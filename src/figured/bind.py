"""Row binding, opt-in (`Policy(bind="rows")`): a right number attached to the wrong row.

A figure that matches a single cell is checked against the words around it. Each row has its label
words (the words of its text cells, accents folded, possessives and plurals stripped), and a word is
distinctive when only that row has it. If the figure's clause names a distinctive word of another row,
and names none of a row holding the matched value, the figure is reported ungrounded with the reason
"misbound: <that row's label>". "Smith received 4,210 votes" over a table where 4,210 is Jones's count
is caught; "Smith defeated Jones with 4,210 votes" is not, since Jones is named too.

Columns too: a figure whose next word is a header word only another column has ("812 wins" where 812
is in the Runs column) is "misbound: column <word>", and a percentage matched in no percentage column
of a table that has one ("8191132% of the vote" in the Votes column) is "misbound: a percentage column".

Exempt: a matched row that is an aggregate (Total, Majority, Turnout, Career total...), mentions of an
aggregate row, and a row already claimed by an earlier number in the same clause ("Williams won 2,975 to
2,187": 2,975 is Williams's, so 2,187 is not bound to Williams). Off by default because it adds false
alarms by construction: on FeTaQA's development split it catches 43.5% of numbers moved to another
cell, for 2.8 points more answers flagged.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

from figured.evidence import Evidence
from figured.report import Result

_STOP = frozenset(
    {
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "the",
        "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "by", "with", "from", "was", "were",
        "is", "are", "be", "as", "that", "this", "it", "its", "his", "her", "their", "he", "she", "they",
        "which", "who", "also", "had", "has", "have", "not", "but", "than", "then", "there", "after",
        "before", "during", "into", "over", "under", "between", "about", "only", "more", "most",
    }
)  # fmt: skip
_AGGREGATE = frozenset(
    {
        "total", "overall", "career", "majority", "margin", "turnout", "all", "sum", "average", "combined",
        "swing", "registered", "elector", "valid", "invalid", "rejected", "result",
    }
)  # fmt: skip
_WORD = re.compile(r"[A-Za-z][A-Za-z\-]+")
# the word right after a figure, which says what it counts
_NEXT_WORD = re.compile(r"\s+([A-Za-z][A-Za-z\-]+)")
# a column header that says its values are percentages
_PERCENT_HEADER = re.compile(r"%|\bper ?cent|\bshare\b|\bpct\b", re.IGNORECASE)
# a clause ends at ";", a sentence end, "while", "whereas", ", and" or "but"; the lookahead lets the
# search skip every other character at once
_CLAUSE = re.compile(r"(?=[;.,wb])(?:;|\.\s|,\s+and\b|\b(?:while|whereas|but)\b)")
_TOTAL = re.compile(
    r"\b(?:totals?|totall?ed|totall?ing|combined|altogether|overall|sum|summed|together|aggregate|in all)\b"
)
_TOTAL_ANY = re.compile(_TOTAL.pattern, re.IGNORECASE)
_TOTAL_WORDS = ("total", "combined", "altogether", "overall", "sum", "together", "aggregate", "in all")


@functools.lru_cache(maxsize=64)
def total_clauses(text: str) -> tuple[tuple[int, int], ...]:
    """The clauses of `text` that say something is a total ("in total", "combined", "altogether"), as
    (start, end) spans. Worked out once per text, the first time a figure gets as far as row sums."""
    low = text.lower()
    if not any(w in low for w in _TOTAL_WORDS):
        return ()
    # lowercasing can change the length ("İ"); positions must be the text's own
    found = _TOTAL.finditer(low) if len(low) == len(text) else _TOTAL_ANY.finditer(text)
    hits = [m.start() for m in found]
    if not hits:
        return ()
    out: list[tuple[int, int]] = []
    a, i = 0, 0
    for m in [*_CLAUSE.finditer(text), None]:
        b = m.start() if m else len(text)
        while i < len(hits) and hits[i] < a:
            i += 1
        if i < len(hits) and hits[i] < b:
            out.append((a, b))
        if m:
            a = m.end()
    return tuple(out)


def says_total(text: str, start: int, end: int) -> bool:
    """Whether the clause holding text[start:end] says it is a total."""
    return any(a <= start and end <= b for a, b in total_clauses(text))


def words(s: str) -> set[str]:
    """The label words of a string: ASCII-folded, lowercase, no possessive, no plural s, no stop words."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().replace("'s", " ")
    out: set[str] = set()
    for m in _WORD.finditer(s):
        w = m.group(0).strip("-").lower()
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if len(w) > 2 and w not in _STOP:
            out.add(w)
    return out


