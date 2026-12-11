"""Round 20 prototypes (docs/loop/round-20-review.md, section 3). Nothing in src/ is edited: each candidate wraps a
function of the installed library in-process and is scored on dev data only. Candidates are switched on by the
environment variable R20_ON (comma-separated), read at import, so pool workers patch themselves too.

Candidates:
- `near`: a string field of a structured extraction (`ground(dict, ...)`) that is not a span of a source must have
  its words near each other in one source (its numbers and dates, checked on their own, aside): every word within W characters of one occurrence of its rarest word,
  W = max(200, 3 x the value's length), in the flattened source. At HEAD the words need only stand in one source
  "sentence", and a table of a long PDF text layer has no full stops: one sentence holds thousands of words, so a
  name taken from another document passes when its words are scattered through this one. Text answers untouched.
- `heading` (with `near`, and `--rows`): a list record's string that `near` flags passes when every word of it (its
  checked numbers and dates aside) stands on the record's row (`_located` and `_row_of`, as rows=True finds it),
  on the line either side of it, or on one of the two nearest lines above the row that hold no digit and some
  letter (its group heading: the issuer of a bond schedule). Records without a row are untouched.
  R20_HEAD_K, R20_ROW_SPAN, R20_HEAD_SKIPREP and R20_HEAD_SMALL tune it (defaults 2, 1, off, off).

    R20_ON=near,heading .venv/bin/python -I benchmarks/round20_candidates.py long --jobs 8 --rows

    .venv/bin/python -I benchmarks/round20_candidates.py long --jobs 4            # HEAD
    R20_ON=near .venv/bin/python -I benchmarks/round20_candidates.py long --jobs 4
    R20_ON=near .venv/bin/python -I benchmarks/round20_candidates.py short --jobs 4
"""

from __future__ import annotations

import argparse
import bisect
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

ON = {x for x in os.environ.get("R20_ON", "").split(",") if x}
_WORD = re.compile(r"[a-z0-9]+")
_IN_FIELDS = [False]


@functools.lru_cache(maxsize=64)
def _index(flat: str) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for m in _WORD.finditer(flat):
        out.setdefault(m.group(0), []).append(m.start())
    return out


def near(flat_value: str, flat_source: str) -> bool:
    """Every word of the value within W characters of one occurrence of its rarest word."""
    words = list(dict.fromkeys(_WORD.findall(flat_value)))
    if len(words) < 2:
        return True
    idx = _index(flat_source)
    spots = [idx.get(w) for w in words]
    if any(not s for s in spots):
        return False
    w = max(200, 3 * len(flat_value))
    order = sorted(range(len(words)), key=lambda i: len(spots[i]))  # type: ignore[arg-type]
    rare = spots[order[0]]
    for p in rare:  # type: ignore[union-attr]
        ok = True
        for i in order[1:]:
            s = spots[i]
            j = bisect.bisect_left(s, p - w)  # type: ignore[arg-type]
            if j >= len(s) or s[j] > p + w:  # type: ignore[arg-type,index]
                ok = False
                break
        if ok:
            return True
    return False


_orig_extractive = G._extractive
_orig_fields = G._fields


def _extractive(text, checks, findings, given, step, flats=None):  # type: ignore[no-untyped-def]
    n = len(checks)
    _orig_extractive(text, checks, findings, given, step, flats)
    if not _IN_FIELDS[0] or len(checks) != n or flats is None:
        return  # flagged at HEAD already, or a text answer
    flat = G._flat(text)
    if not flat or any(flat in f for f in flats):
        return  # a span
    rest = text
    # its checked values (numbers, dates) are sourced on their own: only its words must be near
    for c in checks:
        rest = rest.replace(G._shown(c), " ", 1)
    words = G._flat(rest)
    if any(near(words, f) for f in flats):
        return
    why = "its words stand in the sources, but never near each other"
    checks.append(G.ValueCheck(step, "text", text, "sentence", "unsourced", None, "extractive", why))
    findings.append(Finding("unsupported_words", "warn", step, f'"{text}": {why}', "text"))


def _fields(*a: Any, **kw: Any) -> Any:
    _IN_FIELDS[0] = True
    try:
        return _orig_fields(*a, **kw)
    finally:
        _IN_FIELDS[0] = False


if "near" in ON:
    G._extractive = _extractive
    G._fields = _fields


# `heading` (phase 2, needs near and rows=True): a list record's string that `near` flags passes when every one
# of its words stands on or near the record's row, or in the heading above that row.
_NEAR_WHY = "its words stand in the sources, but never near each other"
_ROW_SPAN = int(os.environ.get("R20_ROW_SPAN", "1"))  # lines either side of the row that count as near it
_HEAD_K = int(os.environ.get("R20_HEAD_K", "2"))  # number-free lines above the row that count as its heading
_LETTERS = re.compile(r"[^\W\d_]")


def _line(lines: Any, raw: str, k: int) -> str:
    end = lines.starts[k + 1] - 1 if k + 1 < len(lines.starts) else len(raw)
    return raw[lines.starts[k] : end]


_HEAD_SKIPREP = (
    os.environ.get("R20_HEAD_SKIPREP", "") == "1"
)  # skip lines written more than once (page headers)
_HEAD_SMALL = (
    os.environ.get("R20_HEAD_SMALL", "") == "1"
)  # a heading may hold whole numbers under 100 ("Luxco 4")
_NUMS = re.compile(r"[0-9][0-9,.]*")


@functools.lru_cache(maxsize=64)
def _repeated(raw: str) -> frozenset[str]:
    seen: dict[str, int] = {}
    for t in raw.split("\n"):
        t = t.strip()
        seen[t] = seen.get(t, 0) + 1
    return frozenset(t for t, c in seen.items() if c > 1)


