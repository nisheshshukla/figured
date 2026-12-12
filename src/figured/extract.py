"""Find the numbers in a piece of text, with their positions and meaning."""

from __future__ import annotations

import functools
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

SCALES: dict[str, float] = {
    "thousand": 1e3,
    "k": 1e3,
    "million": 1e6,
    "mn": 1e6,
    "mln": 1e6,
    "m": 1e6,
    "mm": 1e6,
    "billion": 1e9,
    "bn": 1e9,
    "bln": 1e9,
    "b": 1e9,
    "trillion": 1e12,
    "tn": 1e12,
    "t": 1e12,
    # Indian numbering, as CLDR's en-IN writes it: "12L", "₹1.4Cr", "48 lakh", "2.5 crore"
    "lakh": 1e5,
    "lakhs": 1e5,
    "l": 1e5,
    "crore": 1e7,
    "crores": 1e7,
    "cr": 1e7,
}
PERCENT_WORDS = frozenset({"%", "percent", "pct", "percentage points", "pp"})
# Lowercase letters that are a scale only after a currency sign: "$4m" is four million, "100 m" is a
# distance, "155 mm" a calibre, "4 t" a weight. Capitals ("50M units", "2B") always scale.
# "L" is a lakh only after a currency sign in either case: "₹12L" is 1,200,000, "a 2L bottle" two litres.
CURRENCY_ONLY_SCALES = frozenset({"m", "mm", "b", "t", "l", "L"})
# What comes before a four-digit number that makes it a date: a month (with a day), or a word that
# introduces one. Lets "July 4, 1861" and "born 1889" count as years below `year_range`.
_DATED = re.compile(
    r"(?:\b(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?)?,?"
    r"|\b(?:in|born|died|since|until|from))\s+$",
    re.IGNORECASE,
)

_NUMBER = re.compile(
    r"""
    (?<![\w.])
    (?P<sign>[-−]\s?)?
    (?P<currency>[$€£¥₹])?
    (?P<body>
        \d+(?:\.\d+)?[eE][+-]?\d{1,3}(?![0-9a-fA-F])
      | \d{1,3}(?:,\d{3})+(?:\.\d+)?
      | (?<=[$€£¥₹])\d{1,3}(?:[\u0020\u00a0\u202f]\d{3})+\.\d{2}(?!\d)
      # Indian grouping ("12,34,567") and no-break spaces ("4 820 000"), tried only where one follows
      | (?=\d{1,3}[,\u00a0\u202f]\d)
        (?:\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?|\d{1,3}(?:[\u00a0\u202f]\d{3})+(?:\.\d+)?)
      | \d+(?:\.\d+)?
    )
    (?!\d)
    (?!(?:st|nd|rd|th)\b)
    (?:
        \s?(?P<pct>%)
      | \s?(?P<word>percentage\ points|percent|pct|pp|thousand|million|billion|trillion
                    |mln|bln|mn|mm|bn|tn|k|m|b|t|lakhs?|crores?|cr|l)\b(?![-'][A-Za-z])
    )?
    (?:(?=(?:ml|mg|kg|km|cm|mm|gb|mb|kb|tb|oz|lbs?|ft|hrs?|mins?|secs?|ms|[glmhsx])\b)|(?![A-Za-z_]))
    """,
    re.VERBOSE | re.IGNORECASE,
)
# Where a number can start: a sign, a currency sign or a digit, then the rest of `(?:[-−]\s?)?[$€£¥₹]?\d`
# (each branch checks which of the three it began with). Starting with a character class lets the regex
# engine jump to the next candidate instead of trying every position, about twice as fast on prose.
_START = re.compile(r"[-−$€£¥₹\d](?:(?<=[-−])\s?[$€£¥₹]?\d|(?<=[$€£¥₹])\d|(?<=\d))")
# Words before a figure that say it is approximate: its written precision then applies even where it is
# looser than `rel_tolerance` ("about $5M" for 4.82M). A figure is hedged when one of these, with the
# spaces after it, ends exactly where the figure (with its sign and currency) starts.
_HEDGE = re.compile(
    r"\b(?:about|around|approximately|nearly|almost|roughly|some|over|under|more\ than|less\ than"
    r"|up\ to|at\ least|close\ to)\s+|~\s*",
    re.IGNORECASE,
)
_RANGE_JOIN = re.compile(r"^\s*(?:to|and|or|-|–|—)\s*[$€£¥₹]?$", re.IGNORECASE)
_BETWEEN = re.compile(r"\bbetween\s*$", re.IGNORECASE)


