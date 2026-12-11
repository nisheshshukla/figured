"""Round 16 candidates, prototyped in-process (docs/loop/round-16-review.md, section 5). Changes nothing on disk.

Each candidate wraps `figured.ground` at run time, so the suites' own scorers measure it:

- `years`: a year an answer states ("in 2019", "from 2009 to 2010") must be one a source or the question
  states, as a token ("2019", "2019-03-14"), spaced ("2 0 1 9", as TAT-QA's tables write some), or inside
  a fiscal range ("2018-19", "FY2019"). Today `ground` skips every year.
- `counts`: a count up to 100 that is not money, a percentage, a year, a list marker or an operand of
  the answer's own arithmetic ("12 stores", "seven days a week") must be a number a source or the
  question states, as digits or as a word, or the number of entries of a list or record in a structured
  source. Today `ground` skips numbers up to 100 that are not money.
- `bind`: a number found in a table cell whose clause names a year that heads another column of that
  table, and not the year of its own column, is misbound: "rental expense in 2010 was $57.2 million"
  where 57.2 sits under 2009 and the 2010 column holds 66.9. Tables are JSON row lists, as RAGBench writes
  them, and lists of records (dicts), with the year in a header row or a key.
- `direction`: a change the answer states with a direction word ("increased", "fell", "a decrease of")
  next to the two values it compares ("from $57.2 million to $66.9 million") must go the way the values go.

    .venv/bin/python -I benchmarks/round16_candidates.py ragtruth --candidate years --sample 1000
    .venv/bin/python -I benchmarks/round16_candidates.py ragbench --candidate years,counts
    .venv/bin/python -I benchmarks/round16_candidates.py bindcorrupt --candidate bind
    .venv/bin/python -I benchmarks/round16_candidates.py tau2 --candidate years,counts

No model is called. Test splits are never read: every mode reads the dev half.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import figured  # noqa: E402
import figured.grounding as G  # noqa: E402
from figured import arithmetic as arith  # noqa: E402
from figured.agents.monitor import ValueCheck  # noqa: E402
from figured.agents.values import is_example  # noqa: E402
from figured.extract import extract_numbers  # noqa: E402

_ORIG_GROUND = G.ground
CANDS: set[str] = set()
MODE = "all"  # bindcorrupt: "all" mentions of a value no arithmetic uses, or "one" mention of any

# ---------------------------------------------------------------------------------------------- sources


def _texts(sources: Any) -> list[str]:
    """Each source as text (a structured one as compact JSON), for token lookups."""
    if sources is None:
        return []
    if isinstance(sources, str | bytes) or not isinstance(sources, list | tuple):
        sources = [sources]
    out = []
    for s in sources:
        if isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str):
            s = s[1]
        out.append(s if isinstance(s, str) else json.dumps(s, ensure_ascii=False, default=str))
    return out


def _structures(sources: Any) -> list[Any]:
    """Structured sources: dicts and lists as given, and strings that parse as JSON (RAGBench's tables)."""
    if sources is None:
        return []
    if isinstance(sources, str | bytes) or not isinstance(sources, list | tuple):
        sources = [sources]
    out = []
    for s in sources:
        if isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str):
            s = s[1]
        if isinstance(s, dict | list):
            out.append(s)
        elif isinstance(s, str):
            for m in _JSON_TABLE.finditer(s):
                with contextlib.suppress(ValueError):
                    out.append(json.loads(m.group(0)))
    return out


_JSON_TABLE = re.compile(r"\[\[.*?\]\](?=\s*$|\s*[^\],\s])", re.S)


def _sizes(obj: Any, out: set[int], depth: int = 0) -> None:
    if depth > 6:
        return
    if isinstance(obj, dict):
        out.add(len(obj))
        for v in obj.values():
            _sizes(v, out, depth + 1)
    elif isinstance(obj, list):
        out.add(len(obj))
        for v in obj:
            _sizes(v, out, depth + 1)


# ------------------------------------------------------------------------------------------------ years

