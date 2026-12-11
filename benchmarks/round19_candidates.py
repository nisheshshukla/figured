"""Round 19 prototypes (docs/loop/round-19-review.md, section 7). Nothing in src/ is edited: each candidate wraps a
function of the installed library in-process, and is scored on dev data only. Candidates are switched on by name
in `ON`, or for pool workers by the environment variable R19_ON (comma-separated), read at import.

Candidates:
- `zeros`: a digit run written with a leading zero ("007903107", "NJ 07070", "ID 00123") is sourced when a source
  holds the same digits as a whole token. At HEAD it is read as the number 7903107 or 7070, which sources never
  hold as a number (a bare run of five digits or more is an identifier there), and the text fallback searches
  `str(int(value))`, which drops the zeros, and only from 10,000 up;
- `label`: field-label binding for a structured extraction (`ground(dict, ...)`): a number field whose value
  the document writes, but never within a window of any word of its field's name, while the field's words do
  stand next to another number, is flagged as written under another field.

Modes:
- `diff`: every dev report with and without the candidates, byte for byte (to_dict and explain): RAGTruth,
  RAGBench finance and its frozen sets, the ten domains, HaluBench (default and extractive), MultiHiertt (three
  formats, prose and cases), ExtractBench dev (gold and corrupted fields);
- `card`: every untimed scorecard group with the candidates on (`--on`), into a JSON file to compare with HEAD's;
- `extract`: ExtractBench dev with the candidates, beside the substring check, and the scope floors;
- `swap`: ExtractBench dev, a number moved to another field of the same document (substring and HEAD pass it);
- `speed`: `ground` p50 at HEAD and with the candidates, interleaved.

    .venv/bin/python -I benchmarks/round19_candidates.py diff --on zeros --jobs 12
    .venv/bin/python -I benchmarks/round19_candidates.py card --on zeros --jobs 12 --json OUT
    .venv/bin/python -I benchmarks/round19_candidates.py extract --on zeros --jobs 12
    .venv/bin/python -I benchmarks/round19_candidates.py speed --on zeros
"""

from __future__ import annotations

import argparse
import collections
import functools
import json
import os
import re
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "src"), str(HERE)]

from figured import grounding  # noqa: E402
from figured.agents import monitor as mon  # noqa: E402
from figured.agents.monitor import RunMonitor, ValueCheck  # noqa: E402
from figured.agents.store import Hit  # noqa: E402

ON: set[str] = {x for x in os.environ.get("R19_ON", "").split(",") if x}

# ------------------------------------------------------------------------------------------- zeros (phase 1)

_ORIG_TRACE = RunMonitor._trace


def _lead0(lit: str) -> bool:
    return len(lit) >= 2 and lit[0] == "0" and lit.isdigit()


def _trace(
    self: RunMonitor,
    step: int,
    where: str,
    kind: str,
    value: Any,
    findings: list[Any],
    literal: str | None = None,
    *a: Any,
    **kw: Any,
) -> ValueCheck:
    if "zeros" not in ON or where != "text" or kind != "number" or not literal or not _lead0(literal):
        return _ORIG_TRACE(self, step, where, kind, value, findings, literal, *a, **kw)
    mine: list[Any] = []
    check = _ORIG_TRACE(self, step, where, kind, value, mine, literal, *a, **kw)
    if check.status != "sourced":
        i = self.store._search(literal, None, tails=True)  # the digits as written, as a whole token
        if i >= 0:
            return mon._check(step, where, literal, kind, "sourced", Hit(self.store.sources[i], "exact"))
    findings.extend(mine)
    return check


RunMonitor._trace = _trace  # type: ignore[method-assign]

# ------------------------------------------------------------------------------------ label binding (phase 3)

_ORIG_EXTRACTION = grounding._extraction
_WORD = re.compile(r"[a-z]{3,}")
_STOP = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "from",
        "this",
        "that",
        "are",
        "was",
        "per",
        "its",
        "total",
        "amount",
        "value",
        "number",
        "date",
        "name",
        "code",
        "type",
        "other",
        "line",
        "item",
        "items",
        "list",
        "info",
        "information",
        "data",
        "field",
        "fields",
        "details",
        "detail",
    ]
)
LABEL_WINDOW = 80  # characters before a number that may name its field


def _label_words(path: str) -> set[str]:
    """Words of a field's name, last key first ("income.net_income_loss" -> net, income, loss)."""
    keys = [k for k in re.split(r"[.\[\]]", path) if k and not k.isdigit()]
    if not keys:
        return set()
    last = re.sub(r"([a-z])([A-Z])", r"\1 \2", keys[-1]).lower()
    return {w for w in _WORD.findall(last.replace("_", " ")) if w not in _STOP}