def _joined(text: str, a_start: int, a_end: int, b_start: int) -> bool:
    """Two figures form a range when joined by "to", a dash, or "or"; "and" only after "between",
    since "1,000,000 people and 3,000,000 orders" is two figures, not a range."""
    join = text[a_end:b_start]
    if not _RANGE_JOIN.match(join):
        return False
    return join.strip().lower() != "and" or bool(_BETWEEN.search(text[max(0, a_start - 12) : a_start]))


@dataclass(frozen=True)
class Figure:
    """One number found in the text."""

    literal: str
    value: float
    start: int
    end: int
    is_percent: bool = False
    is_currency: bool = False
    has_scale: bool = False
    range_partner: float | None = None
    # the place value of the last digit written, in the figure's own units: "4.82M" is 10,000, "1,200"
    # is 100 (trailing zeros of an integer are rounding), "48.7%" is 0.1; 0 when unknown
    unit: float = 0.0

    @property
    def is_range(self) -> bool:
        return self.range_partner is not None

    @property
    def bounds(self) -> tuple[float, float]:
        other = self.range_partner if self.range_partner is not None else self.value
        lo, hi = sorted((abs(self.value), abs(other)))
        return lo, hi

    @property
    def looks_like_year(self) -> bool:
        """Four digits, no decimals, scale or percent, from 1000 ("0999" is not a year)."""
        if not 1000 <= abs(self.value) <= 9999 or self.is_percent or self.has_scale:
            return False
        body = self.literal.lstrip("-−$€£¥₹ ").strip()
        return body.isdigit() and len(body) == 4


# what a quantity is counted in: a four-digit figure followed by one is not a year ("1994 yards", "won
# 1989 seats", "the 1998 mm shell")
_QUANTITY_AFTER = re.compile(
    r" ?(?:- ?)?(?:metres?|meters?|m|mm|cm|km|kg|miles?|yards?|feet|ft|votes|seats|carries|points|goals"
    r"|runs|wickets|rebounds|assists|tackles|touchdowns|appearances|passengers|copies|units)\b",
    re.IGNORECASE,
)


def counted(text: str, fig: Figure) -> bool:
    """A unit or a count noun comes right after the figure: it is a quantity, not a year."""
    return _QUANTITY_AFTER.match(text, fig.end) is not None


def hedged(text: str, fig: Figure) -> bool:
    """A word such as "about", "nearly" or "over" comes right before the figure."""
    return fig.start in _hedge_ends(text)


@functools.lru_cache(maxsize=16)
def _hedge_ends(text: str) -> frozenset[int]:
    """Where each hedge in the text ends: one scan per text, however many figures it has."""
    return frozenset(m.end() for m in _HEDGE.finditer(text))


def value_unit(d: float) -> float:
    """The place value of the last significant digit of a table value: 13940 is 10, 4.82 is 0.01."""
    a = abs(d)
    if not 1e-4 <= a < 1e15:  # (also 0, inf, nan) shortest float text is plain decimal in this range
        return 0.0
    if a == int(a):
        n, u = int(a), 1.0
        while n % 10 == 0:
            n //= 10
            u *= 10
        return u
    r = repr(a)
    if "e" in r or "." not in r:
        return 0.0
    return 10.0 ** -len(r.split(".")[1])


def dated(text: str, fig: Figure) -> bool:
    """A month (with a day), or "in", "born", "since", "from" or "until", comes right before the figure."""
    return _DATED.search(text, max(0, fig.start - 24), fig.start) is not None


