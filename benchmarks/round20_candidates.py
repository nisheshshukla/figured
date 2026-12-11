"""Round 20 prototypes (docs/loop/round-20-review.md, section 3). Nothing in src/ is edited: each candidate wraps a
function of the installed library in-process and is scored on dev data only. Candidates are switched on by the
environment variable R20_ON (comma-separated), read at import, so pool workers patch themselves too.

Candidates:
- `near`: a string field of a structured extraction (`ground(dict, ...)`) that is not a span of a source must have
  its words near each other in one source (its numbers and dates, checked on their own, aside): every word within W characters of one occurrence of its rarest word,
  W = max(200, 3 x the value's length), in the flattened source. At HEAD the words need only stand in one source
  "sentence", and a table of a long PDF text layer has no full stops: one sentence holds thousands of words, so a
  name taken from another document passes when its words are scattered through this one. Text answers untouched.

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


# ---------------------------------------------------------------------------------------------------- scoring


def _long_one(i: int) -> dict[str, Any]:
    import extractbench_long_suite as el

    return el.replay(el.records("dev")[i], "dev")


@functools.cache
def _short_rules() -> dict[str, str]:
    import extractbench_suite as eb

    return {
        json.loads(x)["id"]: json.loads(x).get("field_rules") or ""
        for x in (eb.DATA / "raw" / "short.jsonl").open()
    }


def _short_one(i: int) -> dict[str, Any]:
    import extractbench_long_suite as el
    import extractbench_suite as eb

    r = eb.records("dev")[i]
    r = {**r, "split": "short", "policy": el._policies(_short_rules().get(r["id"], ""))}
    el._pools.cache_clear()
    el.records = functools.cache(  # type: ignore[assignment]
        lambda which, scope=True: [{**x, "split": "short"} for x in eb.records("dev")]
    )
    return el.replay(r, "dev")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["long", "short"])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json")
    a = ap.parse_args()
    import extractbench_long_suite as el

    if a.mode == "long":
        recs = el.records("dev")
        order = sorted(range(len(recs)), key=lambda i: -len(recs[i]["text"]))
        with ProcessPoolExecutor(a.jobs) as pool:
            got = dict(zip(order, pool.map(_long_one, order), strict=True))
        outs = [got[i] for i in range(len(recs))]
    else:
        import extractbench_suite as eb

        n = len(eb.records("dev"))
        with ProcessPoolExecutor(a.jobs) as pool:
            outs = list(pool.map(_short_one, range(n)))
    res = {"on": sorted(ON), "mode": a.mode, **el.summarize(outs)}
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": res, "outs": outs}))


if __name__ == "__main__":
    main()