_YEAR = re.compile(r"(?<![\w.,$€£¥/:#])(1[89]\d\d|20\d\d)(?![\w%]|[.,]\d|/\d)")
_FISCAL = re.compile(r"\b((?:19|20)\d\d)\s?[-–/]\s?(\d\d)\b")
_SHORT = re.compile(r"(?:\bFY|\bfiscal\s+(?:year\s+)?|\u2019|')(\d\d)\b", re.I)


def _source_years(texts: list[str]) -> set[int]:
    ys: set[int] = set()
    for t in texts:
        for m in re.finditer(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)", t):
            ys.add(int(m.group(1)))
        for m in re.finditer(r"(?<!\d)([12]) ?([0-9]) ?([0-9]) ?([0-9])(?![0-9])", t):
            ys.add(int("".join(m.groups())))
        for m in _FISCAL.finditer(t):
            a = int(m.group(1))
            ys.add(a - a % 100 + int(m.group(2)))
        for m in _SHORT.finditer(t):
            ys.add(2000 + int(m.group(1)))
            ys.add(1900 + int(m.group(1)))
    return ys


def _years(rep: Any, answer: str, texts: list[str]) -> list[ValueCheck]:
    placed = [(c["start"], c["end"]) for c in rep.citations() if "start" in c]
    known = _source_years(texts)
    out = []
    for m in _YEAR.finditer(answer):
        a, b = m.span(1)
        if any(s < b and a < e for s, e in placed) or is_example(answer, a):
            continue
        y = int(m.group(1))
        if y in known:
            out.append(ValueCheck(0, "text", m.group(1), "year", "sourced", "source", "exact"))
        else:
            out.append(ValueCheck(0, "text", m.group(1), "year", "unsourced"))
    return out


# ----------------------------------------------------------------------------------------------- counts