# A number that is part of a name rather than a claim. Read only for a figure nothing grounded, so it
# can remove a flag but never a match, and only when no text cell of the table names something of the
# same kind with a number: "Route 544" is checked when the table lists routes, "U-371" is not when it
# lists ships sunk.
# a designation: "U-371", "PA-22", "darmstadtium-270", "HX 229", "Bf 109", "Cessna 185", "Flight 940"
_NAME_BEFORE = re.compile(
    r"(?:^|[^\w\-])(?:(?P<a>[A-Z][A-Za-z]{0,3}|[A-Za-z][a-z]{3,})-|(?P<b>[A-Z]{1,4}|[A-Z][a-z]+) )\Z"
)
# capitalised words that start a sentence or a phrase rather than a name
_NOT_NAMES_TEXT = (
    "the in on at by of for from to and but or with his her its their our my your after before during"
    " over under about around only all some this that these those total nearly almost approximately"
    " roughly each every both which while when then than as an it he she they we there here also just"
    " more less top last first next past was were is are had has have since until between among"
    " january february march april may june july august september october november december"
    " jan feb mar apr jun jul aug sep sept oct nov dec"
)
_NOT_NAMES = frozenset(_NOT_NAMES_TEXT.split())
_UNIT = r"(?:metres?|meters?|m|km|miles?|yards?)"
_UNIT_AFTER = re.compile(rf"^ ?(?:- ?)?(?P<u>{_UNIT})\b", re.IGNORECASE)
_EVENTS = (
    r"individual|freestyle|medley|butterfly|backstroke|breaststroke|hurdles|relay|steeplechase"
    r"|semi-?finals?|finals?|heats?|race|sprint|dash|run|walk|event"
)
_EVENT_AFTER = re.compile(rf"^ ?(?:- ?)?{_UNIT} +(?P<e>{_EVENTS})\b", re.IGNORECASE)
_EVENT_BEFORE = re.compile(r"\b(?:men|women|boys|girls|mixed)(?:'s|'|\u2019s|\u2019)? +\Z", re.IGNORECASE)
# a year before 1900 used as an adjective: "the 1874 German federal election"
_THE_BEFORE = re.compile(r"\b[Tt]he +\Z")
_PROPER_AFTER = re.compile(r"^ +(?P<p>[A-Z][a-z]+)")
# a dimension: "720×576", "1920x1080"
_DIMENSION = re.compile(r"^[x\u00d7]\d")
_DIMENSION_BEFORE = re.compile(r"\d[x\u00d7]\Z")
_CONTINUES = re.compile(r"^(?:[\d%]|[.,]\d)")
# words a text cell writes beside a number: "Route 486", "U-99", "100 m hurdles", "720×576"
_CELL_BEFORE = re.compile(r"([A-Za-z]+)[- ]?\d")
_CELL_AFTER = re.compile(r"\d ?-?([A-Za-z]+)(?: +([A-Za-z]+))?")
_CELL_DIMENSION = re.compile(r"\d ?[x\u00d7] ?\d")
# a cell that holds a designation ("NY 454", "I-294", "U-99", "Route 66"): the table lists named things
_CELL_DESIGNATION = re.compile(r"(?:^|[^\w\-])([A-Z][A-Za-z]{0,3}-|[A-Z]{1,4} |[A-Z][a-z]+ )\d")
# the key `named` gives a designation, and `cell_names` gives a table with designations in its cells
DESIGNATION = "#"


def _word(w: str) -> str:
    w = w.lower()
    if w in ("m", "metre", "metres", "meter", "meters"):
        return "m"
    return w[:-1] if w in ("miles", "yards", "finals", "semifinals", "semi-finals", "heats") else w


def named(text: str, fig: Figure) -> tuple[str, ...]:
    """The words that make the figure part of a name, or (): a designation ("U-371", "Flight 940"), an
    event and its unit ("800 metre freestyle"), the event a year before 1900 names ("the 1874 German
    federal election"), or "x" for one side of a dimension ("720×576"). Only a plain integer of two to
    four digits qualifies; a grouped, decimal, currency or percent figure is always a claim, and so is a
    measure ("3000 m", "856 meters") that names no event."""
    lit = fig.literal
    if not (lit.isascii() and lit.isdigit() and 2 <= len(lit) <= 4) or fig.is_currency or fig.is_percent:
        return ()
    before = text[max(0, fig.start - 24) : fig.start]
    after = text[fig.end : fig.end + 40]
    if _CONTINUES.match(after):
        return ()
    if _DIMENSION.match(after) or _DIMENSION_BEFORE.search(before):
        return ("x",)
    if m := _EVENT_AFTER.match(after):
        return (_word(m.group("e")), "m")
    if m := _UNIT_AFTER.match(after):
        return (_word(m.group("u")),) if _EVENT_BEFORE.search(before) else ()
    if len(lit) == 4 and _THE_BEFORE.search(before) and (m := _PROPER_AFTER.match(after)):
        return (_word(m.group("p")),)
    if m := _NAME_BEFORE.search(before):
        w = _word(m.group("a") or m.group("b"))
        return () if w in _NOT_NAMES else (w, DESIGNATION)
    return ()