class _Rows:
    """Every row of every result set: its distinctive words, whether it is an aggregate, its label."""

    def __init__(self, ev: Evidence) -> None:
        self.distinct: list[set[str]] = []
        self.aggregate: list[bool] = []
        self.label: list[str] = []
        self.by_value: dict[float, set[int]] = {}
        # columns: (result set, column) -> header words, the columns holding each value, which columns
        # hold percentages, and header words only one column has
        self.cols_by_value: dict[float, set[tuple[int, int]]] = {}
        self.head: dict[tuple[int, int], set[str]] = {}
        self.percent: set[tuple[int, int]] = set()
        self.head_distinct: dict[tuple[int, int], set[str]] = {}
        base = 0
        for rs in ev.results:
            numeric = sorted(set(rs.col_of))
            heads = rs.headers or ()
            for c in numeric:
                h = str(heads[c]) if c < len(heads) else ""
                self.head[rs.index, c] = words(h) - _AGGREGATE
                if _PERCENT_HEADER.search(h):
                    self.percent.add((rs.index, c))
            by_text = Counter(w for c in numeric for w in {*self.head[rs.index, c]})
            # the same header written twice ("League", "League": apps and goals) is one heading
            same = Counter(str(heads[c]) if c < len(heads) else "" for c in numeric)
            for c in numeric:
                h = str(heads[c]) if c < len(heads) else ""
                self.head_distinct[rs.index, c] = {w for w in self.head[rs.index, c] if by_text[w] == same[h]}
            for k, v in enumerate(rs.values):
                self.cols_by_value.setdefault(v, set()).add((rs.index, rs.col_of[k]))
            n = len(rs.labels)
            texts: list[list[str]] = [[] for _ in range(n)]
            for r, _, s in rs.text_cells:
                if 0 <= r < n:
                    texts[r].append(s)
            labs = [set().union(*map(words, t)) if t else set() for t in texts]
            count = Counter(w for lab in labs for w in lab)
            for r in range(n):
                self.distinct.append({w for w in labs[r] if count[w] == 1})
                agg = bool(labs[r] & _AGGREGATE)
                if agg and texts[r]:  # "Total No. of Houses" names an attribute, "Career Total" a sum
                    agg = all(count[w] > 1 for w in words(texts[r][0]) - _AGGREGATE)
                self.aggregate.append(agg)
                self.label.append(rs.labels[r])
            for k, v in enumerate(rs.values):
                self.by_value.setdefault(v, set()).add(base + rs.row_of(k))
            base += n


def bind_rows(text: str, results: Sequence[Result], ev: Evidence) -> list[Result]:
    """`results` with each grounded single-cell figure bound to the wrong row made ungrounded."""
    if not any(r.status == "grounded" and r.match and r.match.kind == "cell" for r in results):
        return list(results)
    if not any(len(rs.labels) >= 2 for rs in ev.results):
        return list(results)
    rows = _Rows(ev)
    cuts = [(m.start(), m.end()) for m in _CLAUSE.finditer(text)]
    out = list(results)
    for i, res in enumerate(results):
        if res.status != "grounded" or res.match is None or res.match.kind != "cell":
            continue
        column = _wrong_column(res, rows, text)
        if column:
            out[i] = Result(res.figure, "ungrounded", res.match, reason=f"misbound: {column}")
            continue
        hold = rows.by_value.get(res.match.value, set())
        if not hold or any(rows.aggregate[h] for h in hold):
            continue
        start, end = res.figure.start, res.figure.end
        a, b = 0, len(text)
        for cs, ce in cuts:
            if ce <= start:
                a = ce
            elif cs >= end:
                b = cs
                break
        named = words(text[a:b])
        if any(rows.distinct[h] & named for h in hold):
            continue
        claimed: set[int] = set()
        for other in results:
            if (
                other is not res
                and other.status == "grounded"
                and other.match is not None
                and other.match.kind == "cell"
                and a <= other.figure.start < start
            ):
                claimed |= rows.by_value.get(other.match.value, set())
        wrong = next(
            (
                r
                for r in range(len(rows.distinct))
                if r not in hold and r not in claimed and not rows.aggregate[r] and rows.distinct[r] & named
            ),
            None,
        )
        if wrong is not None:
            out[i] = Result(res.figure, "ungrounded", res.match, reason=f"misbound: {rows.label[wrong]}")
    return out


def _wrong_column(res: Result, rows: _Rows, text: str) -> str:
    """The column the figure says it belongs to, when the matched value is in none of its kind: a
    percentage matched in a table that has percentage columns, but not in one of them; or a figure whose
    next word ("530 wins", "70169 seats") is a header word only another column has."""
    assert res.match is not None
    hold = rows.cols_by_value.get(res.match.value, set())
    if not hold:
        return ""
    tables = {t for t, _ in hold}
    if res.figure.is_percent and not hold & rows.percent:
        pct = [c for c in rows.percent if c[0] in tables]
        if pct:
            return "a percentage column"
    m = _NEXT_WORD.match(text, res.figure.end)
    named = words(m.group(1)) if m else set()
    if not named or any(rows.head[c] & named for c in hold):
        return ""
    for c, distinct in rows.head_distinct.items():
        if c[0] in tables and c not in hold and distinct & named:
            return f"column {sorted(distinct & named)[0]}"
    return ""