_WORDS = {
    w: i
    for i, w in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
            "twenty",
        ]
    )
}
_WORDS.update(
    {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
)
_WORD_RX = re.compile(r"\b(" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")\b", re.I)
_MARKER = re.compile(r"(?:^|\n)[ \t]*(?:[-*•][ \t]*)?$")
_OPERATOR_BEFORE = re.compile(r"[*/×x÷+\-=]\s*$")
_OPERATOR_AFTER = re.compile(r"^\s*(?:[*/×÷+=]|x\s)")
_NOT_A_COUNT_AFTER = re.compile(
    r"^\s*(?:%|percent|per ?cent|st\b|nd\b|rd\b|th\b|words?\b|characters?\b|sentences?\b|[ap]\.?m\b|:\d|,\d|\.\d)",
    re.I,
)


def _counts(rep: Any, answer: str, texts: list[str], sources: Any, question: Any) -> list[ValueCheck]:
    placed = [(c["start"], c["end"]) for c in rep.citations() if "start" in c]
    vals: set[float] = set()
    words: set[str] = set()
    for t in texts:
        vals.update(abs(f.value) for f in extract_numbers(t))
        low = t.lower()
        words.update(w for w in _WORDS if w in low and re.search(r"\b" + w + r"\b", low))
    for w in words:
        vals.add(float(_WORDS[w]))
    for s in _structures(sources):
        sizes: set[int] = set()
        _sizes(s, sizes)
        vals.update(float(n) for n in sizes)
    try:
        _, _, operands = arith.read(answer)
    except Exception:
        operands = []
    out = []
    cands: list[tuple[int, int, float, str]] = []
    for f in extract_numbers(answer):
        v = abs(f.value)
        if f.is_currency or f.is_percent or not float(v).is_integer() or not 2 <= v <= 100:
            continue
        if f.unit not in (0.0, 1.0, None):
            continue
        cands.append((f.start, f.end, v, f.literal))
    for m in _WORD_RX.finditer(answer):
        v = _WORDS[m.group(1).lower()]
        if v < 2:
            continue
        cands.append((m.start(), m.end(), float(v), m.group(0)))
    for a, b, v, lit in cands:
        if any(s < b and a < e for s, e in placed) or is_example(answer, a):
            continue
        if any(s < b and a < e for s, e in operands):
            continue
        if _MARKER.search(answer[:a]) and answer[b : b + 1] in (".", ")", ":"):
            continue
        if _OPERATOR_BEFORE.search(answer[max(0, a - 3) : a]) or _OPERATOR_AFTER.search(answer[b : b + 3]):
            continue
        if _NOT_A_COUNT_AFTER.search(answer[b : b + 12]):
            continue
        if answer[max(0, a - 1) : a] in ("(", "[") and answer[b : b + 1] in (")", "]"):
            continue  # a reference "[3]" or "(2)"
        if v in vals:
            out.append(ValueCheck(0, "text", lit, "count", "sourced", "source", "exact"))
        else:
            out.append(ValueCheck(0, "text", lit, "count", "unsourced"))
    return out


# ------------------------------------------------------------------------------------------------- bind

_YEAR_CELL = re.compile(r"^\s*(?:fy\s?|fiscal\s+)?((?:19|20)\d\d)\s*$", re.I)
_CLAUSE_END = re.compile(
    r"[;\n]|\.\s|,\s+(?:and|while|whereas|but)\b|\b(?:while|whereas|compared|versus|vs\.?)\b"
)


def _cell_number(cell: Any) -> list[float]:
    if isinstance(cell, int | float) and not isinstance(cell, bool):
        return [abs(float(cell))]
    if not isinstance(cell, str):
        return []
    return [abs(f.value) for f in extract_numbers(cell)[:2]]


def _year_of(cell: Any) -> int | None:
    if isinstance(cell, int) and 1900 <= cell <= 2100:
        return cell
    if not isinstance(cell, str):
        return None
    s = cell.replace(" ", "") if re.fullmatch(r"[12](?: ?\d){3}", cell.strip()) else cell
    m = _YEAR_CELL.match(s)
    if m:
        return int(m.group(1))
    m = re.search(r"\b((?:19|20)\d\d)\s*$", cell.strip())
    if m and len(cell) < 40 and not re.search(r"\d[\d,.]*\s+\S", cell.strip()[:-4]):
        return int(m.group(1))
    return None


def _tables(sources: Any) -> list[list[tuple[float, int, frozenset[int]]]]:
    """Each table as (value, its column's year, the years every column of the table heads)."""
    out = []
    for s in _structures(sources):
        rows: list[list[Any]] = []
        if isinstance(s, list) and s and all(isinstance(r, list) for r in s):
            rows = s
        elif isinstance(s, list) and s and all(isinstance(r, dict) for r in s):
            keys = list(dict.fromkeys(k for r in s for k in r))
            rows = [keys] + [[r.get(k) for k in keys] for r in s]
        if not rows:
            continue
        width = max(len(r) for r in rows)
        col_year: dict[int, int] = {}
        for r in rows[:4]:  # header rows
            for j, c in enumerate(r):
                y = _year_of(c)
                if y is not None and j not in col_year:
                    col_year[j] = y
        if len(set(col_year.values())) < 2:
            continue
        heads = frozenset(col_year.values())
        cells = []
        for r in rows:
            for j in range(min(len(r), width)):
                if j in col_year and _year_of(r[j]) is None:
                    for v in _cell_number(r[j]):
                        cells.append((v, col_year[j], heads))
        out.append(cells)
    return out


def _clause(answer: str, a: int, b: int) -> tuple[int, int]:
    s = 0
    for m in _CLAUSE_END.finditer(answer, 0, a):
        s = m.end()
    m = _CLAUSE_END.search(answer, b)
    return s, (m.start() if m else len(answer))


def _bind(rep: Any, answer: str, sources: Any) -> list[ValueCheck]:
    tables = _tables(sources)
    if not tables:
        return []
    out = []
    cites = [
        c for c in rep.citations() if "start" in c and c["status"] == "sourced" and c["kind"] == "number"
    ]
    for c in cites:
        figs = extract_numbers(c["value"], 1)
        if not figs:
            continue
        v = abs(figs[0].value)
        s, e = _clause(answer, c["start"], c["end"])
        named = {int(m.group(1)) for m in re.finditer(r"(?<!\d)((?:19|20)\d\d)(?!\d)", answer[s:e])}
        if len(named) != 1:
            continue
        (y,) = named
        hits = [(cy, heads) for t in tables for (cv, cy, heads) in t if _near(cv, v, figs[0].unit)]
        if not hits:
            continue
        if any(cy == y for cy, _ in hits):
            continue
        if not any(y in heads for _, heads in hits):
            continue
        out.append(
            ValueCheck(0, "text", c["value"], "number", "unsourced", None, "misbound",
                       f"{c['value']} is under {sorted({cy for cy, _ in hits})} in its table, not {y}")
        )  # fmt: skip
    return out


def _near(cell: float, v: float, unit: float | None) -> bool:
    if abs(cell - v) <= 1e-9 * max(1.0, v):
        return True
    return any(abs(cell * k - v) <= 1e-9 * max(1.0, v) for k in (1e3, 1e6, 1e9))


# -------------------------------------------------------------------------------------------- direction

_UP = r"(?:increas\w*|rose|risen|rise[sn]?|grew|grow(?:n|s|th)?|gain\w*|climb\w*|jump\w*|(?<![-\w])up\b|higher|improv\w*)"
_DOWN = r"(?:decreas\w*|fell|fall(?:en|s)?|declin\w*|dropp?\w*|lower|(?<![-\w])down\b|reduc\w*|shrank|shrunk|contract\w*)"
_DIR = re.compile(r"\b(?:(?P<up>" + _UP + r")|(?P<down>" + _DOWN + r"))", re.I)
_FROM_TO = re.compile(
    r"\bfrom\s+(?P<a>[-−(]?\s?[$€£]?\s?\(?[\d][\d,]*(?:\.\d+)?\)?(?:\s?(?:%|million|billion|thousand))?)"
    r"(?:\s+(?:in|at|as of|for)\s+[^,;.]{1,30}?)?\s+to\s+"
    r"(?P<b>[-−(]?\s?[$€£]?\s?\(?[\d][\d,]*(?:\.\d+)?\)?(?:\s?(?:%|million|billion|thousand))?)",
    re.I,
)


def _signed(lit: str) -> float | None:
    neg = lit.strip().startswith(("-", "−")) or ("(" in lit and ")" in lit)
    figs = extract_numbers(lit.replace("(", "").replace(")", "").replace("−", "-"))
    if not figs:
        return None
    v = abs(figs[0].value)
    return -v if neg else v


def direction_conflicts(answer: str) -> list[tuple[int, int, str]]:
    out = []
    for m in _FROM_TO.finditer(answer):
        a, b = _signed(m.group("a")), _signed(m.group("b"))
        if a is None or b is None or a == b:
            continue
        if any(re.fullmatch(r"\s*(?:19|20)\d\d\s*", m.group(g)) for g in ("a", "b")):
            continue  # "from 2018 to 2019" names the years, not the values
        if a < 0 or b < 0:
            continue  # "$(3,343) to $(2,085)": whether a smaller cost "decreased" is the reader's call
        if re.search(
            r"\b(?:rang\w*|between|vary\w*|varies)\s*$", answer[max(0, m.start() - 20) : m.start()], re.I
        ):
            continue  # "ranging from 3 to 10 years" is a range, not a change
        s, _ = _clause(answer, m.start(), m.end())
        window = answer[s : m.start()]
        ds = list(_DIR.finditer(window))
        if not ds:
            continue
        d = ds[-1]
        up = d.group("up") is not None
        if up != (b > a):
            out.append((m.start("b"), m.end("b"), f"{d.group(0)} from {m.group('a')} to {m.group('b')}"))
    return out


def _direction(rep: Any, answer: str) -> list[ValueCheck]:
    return [
        ValueCheck(0, "text", answer[a:b], "number", "unsourced", None, "direction", why)
        for a, b, why in direction_conflicts(answer)
    ]


# ---------------------------------------------------------------------------------------------- support

# A score, not a finding: for each sentence of the answer (three content words or more), the share of its
# content words that the best single source sentence lacks; the answer's score is its worst sentence, plus
# 1 when `ground` flags it. Content words: ASCII-lowercased words of three letters or more, not stopwords,
# cut to six letters (a crude stem); numbers as written without commas.
_STOP = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
        "however",
        "therefore",
        "thus",
        "based",
        "provided",
        "given",
        "context",
        "information",
        "answer",
        "question",
        "according",
        "mentioned",
        "stated",
        "document",
        "documents",
        "passage",
        "passages",
        "text",
        "may",
        "might",
        "must",
        "shall",
        "one",
        "two",
        "three",
        "use",
        "used",
        "using",
        "include",
        "includes",
        "including",
        "well",
        "like",
    ]
)
_SWORD = re.compile(r"[a-z][a-z0-9'\-]*|[0-9][0-9.,]*")
_SSPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def _stems(s: str) -> list[str]:
    out = []
    for w in _SWORD.findall(s.lower()):
        if w in _STOP or len(w) <= 2:
            continue
        w = w.strip("'-.,")
        out.append(w[:6] if w.isalpha() else w.replace(",", ""))
    return out