def cell_names(texts: Iterable[str]) -> set[str]:
    """The words the table's text cells write beside a number, in `named`'s spelling."""
    out: set[str] = set()
    for s in texts:
        out.update(_word(w) for w in _CELL_BEFORE.findall(s))
        for a, b in _CELL_AFTER.findall(s):
            out.add(_word(a))
            if b:
                out.add(_word(b))
        if _CELL_DIMENSION.search(s):
            out.add("x")
        if DESIGNATION not in out and any(
            w[:-1].lower() not in _NOT_NAMES for w in _CELL_DESIGNATION.findall(s)
        ):
            out.add(DESIGNATION)
    return out


def rounding(value: float, unit: float) -> float:
    """Half the place value of the second significant digit of `value`, or of its written `unit` if that
    is finer: how far "1.2M" (1,234,567) or "12K" (12,450) may be from the number they round."""
    a = abs(value)
    if not a or not math.isfinite(a):
        return 0.0
    e = math.floor(math.log10(a))
    if 10.0 ** (e + 1) <= a:
        e += 1
    elif 10.0**e > a:
        e -= 1
    return min(unit, 10.0 ** (e - 1)) / 2


# A currency written as a code before an amount: "US$92,364,000", "HK$45", "RMB14,805 million", "GBP1,500",
# "USD 4.5 million". The code is read as a currency sign: its letters are blanked (positions kept) so the
# amount is read whole, and a figure right after a letter code is money.
_CODE = re.compile(
    r"(?<![A-Za-z])(?:US|HK|NZ|S|A|C|R)(?=\$[ \u00a0]?[0-9])"
    r"|(?<![A-Za-z])(?:RMB|USD|EUR|GBP|INR|JPY|CNY|AUD|CAD|CHF|HKD|SGD|NZD)(?=[ \u00a0]?[0-9])"
)


def _codes(text: str) -> tuple[str, set[int]]:
    """`text` with currency codes before amounts blanked, and where an amount after a letter code starts."""
    if _CODE.search(text) is None:
        return text, set()
    starts: set[int] = set()
    out = []
    at = 0
    for m in _CODE.finditer(text):
        out.append(text[at : m.start()])
        out.append(" " * (m.end() - m.start()))
        at = m.end()
        if text[m.end()] != "$":
            starts.add(m.end() + 1 if text[m.end()] in " \u00a0" else m.end())
    out.append(text[at:])
    return "".join(out), starts


def extract_numbers(text: str, limit: int | None = None) -> list[Figure]:
    """Return every number-like token in reading order, or the first `limit` of them.

    Handles thousands separators, decimals, scientific notation, currency symbols, scale
    words (thousand, million, k, bn, ...), percent markers, and ranges such as
    "40 to 50 million", where the scale of the second number is applied to the first.
    """
    out: list[Figure] = []
    pos = 0
    match, search, scales = _NUMBER.match, _START.search, SCALES
    original = text
    text, coded = _codes(text)
    while (start := search(text, pos)) is not None:
        if limit is not None and len(out) >= limit:
            break
        at = start.start()
        m = match(text, at) or (match(text, start.end() - 1) if start.end() - 1 > at else None)
        if m is None:
            pos = start.end()
            continue
        pos = end = m.end()
        sign, body, pct, raw_word, currency = m.group("sign", "body", "pct", "word", "currency")
        if coded and m.start() in coded:
            currency = "code"
        body = _plain(body)
        value = float(body)
        if not math.isfinite(value):
            continue
        # "4.82M" scales only with a currency sign; "$262 pp" is per person, not percentage points
        if raw_word is not None and (
            (raw_word in CURRENCY_ONLY_SCALES and not currency) or (currency and raw_word.lower() == "pp")
        ):
            word, end = "", m.end("body")
            literal = text[m.start() : end].strip()
        else:
            word, literal = raw_word.lower() if raw_word else "", m.group(0).strip()
        is_pct = pct is not None or word in PERCENT_WORDS
        scale = scales.get(word) if word else None
        # the place value of the last digit written: "4.82" is 0.01, "1200" is 100, "1e5" unknown (0)
        if (dot := body.find(".")) >= 0:
            unit = 0.0 if "e" in body or "E" in body else 1.0 / 10.0 ** (len(body) - dot - 1)
        elif "e" in body or "E" in body:
            unit = 0.0
        else:
            zeros = len(body) - len(body.rstrip("0"))
            unit = 10.0**zeros if zeros < len(body) else 1.0
        if scale:
            value *= scale
            unit *= scale
        if sign:
            value = -value
        out.append(
            Figure(literal, value, m.start(), end, is_pct, bool(currency), scale is not None, None, unit)
        )
    return _apply_ranges(original, out)


