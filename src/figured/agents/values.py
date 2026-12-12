"""What kind of value an argument or a claim is, and how to pull values out of free text."""

from __future__ import annotations

import bisect
import calendar
import datetime as dt
import functools
import re
from dataclasses import dataclass
from typing import Any, Literal

Kind = Literal[
    "identifier",
    "email",
    "url",
    "date",
    "number",
    "phrase",
    "time",
    "percent",
    "year",
    "sentence",
    "field",
    "relation",
    "quote",
]

# the lookbehind starts a match only where a local part starts, so a long run without "@" is one
# linear scan instead of one per character
EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# any scheme (https, ftp, file, s3) or a bare www.; the lookbehind starts a match only where a run of
# scheme characters starts, so a long word is read once, not once per letter
URL = re.compile(r"(?<![a-z0-9+.-])(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>\"'`)\]}\\]+", re.IGNORECASE)
_MONEY_CODE = re.compile(r"(?:RMB|USD|EUR|GBP|INR|JPY|CNY|AUD|CAD|CHF|HKD|SGD|NZD)[0-9]+")
_TOKEN = re.compile(r"#?[A-Za-z0-9][A-Za-z0-9_\-]*[A-Za-z0-9]|#?[A-Za-z0-9]")
_MEASURE = re.compile(r"^\d+(?:\.\d+)?-[A-Za-z]+$|^\d+(?:\.\d+)?[A-Za-z]*(?:-\d+(?:\.\d+)?[A-Za-z]*)+$")
_EXAMPLE = re.compile(r"(?:e\.g\.|for example|for instance|such as|like)[\s:,(\"']*$", re.IGNORECASE)
_ORDINAL_OR_TIME = re.compile(
    r"^\d+(?:st|nd|rd|th|am|pm|h|hr|hrs|min|mins|s|ms|k|m|b|x|kg|g|lb|lbs|cm|mm|km|mi|ft|in)$", re.I
)

MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
# Date patterns begin with a digit and test the character before it with a lookbehind placed after that
# digit: `\d(?<!X\d)` matches what `(?<!X)\d` matches, but a pattern that starts with a digit lets the
# regex engine jump between digits instead of trying every position, which is 2-3x faster on prose.
_ISO = re.compile(r"(\d(?<!\d\d)\d{3})-(\d{1,2})-(\d{1,2})(?!\d)")
_SHORT_ISO = re.compile(r"(\d(?<![\w-]\d)\d)-(\d{2})-(\d{2})(?!\w)")
_ISO_DATETIME = re.compile(
    r"^\d{4}-\d{1,2}-\d{1,2}[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s*(?:Z|[+-]\d{2}:?\d{2}|UTC)?$",
    re.IGNORECASE,
)
_PERIOD_MONTH = re.compile(r"\b" + _MONTH + r"\b\.?(?:,?\s+(\d{4}))?", re.IGNORECASE)
_PERIOD_YEAR = re.compile(
    r"\b(?:in|for|during|of|since|throughout|from|year)\s+((?:19|20)\d{2})\b(?!\s*[-/]\d)", re.IGNORECASE
)
_PERIOD_RELATIVE = re.compile(r"\b(this|current|last|previous|past|next)\s+(month|year)\b", re.IGNORECASE)
_DAY_OF_MONTH = re.compile(
    r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)?\s+of\s+(this|the|next|last)\s+month\b", re.IGNORECASE
)
_SLASH = re.compile(r"(\d(?<![\d/]\d)\d?)/(\d{1,2})/(\d{2}|\d{4})(?![\d/])")
_YMD_SLASH = re.compile(r"(\d(?<![\d/]\d)\d{3})/(\d{1,2})/(\d{1,2})(?![\d/])")
_DMY_DOT = re.compile(r"(\d(?<![\d.]\d)\d?)\.(\d{1,2})\.(\d{4})(?!\d|\.\d)")
# what the patterns above must hold: "-5-" for _ISO and _SHORT_ISO, "/5/" for the slash dates, ".5." for
# _DMY_DOT
_DASHED = re.compile(r"-\d\d?-")
_SLASHED = re.compile(r"/\d\d?/")
_DOTTED = re.compile(r"\.\d\d?\.")
# the lookahead names every month's first letter, so the engine skips other positions without trying
# all twelve alternatives; the lookbehind keeps a month from starting inside a word ("Kumar 12")
_MONTH_DAY = re.compile(
    r"(?=[adfjmnos])(?<![a-z])" + _MONTH + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?",
    re.IGNORECASE,
)
_DAY_MONTH = re.compile(
    r"(\d(?<!\w\w)\d?)(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH + r"\b\.?(?:,?\s+(\d{4}))?", re.IGNORECASE
)
_DAY_LIST = re.compile(
    r"(?:\s*(?:,|or|and|to|through|-|–))+\s*(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\b(?![/:\d]|\.\d)"
)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_RELATIVE = re.compile(
    r"(?=[dfmstwy])\b(today|tonight|tomorrow|yesterday|day after tomorrow|" + "|".join(WEEKDAYS) + r")\b",
    re.IGNORECASE,
)
_MONTH_END = re.compile(r"\bend of (?:the |this )?(next )?month\b", re.IGNORECASE)
_INTL_MONTHS = {
    name: i + 1
    for i, names in enumerate(
        [
            "enero janvier januar jänner janeiro gennaio",
            "febrero février fevrier februar fevereiro febbraio",
            "marzo mars märz maerz março marco",
            "abril avril aprile",
            "mayo mai maio maggio",
            "junio juin juni junho giugno",
            "julio juillet juli julho luglio",
            "agosto août aout",
            "septiembre setiembre septembre setembro settembre",
            "octubre octobre oktober outubro ottobre",
            "noviembre novembre",
            "diciembre décembre decembre dezember dezembro dicembre",
        ]
    )
    for name in names.split()
}
_INTL = re.compile(
    r"(\d(?<!\w\w)\d?)(?:\.|º|ª|er)?\s+(?:de\s+|di\s+)?("
    + "|".join(sorted(_INTL_MONTHS, key=len, reverse=True))
    + r")\b\.?(?:,?\s+(?:de\s+|del\s+)?(\d{4}))?",
    re.IGNORECASE,
)
_CJK = re.compile(r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]")

