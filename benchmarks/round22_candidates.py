"""Round 22 prototypes (docs/loop/round-22-review.md, section 3). Nothing in src/ is edited: each candidate wraps a
function of the library in-process and is scored on dev data only. Candidates are switched on by the environment
variable R22_ON (comma-separated), read at import, so pool workers patch themselves too.

Every run also keeps, per leaf, the value and the corrupted value (`v`, `bv`), so slips can be sorted by kind.

    PYTHONPATH=src .venv/bin/python benchmarks/round22_candidates.py vrdu --jobs 6 --json OUT     # HEAD
    R22_ON=spanstr PYTHONPATH=src .venv/bin/python benchmarks/round22_candidates.py vrdu --jobs 6 --json OUT
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import figured.grounding as G  # noqa: E402
from figured.agents.monitor import Finding  # noqa: E402

ON = {x for x in os.environ.get("R22_ON", "").split(",") if x}
STATS = {"checked": 0, "flagged": 0}

# ------------------------------------------------------------------------------------------------ spanstr
# A string field that got no check at all from the text, number, date and word checks (HEAD: a name, an
# address, a title, a program description; or a value of words the word check skipped) must be a span of one
# source once both are flattened (`G._flat`: lowered, every run of non-alphanumerics dropped), which is how an
# address across lines ("123 Main St\nSpringfield") or a value with different spacing or punctuation still
# matches. Variants:
#   R22_MINLEN (default 1): only values whose flattened form has at least this many characters.
#   R22_NEAR=1: a value that fails the span test passes when `near` (its words within the window) would pass.
#   R22_ONLYUNCHECKED=0: also when the field holds checks that are all sourced (default 1: only with no check).
_MINLEN = int(os.environ.get("R22_MINLEN", "1"))
_ALSO_NEAR = os.environ.get("R22_NEAR", "") == "1"
_ONLY_UNCHECKED = os.environ.get("R22_ONLYUNCHECKED", "1") == "1"
_IN_FIELDS = [False]

_orig_check_text = G._check_text
_orig_fields = G._fields


@functools.lru_cache(maxsize=64)
def _flat_src(raw: str) -> str:
    return G._flat(raw)


def _check_text(m: Any, text: str, opts: Any, extractive: bool, flats: Any = None) -> Any:
    checks, findings = _orig_check_text(m, text, opts, extractive, flats)
    if not _IN_FIELDS[0] or extractive:
        return checks, findings
    if checks and (_ONLY_UNCHECKED or any(c.status != "sourced" for c in checks)):
        return checks, findings
    flat = G._flat(text)
    if len(flat) < _MINLEN:
        return checks, findings
    STATS["checked"] += 1
    tools = [s.raw for s in m.store.sources if s.kind == "tool"]
    if not tools or any(flat in _flat_src(raw) for raw in tools):
        return checks, findings
    if _ALSO_NEAR and any(G._near(text, _flat_words(raw)) for raw in tools):
        return checks, findings
    STATS["flagged"] += 1
    why = "no source holds this value, even with spacing and punctuation set aside"
    checks = [*checks, G.ValueCheck(m.step, "text", text, "text", "unsourced", None, "as_written", why)]
    findings = [*findings, Finding("unsourced", "warn", m.step, f'"{text[:60]}": {why}', "text")]
    return checks, findings


@functools.lru_cache(maxsize=64)
def _flat_words(raw: str) -> str:
    return " ".join(G._ALNUM.findall(raw.lower()))


def _fields(*a: Any, **kw: Any) -> Any:
    _IN_FIELDS[0] = True
    try:
        return _orig_fields(*a, **kw)
    finally:
        _IN_FIELDS[0] = False


if "spanstr" in ON:
    G._check_text = _check_text
    G._fields = _fields


# --------------------------------------------------------------------------------------------- wordspan
# A string field with letters goes to `_extractive` (HEAD): it passes when it is a flattened span of a source,
# and otherwise when its words stand in one source sentence. It passes too, unchecked, when the value has no
# word of three letters or more ("M-F 5a-6a", "L.U.R.", "N M") or splits into two or more sentences at an
# initial ("Doral S. Cooper", "Robert D. Stryk."): `_extractive` reads exactly one sentence. Fields only.
# R22_WS (comma-separated) picks which of the passes now also need the flattened span:
#   nowords  - the value has no scored sentence (no content word);
#   multi    - two or more scored sentences: flagged when any lacks a word its best source sentence holds
#              (HEAD's one-sentence test, per sentence; not the span test);
#   multispan - two or more scored sentences: flagged unless a span;
#   all      - every value that is not a span (the substring baseline, flattened).
# R22_WS_MAXWORDS (default 0, no limit): only values of at most this many words.
#   multimiss - two or more scored sentences: flagged only when a content word stands in no source at all.
# R22_TEXT=1: also text answers under `extractive=True` (HEAD's one-sentence test), but only for an answer that
# is one sentence once the breaks after an abbreviation are joined ("JAMES W. NANTZ III", "Glu Mobile, Inc.
# f/k/a Sorrent, Inc."): the R22_WS rule for multi applies to it. A paragraph of real sentences is untouched.
_WS = {x for x in os.environ.get("R22_WS", "nowords,multi").split(",") if x}
_WS_MAXWORDS = int(os.environ.get("R22_WS_MAXWORDS", "0"))
_TEXT = os.environ.get("R22_TEXT", "") == "1"
_orig_extractive = G._extractive
_BREAK = re.compile(r"[.!?][ \t\n\r\f\v]+|\n+")
_ABBR = frozenset(
    [
        "inc",
        "co",
        "corp",
        "ltd",
        "llc",
        "lp",
        "llp",
        "plc",
        "mr",
        "mrs",
        "ms",
        "dr",
        "jr",
        "sr",
        "st",
        "no",
        "nos",
        "vs",
        "etc",
        "al",
        "cie",
        "bv",
        "nv",
        "sa",
        "ag",
        "gmbh",
        "pte",
        "pty",
        "dept",
        "univ",
        "assn",
        "intl",
        "bros",
        "mfg",
    ]
)


def _one_sentence(text: str) -> bool:
    """Every break `support` reads in `text` follows an initial ("W."), an abbreviation ("Inc.", "f/k/a.") or
    runs into a lower-case word: the text is one sentence written with abbreviations."""
    for m in _BREAK.finditer(text):
        if m.group(0)[0] != ".":
            return False
        before = re.search(r"([A-Za-z/&]+)$", text[: m.start()])
        tok = before.group(1).lower().replace("/", "") if before else ""
        after = text[m.end() : m.end() + 1]
        if len(tok) == 1 or tok in _ABBR or tok in ("fka", "dba", "aka") or (after and after.islower()):
            continue
        return False
    return True


def _extractive(
    text: str, checks: list[Any], findings: list[Any], given: Any, step: int, flats: Any = None
) -> None:
    n = len(checks)
    _orig_extractive(text, checks, findings, given, step, flats)
    if len(checks) > n:
        return
    in_text = not _IN_FIELDS[0]
    if in_text and not (_TEXT and _one_sentence(text)):
        return
    flat = G._flat(text)
    if not flat:
        return
    if flats is None:
        flats = [G._flat(raw) for _, raw in given]
    if any(flat in f for f in flats):
        return
    if _WS_MAXWORDS and len(text.split()) > _WS_MAXWORDS:
        return
    rows = G.support_rows(text, given, min_words=1, letters=True, drop=G._YES)
    why = ""
    if in_text:
        pass  # only the multi rules below, for an answer of one sentence with abbreviations
    elif "all" in _WS:
        why = "no source holds this value as written"
    if why or (in_text and len(rows) < 2):
        pass
    elif len(rows) > 1 and "multimiss" in _WS:
        miss = [w for r in rows for w in r["missing"]]
        if miss:
            why = "no source holds " + ", ".join(f'"{w}"' for w in miss)
    elif (not rows and "nowords" in _WS) or (len(rows) > 1 and "multispan" in _WS):
        why = "no source holds this value as written"
    elif len(rows) > 1 and "multi" in _WS:
        bad = [r for r in rows if r["unsupported_share"] > 0]
        if bad:
            miss = [w for r in bad for w in r["missing"]]
            why = (
                "no source holds " + ", ".join(f'"{w}"' for w in miss)
                if miss
                else "no one source sentence holds all its words"
            )
    if not why:
        return
    STATS["flagged"] += 1
    checks.append(G.ValueCheck(step, "text", text, "sentence", "unsourced", None, "extractive", why))
    findings.append(Finding("unsupported_words", "warn", step, f'"{text}": {why}', "text"))


if "wordspan" in ON:
    G._extractive = _extractive
    if "spanstr" not in ON:
        G._fields = _fields


# ---------------------------------------------------------------------------------------------------- scoring
def _annotate(r: dict[str, Any], which: str, out: dict[str, Any]) -> dict[str, Any]:
    import extractbench_long_suite as el

    vals = dict(el.eb.leaves(r["expected"]))
    _, bad = el.digit_corruption(r, which)
    for row in out["rows"]:
        row["v"] = vals.get(row["path"])
        if row["path"] in bad:
            row["bv"] = bad[row["path"]]
    return out


def _kw(rows: bool, near: bool) -> dict[str, bool]:
    return {k: True for k, on in (("rows", rows), ("near", near)) if on}


def _ground(rows: bool, near: bool) -> Any:
    from figured import ground

    kw = _kw(rows, near)
    return functools.partial(ground, **kw) if kw else ground


def _vrdu_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import extractbench_long_suite as el
    import vrdu_suite as vs

    r = vs.records("dev")[i]
    return _annotate(r, "dev", el.replay(r, "dev", _ground(rows, near)))


def _cuad_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import cuad_suite as cu
    import extractbench_long_suite as el

    r = cu.records("dev")[i]
    return _annotate(r, "dev", el.replay(r, "dev", _ground(rows, near)))


def _long_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import extractbench_long_suite as el

    r = el.records("dev")[i]
    return _annotate(r, "dev", el.replay(r, "dev", _ground(rows, near)))


@functools.cache
def _short_rules() -> dict[str, str]:
    import extractbench_suite as eb

    return {
        json.loads(x)["id"]: json.loads(x).get("field_rules") or ""
        for x in (eb.DATA / "raw" / "short.jsonl").open()
    }


def _short_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import extractbench_long_suite as el
    import extractbench_suite as eb

    r = eb.records("dev")[i]
    r = {**r, "split": "short", "policy": el._policies(_short_rules().get(r["id"], ""))}
    el._pools.cache_clear()
    el.records = functools.cache(  # type: ignore[assignment]
        lambda which, scope=True: [{**x, "split": "short"} for x in eb.records("dev")]
    )
    return _annotate(r, "dev", el.replay(r, "dev", _ground(rows, near)))


def _cord_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import cord_suite as cs
    import extractbench_long_suite as el

    out = cs._work("dev", i, rows, near)
    try:
        return _annotate(cs.records("dev")[i], "dev", out)
    except Exception:
        return out
    finally:
        del el


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["long", "short", "cord", "vrdu", "cuad"])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json")
    ap.add_argument("--rows", action="store_true")
    ap.add_argument("--near", action="store_true")
    a = ap.parse_args()
    import extractbench_long_suite as el

    if a.mode == "long":
        recs = el.records("dev")
        order = sorted(range(len(recs)), key=lambda i: -len(recs[i]["text"]))
        fn = _long_one
    elif a.mode == "short":
        import extractbench_suite as eb

        order = list(range(len(eb.records("dev"))))
        fn = _short_one
    elif a.mode == "cuad":
        import cuad_suite as cu

        order = list(range(len(cu.records("dev"))))
        fn = _cuad_one
    elif a.mode == "vrdu":
        import vrdu_suite as vs

        order = list(range(len(vs.records("dev"))))
        fn = _vrdu_one
    else:
        import cord_suite as cs

        order = list(range(len(cs.records("dev"))))
        fn = _cord_one
    with ProcessPoolExecutor(min(a.jobs, 6)) as pool:
        got = dict(
            zip(
                order,
                pool.map(functools.partial(fn, rows=a.rows, near=a.near), order, chunksize=4),
                strict=True,
            )
        )
    outs = [got[i] for i in sorted(got)]
    if a.mode == "vrdu":
        import extractbench_long_suite as el2  # vrdu_suite rebinds el.records; summarize is the same

        del el2
    res = {"on": sorted(ON), "rows": a.rows, "near": a.near, "mode": a.mode, **el.summarize(outs)}
    res.pop("worst", None)
    if a.mode == "vrdu":
        res["by_corpus"] = {}
        for schema in ("ad-buy", "registration"):
            s = el.summarize([o for o in outs if o["split"] == schema])
            s.pop("worst", None)
            res["by_corpus"][schema] = {k: s[k] for k in ("all", "string")}
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": res, "outs": outs}, default=str))


if __name__ == "__main__":
    main()