@functools.lru_cache(maxsize=64)
def _number_spots(raw: str) -> tuple[list[tuple[float, int]], str]:
    from figured.extract import extract_numbers

    low = raw.lower()
    spots = sorted((v, f.start) for f in extract_numbers(raw) for v in grounding._as_written(f))
    return spots, low


def _near_label(low: str, at: int, words: set[str]) -> bool:
    window = low[max(0, at - LABEL_WINDOW) : at]
    return any(w in window for w in words) or any(w[:5] in window for w in words if len(w) >= 7)


def label_flag(value: float, path: str, raws: list[str]) -> bool:
    """True when the field's value stands in a source only far from every word of its name, while the name's
    words stand before some other number there: the value is likely another field's."""
    words = _label_words(path)
    if not words:
        return False
    want = abs(float(value))
    tol = 1e-9 * max(1.0, want)
    found = labelled_elsewhere = False
    for raw in raws:
        spots, low = _number_spots(raw)
        if not any(w in low for w in words):
            continue
        for v, at in spots:
            near = _near_label(low, at, words)
            if abs(v - want) <= tol:
                found = True
                if near:
                    return False
            elif near:
                labelled_elsewhere = True
    return found and labelled_elsewhere


# ------------------------------------------------------------------------------- row coherence (phase 2)

ROW_MIN = int(os.environ.get("R19_ROW_MIN", "3"))  # located fields a record needs before its row is known
ROW_UNIQ = int(os.environ.get("R19_ROW_UNIQ", "1000000"))  # a field on more lines than this does not vote
ROW_VOTES = int(os.environ.get("R19_ROW_VOTES", "2"))  # fields the row's line must hold
ROW_STRICT = (
    os.environ.get("R19_ROW_STRICT", "0") == "1"
)  # the row's line must be the only one that many hold
ROW_MAJORITY = os.environ.get("R19_ROW_MAJORITY", "1") == "1"  # the row's line must hold most voting fields
ROW_SMALL = (
    os.environ.get("R19_ROW_SMALL", "1") == "1"
)  # whole numbers under 100 neither vote nor are flagged


def _small(v: Any) -> bool:
    return ROW_SMALL and isinstance(v, int | float) and float(v).is_integer() and abs(v) < 100


@functools.lru_cache(maxsize=16)
def _line_index(raw: str, strings: bool) -> tuple[dict[float, set[int]], list[str]]:
    """Each number a source writes, by value, with the lines it stands on; and the lines, lower case."""
    from figured.extract import extract_numbers

    lines = raw.split("\n")
    by: dict[float, set[int]] = {}
    for k, line in enumerate(lines):
        if not any(c.isdigit() for c in line):
            continue
        for f in extract_numbers(line):
            for v in grounding._as_written(f):
                by.setdefault(round(v, 6), set()).add(k)
    return by, [x.lower() for x in lines] if strings else []


def _record_lines(fields: dict[str, Any], raw: str, strings: bool) -> dict[str, set[int]]:
    by, low = _line_index(raw, strings)
    out: dict[str, set[int]] = {}
    for k, v in fields.items():
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, int | float):
            if v == 0 or (ROW_SMALL and _small(v)):
                continue  # a zero, or a count or line number, stands on many rows by chance
            got = by.get(round(abs(float(v)), 6))
        elif strings and isinstance(v, str) and len(v.strip()) >= 6 and any(c.isdigit() for c in v):
            s = v.strip().lower()  # an ID or a date as written: a row's anchor, not checked itself
            got = {i for i, line in enumerate(low) if s in line} if s in raw.lower() else None
        else:
            got = None
        if got:
            out[k] = got
    return out


def row_flags(fields: dict[str, Any], raws: list[str], strings: bool = False) -> set[str]:
    """Number fields of one record that a source writes, but on no line holding the record's row: the line
    most of the record's located fields share (at least two, of at least ROW_MIN located)."""
    for raw in raws:
        ls = _record_lines(fields, raw, strings)
        voters = {k: s for k, s in ls.items() if len(s) <= ROW_UNIQ}
        if len(voters) < ROW_MIN:
            continue
        cnt: collections.Counter[int] = collections.Counter()
        for s in voters.values():
            cnt.update(s)
        best = max(cnt.values())
        if best < ROW_VOTES:
            continue
        home = {line for line, c in cnt.items() if c == best}
        if ROW_STRICT and len(home) > 1:
            continue
        if ROW_MAJORITY and 2 * best <= len(voters):
            continue  # no line holds most of the record: a record laid out down the page, not a row
        return {
            k
            for k, s in ls.items()
            if isinstance(fields[k], int | float) and not _small(fields[k]) and not (s & home)
        }
    return set()