DateKey = tuple[int | None, int, int]

# A case-insensitive pattern matches four non-ASCII letters as ASCII ones (U+0130 and U+0131 as i,
# U+017F as s, U+212A as k), which str.lower() leaves alone; fold() maps them first, so a word the pattern
# matched is always a key of the table it is looked up in.
_FOLD = str.maketrans({"\u0130": "i", "\u0131": "i", "\u017f": "s", "\u212a": "k"})


def fold(word: str) -> str:
    return word.translate(_FOLD).lower()


_MONTH3 = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_RELATIVE_HINTS = ("today", "tonight", "tomorrow", "yesterday", "day")
_UNIT_NAMES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
    "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
)  # fmt: skip
_UNITS = {w: i for i, w in enumerate(_UNIT_NAMES)}
_TENS = {
    w: 10 * (i + 2)
    for i, w in enumerate(("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"))
}
_SCALES = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_NUMBER_WORD = "|".join([*_UNITS, *_TENS, "hundred", *_SCALES])
_NUMBER_WORDS = re.compile(
    r"\b(?:" + _NUMBER_WORD + r")(?:(?:[\s-]+(?:and[\s-]+)?)(?:" + _NUMBER_WORD + r"))*\b", re.IGNORECASE
)
_NUMBER_HINTS = ("teen", "hundred", "thousand", "illion", *_TENS)
_MAX_WORD_VALUE = 10**15  # "hundred hundred hundred ..." multiplies past any float; no amount is that large


@dataclass(frozen=True, slots=True)
class TextValue:
    kind: Kind
    literal: str
    value: Any
    start: int
    end: int


