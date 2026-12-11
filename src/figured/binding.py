"""Numbers bound to the wrong year, and changes told the wrong way round (round 16, phase 2).

A number can be in a source and still be wrong: the answer says it is 2019's, and the table puts it under
2018. `misbound` reads the tables a source holds (rows written as JSON lists, or a list of records), the
year each column heads, and the year the answer gives each number it found in one:

- a year written against the number ("2019: $2.41", "$2.41 (2019)");
- in a "respectively" list, the year in the same place ("2019, 2018 and 2017 were $0.34, $0.32 and $0.28
  respectively");
- otherwise the one year its clause names; a clause naming none or several binds nothing.

When that year heads another column of a table holding the number, and no cell under that year holds it,
the number is misbound. The base of a return (100) is never bound.

`direction` reads "increased from A to B" and "fell from A to B": the word must go the way the values go.

Patterns use ASCII classes only, and text is lowered by ASCII only, so Python and TypeScript read it alike.
"""

from __future__ import annotations

import functools
import json
import re
from bisect import bisect_left
from dataclasses import dataclass
from typing import Any

from figured.extract import extract_numbers

_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_SP = " \t\n\r\f\v"
# a table written as JSON rows inside a source's text: '[["", "2019", "2018"], ["Revenue", ...]]'
_JSON_TABLE = re.compile(r"\[\[.*?\]\](?=[ \t\n\r\f\v]*$|[ \t\n\r\f\v]*[^\], \t\n\r\f\v])", re.S)
_YEAR_CELL = re.compile(
    r"[ \t\n\r\f\v]*(?:fy[ \t\n\r\f\v]?|fiscal[ \t\n\r\f\v]+)?((?:19|20)[0-9][0-9])[ \t\n\r\f\v]*"
)
_SPACED_YEAR = re.compile(r"[12](?: ?[0-9]){3}")
_YEARISH = re.compile(r"(?:1 ?9|2 ?0) ?[0-9] ?[0-9]")  # what every year a cell can name holds
_BARE = re.compile(r"(?:19|20)[0-9][0-9]")
# a label ending in a year ("Fiscal Year Ended December 31, 2019", "12/28/2013"); not a range ("2021-2022")
_TAIL_YEAR = re.compile(r"(?<![0-9\-\u2013])((?:19|20)[0-9][0-9])[ \t\n\r\f\v]*$")
_LABEL = re.compile(r"[A-Za-z/]")
_AMOUNT_THEN_WORD = re.compile(r"[0-9][0-9,.]*[ \t\n\r\f\v]+[^ \t\n\r\f\v]")
# `(?:19|20)(?<!...)`: the literal first, so the engine jumps between candidates
_YEARS = re.compile(r"((?:19|20)(?<![0-9]19)(?<![0-9]20)[0-9][0-9])(?![0-9])")
# where a clause ends; a word among them ("while", "compared") only where a word starts, which `_clause_marks`
# checks: a look-behind first in the pattern would keep the engine from jumping between candidates
_CLAUSE_END = re.compile(
    r"[;\n]|\.[ \t\n\r\f\v]|,[ \t\n\r\f\v]+(?:while|whereas|but)(?![A-Za-z0-9_])"
    r"|(?:while|whereas|compared|versus|vs)(?![A-Za-z0-9_])"
)
_WORD_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_")


def _clause_marks(text: str) -> list[tuple[int, int]]:
    return [
        m.span()
        for m in _CLAUSE_END.finditer(text)
        if not (text[m.start()] in "wcv" and m.start() and text[m.start() - 1] in _WORD_CHARS)
    ]


_YEAR_BEFORE = re.compile(r"(?<![0-9])((?:19|20)[0-9][0-9])[ \t]*:[ \t]*\$?[ \t]*$")
_YEAR_AFTER = re.compile(r"[ \t]*\([ \t]*((?:19|20)[0-9][0-9])[ \t]*\)")
# "$314.7 million in 2016": a year right after the number, not one opening a list or range ("in 2016 and
# 2017")
_IN_YEAR = re.compile(
    r"(?:[ \t]+(?:million|billion|thousand)|[ \t]?%)?[ \t]+(?:in|for|during)[ \t]+"
    r"(?:fiscal[ \t]+(?:year[ \t]+)?)?((?:19|20)[0-9][0-9])"
    r"(?![0-9]|[ \t]*(?:[-\u2013,&/]|and|to|through|or)[ \t]*(?:fiscal[ \t]+)?(?:19|20)[0-9][0-9])"
)