def _home(fields: dict[str, Any], raw: str) -> tuple[int | None, dict[str, set[int]]]:
    """A record's row in `raw` (the one line most of its located fields share, at least two of at least
    ROW_MIN, strings that hold a digit voting too), and where each field stands."""
    ls = _record_lines(fields, raw, True)
    if len(ls) < ROW_MIN:
        return None, ls
    cnt: collections.Counter[int] = collections.Counter()
    for v in ls.values():
        cnt.update(v)
    (line, best), *rest = [*cnt.most_common(2), (None, 0)]
    if best < 2 or 2 * best <= len(ls) or rest[0][1] == best:
        return None, ls  # no row: a record laid out down the page, or two lines tie
    return line, ls


def list_flags(items: list[tuple[str, dict[str, Any]]], raw: str) -> set[tuple[str, str]]:
    """(record path, field) for a number field of a list's record that stands outside its record's block (its
    row and the lines after it, up to the next record's row) and on the row of another record of the list
    whose same field holds that value: a value read from the wrong row."""
    homes = []
    for p, fields in items:
        h, ls = _home(fields, raw)
        homes.append((p, fields, h, ls))
    rows = sorted(h for _, _, h, _ in homes if h is not None)
    owner: dict[tuple[int, str], set[float]] = {}  # (row line, field) -> values the record of that row holds
    for _, fields, h, _ in homes:
        if h is None:
            continue
        for k, v in fields.items():
            if isinstance(v, int | float) and not isinstance(v, bool):
                owner.setdefault((h, k), set()).add(round(abs(float(v)), 6))
    out: set[tuple[str, str]] = set()
    for p, fields, h, ls in homes:
        if h is None:
            continue
        nxt = next((r for r in rows if r > h), 10**9)
        for k, lines in ls.items():
            v = fields[k]
            if not isinstance(v, int | float) or isinstance(v, bool) or _small(v):
                continue
            if any(h <= line < nxt for line in lines):
                continue  # in its own block
            key = round(abs(float(v)), 6)
            if any(line != h and key in owner.get((line, k), ()) for line in lines):
                out.add((p, k))
    return out


def _records(obj: Any, path: str = "") -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _records(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list | tuple):
        for i, v in enumerate(obj):
            p = f"{path}[{i}]"
            if isinstance(v, dict):
                out.append((p, v))
            out += _records(v, p)
    return out


def _extraction(answer: Any, monitor: Any, opts: Any, *rest: Any) -> Any:
    rep = _ORIG_EXTRACTION(answer, monitor, opts, *rest)
    if "rows2" in ON and rep.paths:
        raws = [r for k, r in rep.sources.items() if not k.startswith(("user", "system"))]
        at = {p: i for i, p in enumerate(rep.paths)}
        lists: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for p, rec in _records(answer):
            fields = {k: v for k, v in rec.items() if not isinstance(v, dict | list)}
            lists.setdefault(re.sub(r"\[\d+\]$", "", p), []).append((p, fields))
        for items in lists.values():
            if len(items) < 2:
                continue
            for raw in raws:
                for p, k in list_flags(items, raw):
                    i = at.get(f"{p}.{k}")
                    if i is None or rep.checks[i].status != "sourced":
                        continue
                    c = rep.checks[i]
                    why = f"{c.value} stands on the row of another record of the list, not on {p}'s row"
                    rep.checks[i] = ValueCheck(
                        c.step, c.where, c.value, "number", "unsourced", c.source, "misbound", why
                    )
    if ("rows" in ON or "rows_s" in ON) and rep.paths:
        raws = [r for k, r in rep.sources.items() if not k.startswith(("user", "system"))]
        at = {p: i for i, p in enumerate(rep.paths)}
        for p, rec in _records(answer):
            fields = {k: v for k, v in rec.items() if not isinstance(v, dict | list)}
            for k in row_flags(fields, raws, "rows_s" in ON):
                i = at.get(f"{p}.{k}")
                if i is None or rep.checks[i].status != "sourced":
                    continue
                c = rep.checks[i]
                why = f"{c.value} is in the document, but not on the row of {p}'s other values"
                rep.checks[i] = ValueCheck(
                    c.step, c.where, c.value, "number", "unsourced", c.source, "misbound", why
                )
    if "label" not in ON:
        return rep
    raws = [r for k, r in rep.sources.items()]
    for i, c in enumerate(rep.checks):
        if c.kind != "number" or c.status != "sourced" or not rep.paths:
            continue
        try:
            v = float(str(c.value))
        except ValueError:
            continue
        if label_flag(v, rep.paths[i], raws):
            why = f"{c.value} stands in the document, but not under any word of {rep.paths[i]}"
            rep.checks[i] = ValueCheck(
                c.step, c.where, c.value, "number", "unsourced", c.source, "misbound", why
            )
    return rep


