"""Round 18 prototypes (docs/loop/round-18-review.md, section 7). Nothing in src/ is edited: each candidate wraps
or replaces a function of the installed library in-process, and is scored on dev data only.

Modes:
- `tables`: binding reads markdown pipe tables and HTML tables, not only JSON rows (phase 1);
- `precision`: binding's reader fixes, each alone and together (phase 2):
  - `cue`: in a sentence that compares ("compared to", "from", "prior year", "than", "versus"), a number is bound
    only by a cue written against it ("2019: $5", "$5 (2019)", "$5 in 2019", a "respectively" list), never by
    the one year its clause names;
  - `clause`: the row holding the number must share a word with the number's clause, not with the whole answer;
  - `small`: a whole number under 100 is never bound (it matches some other row's cell by chance);
- `json`: grounding a structured extraction, every scalar of a JSON object, against the document (phase 3);
- `speed`: `ground` p50 at HEAD and with each candidate, interleaved, on MultiHiertt and RAGBench dev.

    .venv/bin/python -I benchmarks/round18_candidates.py tables --jobs 12
    .venv/bin/python -I benchmarks/round18_candidates.py precision --jobs 12
    .venv/bin/python -I benchmarks/round18_candidates.py json --jobs 12
    .venv/bin/python -I benchmarks/round18_candidates.py speed
"""

from __future__ import annotations

import argparse
import functools
import html
import json
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "src"), str(HERE)]

from figured import binding  # noqa: E402

_ORIG_ROWS = binding._rows
_ORIG_MISBOUND = binding.misbound

# ------------------------------------------------------------------------------------------- tables (phase 1)

_MD_LINE = re.compile(r"^[ \t]*\|(.*)\|[ \t]*$")
_MD_RULE = re.compile(r"^[ \t]*:?-{3,}:?[ \t]*$")
_TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
_TR = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_TD = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def _markdown_tables(raw: str) -> list[list[list[Any]]]:
    out: list[list[list[Any]]] = []
    rows: list[list[Any]] = []
    for line in [*raw.split("\n"), ""]:
        m = _MD_LINE.match(line)
        if m:
            cells = [c.strip() for c in m.group(1).split("|")]
            if not all(_MD_RULE.match(c) or not c for c in cells):
                rows.append(cells)
            continue
        if len(rows) >= 2:
            out.append(rows)
        rows = []
    return out


def _html_tables(raw: str) -> list[list[list[Any]]]:
    out = []
    for t in _TABLE.finditer(raw):
        rows = []
        for tr in _TR.finditer(t.group(0)):
            cells = [" ".join(html.unescape(_TAG.sub(" ", c)).split()) for c in _TD.findall(tr.group(1))]
            if any(cells):
                rows.append(cells)
        if len(rows) >= 2:
            out.append(rows)
    return out


def rows_any(raw: str) -> list[list[list[Any]]]:
    out = _ORIG_ROWS(raw)
    if "|" in raw:
        out += _markdown_tables(raw)
    if "<t" in raw.lower():
        out += _html_tables(raw)
    return out


# ---------------------------------------------------------------------------------------- precision (phase 2)

_COMPARES = re.compile(
    r"(?<![a-z])(?:compared|from|prior|previous|preceding|than|versus|vs|over)(?![a-z])", re.I
)


def _cued(text: str, a: int, b: int) -> bool:
    """A year written against the number itself, by one of named_year's cues."""
    before = text[max(0, a - 40) : a]
    if ":" in before and binding._YEAR_BEFORE.search(before):
        return True
    m = binding._YEAR_AFTER.match(text, b)
    if m and m.end() - b <= 30:
        return True
    m = binding._IN_YEAR.match(binding._lower(text[b : b + 100]))
    if m and m.end() <= 30:
        return True
    bounds = binding._Bounds(text)
    s, e = bounds.around(bounds.sentences, a, b)
    return "respectively" in binding._lower(text[s:e])