@dataclass(frozen=True)
class Cell:
    value: float
    year: int  # the year its column heads
    heads: frozenset[int]  # the years the table's columns head
    table: int
    row: int
    source: str  # the reference of the source holding the table
    words: frozenset[str]  # the row's label (its cells without a digit), as `_words`


def _lower(s: str) -> str:
    return s.translate(_ASCII_LOWER)


_WORDS = re.compile(r"[a-z]{4,}")
# words of a row label too common to tie an answer to the row
_COMMON = frozenset(
    [
        "total", "totals", "other", "less", "plus", "from", "with", "that", "this", "year", "years", "ended",
        "ending", "fiscal", "period", "note", "notes", "millions", "thousands", "billions", "dollars",
        "amount", "amounts", "balance", "including", "excluding",
    ]
)  # fmt: skip


def _words(s: str) -> frozenset[str]:
    """Words of four letters or more, cut to five (a crude stem), without the most common."""
    return frozenset(w[:5] for w in _WORDS.findall(_lower(s)) if w not in _COMMON)


# a cell that is one plain amount ("$ 1,063", "( 924 )", "-5", "12.5"): read without `extract_numbers`, which
# gives it the same value
_PLAIN = re.compile(
    r"[ \t]*(?:\$[ \t]*)?\(?[ \t]*-?[ \t]*"
    r"(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]{0,14}|0)(?:\.[0-9]+)?[ \t]*\)?[ \t]*"
)
_NOT_DIGITS = re.compile(r"[^0-9.]")


def _value(literal: str) -> float | None:
    """The value of a number as the answer writes it."""
    if _PLAIN.fullmatch(literal):
        return float(_NOT_DIGITS.sub("", literal))
    figs = extract_numbers(literal, 1)
    return abs(figs[0].value) if figs else None


def _numbers(cell: Any) -> list[float]:
    if isinstance(cell, bool):
        return []
    if isinstance(cell, int | float):
        return [abs(float(cell))]
    if not isinstance(cell, str):
        return []
    if _PLAIN.fullmatch(cell):
        return [float(_NOT_DIGITS.sub("", cell))]
    return [abs(f.value) for f in extract_numbers(cell, 2)]


_LETTER = re.compile(r"[A-Za-z]")
_DIGIT = re.compile(r"[0-9]")


def _amount(cell: Any) -> bool:
    """A cell that is a number alone ("$ 250658812", 12.5), not a label holding one ("2008 v 2007")."""
    if isinstance(cell, str):
        return not _LETTER.search(cell) and bool(_numbers(cell))
    return bool(_numbers(cell))


def year_of(cell: Any) -> int | None:
    """The year a table cell names, if it is a header year: 2019, "2019", "FY 2019", "2 0 1 9", "Fiscal Year
    Ended December 31, 2019"."""
    if isinstance(cell, bool):
        return None
    if isinstance(cell, int | float):
        return int(cell) if float(cell).is_integer() and 1900 <= cell <= 2100 else None
    if not isinstance(cell, str) or not _YEARISH.search(cell):
        return None
    if _BARE.fullmatch(cell):
        return int(cell)
    s = cell.strip(_SP)
    if _SPACED_YEAR.fullmatch(s):
        s = s.replace(" ", "")
    m = _YEAR_CELL.fullmatch(_lower(s))
    if m:
        return int(m.group(1))
    m = _TAIL_YEAR.search(s)
    if m and len(cell) < 40 and _LABEL.search(s[:-4]) and not _AMOUNT_THEN_WORD.search(s[:-4]):
        return int(m.group(1))
    return None