grounding._extraction = _extraction

# ------------------------------------------------------------------------------- support index (phase 3)

from figured import support as _sup  # noqa: E402

_ORIG_SUPPORT = grounding.support_rows


@functools.lru_cache(maxsize=32)
def _source_index(raw: str, letters: bool) -> tuple[list[tuple[int, int]], dict[str, list[int]]]:
    """A source's sentences, and for each content stem the sentences holding it: read once per source, not
    once per field of an extraction."""
    word = _sup._LETTER_WORD if letters else _sup._WORD
    stems = _sup._STEMS
    bounds = _sup._bounds(raw)
    index: dict[str, list[int]] = {}
    for u, (s, e) in enumerate(bounds):
        seen = set()
        for w in word.findall(raw, s, e):
            st = stems.get(w)
            if st is None:
                st = _sup._stem(w)
            if st:
                seen.add(st)
        for st in seen:
            index.setdefault(st, []).append(u)
    return bounds, index


def fast_support(
    answer: str,
    given: Any,
    *,
    min_words: int = _sup.MIN_WORDS,
    letters: bool = False,
    drop: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """`figured.support.support` with each source's sentence index cached: the same rows."""
    if "fastsupport" not in ON:
        return _ORIG_SUPPORT(answer, given, min_words=min_words, letters=letters, drop=drop)
    stems = _sup._STEMS
    if len(stems) > _sup._STEMS_MAX:
        stems.clear()
    word = _sup._LETTER_WORD if letters else _sup._WORD
    scored = []
    for s, e in _sup._bounds(answer):
        words = []
        for w in word.findall(answer, s, e):
            st = stems.get(w)
            if st is None:
                st = stems[w] = _sup._stem(w)
            if st and st not in drop:
                words.append((st, w))
        if len(words) >= min_words:
            scored.append((*_sup._trim(answer, s, e), words))
    if not scored:
        return []
    sources = [(ref, raw, *_source_index(raw, letters)) for ref, raw in given]
    out: list[dict[str, Any]] = []
    for s, e, words in scored:
        counts: dict[str, int] = {}
        for w, _ in words:
            counts[w] = counts.get(w, 0) + 1
        best, at = 0, None  # at: (source, sentence), the earliest of the best
        held: set[str] = set()
        for k, (_, _, _, index) in enumerate(sources):
            score: dict[int, int] = {}
            for w, c in counts.items():
                for u in index.get(w, ()):
                    score[u] = score.get(u, 0) + c
                if w in index:
                    held.add(w)
            for u, c in score.items():
                if c > best or (c == best and at is not None and (k, u) < at):
                    best, at = c, (k, u)
        missing: list[str] = []
        gone: set[str] = set()
        for w, written in words:
            if w not in held and w not in gone:
                gone.add(w)
                missing.append(written.strip("'-.,"))
        item: dict[str, Any] = {
            "start": s,
            "end": e,
            "text": answer[s:e],
            "unsupported_share": 1 - best / len(words),
            "missing": missing,
        }
        if at is not None:
            ref, raw, bounds, _ = sources[at[0]]
            qs, qe = _sup._trim(raw, *bounds[at[1]])
            item["source"] = _sup._label(ref)
            item["quote"] = {"start": qs, "end": qe, "text": raw[qs:qe]}
        out.append(item)
    return out


grounding.support_rows = fast_support
_ORIG_FLAT = grounding._flat
_flat_cached = functools.lru_cache(maxsize=64)(_ORIG_FLAT)


def _flat(s: str) -> str:
    """A source flattened for the span test, read once per source with `fastsupport`."""
    return _flat_cached(s) if "fastsupport" in ON and len(s) > 2000 else _ORIG_FLAT(s)


grounding._flat = _flat

from figured import binding as _binding  # noqa: E402

_ORIG_ROWS = _binding._rows
_rows_cached = functools.lru_cache(maxsize=64)(_ORIG_ROWS)


def _rows(raw: str) -> list[list[list[Any]]]:
    """binding's table reader, once per source with `fastsupport` (a long source holds no table for each field
    of an extraction to find again)."""
    return _rows_cached(raw) if "fastsupport" in ON and len(raw) > 2000 else _ORIG_ROWS(raw)


_binding._rows = _rows

from figured.agents import store as _store  # noqa: E402

_ORIG_NUMBERS_IN = _store._numbers_in
_ORIG_PARSE_DATES = _store.parse_dates
_numbers_cached = functools.lru_cache(maxsize=64)(_ORIG_NUMBERS_IN)
_dates_cached = functools.lru_cache(maxsize=64)(_ORIG_PARSE_DATES)


def _numbers_in(text: str) -> Any:
    """A source's numbers, read once per text with `fastsupport` (a structured answer rebuilds its monitor when
    a field adds a derived source, and each rebuild re-read every source); copies, since the store edits them."""
    if "fastsupport" not in ON or len(text) <= 2000:
        return _ORIG_NUMBERS_IN(text)
    nums, lengths, money = _numbers_cached(text)
    return list(nums), list(lengths), [list(g) for g in money]


def _parse_dates(text: str, *a: Any, **kw: Any) -> Any:
    if "fastsupport" not in ON or len(text) <= 2000:
        return _ORIG_PARSE_DATES(text, *a, **kw)
    return set(_dates_cached(text, *a, **kw))


_store._numbers_in = _numbers_in
_store.parse_dates = _parse_dates

# ----------------------------------------------------------------------------------------------- data sets


def _canon(rep: Any, sup: bool = False) -> str:
    """A report as bytes: to_dict, explain, and with `sup` its support rows (computed under the switches on
    when it is called)."""
    rows = rep.support() if sup else []
    return json.dumps([rep.to_dict(), rows], sort_keys=True, default=str) + "\n" + rep.explain()


@functools.cache
def _set(name: str) -> list[tuple[Any, list[Any], Any, dict[str, Any]]]:
    """(answer, sources, question, options) for every `ground` call a dev suite makes."""
    if name == "ragtruth":
        import ragtruth_suite as m

        return [(r["response"], r["sources"], r["question"], {}) for r in m.records("dev")]
    if name in ("ragbench", "ragbench_frozen"):
        import ragbench_suite as rb

        recs = rb.records("dev")
        if name == "ragbench":
            return [(r["response"], r["sources"], r["question"], {}) for r in recs]
        by = {f"{r['id']}|{r['model']}": r for r in recs}
        out = []
        cases = json.loads((HERE / "cases" / "ragbench_dev_corruptions.json").read_text())
        for c in cases["numbers"] + cases["results"]:
            r = by[f"{c['id']}|{c['model']}"]
            text = r["response"][: c["start"]] + c["text"] + r["response"][c["end"] :]
            out.append((text, r["sources"], r["question"], {}))
        frozen = json.loads((HERE / "cases" / "ragbench_dev_bind.json").read_text())
        out += [(c["bad"], by[c["key"]]["sources"], by[c["key"]]["question"], {}) for c in frozen["cases"]]
        return out
    if name == "ragbench_x":
        import ragbench_x_suite as m

        return [(r["response"], r["sources"], r["question"], {}) for r in m.records("dev")]
    if name in ("halubench", "halubench_x"):
        import halubench_suite as m

        recs = m.records("dev")
        if name == "halubench":
            return [(r["answer"], [r["passage"]], r["question"], {}) for r in recs]
        x = [r for r in recs if r["subset"] in ("halueval", "covidQA")]
        return [(r["answer"], [r["passage"]], r["question"], {"extractive": True}) for r in x]
    if name.startswith("multihiertt_"):
        import multihiertt_suite as m

        fmt = name.split("_", 1)[1]
        out = []
        for u in m.units("dev"):
            src = list(m._sources("dev", u["doc"], fmt))
            out.append((u["text"], src, None, {}))
            if u.get("case"):
                out.append((u["case"]["bad"], src, None, {}))
        return out
    if name == "extractbench":
        import extractbench_suite as m

        out = []
        for u in m.units("dev"):
            text = m._text("dev", u["id"])
            for v in (u["value"], u["bad"]):
                if v is None:
                    continue
                obj: Any = v
                for key in reversed(u["path"].split(".")):
                    obj = {key: obj}
                out.append((obj, [text], None, {}))
        return out
    if name == "extractbench_long":
        import extractbench_long_suite as el

        out = []
        for r in el.records("dev"):
            out.append((r["expected"], [r["text"]], None, {}))
            obj, bad = el.digit_corruption(r, "dev")
            if bad:
                out.append((obj, [r["text"]], None, {}))
        return out
    raise KeyError(name)


SETS = (
    "ragtruth",
    "ragbench",
    "ragbench_frozen",
    "ragbench_x",
    "halubench",
    "halubench_x",
    "multihiertt_json",
    "multihiertt_markdown",
    "multihiertt_html",
    "extractbench",
)


def _diff_chunk(on: tuple[str, ...], name: str, lo: int, hi: int) -> dict[str, Any]:
    from figured import ground

    items = _set(name)[lo:hi]
    changed, flips, examples = 0, collections.Counter(), []
    for answer, sources, question, opts in items:
        ON.clear()
        a = ground(answer, sources, question=question, **opts)
        ON.update(on)
        b = ground(answer, sources, question=question, **opts)
        cb = _canon(b, "fastsupport" in on)
        ON.clear()
        ca = _canon(a, "fastsupport" in on)
        if ca != cb:
            changed += 1
            flips[f"{'ok' if a.ok else 'flag'}->{'ok' if b.ok else 'flag'}"] += 1
            if len(examples) < 3:
                gone = sorted(set(a.unsourced) - set(b.unsourced))
                new = sorted(set(b.unsourced) - set(a.unsourced))
                examples.append(
                    {"answer": str(answer)[:160], "now_sourced": gone[:4], "now_flagged": new[:4]}
                )
    return {"set": name, "n": len(items), "changed": changed, "flips": dict(flips), "examples": examples}


def _count(name: str) -> int:
    return len(_set(name))


def mode_diff(on: tuple[str, ...], jobs: int, sets: tuple[str, ...] = SETS) -> dict[str, Any]:
    with ProcessPoolExecutor(jobs) as pool:
        sizes = dict(zip(sets, pool.map(_count, sets), strict=True))
        futs = []
        for s in sets:
            step = 1 if s == "extractbench_long" else max(200, sizes[s] // (jobs * 2))
            futs += [
                pool.submit(_diff_chunk, on, s, lo, min(lo + step, sizes[s]))
                for lo in range(0, sizes[s], step)
            ]
        parts = [f.result() for f in futs]
    out: dict[str, Any] = {}
    for p in parts:
        o = out.setdefault(
            p["set"], {"reports": 0, "changed": 0, "flips": collections.Counter(), "examples": []}
        )
        o["reports"] += p["n"]
        o["changed"] += p["changed"]
        o["flips"].update(p["flips"])
        o["examples"] += p["examples"][: max(0, 4 - len(o["examples"]))]
    for o in out.values():
        o["flips"] = dict(o["flips"])
    return out


# ------------------------------------------------------------------------------------------- scorecard groups


def _group(name: str) -> dict[str, Any]:
    import scorecard

    return getattr(scorecard, name)()


def mode_card(on: tuple[str, ...], jobs: int) -> dict[str, Any]:
    import scorecard

    os.environ["R19_ON"] = ",".join(on)  # spawned workers read it at import
    ON.clear()
    ON.update(on)
    groups = [g for g in scorecard.GROUPS if g not in scorecard.TIMED]
    with ProcessPoolExecutor(jobs) as pool:
        out = dict(zip(groups, pool.map(_group, groups), strict=True))
    out["fetaqa_bind"] = {k: v for k, v in _group("fetaqa_bind").items() if k != "median_us"}
    return {"on": list(on), **out}


# ------------------------------------------------------------------------------- ExtractBench: scope and swaps


def _eb_check(on: tuple[str, ...], u: dict[str, Any]) -> dict[str, Any]:
    import extractbench_suite as m

    from figured import ground

    ON.clear()
    ON.update(on)
    text = m._text("dev", u["id"])
    check = functools.partial(m.api_leaf, ground=ground)
    out = {"gold": check(u["value"], text, u["path"]), "sub_gold": not m.substring(u["value"], text)}
    if u["bad"] is not None:
        out["bad"] = check(u["bad"], text, u["path"])
        out["sub_bad"] = not m.substring(u["bad"], text)
    if u.get("swap") is not None:
        out["swap"] = check(u["swap"], text, u["path"])
        out["sub_swap"] = not m.substring(u["swap"], text)
    ON.clear()
    return out


def _swaps(us: list[dict[str, Any]]) -> None:
    """A number moved to another number field of the same document (what substring and HEAD both pass): for each
    number field, the value of the nearest other number field (by leaf order) whose value differs and is written
    in the document. Chosen by this rule, not by figured."""
    import extractbench_suite as m

    by: dict[str, list[dict[str, Any]]] = {}
    for u in us:
        by.setdefault(u["id"], []).append(u)
    for doc, part in by.items():
        text = m._text("dev", doc)
        nums = [u for u in part if not isinstance(u["value"], str)]
        for k, u in enumerate(nums):
            u["swap"] = None
            for d in sorted(range(len(nums)), key=lambda j: (abs(j - k), j)):
                o = nums[d]
                if d == k or o["value"] == u["value"] or abs(float(o["value"])) == abs(float(u["value"])):
                    continue
                if m._field(o["path"]).rsplit(".", 1)[-1] == m._field(u["path"]).rsplit(".", 1)[-1]:
                    continue  # the same field of another line item: a different record, not another field
                if m.substring(o["value"], text):
                    u["swap"] = o["value"]
                    break


def _floor(text: str, pages: int) -> dict[str, Any]:
    letters = sum(c.isalpha() for c in text)
    words = re.findall(r"[A-Za-z]{2,}", text)
    return {"chars": len(text), "letters": letters, "words": len(words), "pages": pages}


def mode_extract(on: tuple[str, ...], jobs: int) -> dict[str, Any]:
    import extractbench_suite as m

    us = [dict(u) for u in m.units("dev")]
    _swaps(us)
    with ProcessPoolExecutor(jobs) as pool:
        head = list(pool.map(functools.partial(_eb_check, ()), us, chunksize=64))
        cand = list(pool.map(functools.partial(_eb_check, on), us, chunksize=64)) if on else head
    pct = lambda a, b: round(100 * a / b, 2) if b else 0.0  # noqa: E731

    def summary(outs: list[dict[str, Any]], keep: Any) -> dict[str, Any]:
        res = {}
        for kind, sel in (("all", lambda v: True), ("number", lambda v: not isinstance(v, str))):
            part = [o for u, o in zip(us, outs, strict=True) if sel(u["value"]) and keep(u)]
            cor = [o for o in part if "bad" in o]
            sw = [o for o in part if "swap" in o]
            res[kind] = {
                "leaves": len(part),
                "gold_flagged": pct(sum(o["gold"] for o in part), len(part)),
                "corrupt_caught": pct(sum(o["bad"] for o in cor), len(cor)),
                "swaps": len(sw),
                "swap_caught": pct(sum(o["swap"] for o in sw), len(sw)),
                "substring_gold_flagged": pct(sum(o["sub_gold"] for o in part), len(part)),
                "substring_corrupt_caught": pct(sum(o["sub_bad"] for o in cor), len(cor)),
                "substring_swap_caught": pct(sum(o["sub_swap"] for o in sw), len(sw)),
            }
        return res

    # per document: correct leaves flagged, and how much text it has
    recs = {r["id"]: r for r in m.records("dev")}
    per: dict[str, list[int]] = {}
    for u, o in zip(us, cand, strict=True):
        p = per.setdefault(u["id"], [0, 0, 0])
        p[0] += 1
        p[1] += o["gold"]
        p[2] += o["sub_gold"]
    docs = sorted(
        (
            {
                "id": d,
                "leaves": n,
                "flagged": f,
                "substring_flagged": s,
                **_floor(recs[d]["text"], recs[d]["text"].count("\n") + 1),
            }
            for d, (n, f, s) in per.items()
        ),
        key=lambda x: -x["flagged"],
    )
    return {
        "on": list(on),
        "head": summary(head, lambda u: True),
        "cand": summary(cand, lambda u: True),
        "worst_documents": docs[:8],
    }


def mode_long(on: tuple[str, ...], jobs: int, short: bool = False) -> dict[str, Any]:
    """ExtractBench medium and long, dev half (benchmarks/extractbench_long_suite.py), whole extractions; with
    --short, round 18's short dev documents through the same whole-extraction scorer."""
    import extractbench_long_suite as el

    os.environ["R19_ON"] = ",".join(on)
    ON.clear()
    ON.update(on)
    if short:
        import extractbench_suite as eb

        el.records.cache_clear()
        recs = [
            {**r, "split": "short", "policy": el._policies(_short_rules().get(r["id"], ""))}
            for r in eb.records("dev")
        ]
        el.records = functools.cache(lambda which, scope=True: recs)  # type: ignore[assignment]
        outs = [el.replay(r, "dev") for r in recs] if jobs <= 1 else _pool_long(recs, jobs)
        return {"on": list(on), "split": "short dev", **el.summarize(outs)}
    return {"on": list(on), **el.score("dev", jobs=jobs)}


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
    el.records = functools.cache(
        lambda which, scope=True: [{**x, "split": "short"} for x in eb.records("dev")]
    )  # type: ignore[assignment]
    return el.replay(r, "dev")


def _pool_long(recs: list[dict[str, Any]], jobs: int) -> list[dict[str, Any]]:
    with ProcessPoolExecutor(jobs) as pool:
        return list(pool.map(_short_one, range(len(recs))))


# ---------------------------------------------------------------------------------------------------- speed


def _speed_items(name: str, n: int) -> list[tuple[Any, list[Any], Any, dict[str, Any]]]:
    items = _set(name)
    return items[:: max(1, len(items) // n)][:n]


def mode_speed(on: tuple[str, ...], n: int = 1000, rounds: int = 5) -> dict[str, Any]:
    from figured import ground

    out = {}
    for name in ("ragtruth", "ragbench", "ragbench_x", "halubench", "multihiertt_markdown", "extractbench"):
        items = _speed_items(name, n)
        meds: dict[str, list[float]] = {"head": [], "cand": []}
        for r in range(rounds):
            for which in ("head", "cand") if r % 2 == 0 else ("cand", "head"):
                ON.clear()
                if which == "cand":
                    ON.update(on)
                times = []
                for answer, sources, question, opts in items:
                    t0 = time.perf_counter()
                    ground(answer, sources, question=question, **opts)
                    times.append((time.perf_counter() - t0) * 1e6)
                meds[which].append(statistics.median(times))
        ON.clear()
        h, c = min(meds["head"]), min(meds["cand"])
        out[name] = {
            "head_p50_us": round(h, 1),
            "cand_p50_us": round(c, 1),
            "delta_pct": round(100 * (c / h - 1), 2),
        }
    return out


def _clear() -> None:
    """Empty every per-source cache, so each timed call reads its document cold."""
    for c in (_source_index, _flat_cached, _rows_cached, _numbers_cached, _dates_cached, _line_index):
        c.cache_clear()


def mode_speed_extraction(on: tuple[str, ...], rounds: int = 3) -> dict[str, Any]:
    """Seconds per whole extraction, `ground(expected, [document])`, on ExtractBench medium and long dev, at HEAD
    and with the candidates, alternating; the three largest documents once each (HEAD takes about a minute)."""
    import extractbench_long_suite as el

    from figured import ground

    recs = sorted(el.records("dev"), key=lambda r: len(json.dumps(r["expected"])))
    small, big = recs[:-3], recs[-3:]
    per: dict[str, list[float]] = {"head": [], "cand": []}
    for r in small:
        best = {"head": float("inf"), "cand": float("inf")}
        for k in range(rounds):
            for which in ("head", "cand") if k % 2 == 0 else ("cand", "head"):
                ON.clear()
                if which == "cand":
                    ON.update(on)
                _clear()
                t0 = time.perf_counter()
                ground(r["expected"], [r["text"]])
                best[which] = min(best[which], time.perf_counter() - t0)
        for w in per:
            per[w].append(best[w])
    out: dict[str, Any] = {
        "documents": len(small),
        "head_p50_s": round(statistics.median(per["head"]), 3),
        "cand_p50_s": round(statistics.median(per["cand"]), 3),
        "head_max_s": round(max(per["head"]), 2),
        "cand_max_s": round(max(per["cand"]), 2),
        "largest": [],
    }
    for r in big:
        row: dict[str, Any] = {"id": r["id"], "fields": len(grounding._leaves(r["expected"]))}
        for which in ("cand", "head"):
            ON.clear()
            if which == "cand":
                ON.update(on)
            _clear()
            t0 = time.perf_counter()
            ground(r["expected"], [r["text"]])
            row[f"{which}_s"] = round(time.perf_counter() - t0, 2)
        out["largest"].append(row)
    ON.clear()
    return out


# ----------------------------------------------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("diff", "card", "extract", "long", "speed", "speed_extraction"))
    ap.add_argument("--on", default="", help="candidates, comma-separated")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--sets", default="")
    ap.add_argument("--json")
    ap.add_argument(
        "--short", dest="held_never", action="store_true", help="long: round 18's short dev instead"
    )
    a = ap.parse_args()
    on = tuple(x for x in a.on.split(",") if x)
    if a.mode == "diff":
        out = mode_diff(on, a.jobs, tuple(a.sets.split(",")) if a.sets else SETS)
    elif a.mode == "card":
        out = mode_card(on, a.jobs)
    elif a.mode == "extract":
        out = mode_extract(on, a.jobs)
    elif a.mode == "long":
        out = mode_long(on, a.jobs, a.held_never)
    elif a.mode == "speed_extraction":
        out = mode_speed_extraction(on)
    else:
        out = mode_speed(on)
    text = json.dumps(out, indent=1, default=str)
    print(text)
    if a.json:
        Path(a.json).write_text(text + "\n")


if __name__ == "__main__":
    main()