def make_misbound(fixes: frozenset[str]) -> Any:
    def misbound(text: str, numbers: list[tuple[int, int, str]], sources: list[tuple[str, str]]) -> list[Any]:
        out = _ORIG_MISBOUND(text, numbers, sources)
        if not out:
            return out
        bounds = binding._Bounds(text)
        keep = []
        for f in out:
            if "small" in fixes:
                v = binding._value(text[f.start : f.end])
                if v is not None and v < 100 and float(v).is_integer():
                    continue
            if "cue" in fixes:
                s, e = bounds.around(bounds.sentences, f.start, f.end)
                if _COMPARES.search(text[s:e]) and not _cued(text, f.start, f.end):
                    continue
            if "side" in fixes and not _cued(text, f.start, f.end):
                s, e = bounds.around(bounds.sentences, f.start, f.end)
                marks = [m.start() for m in _COMPARES.finditer(text, s, e)]
                ys = [p for p, y in bounds.years_in(s, e) if y == f.year]
                if marks and ys and all(any(min(f.start, p) < m < max(f.end, p) for m in marks) for p in ys):
                    continue
            if "clause" in fixes:
                s, e = bounds.around(bounds.clauses, f.start, f.end)
                if not f.cell.words & binding._words(text[s:e]):
                    continue
            keep.append(f)
        return keep

    return misbound


def install(tables: bool = False, fixes: frozenset[str] = frozenset()) -> None:
    binding._rows = rows_any if tables else _ORIG_ROWS
    binding.misbound = make_misbound(fixes) if fixes else _ORIG_MISBOUND


# ------------------------------------------------------------------------------------ structured extraction


@functools.lru_cache(maxsize=64)
def _doc_numbers(text: str) -> tuple[float, ...]:
    from figured.extract import extract_numbers

    return tuple(sorted({abs(f.value) for f in extract_numbers(text)}))


def json_leaf(value: Any, text: str, path: str) -> bool:
    """Phase 3's rule for one scalar of an extraction: a number must be a number the document writes (read by
    figured's own reader, so "22,027", "$22,027.00" and "(22,027)" all hold 22027; no count is exempt, since a
    field's value is never prose); a string must be a span of the document or have every word in one of its
    sentences (`ground(..., extractive=True)`), and any value it holds (date, ID, amount) must be sourced."""
    from figured import ground

    if isinstance(value, int | float):
        nums = _doc_numbers(text)
        v = abs(float(value))
        tol = 1e-9 * max(1.0, v)
        import bisect

        i = bisect.bisect_left(nums, v - tol)
        return not (i < len(nums) and abs(nums[i] - v) <= tol)
    return not ground(str(value), [text], extractive=True).ok


# ------------------------------------------------------------------------------------------ scoring helpers


def _mh(which: str, fmt: str, tables: bool, fixes: tuple[str, ...], u: dict[str, Any]) -> dict[str, Any]:
    import multihiertt_suite as mh

    install(tables, frozenset(fixes))
    return mh.replay(u, which, fmt)


def score_mh(fmt: str, tables: bool, fixes: tuple[str, ...], jobs: int) -> dict[str, Any]:
    import multihiertt_suite as mh

    us = mh.units("dev")
    from multiprocessing import Pool

    with Pool(jobs) as pool:
        outs = pool.map(functools.partial(_mh, "dev", fmt, tables, fixes), us, chunksize=64)
    return mh.summarize(us, outs)


def _rb_one(tables: bool, fixes: tuple[str, ...], item: tuple[str, str, list[str], str]) -> bool:
    from figured import ground

    install(tables, frozenset(fixes))
    _, text, sources, question = item
    return not ground(text, sources, question=question).ok