# tables as document parsers write them: runs of markdown pipe rows, and HTML <table> markup. ASCII classes
# and an entity table of their own, so that both languages read a cell alike
_MD_START = re.compile(r"(?:^|\n)[ \t]*\|")
_MD_ROW = re.compile(r"[ \t]*\|([^\n]*)\|[ \t]*")
_MD_RULE = re.compile(r":?-{3,}:?")
_HTML_TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
_HTML_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_HTML_CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_ENTITY = re.compile(r"&(?:#([0-9]{1,7})|#[xX]([0-9A-Fa-f]{1,6})|(amp|lt|gt|quot|apos|nbsp));")
_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "nbsp": "\xa0"}
_RUNS = re.compile(r"[ \t\n\r\f\v\xa0]+")


def _entity(m: re.Match[str]) -> str:
    if m.group(3):
        return _ENTITIES[m.group(3)]
    cp = int(m.group(1)) if m.group(1) else int(m.group(2), 16)
    return chr(cp) if 0 < cp <= 0x10FFFF and not 0xD800 <= cp <= 0xDFFF else m.group(0)


def _markdown(raw: str) -> list[list[list[Any]]]:
    """Runs of two rows or more of `| a | b |` lines; rows of dashes (the header rule) are skipped."""
    out: list[list[list[Any]]] = []
    rows: list[list[Any]] = []
    for line in [*raw.split("\n"), ""]:
        m = _MD_ROW.fullmatch(line)
        if m:
            cells = [c.strip(_SP) for c in m.group(1).split("|")]
            if not all(not c or _MD_RULE.fullmatch(c) for c in cells):
                rows.append(cells)
            continue
        if len(rows) >= 2:
            out.append(rows)
        rows = []
    return out


def _html(raw: str) -> list[list[list[Any]]]:
    """Each `<table>`'s rows of `<td>` and `<th>` cells: tags dropped, entities read, space collapsed."""
    out: list[list[list[Any]]] = []
    for t in _HTML_TABLE.finditer(raw):
        rows = []
        for tr in _HTML_ROW.finditer(t.group(0)):
            cells = [
                _RUNS.sub(" ", _ENTITY.sub(_entity, _TAG.sub(" ", c))).strip(" ")
                for c in _HTML_CELL.findall(tr.group(1))
            ]
            if any(cells):
                rows.append(cells)
        if len(rows) >= 2:
            out.append(rows)
    return out


def _rows(raw: str) -> list[list[list[Any]]]:
    """The tables in a source's text, each a list of rows (read, never changed): a long source once, for every
    field and answer checked against it."""
    return _rows_long(raw) if len(raw) > 2000 else _read_rows(raw)


def _read_rows(raw: str) -> list[list[list[Any]]]:
    """The tables in a source's text, each a list of rows: JSON rows or records, markdown, HTML."""
    out: list[list[list[Any]]] = []
    if "[[" in raw:
        for m in _JSON_TABLE.finditer(raw):
            try:
                t = json.loads(m.group(0))
            except ValueError:
                continue
            if isinstance(t, list) and t and all(isinstance(r, list) for r in t):
                out.append(t)
    if raw.lstrip(_SP).startswith("[{"):
        try:
            t = json.loads(raw)
        except ValueError:
            t = None
        if isinstance(t, list) and t and all(isinstance(r, dict) for r in t):
            keys = list(dict.fromkeys(k for r in t for k in r))
            out.append([keys] + [[r.get(k) for k in keys] for r in t])
    if "|" in raw and _MD_START.search(raw):
        out.extend(_markdown(raw))
    if "<" in raw:
        out.extend(_html(raw))
    return out


_rows_long = functools.lru_cache(maxsize=64)(_read_rows)


@dataclass(frozen=True)
class Table:
    source: str  # the reference of the source holding it
    number: int  # its place among the tables of all sources, from 1
    rows: list[list[Any]]
    columns: dict[int, int]  # the year each year column heads
    heads: frozenset[int]


