"""Round 21 prototypes (docs/loop/round-21-review.md, section 3). Nothing in src/ is edited: each candidate wraps a
function of the installed library in-process and is scored on dev data only. Candidates are switched on by the
environment variable R21_ON (comma-separated: numstr, joined, anchor), read at import, so pool workers patch themselves too.

Candidates:
- `anchor` (with --rows): a record's string field with no digit, of four letters or more, that stands on exactly
  one line of the source (as written, not inside a longer word) locates the record's row: when such an anchor
  exists and every anchored string agrees on one line, that line is the row, whatever the record's numbers say.
  At HEAD a row needs three located values (numbers that are not small, strings of six characters holding a
  digit), and a receipt line holds a name, a count under 100 and one price: no row, so no row check.
  R21_ANCHOR_MIN (default 4) is the least length of an anchor; R21_ANCHOR_ONLY=1 uses an anchor only when the
  record has fewer than three located values (HEAD's rule otherwise); R21_ANCHOR_MAXLOC=n only with n or fewer.
- `tight` (with --near): `near`'s window W = max(R21_MIN, R21_K x length) (HEAD: 200 and 3), and, with R21_ORDER=1,
  the value's words must also stand in its order inside the window.

    .venv/bin/python -I benchmarks/round21_candidates.py cord --jobs 6 --rows               # HEAD
    R21_ON=anchor .venv/bin/python -I benchmarks/round21_candidates.py cord --jobs 6 --rows
    R21_ON=anchor .venv/bin/python -I benchmarks/round21_candidates.py long --jobs 6 --rows
"""

from __future__ import annotations

import argparse
import bisect
import functools
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import figured.grounding as G  # noqa: E402

ON = {x for x in os.environ.get("R21_ON", "").split(",") if x}

# ------------------------------------------------------------------------------------------------ anchor
_ANCHOR_MIN = int(os.environ.get("R21_ANCHOR_MIN", "4"))
_ANCHOR_ONLY = os.environ.get("R21_ANCHOR_ONLY", "") == "1"
# R21_ANCHOR_MIN_LONG: the least length of an anchor in a source over 2,000 characters (0: as R21_ANCHOR_MIN)
_ANCHOR_MIN_LONG = int(os.environ.get("R21_ANCHOR_MIN_LONG", "0"))
_ANCHOR_MAXLOC = int(
    os.environ.get("R21_ANCHOR_MAXLOC", "99")
)  # use an anchor only with at most this many located
STATS = {"anchored": 0, "records": 0}


class _Located(dict):  # type: ignore[type-arg]
    anchor: int | None = None


_orig_located = G._located
_orig_row_of = G._row_of


def _located(fields: dict[str, Any], lines: Any) -> dict[str, set[int]]:
    out = _Located(_orig_located(fields, lines))
    STATS["records"] += 1
    spots: set[int] = set()
    for k, v in fields.items():
        if k in out or not isinstance(v, str) or "\n" in v or G._DIGIT.search(v):
            continue
        t = v.strip(G._WS)
        least = _ANCHOR_MIN_LONG if _ANCHOR_MIN_LONG and len(lines.low) > 2000 else _ANCHOR_MIN
        if len(t) < least or not G._LETTER.search(t):
            continue
        got = lines.lines_of(t.translate(G._ASCII_LOWER))
        if len(got) == 1:
            spots |= got
    if len(spots) == 1:
        out.anchor = next(iter(spots))
    return out


def _row_of(located: dict[str, set[int]]) -> int | None:
    a = getattr(located, "anchor", None)
    if a is None:
        return _orig_row_of(located)
    if (_ANCHOR_ONLY and len(located) >= G._ROW_MIN) or len(located) > _ANCHOR_MAXLOC:
        return _orig_row_of(located)
    STATS["anchored"] += 1
    return a


if "anchor" in ON:
    G._located = _located
    G._row_of = _row_of

# ------------------------------------------------------------------------------------------------- tight
_MIN = int(os.environ.get("R21_MIN", "200"))
_K = float(os.environ.get("R21_K", "3"))
_ORDER = os.environ.get("R21_ORDER", "") == "1"


def _near(words: str, flat: str) -> bool:
    seq = G._ALNUM.findall(words)
    ws = list(dict.fromkeys(seq))
    if len(ws) < 2:
        return True
    idx = G._word_places(flat)
    spots = [idx.get(w) for w in ws]
    if not all(spots):
        return False
    w = max(_MIN, _K * len(words))
    order = sorted(range(len(ws)), key=lambda i: len(spots[i]))  # type: ignore[arg-type]
    for p in spots[order[0]]:  # type: ignore[union-attr]
        for i in order[1:]:
            s = spots[i]
            j = bisect.bisect_left(s, p - w)  # type: ignore[arg-type]
            if j >= len(s) or s[j] > p + w:  # type: ignore[index]
                break
        else:
            if not _ORDER:
                return True
            # in order: each next word after the previous, all inside [p - w, p + w]
            at = p - w - 1
            ok = True
            for x in seq:
                s = idx[x]
                j = bisect.bisect_right(s, at)
                if j >= len(s) or s[j] > p + w:
                    ok = False
                    break
                at = s[j]
            if ok:
                return True
    return False


if "tight" in ON:
    G._near = _near