def support_score(answer: str, sources: Any, question: Any = None) -> tuple[float, list[dict[str, Any]]]:
    """The answer's worst sentence support (0 = every content word in one source sentence, 1 = none), and
    each scored sentence with its best source sentence's index and the words no source sentence gave it."""
    units: list[set[str]] = []
    for t in _texts(sources) + _texts(question):
        units += [u for u in (set(_stems(x)) for x in _SSPLIT.split(t)) if u]
    worst, rows = 0.0, []
    for s in _SSPLIT.split(answer):
        st = _stems(s)
        if len(st) < 3:
            continue
        best, at = 0, -1
        for i, u in enumerate(units):
            k = sum(1 for w in st if w in u)
            if k > best:
                best, at = k, i
        miss = 1 - best / len(st)
        worst = max(worst, miss)
        rows.append({"sentence": s[:80], "unsupported_share": round(miss, 3), "best_unit": at})
    return worst, rows


def support_auroc(which_sets: tuple[str, ...] = ("ragbench_x", "ragbench", "ragtruth")) -> dict[str, Any]:
    """AUROC of the support score (plus 1 when `ground` flags the answer) against each dev set's labels."""
    groups: dict[str, tuple[list[float], list[float]]] = {}

    def add(g: str, bad: bool, v: float) -> None:
        groups.setdefault(g, ([], []))[0 if bad else 1].append(v)

    recs: list[tuple[str, bool, dict[str, Any]]] = []
    if "ragbench_x" in which_sets:
        import ragbench_x_suite as rx

        recs += [(r["subset"], not r["supported"], r) for r in rx.records("dev")]
    if "ragbench" in which_sets:
        import ragbench_suite as rb

        recs += [(r["subset"], not r["supported"], r) for r in rb.records("dev")]
    if "ragtruth" in which_sets:
        import ragtruth_suite as rt

        recs += [("ragtruth_" + r["task"], bool(r["spans"]), r) for r in rt.records("dev")]
    for g, bad, r in recs:
        v, _ = support_score(r["response"], r["sources"], r["question"])
        flagged = not G.ground(r["response"], r["sources"], question=r["question"]).ok
        add(g, bad, v + (1.0 if flagged else 0.0))
        add(g + "/ground_flag", bad, 1.0 if flagged else 0.0)
    out = {g: _auroc(p, n) for g, (p, n) in sorted(groups.items())}
    ten = (
        "covidqa",
        "cuad",
        "delucionqa",
        "emanual",
        "expertqa",
        "hagrid",
        "hotpotqa",
        "msmarco",
        "pubmedqa",
        "techqa",
    )
    for suffix in ("", "/ground_flag"):
        vals = [out[d + suffix] for d in ten if out.get(d + suffix) is not None]
        if len(vals) == len(ten):
            out["macro10" + suffix] = round(sum(vals) / len(vals), 3)
    return out