def scan_values(text: str) -> list[float]:
    """The values `extract_numbers` would return, without building Figure objects. For hot paths."""
    return scan_values_at(text)[0]


# thousands separators: commas, no-break and narrow no-break spaces, and spaces in an amount with cents
# ("$2 459.74")
_SEPARATORS = str.maketrans("", "", ",\u0020\u00a0\u202f")


def _plain(body: str) -> str:
    """The digits of a number without thousands separators. A space-grouped number ("4 820") is at
    least five characters, so a short body skips the translation."""
    if "," in body:
        return body.replace(",", "")
    return body.translate(_SEPARATORS) if len(body) > 4 else body


def scan_values_at(text: str) -> tuple[list[float], list[int]]:
    """`scan_values` and where each value starts in the text."""
    vals: list[float] = []
    spans: list[tuple[int, int, float | None, bool]] = []
    pos = 0
    match, search, scales, pct_words = _NUMBER.match, _START.search, SCALES, PERCENT_WORDS
    while (start := search(text, pos)) is not None:
        at = start.start()
        m = match(text, at) or (match(text, start.end() - 1) if start.end() - 1 > at else None)
        if m is None:
            pos = start.end()
            continue
        pos = end = m.end()
        sign, body, pct, word, currency = m.group("sign", "body", "pct", "word", "currency")
        if word is not None and (
            (word in CURRENCY_ONLY_SCALES and not currency) or (currency and word.lower() == "pp")
        ):
            word, end = None, m.end("body")
        v = float(_plain(body))
        if not math.isfinite(v):
            continue
        scale: float | None = None
        if word:
            w = word.lower()
            is_pct = w in pct_words
            scale = scales.get(w)
            if scale:
                v *= scale
        else:
            is_pct = pct is not None
        if sign:
            v = -v
        vals.append(v)
        spans.append((m.start(), end, scale, is_pct))
    for i in range(len(spans) - 1):
        a_start, a_end, a_scale, a_pct = spans[i]
        b_start, _, b_scale, _ = spans[i + 1]
        if b_scale and not a_scale and not a_pct and _joined(text, a_start, a_end, b_start):
            vals[i] *= b_scale
    return vals, [sp[0] for sp in spans]


def _apply_ranges(text: str, figures: list[Figure]) -> list[Figure]:
    if len(figures) < 2:
        return figures
    fixed = list(figures)
    for i in range(len(fixed) - 1):
        a, b = fixed[i], fixed[i + 1]
        if not _joined(text, a.start, a.end, b.start):
            continue
        if abs(b.value) < abs(a.value):
            # "777-8", "15-10", "15,788 to 7,520 votes", "48.5% to 44.9%": a name, a score or two
            # results; a range is written from low to high
            continue
        if b.has_scale and not a.has_scale and not a.is_percent:
            scale = _scale_of(b)
            a = Figure(
                a.literal, a.value * scale, a.start, a.end, False, a.is_currency, True, None, a.unit * scale
            )
        elif b.is_percent and not a.is_percent and not a.has_scale:
            a = Figure(a.literal, a.value, a.start, a.end, True, a.is_currency, False, None, a.unit)
        if a.is_percent == b.is_percent and a.looks_like_year == b.looks_like_year and not a.looks_like_year:
            fixed[i] = Figure(
                a.literal, a.value, a.start, a.end, a.is_percent, a.is_currency, a.has_scale, b.value, a.unit
            )
            fixed[i + 1] = Figure(
                b.literal, b.value, b.start, b.end, b.is_percent, b.is_currency, b.has_scale, a.value, b.unit
            )
        else:
            fixed[i] = a
    return fixed


def _scale_of(fig: Figure) -> float:
    word = fig.literal.split()[-1].lower() if " " in fig.literal else _trailing_word(fig.literal)
    return SCALES.get(word, 1.0)


def _trailing_word(literal: str) -> str:
    m = re.search(r"[a-z]+$", literal, re.IGNORECASE)
    return m.group(0).lower() if m else ""