def tables(sources: list[tuple[str, str]]) -> list[Table]:
    """The tables in `(reference, text)` sources with year columns. A table counts when its header rows give
    two years or more: among the first four rows, those with two year cells or more after the first and no
    amount there (FinQA prints a dash as "2014", so a row of dashes is no header)."""
    out: list[Table] = []
    t = 0
    for ref, raw in sources:
        for rows in _rows(raw):
            t += 1
            col: dict[int, int] = {}
            for r in rows[:4]:
                ys = [(j, year_of(c)) for j, c in enumerate(r)]
                if sum(y is not None for j, y in ys if j) < 2:
                    continue
                if any(y is None and _amount(r[j]) for j, y in ys if j):
                    continue
                for j, y in ys:
                    if y is not None and j not in col:
                        col[j] = y
            heads = frozenset(col.values())
            if len(heads) >= 2:
                out.append(Table(ref, t, rows, col, heads))
    return out


def cells(
    found: list[Table], said: frozenset[str] | None = None, wanted: list[float] | None = None
) -> list[Cell]:
    """Every number in a year column of `found`; with `said`, only in rows whose label shares one of those
    words (`_words`); with `wanted`, only in rows where one of those numbers is `near` a cell."""
    out: list[Cell] = []
    for tb in found:
        for i, r in enumerate(tb.rows):
            vals = [
                (y, v)
                for j, y in tb.columns.items()
                if j < len(r) and year_of(r[j]) is None
                for v in _numbers(r[j])
            ]
            if wanted is not None and not any(near(v, w) for _, v in vals for w in wanted):
                continue
            label = _words(" ".join(c for c in r if isinstance(c, str) and not _DIGIT.search(c)))
            if said is not None and not label & said:
                continue
            out.extend(Cell(v, y, tb.heads, tb.number, i, tb.source, label) for y, v in vals)
    return out


def near(cell: float, v: float) -> bool:
    """`v` is the cell's value, or the cell in thousands, millions or billions."""
    tol = 1e-9 * max(1.0, v)
    return any(abs(cell * k - v) <= tol for k in (1.0, 1e3, 1e6, 1e9))