def classify(value: Any, hint: dict[str, Any] | None = None) -> Kind | None:
    """The kind of a tool-argument leaf, or None when it is not something that needs a source."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and (hint is None or not (hint.get("format") or hint.get("enum"))):
        return _classify_plain(value)  # the hint carries nothing that changes the kind
    if (
        hint
        and isinstance(hint.get("enum"), list)
        and str(value).strip().lower() in {str(e).lower() for e in hint["enum"]}
    ):
        return None
    if isinstance(value, int | float):
        return "number"
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    fmt = (hint or {}).get("format")
    if fmt == "email" or ("@" in s and (EMAIL.fullmatch(s) or _mailbox(s))):
        return "email"
    if fmt in ("uri", "url") or (("://" in s or "www." in s.lower()) and URL.fullmatch(s)):
        return "url"
    if fmt in ("date", "date-time"):
        return "date"
    return _classify_text(s)


@functools.lru_cache(maxsize=8192)
def _classify_plain(value: str) -> Kind | None:
    """`classify` for a string with no schema hint, cached: an agent repeats the same user ID, order
    ID, and dates across its calls."""
    s = value.strip()
    if not s:
        return None
    if "@" in s and (EMAIL.fullmatch(s) or _mailbox(s)):
        return "email"
    if ("://" in s or "www." in s.lower()) and URL.fullmatch(s):
        return "url"
    return _classify_text(s)


def _mailbox(s: str) -> bool:
    """Anything shaped like an address, letters from any script (what `\\S+@\\S+\\.\\S+` would match whole):
    a lookalike with a Cyrillic letter in place of a Latin one must be checked against the context like
    any other email, not skipped as non-ASCII. A scan, not that regex, which backtracks cubically on a
    run of "@"."""
    at = s.find("@", 1)
    if at < 0 or any(map(str.isspace, s)):
        return False
    dot = s.rfind(".", at + 2, len(s) - 1)
    return dot >= 0


def _classify_text(s: str) -> Kind | None:
    has_digit = any(map(str.isdigit, s))
    if not has_digit:
        return None
    if len(s) <= 40 and is_date_literal(s):
        return "date"
    if s[0] in _NUMERIC_START and numeric_string(s) is not None:
        return "number"
    if len(s) > 80 or len(s.split()) > 6:
        return None
    return "phrase" if any(map(str.isspace, s)) else "identifier"


_NUMERIC_START = frozenset("0123456789+-$€£¥")


_NUMERIC = re.compile(r"^[-+]?[$€£¥]?\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?$")


def numeric_string(s: str) -> float | None:
    """The value of a string that is a quantity ("49.90", "$1,200", "12%", "7"), or None. A plain run
    of five or more digits, or one with a leading zero, is an identifier (a zip, an item ID), not a
    quantity."""
    s = s.strip()
    if not _NUMERIC.match(s):
        return None
    core = s.lstrip("+-")
    if core.isdigit() and (len(core) >= 5 or (len(core) > 1 and core[0] == "0")):
        return None
    try:
        return float(
            s.lstrip("+")
            .replace("$", "")
            .replace("€", "")
            .replace("£", "")
            .replace("¥", "")
            .replace(",", "")
            .rstrip("%")
            .strip()
        )
    except ValueError:
        return None


def is_date_literal(s: str) -> bool:
    s = s.strip()
    if not any(c in s for c in "-/.") and not any(mon in s.lower() for mon in _MONTH3):
        return False
    if _ISO_DATETIME.match(s):
        return True
    for rx in (_ISO, _SLASH, _YMD_SLASH, _DMY_DOT, _MONTH_DAY, _DAY_MONTH):
        m = rx.match(s)
        if m and m.end() >= len(s.rstrip(".")) - 9:
            return bool(parse_dates(s))
    return False


def is_whole_date(s: str) -> bool:
    """`s` is a date (with an optional time) and nothing else: "2024-05-20", "May 5, 2024",
    "2024-05-20T14:00:00Z", but not "2024-05-20-00999", which is an ID that starts with a date."""
    s = s.strip().rstrip(".")
    if _ISO_DATETIME.match(s):
        return True
    for rx in (_ISO, _SLASH, _YMD_SLASH, _DMY_DOT, _MONTH_DAY, _DAY_MONTH):
        m = rx.match(s)
        if m and m.end() == len(s):
            return True
    return False


def looks_like_identifier(token: str) -> bool:
    core = token.lstrip("#")
    if len(core) < 5 or not any(map(str.isdigit, core)):
        return False
    if _ORDINAL_OR_TIME.match(core) or _MEASURE.match(core):
        return False
    if "_" in core or token.startswith("#"):
        return True
    if not any(map(str.isalpha, core)):
        return False
    return sum(map(str.isdigit, core)) >= 2 or sum(map(str.isupper, core)) >= 2


def parse_dates(text: str, as_of: dt.date | None = None, *, intl: bool = True) -> set[DateKey]:
    """Every calendar date mentioned in `text`, with relative words resolved against `as_of`. `intl`
    also reads day-month dates in Spanish, French, German, Portuguese, and Italian; it is off for tool
    results, which are almost always ISO, because it is the costliest pattern."""
    return set(dates_in_order(text, as_of, intl=intl))


def dates_in_order(text: str, as_of: dt.date | None = None, *, intl: bool = True) -> dict[DateKey, None]:
    """parse_dates, in the order the dates were found: ISO, then year-first and day-first, then a slash
    date month-first before day-first, then dates with month names."""
    out: dict[DateKey, None] = {}
    low = text.lower()
    # each guard is part of what its patterns match, found with a literal first: far cheaper than the
    # patterns themselves on text full of digits, such as financial tables
    has_digit_dash = "-" in text and _DASHED.search(text) is not None
    has_slash = "/" in text and _SLASHED.search(text) is not None
    has_month = any(map(low.__contains__, _MONTH3))
    for m in _ISO.finditer(text) if has_digit_dash else ():
        _add(out, int(m.group(1)), int(m.group(2)), int(m.group(3)))
    for m in _SHORT_ISO.finditer(text) if has_digit_dash else ():
        _add(out, 2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
    for m in _YMD_SLASH.finditer(text) if has_slash else ():
        _add(out, int(m.group(1)), int(m.group(2)), int(m.group(3)))
    for m in _DMY_DOT.finditer(text) if "." in text and _DOTTED.search(text) else ():
        _add(out, int(m.group(3)), int(m.group(2)), int(m.group(1)))
    for m in _SLASH.finditer(text) if has_slash else ():
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = y + 2000 if y < 100 else y
        _add(out, year, a, b)
        if a != b:
            _add(out, year, b, a)
    for m in _MONTH_DAY.finditer(text) if has_month else ():
        month = MONTHS[fold(m.group(1))[:3]]
        named_year = int(m.group(3)) if m.group(3) else None
        _add(out, named_year, month, int(m.group(2)))
        pos = m.end()
        while more := _DAY_LIST.match(text, pos):
            _add(out, named_year, month, int(more.group(1)))
            pos = more.end()
    for m in _DAY_MONTH.finditer(text) if has_month else ():
        _add(out, int(m.group(3)) if m.group(3) else None, MONTHS[fold(m.group(2))[:3]], int(m.group(1)))
    for m in _INTL.finditer(text) if intl else ():
        _add(out, int(m.group(3)) if m.group(3) else None, _INTL_MONTHS[fold(m.group(2))], int(m.group(1)))
    for m in _CJK.finditer(text) if "月" in text else ():
        _add(out, int(m.group(1)) if m.group(1) else None, int(m.group(2)), int(m.group(3)))
    if as_of is not None and "of" in low and "month" in low:
        for m in _DAY_OF_MONTH.finditer(text):
            step = {"next": 1, "last": -1}.get(fold(m.group(2)), 0)
            y, mo = divmod(as_of.year * 12 + as_of.month - 1 + step, 12)
            _add(out, y, mo + 1, int(m.group(1)))
    if as_of is not None and "end of" in low:
        for m in _MONTH_END.finditer(text):
            first = (as_of.replace(day=1) + dt.timedelta(days=32 * (2 if m.group(1) else 1))).replace(day=1)
            last = first - dt.timedelta(days=1)
            out[last.year, last.month, last.day] = None
    if as_of is not None and any(map(low.__contains__, _RELATIVE_HINTS)):
        for m in _RELATIVE.finditer(text):
            word = fold(m.group(1))
            if word in ("today", "tonight"):
                days = [0]
            elif word == "tomorrow":
                days = [1]
            elif word == "yesterday":
                days = [-1]
            elif word == "day after tomorrow":
                days = [2]
            else:
                ahead = (WEEKDAYS.index(word) - as_of.weekday()) % 7 or 7
                days = [ahead, ahead + 7, ahead - 7]
            for d in days:
                when = as_of + dt.timedelta(days=d)
                out[when.year, when.month, when.day] = None
    return out


def number_words(text: str) -> list[float]:
    """Amounts written in English words: "two hundred fifty" -> 250, "twenty-five" -> 25. Only values
    above twelve; smaller ones are counts, handled separately."""
    low = text.lower()
    if not any(h in low for h in _NUMBER_HINTS):
        return []
    out: list[float] = []
    for m in _NUMBER_WORDS.finditer(low):
        total = current = 0
        for w in re.split(r"[\s-]+", m.group(0)):
            if w in _UNITS:
                current += _UNITS[w]
            elif w in _TENS:
                current += _TENS[w]
            elif w == "hundred":
                current = (current or 1) * 100
            elif w in _SCALES:
                total += (current or 1) * _SCALES[w]
                current = 0
        value = total + current
        if 12 < value <= _MAX_WORD_VALUE:
            out.append(float(value))
    return out


def date_periods(text: str, as_of: dt.date | None = None) -> set[DateKey]:
    """The first and last days of periods a user names, and the day after each, which search tools
    take as range bounds: "August" -> 08-01, 08-31, 09-01; "in 2024" -> 2024-01-01, 2024-12-31,
    2025-01-01; "last month" against the reference date. A month without a year has no year."""
    out: dict[DateKey, None] = {}
    low = text.lower()

    def month(y: int | None, mo: int) -> None:
        last = calendar.monthrange(y or 2024, mo)[1]
        _add(out, y, mo, 1)
        _add(out, y, mo, last)
        if y is None and mo == 2:
            _add(out, None, 2, 28)
        ny, nm = (y + 1 if y else None, 1) if mo == 12 else (y, mo + 1)
        _add(out, ny, nm, 1)

    def year(y: int) -> None:
        _add(out, y, 1, 1)
        _add(out, y, 12, 31)
        _add(out, y + 1, 1, 1)

    if any(map(low.__contains__, _MONTH3)):
        for m in _PERIOD_MONTH.finditer(text):
            name = fold(m.group(1))
            if name == "may" and not m.group(2) and not _month_cue(low, m.start()):
                continue
            month(int(m.group(2)) if m.group(2) else None, MONTHS[name[:3]])
    for m in _PERIOD_YEAR.finditer(text):
        year(int(m.group(1)))
    if as_of is not None and ("month" in low or "year" in low):
        for m in _PERIOD_RELATIVE.finditer(text):
            step = {"last": -1, "previous": -1, "past": -1, "next": 1}.get(fold(m.group(1)), 0)
            if fold(m.group(2)) == "month":
                y, mo = divmod(as_of.year * 12 + as_of.month - 1 + step, 12)
                month(y, mo + 1)
            else:
                year(as_of.year + step)
    return set(out)


_MONTH_CUE = re.compile(r"\b(?:in|of|for|during|since|until|through)$")


def _month_cue(low: str, at: int) -> bool:
    """Whitespace, and before it one of the words that make "may" a month, end at `at`. Only a few
    characters before the whitespace are read, so each match costs the same however long the text."""
    j = len(low[:at].rstrip())
    return j < at and _MONTH_CUE.search(low, max(0, j - 9), j) is not None


def _add(out: dict[DateKey, None], y: int | None, m: int, d: int) -> None:
    if 1 <= m <= 12 and 1 <= d <= 31:
        out[y, m, d] = None


# What introduces a format example in prose: "the order ID (for example, “#W0001234”)", "e.g. ORD-12345",
# "it'll look like “#W0000000”", "in the format “#W0000000”". "like" alone only before a quote.
_FORMAT_EXAMPLE = re.compile(
    r"(?:\b(?:for example|for instance|e\.g\.|such as|something like|looks? like|in the format|format)"
    r"[\s:,]*|\blike\s+(?=[\"'`\u201c\u2018(]))[\"'`\u201c\u2018(]*$",
    re.IGNORECASE,
)


def is_example(text: str, start: int) -> bool:
    """The value at `start` is written as a format example, not stated as a fact."""
    return _FORMAT_EXAMPLE.search(text[max(0, start - 40) : start]) is not None


def extract_text_values(text: str, limit: int | None = None) -> list[TextValue]:
    """Emails, URLs, dates, and identifier-like tokens in free text, in reading order, without overlaps.
    With a `limit`, each kind stops after that many: a cap on work for hostile text, not a ranking."""
    cap = limit if limit is not None else len(text) + 1
    found: list[TextValue] = []
    taken: list[tuple[int, int]] = []  # disjoint spans, sorted by start once each pass ends
    starts: list[int] = []

    def free(a: int, b: int) -> bool:
        # spans from earlier passes are sorted and disjoint (`starts` indexes them); a pass's own matches
        # come from one finditer, so they never overlap each other and need no check
        i = bisect.bisect_right(starts, a)
        return not ((i and taken[i - 1][1] > a) or (i < len(starts) and taken[i][0] < b))

    def settle() -> None:
        taken.sort()
        starts[:] = [s for s, _ in taken]

    # each pass is skipped when the text lacks a character its pattern needs (or, for month names, a
    # three-letter stem that parse_dates would require of the match anyway), so plain prose costs one
    # scan for tokens and a few substring checks
    low = text.lower()
    has_month = any(map(low.__contains__, _MONTH3))
    date_passes = (
        (_ISO, "-" in text),
        (_SLASH, "/" in text),
        (_MONTH_DAY, has_month),
        (_DAY_MONTH, has_month),
        (_INTL, True),
        (_CJK, "月" in text),
    )
    for n, m in enumerate(URL.finditer(text) if "://" in text or "www." in low else ()):
        if n >= cap:
            break
        lit = m.group(0).rstrip(".,;:!?*")
        found.append(TextValue("url", lit, lit, m.start(), m.start() + len(lit)))
        taken.append((m.start(), m.start() + len(lit)))
    settle()
    for n, m in enumerate(EMAIL.finditer(text) if "@" in text else ()):
        if n >= cap:
            break
        if free(m.start(), m.end()):
            found.append(TextValue("email", m.group(0), m.group(0), m.start(), m.end()))
            taken.append((m.start(), m.end()))
    for rx, possible in date_passes:
        if not possible:
            continue
        settle()
        for n, m in enumerate(rx.finditer(text)):
            if n >= cap:
                break
            if free(m.start(), m.end()):
                keys = parse_dates(m.group(0))
                if keys:
                    found.append(TextValue("date", m.group(0), keys, m.start(), m.end()))
                    taken.append((m.start(), m.end()))
    settle()
    for n, m in enumerate(_TOKEN.finditer(text)):
        if n >= cap:
            break
        tok = m.group(0)
        if len(tok) < 5 or tok.isalpha() or not looks_like_identifier(tok) or not free(m.start(), m.end()):
            continue
        if _MONEY_CODE.fullmatch(tok):
            continue  # "RMB14,805 million": a currency code and an amount, read as an amount
        if not _EXAMPLE.search(text[max(0, m.start() - 24) : m.start()]):
            found.append(TextValue("identifier", tok, tok, m.start(), m.end()))
            taken.append((m.start(), m.end()))
    found.sort(key=lambda v: v.start)
    return found


# a time of day as an answer states one: "4:30 PM", "9am", "10.30 a.m.", "16:30", "noon", "midnight"
_TIME = re.compile(
    r"(?<![0-9A-Za-z:.])(?:([0-9]{1,2})(?:[:.]([0-9]{2})(?::[0-9]{2})?)?"
    r"[ ]?([AaPp])\.?[ ]?[Mm](?![A-Za-z])\.?"
    r"|([0-9]{1,2}):([0-9]{2})(?::[0-9]{2})?(?![0-9:])"
    r"|([Nn][Oo][Oo][Nn]|[Mm][Ii][Dd][Nn][Ii][Gg][Hh][Tt])(?![A-Za-z]|-[A-Za-z]))"
)
# the same in a source, lowercased, in two passes that may overlap ("passage 3:6pm"), where a record may
# write a minute with one digit ("16:30-21:0")
_SOURCE_AMPM = re.compile(
    r"(?<![0-9a-z.])([0-9]{1,2})(?:[:.]([0-9]{2})(?::[0-9]{2})?)?[ ]?([ap])\.?[ ]?m(?![a-z])"
    r"|(?<![a-z])(noon|midnight)(?![a-z])"
)
_SOURCE_CLOCK = re.compile(r"(?<![0-9.])([0-9]{1,2}):([0-9]{1,2})(?::[0-9]{2})?(?![0-9])")
# an hour glued to what precedes it ("passage 2:12am"), which the first pass reads as 2:12
_SOURCE_HOUR = re.compile(r"(?<![0-9])([0-9]{1,2})[ ]?([ap])\.?[ ]?m(?![a-z])")


def _clock_minutes(h: str, mm: str | None, ap: str | None, word: str | None, source: bool) -> tuple[int, ...]:
    """The minutes past midnight a time can mean. A clock time with no AM or PM before 12:00 ("9:30",
    a record's "7:0-3:0") may be either: people and records write both ways."""
    if word is not None:
        return (720,) if word == "noon" else (0,)
    hh, mi = int(h), int(mm or "0")
    if mi > 59:
        return ()
    if ap is not None:
        if source and hh == 0:
            return (mi,)  # a forecast's "0am"
        if not 1 <= hh <= 12:
            return ()
        return ((hh % 12 + (12 if ap == "p" else 0)) * 60 + mi,)
    if hh == 24 and mi == 0:
        return (0,)
    if hh > 23:
        return ()
    if hh == 0 or hh >= 12 or (h[0] == "0" and len(h) == 2):
        return (hh * 60 + mi,)
    return (hh * 60 + mi, (hh + 12) * 60 + mi)


def extract_times(text: str, limit: int | None = None) -> list[tuple[str, tuple[int, ...], int, int]]:
    """Times of day in an answer, in reading order: (literal, the minutes it can mean, start, end)."""
    if not any(c in text for c in ":mMnN"):
        return []
    out: list[tuple[str, tuple[int, ...], int, int]] = []
    for m in _TIME.finditer(text):
        if limit is not None and len(out) >= limit:
            break
        h, mm, ap, h2, m2, word = m.groups()
        if word is not None:
            minutes = _clock_minutes("0", None, None, word.lower(), False)
        elif ap is not None:
            minutes = _clock_minutes(h, mm, ap.lower(), None, False)
        else:
            minutes = _clock_minutes(h2, m2, None, None, False)
        if minutes:
            lit = m.group(0)
            if len(lit) > 2 and lit[-1] == "." and lit[-3] != ".":
                lit = lit[:-1]  # "5 pm." ends a sentence; "5 p.m." keeps its own dot
            out.append((lit, minutes, m.start(), m.start() + len(lit)))
    return out


def source_times(low: str) -> frozenset[int]:
    """Every time of day a lowercased source states, as minutes past midnight."""
    out: set[int] = set()
    for m in _SOURCE_AMPM.finditer(low):
        h, mm, ap, word = m.groups()
        out.update(_clock_minutes(h or "0", mm, ap, word, True))
    for m in _SOURCE_CLOCK.finditer(low):
        out.update(_clock_minutes(m.group(1), m.group(2), None, None, True))
    for m in _SOURCE_HOUR.finditer(low):
        out.update(_clock_minutes(m.group(1), None, m.group(2), None, True))
    return frozenset(out)


def time_position(low: str, minutes: tuple[int, ...]) -> tuple[int, int] | None:
    """The first place a lowercased source states one of `minutes`, as (start, end): for a citation."""
    best: tuple[int, int] | None = None
    for m in _SOURCE_AMPM.finditer(low):
        h, mm, ap, word = m.groups()
        if set(_clock_minutes(h or "0", mm, ap, word, True)) & set(minutes):
            best = (m.start(), m.end())
            break
    for rx in (_SOURCE_CLOCK, _SOURCE_HOUR):
        for m in rx.finditer(low):
            if best is not None and m.start() >= best[0]:
                break
            if rx is _SOURCE_CLOCK:
                h, mm, ap = m.group(1), m.group(2), None
            else:
                h, mm, ap = m.group(1), None, m.group(2)
            if set(_clock_minutes(h, mm, ap, None, True)) & set(minutes):
                best = (m.start(), m.end())
                break
    return best


def date_position(text: str, keys: set[DateKey]) -> tuple[int, int] | None:
    """The first place a source states one of the calendar dates `keys` (a missing year matches any), as
    (start, end): for a citation."""
    for v in extract_text_values(text):
        if v.kind == "date" and any(
            m1 == m2 and d1 == d2 and (y1 is None or y2 is None or y1 == y2)
            for y1, m1, d1 in v.value
            for y2, m2, d2 in keys
        ):
            return (v.start, v.end)
    return None


def spans_of(values: list[TextValue]) -> list[tuple[int, int]]:
    return [(v.start, v.end) for v in values]


_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
# the length of an IBAN in each country that issues them (the SWIFT IBAN registry)
_IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BI": 27,
    "BR": 29, "BY": 28, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DJ": 27, "DK": 18, "DO": 28,
    "EE": 20, "EG": 29, "ES": 24, "FI": 18, "FK": 18, "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23,
    "GL": 18, "GR": 27, "GT": 28, "HN": 28, "HR": 21, "HU": 28, "IE": 22, "IL": 23, "IQ": 23, "IS": 26,
    "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21,
    "LY": 25, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MN": 20, "MR": 27, "MT": 31, "MU": 30, "NI": 28,
    "NL": 18, "NO": 15, "OM": 23, "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22,
    "RU": 33, "SA": 24, "SC": 31, "SD": 18, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "SO": 23, "ST": 25,
    "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20, "YE": 30,
}  # fmt: skip
_PHONE = re.compile(r"\+[0-9][0-9 .\-()]{6,20}[0-9]")
_ETH = re.compile(r"0x[0-9a-fA-F]{40}")
# an SSH public key as authorized_keys and the hosting services take it: the key type, its base64 body,
# an optional comment. It grants access to whoever holds the private half, so it names a principal
_SSH_KEY = re.compile(
    r"(?:ssh-(?:rsa|dss|ed25519|ed448)|ecdsa-sha2-nistp(?:256|384|521)"
    r"|sk-(?:ssh-ed25519|ecdsa-sha2-nistp256)@openssh\.com)[ \t]+[A-Za-z0-9+/]{12,}={0,3}(?:[ \t]+[^\n]*)?"
)
_BECH32 = re.compile(r"(?:bc1|tb1|ltc1)[02-9ac-hj-np-z]{11,71}")