# ------------------------------------------------------------------------------------------------ numstr
# A string field that is a number as written ("25.000", "Rp 25.000", "1.00", "x2", "14.545"), with at most
# R21_LETTERS letters beside its digits, and that the text check gave no number check (HEAD reads "25.000" as
# 25.0, a small number, and checks none): each digit run of it must stand in one source as a whole token,
# as written ("25.000" is not inside "125.000" or "25.0001"). Structured answers only.
import re  # noqa: E402

from figured.agents.monitor import Finding  # noqa: E402

_NLETTERS = int(os.environ.get("R21_LETTERS", "3"))
_RUN = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
_LET = re.compile(r"[^\W\d_]")
_IN_FIELDS = [False]
NUMSTR = {"checked": 0, "flagged": 0}


@functools.lru_cache(maxsize=256)
def _tokens(raw: str) -> frozenset[str]:
    return frozenset(_RUN.findall(raw))


_orig_check_text = G._check_text
_orig_fields = G._fields


def _check_text(m: Any, text: str, opts: Any, extractive: bool, flats: Any = None) -> Any:
    checks, findings = _orig_check_text(m, text, opts, extractive, flats)
    if not _IN_FIELDS[0] or extractive:
        return checks, findings
    runs = _RUN.findall(text)
    if not runs or len(_LET.findall(text)) > _NLETTERS or checks:
        return checks, findings  # a date or a number checked on its own: HEAD's verdict stands
    NUMSTR["checked"] += 1
    tools = [s.raw for s in m.store.sources if s.kind == "tool"]
    if any(all(r in _tokens(raw) for r in runs) for raw in tools):
        return checks, findings
    flat = G._flat(text)
    if flat and any(flat in G._flat(raw) for raw in tools):
        return checks, findings  # a span of a source ("13342B105" written "13342B 105")
    NUMSTR["flagged"] += 1
    why = "no source writes " + ", ".join(f'"{r}"' for r in runs if not any(r in _tokens(t) for t in tools))
    checks = [*checks, G.ValueCheck(m.step, "text", text, "number", "unsourced", None, "as_written", why)]
    findings = [*findings, Finding("unsourced", "warn", m.step, f'"{text}": {why}', "text")]
    return checks, findings


def _fields(*a: Any, **kw: Any) -> Any:
    _IN_FIELDS[0] = True
    try:
        return _orig_fields(*a, **kw)
    finally:
        _IN_FIELDS[0] = False


if "numstr" in ON:
    G._check_text = _check_text
    G._fields = _fields


# "joined" (added by the main session, round 21 section 5): with two or more digit runs, the runs must stand in
# one source in order, each pair apart by 1 to 3 characters that are neither letter nor digit.
@functools.lru_cache(maxsize=4096)
def _joined(runs: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(r"(?<![0-9])" + r"[^0-9A-Za-z]{1,3}".join(map(re.escape, runs)) + r"(?![0-9])")


def _check_joined(m: Any, text: str, opts: Any, extractive: bool, flats: Any = None) -> Any:
    global _tokens
    runs = tuple(_RUN.findall(text))
    if len(runs) < 2:
        return _check_text(m, text, opts, extractive, flats)
    ok = any(_joined(runs).search(s.raw) for s in m.store.sources if s.kind == "tool")
    keep = _tokens
    _tokens = (lambda raw: frozenset(runs)) if ok else (lambda raw: frozenset())  # type: ignore[assignment]
    try:
        return _check_text(m, text, opts, extractive, flats)
    finally:
        _tokens = keep


if "numstr" in ON and "joined" in ON:
    G._check_text = _check_joined


# ---------------------------------------------------------------------------------------------------- scoring
def _kw(rows: bool, near: bool) -> dict[str, bool]:
    return {k: True for k, on in (("rows", rows), ("near", near)) if on}


def _long_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import extractbench_long_suite as el

    from figured import ground

    kw = _kw(rows, near)
    return el.replay(el.records("dev")[i], "dev", functools.partial(ground, **kw) if kw else None)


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

    from figured import ground

    r = eb.records("dev")[i]
    r = {**r, "split": "short", "policy": el._policies(_short_rules().get(r["id"], ""))}
    el._pools.cache_clear()
    el.records = functools.cache(  # type: ignore[assignment]
        lambda which, scope=True: [{**x, "split": "short"} for x in eb.records("dev")]
    )
    kw = _kw(rows, near)
    return el.replay(r, "dev", functools.partial(ground, **kw) if kw else None)


def _cord_one(i: int, rows: bool, near: bool) -> dict[str, Any]:
    import cord_suite as cs

    return cs._work("dev", i, rows, near)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["long", "short", "cord"])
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
    else:
        import cord_suite as cs

        order = list(range(len(cs.records("dev"))))
        fn = _cord_one
    with ProcessPoolExecutor(min(a.jobs, 8)) as pool:
        got = dict(
            zip(
                order,
                pool.map(functools.partial(fn, rows=a.rows, near=a.near), order, chunksize=4),
                strict=True,
            )
        )
    outs = [got[i] for i in sorted(got)]
    res = {"on": sorted(ON), "rows": a.rows, "near": a.near, "mode": a.mode, **el.summarize(outs)}
    res.pop("worst", None)
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": res, "outs": outs}))


if __name__ == "__main__":
    main()