class _Bounds:
    """Where the clauses and sentences of a text end, and where its years stand, found once."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.n = len(text)
        self.sentences = [m.span() for m in _SENTENCE_END.finditer(text)]
        self.found = [(m.start(), int(m.group(1))) for m in _YEARS.finditer(text)]
        self.years = [s for s, _ in self.found]
        self._clauses: list[tuple[int, int]] | None = None

    @property
    def clauses(self) -> list[tuple[int, int]]:
        if self._clauses is None:  # read only when a number's clause is needed
            self._clauses = _clause_marks(self.text)
        return self._clauses

    def any_year(self, s: int, e: int) -> bool:
        i = bisect_left(self.years, s)
        return i < len(self.years) and self.years[i] + 4 <= e

    def years_in(self, s: int, e: int) -> list[tuple[int, int]]:
        """The years written in `s:e`: (place, year)."""
        i = bisect_left(self.years, s)
        out = []
        while i < len(self.found) and self.found[i][0] + 4 <= e:
            out.append(self.found[i])
            i += 1
        return out

    def around(self, marks: list[tuple[int, int]], a: int, b: int) -> tuple[int, int]:
        """From the end of the last mark before `a` to the start of the first at or after `b`."""
        s, e = 0, self.n
        for ms, me in marks:
            if me <= a:
                s = me
            if ms >= b:
                e = ms
                break
        return s, e


_SENTENCE_END = re.compile(r"[;\n]|\.[ \t\n\r\f\v]")
# a year that opens a range or list, so is not the year of what follows: "2017-2019:", "2018 and 2019:"
_LISTED = re.compile(r"(?:19|20)[0-9][0-9][ \t]*(?:[-\u2013,&]|and|to|through)[ \t]*$")
_OPERATORS = "-+*/=\u2212\u00d7"
# a bound, not a value: "less than $140 million", "greater than $1.4 million", "above 5%"
_BOUND = re.compile(
    r"(?<![A-Za-z0-9_])(?:(?:less|more|greater|fewer|higher|lower|larger|smaller)[ \t]+than"
    r"|above|below|over|under|exceed[a-z]*|at[ \t]+(?:least|most))[ \t]*\$?[ \t]*$"
)
_OPERATOR_AFTER = re.compile(r"[ \t]*\)?[ \t]*[-+*/=\u2212\u00d7][ \t]*\(?\$?[ \t]*[0-9](?![0-9]{3}[ \t]*:)")


def operand(text: str, a: int, b: int) -> bool:
    """The number at `a:b` is a term of arithmetic written out: "(36800 - 34400)", "= $33 million"."""
    if text[a : a + 1] in ("-", "\u2212"):  # "(36800 - 34400)" found as "- 34400"
        if text[a + 1 : a + 2] == " ":
            return True  # a minus, not a sign: "- $3,155,228"
        j = a - 1
        while j >= max(0, a - 2) and text[j] in " \t":
            j -= 1
        if j >= max(0, a - 3) and text[j] in "0123456789)%":
            return True
    # an operator just before: "+ $5", "= (5", read back from `a` over at most six characters
    lo, j = max(0, a - 6), a - 1
    while j >= lo and text[j] in " \t":
        j -= 1
    if j >= lo and text[j] == "$":
        j -= 1
    if j >= lo and text[j] == "(":
        j -= 1
    while j >= lo and text[j] in " \t":
        j -= 1
    if j >= lo and text[j] in _OPERATORS and (j == 0 or (j - 1 >= lo and text[j - 1] in " \t()")):
        return True
    return bool(_OPERATOR_AFTER.match(text, b))


def named_year(
    text: str, a: int, b: int, values: list[tuple[int, int]], bounds: _Bounds | None = None
) -> int | None:
    """The year the answer gives the number at `a:b`; `values` are the places of the numbers it found.

    - a year written just before it with a colon ("2019: $2.41"), unless that year ends a range or a list;
    - a year in parentheses just after it ("$2.41 (2019)"), or after "in", "for", "during" ("$2.41 in 2019");
    - years listed in a sentence and as many values after them, or with "respectively", in order;
    - otherwise the one year its clause names."""
    bounds = bounds or _Bounds(text)
    s, e = bounds.around(bounds.sentences, a, b)
    if not bounds.any_year(s, e):
        return None  # every way of giving a number a year names one in its sentence
    before = text[max(0, a - 40) : a]
    m = _YEAR_BEFORE.search(before) if ":" in before else None
    if m:
        return None if _LISTED.search(before[: m.start(1)]) else int(m.group(1))
    after = _YEAR_AFTER.match(text, b)
    if after and after.end() - b <= 30:
        return int(after.group(1))
    after = _IN_YEAR.match(_lower(text[b : b + 100]))  # its matches and look-ahead run under 100 characters
    if after and after.end() <= 30:
        return int(after.group(1))
    found = bounds.years_in(s, e)
    if len(found) >= 2:
        mine = [(x, y) for x, y in values if s <= x and y <= e]
        if (a, b) in mine:
            listed = len(mine) == len(found) and found[-1][0] + 4 <= mine[0][0]
            if listed or "respectively" in _lower(text[s:e]):
                return found[mine.index((a, b))][1] if len(mine) == len(found) else None
    s, e = bounds.around(bounds.clauses, a, b)
    years = {y for _, y in bounds.years_in(s, e)}
    return years.pop() if len(years) == 1 else None


# a word that sets one side of a sentence against the other: "$5 million in 2019, compared with 2018"
_COMPARES = re.compile(
    r"(?<![A-Za-z])(?:compared|from|prior|previous|preceding|than|versus|vs|over)(?![A-Za-z])", re.I
)


# "from" opening a figure, or a date soon after ("from $9.2 million", "from the year ended 2016"), not a
# noun's ("income from sales")
_FROM_FIGURE = re.compile(
    r"[ \t]+(?:[-\u2212(]?[ \t]?[$\u20ac\u00a3]?[ \t]?[0-9]"
    r"|[^.;\n]{0,25}?(?<![0-9])(?:19|20)[0-9][0-9](?![0-9]))"
)


_OPENS_AMOUNT = re.compile(
    r"[ \t]+[-\u2212(]?[ \t]?[$\u20ac\u00a3]?[ \t]?(?!(?:19|20)[0-9][0-9](?![0-9]))[0-9]"
)
_SIDE_END = re.compile(r",[ \t\n\r\f\v]")


def _cued(text: str, a: int, b: int, bounds: _Bounds) -> bool:
    """The year is written against the number itself: by a colon before it, in parentheses or after "in" just
    after it, or by "respectively"."""
    before = text[max(0, a - 40) : a]
    if ":" in before and _YEAR_BEFORE.search(before):
        return True
    m = _YEAR_AFTER.match(text, b)
    if m and m.end() - b <= 30:
        return True
    m = _IN_YEAR.match(_lower(text[b : b + 100]))
    if m and m.end() <= 30:
        return True
    s, e = bounds.around(bounds.sentences, a, b)
    return "respectively" in _lower(text[s:e])


def _across(text: str, a: int, b: int, year: int, bounds: _Bounds) -> bool:
    """In a sentence that compares, every writing of the number's year stands on the other side of a comparing
    word ("$5 million in the third quarter, compared with $4 million in 2018"), and no cue ties the two."""
    s, e = bounds.around(bounds.sentences, a, b)
    marks = [
        m.span()
        for m in _COMPARES.finditer(text, s, e)
        if m.group(0).lower() != "from" or _FROM_FIGURE.match(text, m.end())
    ]
    if not marks:
        return False
    ys = [p for p, y in bounds.years_in(s, e) if y == year]
    if not ys or not all(any(_sides(text, a, b, p, m) for m in marks) for p in ys):
        return False
    return not _cued(text, a, b, bounds)


def _sides(text: str, a: int, b: int, p: int, m: tuple[int, int]) -> bool:
    """The comparing word at `m` stands between the number at `a:b` and the year at `p`. When it opens an
    amount, a comma closes its side: "less than 600, specifically 610" sets nothing against 610."""
    if not min(a, p) < m[0] < max(b, p):
        return False
    return not (_OPENS_AMOUNT.match(text, m[1]) and _SIDE_END.search(text, m[1], max(a, p)))


# the base of a return ("$100 invested on January 3, 2015"): under the first year, never that year's figure
_BASES = frozenset([100.0, 1000.0, 10000.0, 100000.0])


@dataclass(frozen=True)
class Misbound:
    start: int  # the number's place in the answer
    end: int
    year: int  # the year the answer gives it
    cell: Cell  # the cell holding it, under another year
    same: Cell | None  # the cell of the same row under `year`, if there is one


def misbound(
    text: str, numbers: list[tuple[int, int, str]], sources: list[tuple[str, str]]
) -> list[Misbound]:
    """Numbers the answer gives a year that a table holding them puts under another year.

    `numbers` are the places and literals of the numbers found in a source, in the answer's order. A number
    that is a term of arithmetic written out, or a bound ("less than $140 million"), is not read.
    The year the answer gives it must head a column of the table, no cell under that year in any row
    may hold it, and the label of the row holding it must share a word with the answer. In a sentence that
    compares, a year across the comparing word from the number is not its year unless a cue ties them."""
    found = tables(sources)
    if not found:
        return []
    places = [(a, b) for a, b, _ in numbers]
    bounds = _Bounds(text)
    named = []
    for a, b, lit in numbers:
        year = named_year(text, a, b, places, bounds)
        if year is None or operand(text, a, b) or _BOUND.search(_lower(text[max(0, a - 20) : a])):
            continue
        v = _value(lit)
        if v is not None and v not in _BASES:
            named.append((a, b, v, year))
    if not named:
        return []
    # read only when some number is given a year, and only rows holding one of those numbers
    table = cells(found, None, [v for _, _, v, _ in named])
    if not table:
        return []
    said = _words(text)
    out = []
    for a, b, v, year in named:
        hits = [c for c in table if near(c.value, v)]
        if not hits or any(c.year == year for c in hits):
            continue  # under its year in some row: an ending balance is the next year's beginning
        hits = [c for c in hits if year in c.heads and c.words & said]
        if not hits or _across(text, a, b, year, bounds):
            continue
        c = hits[0]
        same = next((d for d in table if d.table == c.table and d.row == c.row and d.year == year), None)
        out.append(Misbound(a, b, year, c, same))
    return out


# ---------------------------------------------------------------------------------------------- direction

_WORD = r"[a-z]*"
_UP = (
    r"(?:increas" + _WORD + r"|rose|risen|rise[sn]?|grew|grow(?:n|s|th)?|gain" + _WORD + r"|climb" + _WORD
    + r"|jump" + _WORD + r"|(?<![-A-Za-z0-9_])up(?![A-Za-z0-9_])|higher|improv" + _WORD + r")"
)  # fmt: skip
_DOWN = (
    r"(?:decreas" + _WORD + r"|fell|fall(?:en|s)?|declin" + _WORD + r"|dropp?" + _WORD + r"|lower"
    + r"|(?<![-A-Za-z0-9_])down(?![A-Za-z0-9_])|reduc" + _WORD + r"|shrank|shrunk|contract" + _WORD + r")"
)  # fmt: skip
_DIR = re.compile(r"(?<![A-Za-z0-9_])(?:(?P<up>" + _UP + r")|(?P<down>" + _DOWN + r"))")
_AMOUNT = (
    r"[-−(]?[ \t]?[$€£]?[ \t]?\(?[0-9][0-9,]*(?:\.[0-9]+)?\)?"
    r"(?:[ \t]?(?:%|million|billion|thousand))?"
)
_FROM_TO = re.compile(
    r"from(?<![A-Za-z0-9_]from)[ \t\n\r\f\v]+(?P<a>" + _AMOUNT + r")"
    r"(?:[ \t\n\r\f\v]+(?:in|at|as of|for)[ \t\n\r\f\v]+[^,;.]{1,30}?)?[ \t\n\r\f\v]+to[ \t\n\r\f\v]+"
    r"(?P<b>" + _AMOUNT + r")"
)
_BARE_YEAR = re.compile(r"[ \t\n\r\f\v]*(?:19|20)[0-9][0-9][ \t\n\r\f\v]*")
_RANGE = re.compile(r"(?<![A-Za-z0-9_])(?:rang[a-z]*|between|vary[a-z]*|varies)[ \t\n\r\f\v]*$")


def _signed(lit: str) -> float | None:
    s = lit.strip(_SP)
    neg = s.startswith(("-", "−")) or ("(" in lit and ")" in lit)
    figs = extract_numbers(lit.replace("(", "").replace(")", "").replace("−", "-"))
    if not figs:
        return None
    v = abs(figs[0].value)
    return -v if neg else v


@dataclass(frozen=True)
class Contradiction:
    start: int  # the place of the second value, B
    end: int
    words: str  # "decreased from 9.166 to 18.668"


def direction(text: str) -> list[Contradiction]:
    """Changes written with a direction word that goes the other way from the values: "decreased from
    $9.166 million in 2018 to $18.668 million in 2019". Years named as the values, negative amounts and
    ranges are skipped."""
    low = _lower(text)
    if "from" not in low:
        return []
    out = []
    marks: list[tuple[int, int]] | None = None
    for m in _FROM_TO.finditer(low):
        a, b = _signed(m.group("a")), _signed(m.group("b"))
        if a is None or b is None or a == b:
            continue
        if _BARE_YEAR.fullmatch(m.group("a")) or _BARE_YEAR.fullmatch(m.group("b")):
            continue  # "from 2018 to 2019" names the years, not the values
        if a < 0 or b < 0:
            continue  # "$(3,343) to $(2,085)": whether a smaller cost "decreased" is the reader's call
        if _RANGE.search(low[max(0, m.start() - 20) : m.start()]):
            continue  # "ranging from 3 to 10 years" is a range, not a change
        marks = _clause_marks(low) if marks is None else marks
        s = max((me for _, me in marks if me <= m.start()), default=0)
        ds = list(_DIR.finditer(low[: m.start()], s))
        if not ds:
            continue
        d = ds[-1]
        if (d.group("up") is not None) != (b > a):
            said, va, vb = (
                text[d.start() : d.end()],
                text[m.start("a") : m.end("a")],
                text[m.start("b") : m.end("b")],
            )
            words = f"{said} from {va} to {vb}"
            out.append(Contradiction(m.start("b"), m.end("b"), words))
    return out