def _auroc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    allv = sorted([(x, 1) for x in pos] + [(x, 0) for x in neg])
    rank_pos, i = 0.0, 0
    while i < len(allv):
        j = i
        while j < len(allv) and allv[j][0] == allv[i][0]:
            j += 1
        rank_pos += sum(lab for _, lab in allv[i:j]) * (i + j + 1) / 2
        i = j
    n1, n0 = len(pos), len(neg)
    return round((rank_pos - n1 * (n1 + 1) / 2) / (n1 * n0), 3)


# ------------------------------------------------------------------------------------------ the wrapper


def uninstall() -> None:
    G.ground = _ORIG_GROUND
    figured.ground = _ORIG_GROUND


def install(cands: set[str]) -> None:
    global CANDS
    CANDS = set(cands)

    def ground(answer, sources=None, **kw):  # type: ignore[no-untyped-def]
        rep = _ORIG_GROUND(answer, sources, **kw)
        if not CANDS:
            return rep
        texts = _texts(sources) + _texts(kw.get("question")) + _texts(kw.get("system"))
        extra: list[ValueCheck] = []
        if "years" in CANDS:
            extra += _years(rep, answer, texts)
        if "counts" in CANDS:
            extra += _counts(rep, answer, texts, sources, kw.get("question"))
        if "bind" in CANDS:
            bad = _bind(rep, answer, sources)
            if bad:
                lits = {c.value for c in bad}
                rep.checks[:] = [c for c in rep.checks if not (c.kind == "number" and c.value in lits)]
                extra += bad
        if "direction" in CANDS:
            extra += _direction(rep, answer)
        rep.checks.extend(extra)
        return rep

    G.ground = ground
    figured.ground = ground