def _numberless(t: str) -> bool:
    if not _HEAD_SMALL:
        return not G._DIGIT.search(t)
    return all(x.isdigit() and int(x) < 100 for x in _NUMS.findall(t))


def _heading_words(raw: str, lines: Any, row: int) -> set[str]:
    """The words on the row and the `_ROW_SPAN` lines either side, and on the `_HEAD_K` nearest lines above the
    row that hold no digit and some letter: the record's group heading (two, since a page header or a
    "Chemicals (continued)" line can stand between the issuer and its row)."""
    n = len(lines.starts)
    parts = [_line(lines, raw, k) for k in range(max(0, row - _ROW_SPAN), min(n, row + _ROW_SPAN + 1))]
    rep = _repeated(raw) if _HEAD_SKIPREP else frozenset()
    got, k = 0, row - 1
    while k >= 0 and got < _HEAD_K:
        t = _line(lines, raw, k)
        if _numberless(t) and _LETTERS.search(t) and t.strip() not in rep:
            parts.append(t)
            got += 1
        k -= 1
    return set(_WORD.findall(G._flatten("\n".join(parts))))


_orig_rows_check = G._rows_check
HEAD_STATS = {"rescued": 0, "no_row": 0, "missed": 0}


def _rows_check(answer: Any, rep: Any) -> None:
    _orig_rows_check(answer, rep)
    flagged = {i for i, c in enumerate(rep.checks) if c.explanation == _NEAR_WHY and c.status == "unsourced"}
    if not flagged:
        return
    by_path = {rep.paths[i]: i for i in flagged}
    own: dict[str, list[Any]] = {}
    for p, c in zip(rep.paths, rep.checks, strict=True):
        if p in by_path and c.kind != "sentence":
            own.setdefault(p, []).append(c)
    tools = [raw for ref, raw in rep.given if not ref.startswith("user")]
    drop: set[int] = set()
    for _at, path, fields in G._records(answer):
        keys = [k for k in fields if f"{path}.{k}" in by_path]
        if not keys:
            continue
        for raw in tools:
            lines = G._lines_long(raw) if len(raw) > 2000 else G._Lines(raw)
            row = G._row_of(G._located(fields, lines))
            if row is None:
                HEAD_STATS["no_row"] += len(keys)
                continue
            have = _heading_words(raw, lines, row)
            for k in keys:
                i = by_path[f"{path}.{k}"]
                v = fields[k]
                rest = v
                for c in own.get(f"{path}.{k}", ()):  # its checked values (numbers, dates) aside, as `near`
                    rest = rest.replace(G._shown(c), " ", 1)
                words = set(_WORD.findall(G._flat(rest)))
                if words <= have:
                    drop.add(i)
                else:
                    HEAD_STATS["missed"] += 1
    if drop:
        HEAD_STATS["rescued"] += len(drop)
        texts = {rep.checks[i].value for i in drop}
        keep = [i for i in range(len(rep.checks)) if i not in drop]
        rep.checks[:] = [rep.checks[i] for i in keep]
        rep.paths[:] = [rep.paths[i] for i in keep]
        rep.findings[:] = [
            f
            for f in rep.findings
            if not (f.type == "unsupported_words" and any(f'"{t}"' in f.message for t in texts))
        ]


if "heading" in ON:
    G._rows_check = _rows_check


# ---------------------------------------------------------------------------------------------------- scoring


def _ground(rows: bool) -> Any:
    import extractbench_long_suite as el

    return el._rows_ground() if rows else None


def _long_one(i: int, rows: bool = False) -> dict[str, Any]:
    import extractbench_long_suite as el

    before = dict(HEAD_STATS)
    out = el.replay(el.records("dev")[i], "dev", _ground(rows))
    return {**out, "head": {k: HEAD_STATS[k] - before[k] for k in HEAD_STATS}}


@functools.cache
def _short_rules() -> dict[str, str]:
    import extractbench_suite as eb

    return {
        json.loads(x)["id"]: json.loads(x).get("field_rules") or ""
        for x in (eb.DATA / "raw" / "short.jsonl").open()
    }


def _short_one(i: int, rows: bool = False) -> dict[str, Any]:
    import extractbench_long_suite as el
    import extractbench_suite as eb

    r = eb.records("dev")[i]
    r = {**r, "split": "short", "policy": el._policies(_short_rules().get(r["id"], ""))}
    el._pools.cache_clear()
    el.records = functools.cache(  # type: ignore[assignment]
        lambda which, scope=True: [{**x, "split": "short"} for x in eb.records("dev")]
    )
    return el.replay(r, "dev", _ground(rows))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["long", "short"])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json")
    ap.add_argument("--rows", action="store_true", help="check with ground(..., rows=True)")
    a = ap.parse_args()
    import extractbench_long_suite as el

    if a.mode == "long":
        recs = el.records("dev")
        order = sorted(range(len(recs)), key=lambda i: -len(recs[i]["text"]))
        with ProcessPoolExecutor(a.jobs) as pool:
            got = dict(zip(order, pool.map(functools.partial(_long_one, rows=a.rows), order), strict=True))
        outs = [got[i] for i in range(len(recs))]
    else:
        import extractbench_suite as eb

        n = len(eb.records("dev"))
        with ProcessPoolExecutor(a.jobs) as pool:
            outs = list(pool.map(functools.partial(_short_one, rows=a.rows), range(n)))
    res = {"on": sorted(ON), "rows": a.rows, "mode": a.mode, **el.summarize(outs)}
    if "heading" in ON and a.mode == "long":
        res["heading"] = {k: sum(o["head"][k] for o in outs) for k in HEAD_STATS}
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": res, "outs": outs}))


if __name__ == "__main__":
    main()