def score_rb_bind(tables: bool, fixes: tuple[str, ...], jobs: int) -> dict[str, Any]:
    """RAGBench's frozen wrong-year set (round 16), dev: the scorecard's `bind_caught`."""
    import ragbench_suite as rb

    frozen = json.loads((HERE / "cases" / "ragbench_dev_bind.json").read_text())
    recs = {f"{r['id']}|{r['model']}": r for r in rb.records("dev")}
    orig = [("o", recs[k]["response"], recs[k]["sources"], recs[k]["question"]) for k in frozen["originals"]]
    bad = [("c", c["bad"], recs[c["key"]]["sources"], recs[c["key"]]["question"]) for c in frozen["cases"]]
    from multiprocessing import Pool

    with Pool(jobs) as pool:
        fo = pool.map(functools.partial(_rb_one, tables, fixes), orig, chunksize=64)
        fc = pool.map(functools.partial(_rb_one, tables, fixes), bad, chunksize=64)
    return {
        "bind_caught": round(100 * sum(fc) / len(fc), 2),
        "bind_originals_flagged": round(100 * sum(fo) / len(fo), 2),
    }


# ------------------------------------------------------------------------------------------------- modes


def mode_tables(jobs: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for fmt in ("json", "markdown", "html"):
        out[f"head_{fmt}"] = score_mh(fmt, False, (), jobs)
        out[f"tables_{fmt}"] = score_mh(fmt, True, (), jobs)
    out["ragbench_bind_tables"] = score_rb_bind(True, (), jobs)
    return out


VARIANTS = {
    "head": (),
    "cue": ("cue",),
    "side": ("side",),
    "clause": ("clause",),
    "small": ("small",),
    "side+clause": ("side", "clause"),
    "side+clause+small": ("side", "clause", "small"),
}


def mode_precision(jobs: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, fixes in VARIANTS.items():
        out[name] = {
            "multihiertt_json": score_mh("json", False, fixes, jobs),
            "multihiertt_markdown_with_tables": score_mh("markdown", True, fixes, jobs),
            "ragbench_bind": score_rb_bind(False, fixes, jobs),
        }
        print(name, json.dumps(out[name]), flush=True)
    return out


def mode_speed(n: int = 1500, rounds: int = 5) -> dict[str, Any]:
    """`ground` p50, interleaved: HEAD, then each candidate, on the same answers in the same process."""
    import multihiertt_suite as mh
    import ragbench_suite as rb

    from figured import ground

    us = mh.units("dev")[:n]
    mh_items = [(u["text"], list(mh._sources("dev", u["doc"], "markdown")), None) for u in us]
    rb_items = [(r["response"], r["sources"], r["question"]) for r in rb.records("dev")][:n]
    configs = {
        "head": (False, frozenset()),
        "tables": (True, frozenset()),
        "tables+side": (True, frozenset(("side",))),
    }
    times: dict[str, dict[str, list[float]]] = {k: {"multihiertt": [], "ragbench": []} for k in configs}
    for _ in range(rounds):
        for name, (t, f) in configs.items():
            install(t, f)
            for setname, items in (("multihiertt", mh_items), ("ragbench", rb_items)):
                for text, src, q in items:
                    t0 = time.perf_counter()
                    ground(text, src, question=q)
                    times[name][setname].append(time.perf_counter() - t0)
    install()
    return {
        name: {s: round(1e6 * statistics.median(v), 1) for s, v in d.items()} for name, d in times.items()
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["tables", "precision", "json", "speed"])
    ap.add_argument("--jobs", type=int, default=12)
    ap.add_argument("--variants", help="comma-separated names from VARIANTS (precision mode)")
    ap.add_argument("--json")
    a = ap.parse_args()
    if a.variants:
        for k in [k for k in VARIANTS if k not in a.variants.split(",")]:
            del VARIANTS[k]
    if a.mode == "tables":
        out = mode_tables(a.jobs)
    elif a.mode == "precision":
        out = mode_precision(a.jobs)
    elif a.mode == "json":
        import extractbench_suite as eb

        out = eb.candidates(a.jobs)
    else:
        out = mode_speed()
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