# ---------------------------------------------------------------------------------------------- scoring


def _sample(recs: list[Any], n: int) -> list[Any]:
    return recs[:: max(1, len(recs) // n)][:n] if n else recs


def rx_sample(recs: list[Any], n: int) -> list[Any]:
    return _sample(recs, n)


def ragtruth(n: int = 0) -> dict[str, Any]:
    import ragtruth_suite as rt

    recs = _sample(rt.records("dev"), n)
    rows = [(r, rt.replay(r)) for r in recs]
    out = {"pooled": rt.summarize(rows)}
    for t in rt.TASKS:
        out[t] = rt.summarize([(r, o) for r, o in rows if r["task"] == t])
    return out


def ragbench(n: int = 0) -> dict[str, Any]:
    import ragbench_suite as rb

    recs = _sample(rb.records("dev"), n)
    rows = [(r, rb.replay(r, G.ground)) for r in recs]
    out = {"pooled": rb.summarize(rows)}
    for s in rb.SUBSETS:
        out[s] = rb.summarize([x for x in rows if x[0]["subset"] == s])
    return out


def bindcorrupt(n: int = 0, seed: int = 16) -> dict[str, Any]:
    """Label-free: supported RAGBench dev answers that HEAD's `ground` passes; each number it finds in a
    table cell under a year column is replaced by the cell of the same row under another year column
    (the wrong year), keeping the answer's format. Share of corrupted answers flagged; share of the
    originals flagged by the candidate."""
    import ragbench_suite as rb

    rng = random.Random(seed)
    recs = [r for r in _sample(rb.records("dev"), n) if r["supported"]]
    cases, orig_flag, orig_n, skipped = [], 0, 0, 0
    for r in recs:
        base = _ORIG_GROUND(r["response"], r["sources"], question=r["question"])
        if not base.ok:
            continue
        orig_n += 1
        cand = G.ground(r["response"], r["sources"], question=r["question"])
        orig_flag += not cand.ok
        rows_ = _year_rows(r["sources"])
        if not rows_:
            continue
        for c in base.citations():
            if c["status"] != "sourced" or c["kind"] != "number" or "start" not in c:
                continue
            figs = extract_numbers(c["value"], 1)
            if not figs:
                continue
            v = abs(figs[0].value)
            alts = [alt for row in rows_ for (cv, alt) in row if _near(cv, v, None)]
            alts = [x for x in alts if x is not None]
            if not alts:
                continue
            new = rng.choice(alts)
            lit = c["value"]
            m = re.search(r"[0-9][0-9,]*(?:\.[0-9]+)?", lit)
            if not m:
                continue
            body = m.group(0)
            dec = len(body.split(".")[1]) if "." in body else 0
            cell = next(cv for row in rows_ for (cv, a) in row if _near(cv, v, None))
            nv = new * (float(body.replace(",", "")) / cell) if cell else new
            txt = f"{nv:,.{dec}f}" if "," in body else f"{nv:.{dec}f}"
            if txt == body:
                skipped += 1
                continue
            newlit = lit[: m.start()] + txt + lit[m.end() :]
            if MODE == "one":
                bad = r["response"][: c["start"]] + newlit + r["response"][c["end"] :]
            else:
                # a consistent wrong pick: a value no written arithmetic uses, replaced at every mention
                worked, _wrong, operands = arith.read(r["response"])
                spans = list(operands) + [(w.start, w.end) for w in worked]
                at = [i.start() for i in re.finditer(re.escape(lit), r["response"])]
                if any(s0 < a0 + len(lit) and a0 < e0 for a0 in at for s0, e0 in spans):
                    continue
                bad = r["response"].replace(lit, newlit)
            cases.append((r, bad))
    caught_base = sum(not _ORIG_GROUND(b, r["sources"], question=r["question"]).ok for r, b in cases)
    caught = sum(not G.ground(b, r["sources"], question=r["question"]).ok for r, b in cases)
    return {
        "originals": orig_n,
        "originals_flagged": round(100 * orig_flag / max(1, orig_n), 2),
        "cases": len(cases),
        "caught_head": round(100 * caught_base / max(1, len(cases)), 2),
        "caught": round(100 * caught / max(1, len(cases)), 2),
    }


def _year_rows(sources: Any) -> list[list[tuple[float, float | None]]]:
    """For each table row with year columns: (a cell's value, the value of another year's cell in it)."""
    out = []
    for s in _structures(sources):
        if not (isinstance(s, list) and s and all(isinstance(r, list) for r in s)):
            continue
        col_year: dict[int, int] = {}
        for r in s[:4]:
            for j, c in enumerate(r):
                y = _year_of(c)
                if y is not None and j not in col_year:
                    col_year[j] = y
        if len(set(col_year.values())) < 2:
            continue
        for r in s:
            vals = {j: _cell_number(r[j]) for j in col_year if j < len(r) and _year_of(r[j]) is None}
            vals = {j: v[0] for j, v in vals.items() if v}
            if len(vals) < 2:
                continue
            row = []
            for j, v in vals.items():
                others = [
                    w for k, w in vals.items() if k != j and col_year[k] != col_year[j] and w != v and w > 0
                ]
                for w in others:
                    row.append((v, w))
            out.append(row)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "suite", choices=["ragbench", "ragbench_x", "ragtruth", "tau2", "bindcorrupt", "corrupt", "support"]
    )
    ap.add_argument("--candidate", default="")
    ap.add_argument("--sample", type=int, default=0)
    a = ap.parse_args()
    install({c for c in a.candidate.split(",") if c})
    if a.suite == "ragbench":
        print(json.dumps(ragbench(a.sample), indent=1))
    elif a.suite == "ragtruth":
        print(json.dumps(ragtruth(a.sample), indent=1))
    elif a.suite == "ragbench_x":
        import ragbench_x_suite as rx

        print(json.dumps(rx.score("dev", G.ground, rx_sample(rx.records("dev"), a.sample)), indent=1))
    elif a.suite == "support":
        print(json.dumps(support_auroc(), indent=1))
    elif a.suite == "bindcorrupt":
        print(json.dumps(bindcorrupt(a.sample), indent=1))
    elif a.suite == "corrupt":
        import ragbench_corruptions as rbc

        print(json.dumps(rbc.score("dev"), indent=1))
    elif a.suite == "tau2":
        import scorecard

        print(json.dumps(scorecard.ground_tau2(), indent=1))


if __name__ == "__main__":
    main()