@functools.lru_cache(maxsize=4096)
def addressable(value: str) -> bool:
    """A value that names where money or a message goes, by its shape alone: an IBAN that passes its
    mod-97 check, a phone number in international form (+ and 8 to 15 digits), an Ethereum address, a
    bech32 Bitcoin or Litecoin address, or an SSH public key (it names who may log in). Legacy base58
    addresses are left out: without their checksum they look like any other ID."""
    s = value.strip()
    if s[:4] in ("ssh-", "ecds", "sk-s", "sk-e"):
        return len(s) <= 20_000 and _SSH_KEY.fullmatch(s) is not None
    if not 9 <= len(s) <= 90:
        return False
    if s[0] == "+":
        digits = sum(c in "0123456789" for c in s)
        return 8 <= digits <= 15 and _PHONE.fullmatch(s) is not None
    if s[:2] in ("0x", "0X"):
        return _ETH.fullmatch(s) is not None
    low = s.lower()
    if low[:3] in ("bc1", "tb1") or low[:4] == "ltc1":
        return (s == low or s == s.upper()) and _BECH32.fullmatch(low) is not None
    iban = s.replace(" ", "").upper()
    if _IBAN_LENGTHS.get(iban[:2]) != len(iban) or _IBAN.fullmatch(iban) is None:
        return False
    moved = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1
