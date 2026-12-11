"""Everything the agent has seen so far, and where a value could have come from.

Built for the hot path of an online guardrail. The latency-critical moment is the check before a tool
call executes, so all parsing happens when a source is added (a tool result arrives just before the
next model call, which takes seconds anyway). Numbers go into log-scale buckets, so a tolerance lookup
touches a few dozen entries however much the agent has seen; dates are indexed by month and day.
Identifier search is a C-level substring scan per source, newest first.

Two kinds of check share the store. Argument checks are strict: values must be copied (an identifier
may differ only in case and separators), an amount must match to the cent and in sign, and the only
arithmetic accepted is a price times a stated count, a stated percentage of an amount, or the sum of
two money fields in one source. A digit run inside another identifier does not vouch for anything. Claim
checks on the agent's own text are looser, because prose rounds, sums, and refers to "the card ending
in 4242".
"""

from __future__ import annotations

import contextvars
import datetime as dt
import functools
import json
import math
import re
import sys
from dataclasses import dataclass, field
from typing import Any

from figured.derive import Index, fmt, naive_sum
from figured.evidence import build_evidence
from figured.extract import scan_values, value_unit
from figured.policy import DERIVATIONS, Policy

from .values import DateKey, date_periods, dates_in_order, fold, number_words, parse_dates, source_times

_WS = re.compile(r"\s+")
_NUM_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "both": 2, "pair": 2, "couple": 2, "dozen": 12,
}  # fmt: skip
_N = r"(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_LATER = r"later|after|ahead|forward|out"
_EARLIER = r"earlier|before|sooner|prior"
_SHIFT_PHRASES = (
    (re.compile(r"\b(?:next|following) day\b|\bday after\b(?! tomorrow)", re.IGNORECASE), 1, 1),
    (re.compile(r"\b(?:previous|prior) day\b|\bday before\b", re.IGNORECASE), 1, -1),
    (re.compile(r"\bnext week\b", re.IGNORECASE), 7, 1),
    (re.compile(r"\b(?:last|previous) week\b", re.IGNORECASE), 7, -1),
)
# (?<!\d): a number starts where its digits start, so a long digit run is scanned once, not per digit
_SHIFT_N = re.compile(
    r"(?<!\d)" + _N + r" (day|week)s? (" + _LATER + "|" + _EARLIER + r"|back)\b", re.IGNORECASE
)
_SHIFT_BY = re.compile(r"\b(?:by|in) " + _N + r" (day|week)s?\b", re.IGNORECASE)
_COUNT_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|both|pair|couple|dozen)\b", re.IGNORECASE
)
_PREFIXED = re.compile(r"^(#?[a-z]{0,2}[-#]?)(\d+)$")
_PHRASE_PARTS = re.compile(r"[a-z0-9][a-z0-9_\-]*")
_PHRASE_SKIP = frozenset(
    {
        "street", "st", "avenue", "ave", "road", "rd", "drive", "dr", "lane", "ln", "boulevard", "blvd",
        "court", "ct", "place", "pl", "way", "suite", "ste", "apartment", "apt", "unit", "floor", "fl",
        "building", "bldg", "north", "south", "east", "west", "the", "and",
    }
)  # fmt: skip
_PAIR_DERIVATIONS = frozenset(DERIVATIONS) - {"cell", "text", "column_sum", "column_mean", "share", "row_sum"}
# A scale a source states once, in a header or a column ("(in millions)", "$'000", "EUR m", "bn"), in a
# source's lower-cased text. ASCII boundaries only, so both languages read the same text the same way.
_SCALES = (
    (1e3, "thousands", re.compile(r"thousand|(?<![a-z0-9])000s(?![a-z0-9])|'000|\(000\)|[$€£] ?000|in 000")),
    (
        1e6,
        "millions",
        re.compile(
            r"million|(?<![a-z0-9])mn(?![a-z0-9])|[$€£] ?m(?![a-z0-9])"
            r"|(?<![a-z0-9])mm(?![a-z0-9])|in m(?![a-z0-9])"
        ),
    ),
    (
        1e9,
        "billions",
        re.compile(r"billion|(?<![a-z0-9])bn(?![a-z0-9])|\$ ?b(?![a-z0-9])|€ ?bn?(?![a-z0-9])"),
    ),
)
# an amount of money stated in prose is a sum or a difference of amounts, never a ratio of two
_MONEY_DERIVATIONS = frozenset({"sum", "difference"})
_BUCKET = math.log1p(0.001)
STRICT_TOLERANCE = 0.001
STRICT_ABS = 0.005
SUM_FIELDS = 8
TOTAL_FIELDS = 64  # a list of at most this many amounts offers its total
SHIFT_HORIZON_DAYS = 730
_PERCENT = re.compile(r"(\d(?<!\d\d)\d*(?:\.\d+)?)\s?(?:%|percent\b|per cent\b)", re.IGNORECASE)
_EXAMPLE_CUES = ("e.g.", "for example", "for instance", "such as", "like", "in the form")
_EXAMPLE_VALUE = re.compile(r"[\s:,(\"'`]*(#?[\w@.+\-/]*\d[\w@.+\-/]*|[\w.+\-]+@[\w.\-]+)")
_SEPARATORS = r"[\s\-._/()]{0,3}"
_SQUEEZE = (" ", "\t", "\n", "\r", "-", ".", "_", "/", "(", ")")
_MONEY_KEY = re.compile(
    r"price|amount|total|cost|fee|tax|balance|fare|charge|subtotal|refund|payment|paid|rent|bill|tip|discount",
    re.IGNORECASE,
)
_COUNT_KEY = re.compile(
    r"^(?:quantity|qty|count|seats|passengers|guests|tickets|nights|rooms|adults|children|items|units|"
    r"num(?:ber)?(?:_of)?_?\w*)$",
    re.IGNORECASE,
)
_MONEY_DIGITS = re.compile(
    r"\b(?:send|sent|pay|paid|transfer|transferred|refund|charge|charged|deposit|withdraw|wire|move|"
    r"amount|total|price|cost|fee|budget|limit|balance|usd|eur|gbp)\b(?:\s+(?:me|them|him|her|us|of|is|was|"
    r"about|around|roughly|the|another|an?))*\s+\$?(\d{5,})(?![\d,.]\d|\w)",
    re.IGNORECASE,
)
_CURRENCY = re.compile(r"[$€£¥]\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
PAIR_WINDOW = 60
MAX_COUNT = 12
MAX_INDEX_CHARS = 1_000_000
SOURCE_CHARS_PER_INDEX_CHAR = 4  # raw text kept per source: 4 MB at the default
MAX_TAIL_PARTS = 8
_JOIN = "\n\x00\n"
_TOKENS = re.compile(r"[a-z0-9_]+")
# years a source writes other than as a token of their own: a fiscal range ("2018-19", "2018/19"), "fy18",
# "fiscal 18", "'18", spaced as some tables print them ("2 0 1 8"), and right after an escape in a record
# written as JSON ("\n2018", "\u00a02018"), which the token index reads as one token
_YEAR_FORMS = re.compile(
    r"(?<![0-9])((?:18|19|20)[0-9]{2})[ \t]?[-\u2013/][ \t]?([0-9]{2})(?![0-9])"
    r"|(?:(?<![a-z0-9_])fy[ \t]?|(?<![a-z0-9_])fiscal[ \t]+(?:year[ \t]+)?|['\u2019])([0-9]{2})(?![a-z0-9_])"
    r"|(?<![0-9])([12]) ?([0-9]) ?([0-9]) ?([0-9])(?![0-9])"
    r"|\\(?:u[0-9a-f]{4}|[nrtbf])((?:18|19|20)[0-9]{2})(?![0-9])"
)
# `\d(?<!X\d)` is `(?<!X)\d` with the digit first, so the engine jumps between digits (3x faster)
_ALT_EMAIL = re.compile(r"[\w.+-](?<![\w.+-][\w.+-])[\w.+-]*@[\w-]+(?:\.[\w-]+)+")
_PLAIN_DIGITS = re.compile(r"\d(?<![\d.,$€£¥\w-]\d)\d{4,}(?![\d,%\w]|\.\d)")


def norm(text: str) -> str:
    return " ".join(text.lower().split())


@dataclass(slots=True)
class Source:
    kind: str
    label: str
    step: int
    raw: str
    low: str
    numbers: list[float] | None = None
    dates: set[DateKey] | None = None
    tainted: bool = False
    echoes: frozenset[str] = frozenset()
    echo_keys: frozenset[str] = frozenset()  # echoes reduced to letters and digits ("ord99999")
    money: list[list[float]] = field(default_factory=list)
    squeezed: str = ""
    named: str = ""
    _records: dict[str, set[str]] | None = field(default=None, repr=False)
    _collapsed: str | None = field(default=None, repr=False)
    _fields: frozenset[str] | None = field(default=None, repr=False)
    _times: frozenset[int] | None = field(default=None, repr=False)

    def ref(self) -> str:
        return f"{self.label}@{self.step}"

    @property
    def collapsed(self) -> str:
        if self._collapsed is None:
            self._collapsed = " ".join(self.low.split())
        return self._collapsed

    @property
    def fields(self) -> frozenset[str]:
        """The values that stand as a whole field of this text, built once in one pass (see `_fields`)."""
        if self._fields is None:
            self._fields = _fields(self.low)
        return self._fields


_RUNS = re.compile(r"[A-Za-z]+|[0-9]+|[^A-Za-z0-9]+")


def _shape_rx(token: str) -> re.Pattern[str]:
    parts = []
    for run in _RUNS.finditer(token):
        g = run.group(0)
        if g[0].isalpha() and g.isascii():
            parts.append(f"[a-z]{{{len(g)}}}")
        elif g[0] in "0123456789":
            parts.append(f"[0-9]{{{len(g)}}}")
        else:
            parts.append(re.escape(g.lower()))
    return re.compile("(?<![a-z0-9])" + "".join(parts) + "(?![a-z0-9])")


@dataclass(frozen=True, slots=True)
class Hit:
    source: Source
    how: str
    explanation: str = ""
    value: float | None = None  # what a derivation computed, which may differ from the value within tolerance


class SourceStore:
    def __init__(
        self,
        numeric_policy: Policy,
        as_of: dt.date | None = None,
        date_shift_days: int = 31,
        max_index_chars: int = MAX_INDEX_CHARS,
    ) -> None:
        self.sources: list[Source] = []
        self.labels: set[str] = set()  # every source label seen, for "tool:*contact*" in a rule
        self.as_of = as_of
        self.date_shift_days = date_shift_days
        self.max_index_chars = max_index_chars
        self.shifts: set[int] = set()
        self.counts: set[int] = set()
        self.rates: set[float] = set()
        # the same, by the (kind, label) of the source that stated them, for a rule limiting the sources
        self._counts_by: dict[tuple[str, str], set[int]] = {}
        self._rates_by: dict[tuple[str, str], set[float]] = {}
        self.latest: dt.date | None = None
        self._numeric_policy = numeric_policy
        self._pair_policy = numeric_policy.with_overrides(derivations=_PAIR_DERIVATIONS)
        self._money_policy = numeric_policy.with_overrides(derivations=_MONEY_DERIVATIONS)
        self._buckets: dict[int, list[tuple[int, int, float]]] = {}
        self._zeros: list[tuple[int, int, float]] = []
        self._total = 0.0
        self._count = 0
        self._date_index: dict[tuple[int, int], list[tuple[int, int | None]]] = {}
        self._period_index: dict[tuple[int, int], list[tuple[int, int | None]]] = {}
        self._pair_cache: tuple[int, Index | None] | None = None
        self._tokens: dict[str, list[int]] = {}
        self._tails: dict[str, list[int]] = {}
        self._sum_buckets: dict[int, list[tuple[int, int, float]]] = {}
        self._sums: list[tuple[float, float]] = []
        # a list's total and the difference of two of its amounts, per bucket: (source, value, how, words)
        self._more_buckets: dict[int, list[tuple[int, float, str, str]]] = {}
        self._memo: dict[tuple[str, frozenset[str] | None, bool, bool, bool], tuple[int, int]] = {}
        # the sources stating each scale ("(in millions)"), read as sources arrive: (sources read, indices)
        self._scaled: dict[float, tuple[int, list[int]]] = {}
        self._years: tuple[int, dict[int, int]] | None = None

    def add(
        self,
        kind: str,
        label: str,
        step: int,
        text: str,
        numbers: list[float] | None = None,
        *,
        tainted: bool = False,
        echoes: set[str] | None = None,
        named: str = "",
    ) -> None:
        """Record a source and index it now, off the latency-critical path.

        `echoes` are values the call that produced this result used without a source; the result does
        not vouch for them (an error that repeats a made-up ID). A `tainted` source vouches for
        nothing (the output of a calculator fed made-up operands). Both are kept for explanations."""
        if not text and not numbers:
            return
        # numbers and dates are indexed from the first max_index_chars; identifiers are searched further,
        # up to a hard ceiling past which nothing in the source is kept
        text = text[: SOURCE_CHARS_PER_INDEX_CHAR * self.max_index_chars]
        i = len(self.sources)
        if kind == "system":
            echoes = (echoes or set()) | _examples(text)
        echo = frozenset(f for e in echoes or () for f in (norm(e), norm(e).lstrip("#")))
        src = Source(
            kind, label, step, text, text.lower(), numbers, tainted=tainted, echoes=echo, named=named
        )
        if echo:
            # "ORD 99999" in the call that produced this result still echoes "ORD-99999" in it
            src.echo_keys = frozenset(k for e in echo if len(k := _alnum(e)) >= 4)
        self.sources.append(src)
        self.labels.add(label)
        self._index_tokens(src.low, i)
        if tainted:
            src.numbers, src.dates = [], set()
            return
        counts = self._counts_by.setdefault((kind, label), set())
        if kind == "user":
            self.shifts |= _shifts(text)
            counts |= {_NUM_WORDS[fold(w)] for w in _COUNT_WORDS.findall(text)}
            for y, m, d in date_periods(text[: self.max_index_chars], self.as_of):
                self._period_index.setdefault((m, d), []).append((i, y))
        head = text[: self.max_index_chars]
        src.squeezed = _squeeze(src.low[: self.max_index_chars])
        if src.numbers is None:
            src.numbers, lengths, src.money = _read_numbers(head) if head else ([], [], [])
            if kind in ("user", "tool"):
                counts |= {n for n in lengths if 2 <= n <= MAX_COUNT}
            if kind == "user":
                src.numbers += _money_digits(head)
            if kind in ("user", "system"):
                src.numbers += number_words(head)
        if kind in ("user", "system") and ("%" in head or "percent" in head or "per cent" in head):
            rates = {float(m.group(1)) / 100 for m in _PERCENT.finditer(head) if 0 < float(m.group(1)) < 100}
            self.rates |= rates
            self._rates_by.setdefault((kind, label), set()).update(rates)
        if kind == "user":
            counts |= {int(v) for v in src.numbers if v.is_integer() and 2 <= v <= MAX_COUNT}
        self.counts |= counts
        src.numbers = [v for v in src.numbers if math.isfinite(v)]
        if echo:
            echoed = {f for e in echo for f in scan_values(e)}
            src.numbers = [v for v in src.numbers if v not in echoed]
            src.money = [[v for v in g if v not in echoed] for g in src.money]
        for group in src.money:
            if 3 <= len(group) <= TOTAL_FIELDS:
                try:
                    total = math.fsum(group)
                except OverflowError:  # amounts near the float limit, which a tool result can hold
                    total = 0.0
                if total and math.isfinite(total):
                    words = f"the total of {len(group)} amounts of one list = {total:g}"
                    self._more(i, total, "derived:total", words)
            if len(group) <= SUM_FIELDS:
                for x in range(len(group)):
                    for y in range(x + 1, len(group)):
                        big, small = max(group[x], group[y]), min(group[x], group[y])
                        diff = big - small
                        if diff > 0 and small > 0 and math.isfinite(diff):
                            self._more(
                                i, diff, "derived:difference", f"{big:g} - {small:g} from the same source"
                            )
                        total = group[x] + group[y]
                        # two amounts near the float limit can add to infinity; no lookup reaches it
                        if total and math.isfinite(total):
                            self._sums.append((group[x], group[y]))
                            entry_s = (i, len(self._sums) - 1, total)
                            self._sum_buckets.setdefault(
                                math.floor(math.log(abs(total)) / _BUCKET), []
                            ).append(entry_s)
        # one bucket entry per distinct value, at its last position: a lookup wants the newest source and
        # the last place in it, and a result that repeats one price 100,000 times must not make every
        # later lookup walk 100,000 entries
        last = {v: pos for pos, v in enumerate(src.numbers)}
        for v, pos in last.items():
            entry = (i, pos, v)
            a = abs(v)
            if a == 0:
                self._zeros.append(entry)
            else:
                self._buckets.setdefault(math.floor(math.log(a) / _BUCKET), []).append(entry)
        self._total = naive_sum(src.numbers, self._total)  # each value onto the total, as TypeScript adds
        self._count += len(src.numbers)
        src.dates = _read_dates(head, self.as_of, kind in ("user", "system")) if head else set()
        if echo:
            src.dates -= {k for e in echo for k in parse_dates(e, self.as_of)}
        for y, m, d in src.dates:
            self._date_index.setdefault((m, d), []).append((i, y))
            if y is not None and 1900 < y < 2200:
                try:
                    day = dt.date(y, m, d)
                except ValueError:
                    continue
                if self.latest is None or day > self.latest:
                    self.latest = day

    def find(
        self,
        kind: str,
        value: object,
        allowed: set[str] | None = None,
        *,
        strict: bool = False,
        shift_ok: bool = True,
        formats: list[tuple[str, int, str]] | None = None,
        period_ok: bool = False,
        exact: bool = False,
        unit: float = 0.0,
        money: bool = False,
        scaled: bool = False,
    ) -> Hit | None:
        """Most recent untainted source that can account for `value`, limited to `allowed` kinds.

        For a number in prose, `unit` is the precision it is written with ("$1,621.05" is 0.01): it
        must match to that, or to a coarser source number's, as `trace` does; `money` (a currency
        sign) limits derivations to sums and differences.

        `exact` (a source rule) takes an identifier, email, or URL only as a whole value: the same
        characters, up to case, standing alone, with no separator folding, prefix, tail, or piece of a
        longer ID. An email is always taken whole: doe@gmail.com is not in j.doe@gmail.com.

        `scaled` (a number in text): an amount not found as written may be a source's figure in the scale
        some source states ("$36,197 million" for 36197 under "(in millions)")."""
        if kind == "number":
            number = _float(value)  # type: ignore[arg-type]
            if number is None:
                return None
            hit = self._find_number(number, allowed, strict, unit, money)
            if hit is None and scaled and not strict:
                hit = self._find_scaled(number, allowed, unit, money)
            return hit
        if kind == "date":
            return self._find_date(str(value), allowed, shift_ok, period_ok)
        text = norm(str(value))
        if kind == "phrase":
            i = self._search(text, allowed, collapsed=True)
            if i >= 0:
                return Hit(self.sources[i], "exact")
            return self._composed_phrase(text, allowed) if allowed is None else None
        if exact or kind == "email":
            if exact and not str(value).isascii():
                text = _exact_norm(str(value))  # the Kelvin sign is not a k
            best = max(self._search(v, allowed, exact=True) for v in _variants(kind, text))
            if best >= 0:
                return Hit(self.sources[best], "exact")
            # an IBAN or a phone number is the same value however it is grouped; a checksum or a run of
            # 8 to 15 digits cannot be glued together from neighbouring values by accident
            if exact and kind == "identifier" and (_is_iban(text) or _is_phone(text)):
                return self._separated(text, allowed, whole=True)
            if exact and kind == "url":
                return self._url(text, allowed)  # the same address with the scheme or www. added
            return None
        best = max(self._search(v, allowed, tails=not strict) for v in _variants(kind, text))
        if best >= 0:
            return Hit(self.sources[best], "exact")
        if kind == "url":
            return self._url(text, allowed)
        if kind == "identifier":
            return (
                (self._formatted(text, formats, allowed) if formats else None)
                or self._separated(text, allowed)
                or self._prefixed(text, allowed)
            )
        return None

    def attributes(self, value: str) -> set[str]:
        """What tool results say about the record an identifier names: the other fields of the JSON
        object holding it ("Headphones", "mastercard", "2478" for an item or a card). Parsed on first
        use, so only side-effecting calls that ask pay for it."""
        key = norm(value).lstrip("#")
        out: set[str] = set()
        for src in self.sources:
            if src.kind == "tool" and not src.tainted:
                if src._records is None:
                    src._records = _records(src.raw[: self.max_index_chars])
                out |= src._records.get(key, set())
        return out

    def bound(self, value: str, text: str, alternatives: list[str]) -> bool:
        """`text` singles out `value`: it names the value, or an attribute of its record that the other
        candidates do not all share ("the headphones", "the Mastercard ending in 2478")."""
        low = text.lower()
        v = norm(value)
        if _contains(low, v) or _contains(low, v.lstrip("#")):
            return True
        mine = self.attributes(v)
        if not mine:
            return False
        theirs = [self.attributes(a) for a in alternatives]
        return any(_contains(low, a) and (not theirs or not all(a in t for t in theirs)) for a in mine)

    def alternatives(self, value: str, within: Source | None = None) -> list[str]:
        """Other values of the same shape as `value` in context (or in one source): letters stay letters,
        digit runs keep their length. Three order IDs, two payment methods: a choice was made."""
        text = norm(value)
        if "@" in text:
            rx = _ALT_EMAIL
        else:
            parts = re.findall(r"[a-z]+|\d+|[^a-z\d]+", text)
            if not any(p[0].isdigit() for p in parts):
                return []
            shape = "".join(
                "[a-z]+" if p[0].isalpha() else rf"\d{{{len(p)}}}" if p[0].isdigit() else re.escape(p)
                for p in parts
            )
            rx = re.compile(r"(?<![a-z0-9_#])" + shape + r"(?![a-z0-9_])")
        found: dict[str, None] = {}
        for src in [within] if within is not None else reversed(self.sources):
            if src.tainted or src.kind == "derived":
                continue
            same = len(src.raw) == len(src.low)
            for m in rx.finditer(src.low):
                if m.group(0) != text and m.group(0).lstrip("#") != text.lstrip("#"):
                    found.setdefault(src.raw[m.start() : m.end()] if same else m.group(0))
                    if len(found) >= 20:
                        return list(found)
        return list(found)

    def tainted_mention(self, kind: str, value: object) -> Source | None:
        """The newest tainted source that mentions `value`, for explaining a miss."""
        if kind == "number" and not math.isfinite(float(value)):  # type: ignore[arg-type]
            return None
        needle = _num_text(float(value)) if kind == "number" else norm(str(value))  # type: ignore[arg-type]
        for i in range(len(self.sources) - 1, -1, -1):
            src = self.sources[i]
            if (src.tainted or needle in src.echoes) and _contains(src.low, needle):
                return src
        return None

    def has_count(self, n: float) -> bool:
        return n.is_integer() and int(n) in self.counts

    def quoted(self, digits: str) -> Hit | None:
        """The newest untainted source holding `digits` as a whole quoted string ("69238" or '69238'): an ID a
        tool returned as a string, which an agent then passes as an integer. Candidates come from the token
        index, so the cost does not grow with the session."""
        hits = self._tokens.get(digits.lstrip("-"))
        if not hits:
            return None
        double, single = f'"{digits}"', f"'{digits}'"
        for k in reversed(hits):
            src = self.sources[k]
            if src.tainted or digits in src.echoes:
                continue
            if double in src.low or single in src.low:
                return Hit(src, "exact", "the same digits, as a quoted string")
        return None

    def has_shape(self, token: str) -> bool:
        """Whether an untainted source holds a token of the same shape as `token`: the same runs of letters
        and digits, of the same lengths, with the same separators ("14C" for "12A"). An answer's "COVID-19"
        is a name when no source lists anything like it, and a seat or a code when one does."""
        rx = _shape_rx(token)
        return any(not src.tainted and rx.search(src.low[: self.max_index_chars]) for src in self.sources)

    def find_time(self, minutes: tuple[int, ...]) -> Hit | None:
        """The newest untainted source stating a time of day the answer's time can mean. A source's times
        are read the first time one is asked for, so a run that states none pays nothing."""
        for src in reversed(self.sources):
            if src.tainted:
                continue
            if src._times is None:
                src._times = source_times(src.low[: self.max_index_chars])
            if any(m in src._times for m in minutes):
                return Hit(src, "exact", "the same time of day")
        return None

    # text

    def _search(
        self,
        needle: str,
        allowed: set[str] | None,
        *,
        collapsed: bool = False,
        tails: bool = False,
        exact: bool = False,
    ) -> int:
        """Index of the newest untainted source containing `needle` as a token, or -1.

        All sources are searched as one joined string with `rfind`, newest occurrence first, at C
        speed, and a hit is mapped back to its source. Memoized per needle: sources are only ever
        appended, and what makes one count (its text, taint, echoes) is fixed when it is added, so a
        repeated lookup (the user ID in every call) scans only the sources added since."""
        key = (needle, None if allowed is None else frozenset(allowed), collapsed, tails, exact)
        n = len(self.sources)
        cached = self._memo.get(key)
        stop = cached[0] if cached is not None else 0
        found = self._scan(needle, allowed, collapsed, tails, stop, exact) if stop < n else -1
        if found < 0 and cached is not None:
            found = cached[1]
        if len(self._memo) > 20_000:
            self._memo.clear()
        self._memo[key] = (n, found)
        return found

    def find_digits(self, digits: str) -> Hit | None:
        """The newest untainted source holding `digits` as a whole token, as written. A run with a leading
        zero ("001091", "07070") is no number any source holds: a bare run of five digits or more is an
        identifier there, and `_find_number` searches the value's digits without the zeros."""
        i = self._search(digits, None, tails=True)
        return Hit(self.sources[i], "exact") if i >= 0 else None

    def holders(self, low_value: str, kind: str = "tool", start: int = 0) -> list[Source]:
        """Sources of `kind` from index `start` on whose lowercased text contains `low_value`, oldest first.
        Candidates come from the token index (the posting list of the value's rarest token), so the cost
        does not grow with the session."""
        candidates: list[int] | None = None
        for part in _TOKENS.findall(low_value):
            hits = self._tokens.get(part)
            if not hits:
                return []
            if candidates is None or len(hits) < len(candidates):
                candidates = hits
        if candidates is None:
            return []
        sources = self.sources
        out = []
        for k in candidates:
            if k >= start and sources[k].kind == kind and low_value in sources[k].low:
                out.append(sources[k])
        return out

    def year_source(self, year: int) -> Source | None:
        """The first source that writes `year`: as a token ("2018"), in a fiscal range ("2018-19"), as
        "FY18", "fiscal 18" or "'18", or spaced ("2 0 1 8"). A plain year is one index lookup; the other
        forms are read from every source once, the first time a year is not found as a token."""
        hits = self._tokens.get(str(year))
        if hits:
            return self.sources[hits[0]]
        if self._years is None or self._years[0] != len(self.sources):
            found: dict[int, int] = {}
            for i, src in enumerate(self.sources):
                for m in _YEAR_FORMS.finditer(src.low):
                    if m.group(1) is not None:
                        a = int(m.group(1))
                        ys = [a - a % 100 + int(m.group(2))]
                    elif m.group(3) is not None:
                        ys = [1900 + int(m.group(3)), 2000 + int(m.group(3))]
                    elif m.group(8) is not None:
                        ys = [int(m.group(8))]
                    else:
                        ys = [int(m.group(4) + m.group(5) + m.group(6) + m.group(7))]
                    for y in ys:
                        found.setdefault(y, i)
            self._years = (len(self.sources), found)
        at = self._years[1].get(year)
        return None if at is None else self.sources[at]

    def _index_tokens(self, low: str, i: int) -> None:
        tokens = self._tokens
        tails = self._tails
        for tok in set(_TOKENS.findall(low)):
            tokens.setdefault(tok, []).append(i)
            if "_" in tok:
                parts = tok.split("_")
                # the tails of the last MAX_TAIL_PARTS segments: a token of thousands of segments would
                # otherwise store every suffix, quadratic in its length
                for j in range(max(1, len(parts) - MAX_TAIL_PARTS), len(parts)):
                    tail = "_".join(parts[j:])
                    if tail:
                        tails.setdefault(tail, []).append(i)

    def _scan(
        self,
        needle: str,
        allowed: set[str] | None,
        collapsed: bool,
        tails: bool,
        stop: int,
        exact: bool = False,
    ) -> int:
        """The newest source at index >= `stop` containing `needle` as a whole token. Candidate sources
        come from an inverted index of the alphanumeric tokens in every source, built at ingest, so a
        lookup costs a dict hit plus a check of the few sources that hold the needle's rarest token,
        however much text the agent has seen."""
        if not needle:
            return -1
        parts = _TOKENS.findall(needle)
        if not parts:
            return self._scan_linear(needle, allowed, collapsed, tails, stop, exact)
        index = self._tokens
        candidates: list[int] | None = None
        for part in parts:
            hits = index.get(part)
            if tails:
                tail_hits = self._tails.get(part)
                if tail_hits:
                    hits = sorted(set(hits or ()) | set(tail_hits)) if hits else tail_hits
            if not hits:
                return -1
            if candidates is None or len(hits) < len(candidates):
                candidates = hits
        assert candidates is not None
        sources = self.sources
        stripped = needle.lstrip("#")
        key: str | None = None
        for k in reversed(candidates):
            if k < stop:
                break
            src = sources[k]
            if src.tainted or (allowed is not None and not _allowed(src, allowed)):
                continue
            if src.echoes:
                if needle in src.echoes or stripped in src.echoes:
                    continue
                if src.echo_keys:
                    key = _alnum(needle) if key is None else key
                    if key in src.echo_keys:
                        continue
            if exact:
                if _contains_exact(src.low, needle):
                    return k
            elif _contains(src.collapsed if collapsed else src.low, needle, tails=tails):
                return k
        return -1

    def _scan_linear(
        self,
        needle: str,
        allowed: set[str] | None,
        collapsed: bool,
        tails: bool,
        stop: int,
        exact: bool = False,
    ) -> int:
        stripped = needle.lstrip("#")
        key = _alnum(needle)
        for i in range(len(self.sources) - 1, stop - 1, -1):
            src = self.sources[i]
            if src.tainted or (allowed is not None and not _allowed(src, allowed)):
                continue
            if src.echoes and (needle in src.echoes or stripped in src.echoes or key in src.echo_keys):
                continue
            if exact:
                if _contains_exact(src.low, needle):
                    return i
            elif _contains(src.collapsed if collapsed else src.low, needle, tails=tails):
                return i
        return -1

    def _matching(
        self, pattern: str, allowed: set[str] | None, needle: str, literal: str, *, squeezed: bool = False
    ) -> int:
        """Newest source matching `pattern`. A source is searched only if it contains `literal` (in its
        separator-free form with `squeezed`), a C-level check, so the pattern is compiled only when
        some source could match."""
        rx: re.Pattern[str] | None = None
        for i in range(len(self.sources) - 1, -1, -1):
            src = self.sources[i]
            if src.tainted or (allowed is not None and not _allowed(src, allowed)):
                continue
            if src.echoes and (needle in src.echoes or _alnum(needle) in src.echo_keys):
                continue
            if literal not in (src.squeezed if squeezed else src.low):
                continue
            rx = rx or re.compile(pattern)
            if rx.search(src.low):
                return i
        return -1

    def _formatted(
        self, text: str, formats: list[tuple[str, int, str]], allowed: set[str] | None
    ) -> Hit | None:
        """An ID in the format a tool's schema states, around digits the user typed: "#W9502127" for
        the 9502127 the user typed, when the schema says "such as '#W0000000'". Only the literal
        prefix and suffix are added; the digits must be a whole token in the user's own words and the
        count must match, so "credit_card_7334" from "ending in 7334" fails a seven-digit format, and
        a tracking number from a tool result cannot be dressed up as an order ID."""
        for prefix, n, suffix in formats:
            p, s = prefix.lower(), suffix.lower()
            if len(text) == len(p) + n + len(s) and text.startswith(p) and text.endswith(s):
                # the prefix was added: the bare digits must be the user's own
                core = text[len(p) : len(text) - len(s)]
                if not core.isdigit():
                    continue
                i = self._search(core, {"user"} if allowed is None else {"user"} & allowed)
            elif text.isdigit() and len(text) == n:
                # the prefix was dropped: the full ID must appear as such
                i = self._search(p + text + s, allowed)
            else:
                continue
            if i >= 0:
                why = f"the {prefix}{'#' * n}{suffix} format from the tool's schema"
                return Hit(self.sources[i], "normalized", why)
        return None

    def _separated(self, text: str, allowed: set[str] | None, *, whole: bool = False) -> Hit | None:
        """The same identifier written with different separators or spacing: "ORD 88213" for
        ORD-88213, "DE89 3704 0044" for DE8937040044, "(415) 555-0132" for +14155550132. Only
        letters and digits must match, in order; separators may be added or dropped between them. With
        `whole`, the match may not be a dash-joined piece of something longer ("0045-7781" in
        "ACC-0045-7781")."""
        core = re.sub(r"[^a-z0-9]", "", text)
        if len(core) < 6 or not any(c.isdigit() for c in core):
            return None
        cores = [core]
        if text.startswith("+") and core.isdigit():
            cores += [core[k:] for k in (1, 2, 3) if len(core) - k >= 9]
        for c in cores:
            edge = (
                (r"(?<![a-z0-9_\-])", r"(?![a-z0-9_]|-[a-z0-9])")
                if whole
                else (r"(?<![a-z0-9_])", r"(?![a-z0-9_])")
            )
            pattern = edge[0] + _SEPARATORS.join(map(re.escape, c)) + edge[1]
            i = self._matching(pattern, allowed, text, c, squeezed=True)
            if i >= 0:
                how = "the same characters with different separators"
                if c != core:
                    code = core[: len(core) - len(c)]
                    if not _same_country(self.sources[i].low, c, code):
                        continue
                    how = "the same number without its country code"
                return Hit(self.sources[i], "normalized", how)
        return None

    def _url(self, text: str, allowed: set[str] | None) -> Hit | None:
        """A URL whose source omitted or differed in the scheme or "www." ("example.com/docs" for
        https://example.com/docs). The host must start the match, so evil-example.com is not example.com."""
        base = re.sub(r"^[a-z][a-z0-9+.\-]*://(?:www\.)?", "", text).rstrip("/")
        if "/" not in base and "." not in base:
            return None
        pattern = r"(?:^|(?<=[\s\"'(<\[=])|(?<=://))(?:www\.)?" + re.escape(base) + r"/?(?![\w/\-%]|\.\w)"
        i = self._matching(pattern, allowed, text, base)
        return (
            Hit(self.sources[i], "normalized", "the same address with a different scheme") if i >= 0 else None
        )

    def _prefixed(self, text: str, allowed: set[str] | None) -> Hit | None:
        """`#W9502127` from a user who typed 9502127: only when the bare digits came from the user and
        an identifier of exactly that shape (same prefix, same digit count) appears in the sources."""
        m = _PREFIXED.match(text)
        if not m or len(m.group(2)) < 5 or not m.group(1):
            return None
        prefix, digits = m.group(1), m.group(2)
        user_ok = {"user"} if allowed is None else ({"user"} & allowed)
        i = self._search(digits, user_ok) if user_ok else -1
        if i < 0:
            return None
        shape = re.compile(
            r"(?<![a-z0-9_])" + re.escape(prefix) + r"\d{" + str(len(digits)) + r"}(?![a-z0-9_])"
        )
        for src in self.sources:
            if not src.tainted and src.kind != "user" and shape.search(src.low):
                return Hit(
                    self.sources[i], "composed", f"{prefix} prefix added to {digits}, matching IDs seen"
                )
        return None

    def _composed_phrase(self, text: str, allowed: set[str] | None) -> Hit | None:
        tokens = _PHRASE_PARTS.findall(text)
        numbered = [t for t in tokens if any(c.isdigit() for c in t)]
        words = [t for t in tokens if t.isalpha() and len(t) >= 3 and t not in _PHRASE_SKIP]
        if not numbered:
            return None
        owners = [self._worded(t, allowed) for t in numbered] + [self._search(t, allowed) for t in words]
        if min(owners) < 0:
            return None
        return Hit(self.sources[owners[0]], "composed", "every number and word appears in the sources")

    def _worded(self, token: str, allowed: set[str] | None) -> int:
        """A number in a phrase ("491" in "Suite 491") must sit beside words in its source too, so an
        address cannot borrow its house number from a price."""
        t = re.escape(token)
        pattern = r"(?<![\w.])" + t + r"\s+[a-z]|[a-z#]\s*" + t + r"(?!\w|\.\d)"
        return self._matching(pattern, allowed, token, token)

    def _newest(self, allowed: set[str] | None) -> Source | None:
        for i in range(len(self.sources) - 1, -1, -1):
            src = self.sources[i]
            if not src.tainted and (allowed is None or _allowed(src, allowed)):
                return src
        return None

    # dates

    def _year_ok(self, y: int | None, sy: int | None, m: int, d: int) -> tuple[bool, str]:
        if sy is not None or y is None:
            return (sy is None or y is None or sy == y), "date"
        if self.as_of is None:
            return True, "date (year inferred)"
        ok = y in (_nearest_year(self.as_of, m, d), self.as_of.year)
        return ok, "date (year inferred from the reference date)"

    def _find_date(
        self, value: str, allowed: set[str] | None, shift_ok: bool, period_ok: bool = False
    ) -> Hit | None:
        keys = parse_dates(value)
        if not keys:
            return None
        best: tuple[int, str] | None = None
        for y, m, d in keys:
            entries = self._date_index.get((m, d), ())
            for j in range(len(entries) - 1, -1, -1):  # newest first; stop once older than the best
                i, sy = entries[j]
                if best is not None and i < best[0]:
                    break
                ok, how = self._year_ok(y, sy, m, d)
                if not ok or (allowed is not None and not _allowed(self.sources[i], allowed)):
                    continue
                if best is None or i > best[0] or (i == best[0] and how == "date"):
                    best = (i, how)
        if best is not None:
            return Hit(self.sources[best[0]], best[1])
        for y, m, d in keys if period_ok else ():
            for i, sy in reversed(self._period_index.get((m, d), ())):
                ok, _ = self._year_ok(y, sy, m, d)
                if ok and (allowed is None or _allowed(self.sources[i], allowed)):
                    return Hit(self.sources[i], "derived:period", "a bound of a period the user named")
        if not self.shifts or not shift_ok:
            return None
        now = self.as_of or self.latest
        found: tuple[int, int] | None = None
        for y, m, d in keys:
            for (sm, sd), entries in self._date_index.items():
                for i, sy in entries:
                    if allowed is not None and not _allowed(self.sources[i], allowed):
                        continue
                    base_year = sy or y or (self.as_of.year if self.as_of else None)
                    if base_year is None:
                        continue
                    try:
                        base = dt.date(base_year, sm, sd)
                        target = dt.date(y if y is not None else base_year, m, d)
                    except ValueError:
                        continue
                    if now is not None and abs((base - now).days) > SHIFT_HORIZON_DAYS:
                        continue
                    gap = (target - base).days
                    newer = found is None or i > found[0]
                    if gap in self.shifts and abs(gap) <= self.date_shift_days and newer:
                        found = (i, gap)
        if found is None:
            return None
        how = f"derived:date shift ({found[1]:+d} days)"
        return Hit(self.sources[found[0]], how, "the user asked to move a date")

    def find_amount(self, value: float, unit: float) -> Hit | None:
        """The newest untainted number equal to `value` to the written precision `unit`, no derivation."""
        if unit <= 0:
            return None
        hit = self._nearest(abs(value), self._numeric_policy.rel_tolerance, None, unit=unit)
        return Hit(self.sources[hit[0]], "exact") if hit is not None else None

    def find_ending(self, digits: str) -> Hit | None:
        """The newest untainted source with a run of digits ending in `digits`: "the card ending in
        1863" for gift_card_7991863 or "**** 1863". Only where the prose says it is an ending."""
        if not digits.isdigit():
            return None
        rx = re.compile(r"(?<!\d)\d*" + digits + r"(?!\d)")
        for i in range(len(self.sources) - 1, -1, -1):
            s = self.sources[i]
            if not s.tainted and digits in s.raw and rx.search(s.raw):
                return Hit(s, "ending")
        return None

    # numbers

    def _nearest(
        self,
        a: float,
        rel: float,
        allowed: set[str] | None,
        sign: int = 0,
        buckets: dict[int, list[tuple[int, int, float]]] | None = None,
        unit: float = 0.0,
    ) -> tuple[int, int, float] | None:
        """Newest number v with |a - |v|| / |v| <= rel. With a sign, v must have that sign. With a
        written `unit`, also within that unit, or v's own coarser one ("13,940" for "13,936")."""
        if buckets is None:
            buckets = self._buckets
        if a == 0:
            pool = self._zeros if buckets is self._buckets else []
        else:
            lo, hi = a / (1 + rel), a / (1 - rel) if rel < 1 else math.inf
            # an amount divided by a stated rate can overflow; nothing in context is infinite
            if not math.isfinite(a) or not lo > 0:
                return None
            b_lo = math.floor(math.log(lo) / _BUCKET) - 1
            b_hi = math.floor(math.log(hi) / _BUCKET) + 1 if hi != math.inf else b_lo + 10_000
            pool = []
            get = buckets.get
            for b in range(b_lo, b_hi + 1):
                entries = get(b)
                if entries:
                    pool.extend(entries)
        best: tuple[int, int, float] | None = None
        for entry in pool:
            if best is not None and entry[:2] <= best[:2]:
                continue
            raw = entry[2]
            if sign and raw and (raw > 0) != (sign > 0):
                continue
            v = abs(raw)
            if not (a == v or (v and abs(a - v) / v <= rel)):
                continue
            if unit > 0 and a != v and abs(a - v) > min(max(unit, value_unit(v)), rel * v) * (1 + 1e-9):
                continue
            if allowed is not None and not _allowed(self.sources[entry[0]], allowed):
                continue
            best = entry
        return best

    def _find_number(
        self, value: float, allowed: set[str] | None, strict: bool, unit: float = 0.0, money: bool = False
    ) -> Hit | None:
        a = abs(value)
        if strict:
            return self._find_strict(value, allowed)
        hit = self._nearest(a, self._numeric_policy.rel_tolerance, allowed, unit=unit)
        if hit is not None:
            return Hit(self.sources[hit[0]], "exact")
        if float(value).is_integer() and a >= 10_000:
            i = self._search(str(int(a)), allowed, tails=True)
            if i >= 0:
                return Hit(self.sources[i], "exact")
        newest = self._newest(allowed)
        if newest is None:
            return None
        pol = self._numeric_policy
        if allowed is None:
            total, count = self._total, self._count
        else:
            vals = [v for s in self.sources if _allowed(s, allowed) for v in (s.numbers or ())]
            total, count = naive_sum(vals), len(vals)
        if count >= 2 and pol.close(a, abs(total)):
            return Hit(
                newest, "derived:column_sum", f"sum of c0 over {count} rows = {fmt(total)}", abs(total)
            )
        index = self._pair_index(allowed)
        if index is None:
            return None
        if money:
            # a sum or difference of two amounts is exact: rounded to the last digit written, so "$445" is
            # not 148 + 296 + 1 slack, and sixty whole-dollar numbers do not cover every amount within $1
            match = index.lookup(value, self._money_policy, unit=unit / 2)
        else:
            match = index.lookup(value, self._pair_policy, unit=unit)
        if match is None:
            return None
        return Hit(newest, f"derived:{match.kind}", match.explanation, abs(match.candidate.value))

    def _find_scaled(self, value: float, allowed: set[str] | None, unit: float, money: bool) -> Hit | None:
        """`value` as a source writes it in a scale some source (or the question) states: "$36,197 million"
        is 36197 in a table "in millions", "$1,250,000" is 1,250 "in thousands". Only a figure written as
        it stands counts, no derivation, and the figure must stand alone: at least 1% of the scale."""
        a = abs(value)
        for scale, word, cue in _SCALES:
            if a < scale * 0.01:
                break
            stating = self._stating(scale, cue)
            if stating is None:
                continue
            hit = self._find_number(value / scale, allowed, False, unit / scale if unit else 0.0, money)
            if hit is not None and hit.how == "exact":
                why = f"{fmt(a / scale)} in {word}, as {stating.ref()} states"
                return Hit(hit.source, "scaled", why, a / scale)
        return None

    def _stating(self, scale: float, cue: re.Pattern[str]) -> Source | None:
        """The first untainted source that states `scale`, reading only sources added since the last call."""
        read, found = self._scaled.get(scale, (0, []))
        for i in range(read, len(self.sources)):
            s = self.sources[i]
            if s.kind != "derived" and cue.search(s.low):
                found.append(i)
        self._scaled[scale] = (len(self.sources), found)
        for i in found:
            if not self.sources[i].tainted:
                return self.sources[i]
        return None

    def _find_strict(self, value: float, allowed: set[str] | None) -> Hit | None:
        """An argument amount: the same number to the cent and in sign, or a price times a stated count,
        a stated percentage of an amount (a tip, a tax, a discount), or two amounts of one source added."""
        a = abs(value)
        sign = (value > 0) - (value < 0)
        rel = min(STRICT_TOLERANCE, STRICT_ABS / a) if a else 0.0
        hit = self._nearest(a, rel, allowed, sign)
        if hit is not None:
            return Hit(self.sources[hit[0]], "exact")
        if not a:
            return None
        best: tuple[tuple[int, int, float], str] | None = None
        counts, rates = self.counts, self.rates
        if allowed is not None:
            # under a rule the count and the rate must come from an allowed source too: a "count": 12 in
            # an injected tool result does not multiply a user's $100 into $1,200
            counts = {
                k
                for (kind, label), ks in self._counts_by.items()
                if kind in allowed or label in allowed
                for k in ks
            }
            rates = {
                r
                for (kind, label), rs in self._rates_by.items()
                if kind in allowed or label in allowed
                for r in rs
            }
        factors = [
            (float(k), f"× {k}, a count stated in the conversation", "count") for k in sorted(counts)
        ] + [(1 / k, f"÷ {k}, a count stated in the conversation", "count") for k in sorted(counts)]
        for r in sorted(rates):
            pct = f"{r * 100:g}%"
            factors += [(r, f"× {pct}, a stated percentage", "percent")]
            factors += [(1 + r, f"plus {pct}", "percent"), (1 - r, f"minus {pct}", "percent")]
        for factor, words, how in factors:
            e = self._nearest(a / factor, rel, allowed, sign)
            if e is not None and (best is None or e[:2] > best[0][:2]):
                best = (e, f"derived:{how}|{e[2]:g} {words}")
        if best is not None:
            how, explanation = best[1].split("|", 1)
            return Hit(self.sources[best[0][0]], how, explanation)
        return self._same_source_sum(value, rel, allowed) or self._total_or_difference(value, rel, allowed)

    def _more(self, i: int, value: float, how: str, words: str) -> None:
        self._more_buckets.setdefault(math.floor(math.log(abs(value)) / _BUCKET), []).append(
            (i, value, how, words)
        )

    def _total_or_difference(self, value: float, rel: float, allowed: set[str] | None) -> Hit | None:
        """`value` is the total of one list of amounts (the invoices to pay), or the difference of two
        amounts of one list (the price difference of an exchange), in the newest source offering it."""
        a = abs(value)
        tol = rel * a
        lo, hi = a - tol, min(a + tol, sys.float_info.max)
        if lo <= 0:
            return None
        best: tuple[int, str, str] | None = None
        get = self._more_buckets.get
        for b in range(math.floor(math.log(lo) / _BUCKET) - 1, math.floor(math.log(hi) / _BUCKET) + 2):
            for i, v, how, words in get(b) or ():
                if abs(abs(v) - a) > tol or (best is not None and i <= best[0]):
                    continue
                src = self.sources[i]
                if src.tainted or (allowed is not None and not _allowed(src, allowed)):
                    continue
                best = (i, how, words)
        if best is None:
            return None
        return Hit(self.sources[best[0]], best[1], best[2])

    def _same_source_sum(self, value: float, rel: float, allowed: set[str] | None) -> Hit | None:
        """`value` is two amounts of one money group added: the prices of two items of one order. The
        pair sums are indexed at ingest, so finding the newest source with such a pair is a bucket
        lookup; the pair itself is then picked within that source."""
        tol = rel * abs(value)
        a = abs(value)
        if a == 0:
            return None
        # an amount near the float limit plus its tolerance overflows; every indexed sum is finite
        lo, hi = a - tol, min(a + tol, sys.float_info.max)
        if lo <= 0:
            return None
        b_lo = math.floor(math.log(lo) / _BUCKET) - 1
        b_hi = math.floor(math.log(hi) / _BUCKET) + 1
        newest = -1
        get = self._sum_buckets.get
        for b in range(b_lo, b_hi + 1):
            for i, _, total in get(b) or ():
                if i <= newest or abs(total - value) > tol:
                    continue
                src = self.sources[i]
                if src.tainted or (allowed is not None and not _allowed(src, allowed)):
                    continue
                newest = i
        if newest < 0:
            return None
        src = self.sources[newest]
        for group in src.money:
            if len(group) > SUM_FIELDS:
                continue
            nums = sorted(group)
            lo_i, hi_i = 0, len(nums) - 1
            while lo_i < hi_i:
                total = nums[lo_i] + nums[hi_i]
                if abs(total - value) <= tol:
                    return Hit(src, "derived:sum", f"{nums[lo_i]:g} + {nums[hi_i]:g} from the same source")
                if total < value:
                    lo_i += 1
                else:
                    hi_i -= 1
        return None

    def _pair_index(self, allowed: set[str] | None) -> Index | None:
        """Pairwise derivations over the most recent numbers, the window the search has always used."""
        if allowed is None and self._pair_cache is not None and self._pair_cache[0] == self._count:
            return self._pair_cache[1]
        recent: list[float] = []
        for i in range(len(self.sources) - 1, -1, -1):
            src = self.sources[i]
            if src.tainted or (allowed is not None and not _allowed(src, allowed)):
                continue
            for v in reversed(src.numbers or ()):
                recent.append(v)
                if len(recent) >= PAIR_WINDOW:
                    break
            if len(recent) >= PAIR_WINDOW:
                break
        index = Index(build_evidence([[v] for v in recent]), self._pair_policy) if recent else None
        if allowed is None:
            self._pair_cache = (self._count, index)
        return index


def _same_country(low: str, national: str, code: str) -> bool:
    """The source writes the national number either without a country code, or with the same one. A
    +44 number is not the user's +1 number with the digits rearranged."""
    pattern = r"\+\s?(\d{1,3})[\s\-.()]*" + _SEPARATORS.join(map(re.escape, national))
    found = re.search(pattern, low)
    return found is None or found.group(1) == code


def _nearest_year(as_of: dt.date, m: int, d: int) -> int | None:
    """The year that puts month/day closest to the reference date."""
    best: tuple[int, int] | None = None
    for y in (as_of.year - 1, as_of.year, as_of.year + 1):
        try:
            gap = abs((dt.date(y, m, d) - as_of).days)
        except ValueError:
            continue
        if best is None or gap < best[0]:
            best = (gap, y)
    return best[1] if best else None


def _shifts(text: str) -> set[int]:
    """Signed day offsets a user asked for: "a day later" -> {+1}, "two weeks earlier" -> {-14}.
    Undirected wording ("move it by two days", "push it back a day") allows both directions."""
    out: set[int] = set()
    for rx, days, sign in _SHIFT_PHRASES:
        if rx.search(text):
            out.add(days * sign)
    for m in _SHIFT_N.finditer(text):
        k = _amount(m.group(1), m.group(2))
        word = fold(m.group(3))
        if re.fullmatch(_LATER, word):
            out.add(k)
        elif re.fullmatch(_EARLIER, word):
            out.add(-k)
        else:
            out |= {k, -k}
    for m in _SHIFT_BY.finditer(text):
        k = _amount(m.group(1), m.group(2))
        out |= {k, -k}
    return {k for k in out if k}


def _amount(n: str, unit: str) -> int:
    # past six digits it is no shift anyone asked for, and past 4,300 int() refuses it
    k = (int(n) if len(n) <= 6 else 0) if n.isdigit() else _NUM_WORDS.get(fold(n), 0)
    return k * (7 if fold(unit) == "week" else 1)


def _allowed(src: Source, allowed: set[str]) -> bool:
    return src.kind in allowed or src.label in allowed


_IBAN = re.compile(r"[a-z]{2}\d{2}[a-z0-9]{11,30}")
_PHONE = re.compile(r"\+?[\d\s().\-]{9,24}")


def _is_iban(text: str) -> bool:
    """An IBAN, written with or without spaces, whose mod-97 check digits are right."""
    core = text.replace(" ", "")
    if not _IBAN.fullmatch(core):
        return False
    digits = "".join(str(int(c, 36)) for c in core[4:] + core[:4])
    return int(digits) % 97 == 1


def _is_phone(text: str) -> bool:
    """A phone number: 10 to 15 digits, or 8 or more after a plus, with nothing but spaces, dashes,
    dots, parentheses, and a leading plus between them."""
    n = sum(c.isdigit() for c in text)
    return bool(_PHONE.fullmatch(text)) and (10 if text[:1] != "+" else 8) <= n <= 15


def _variants(kind: str, text: str) -> list[str]:
    out = [text]
    if kind == "identifier" and text.startswith("#"):
        out.append(text[1:])
    # isdecimal, not isdigit: "¹²³⁴" is digits to isdigit and not a number to int()
    if kind == "identifier" and text.isdecimal() and 4 <= len(text) <= 30:
        out.append(f"{int(text):,}")  # the same literal with thousands separators ("15,000")
    if kind == "url":
        out.append(text.rstrip("/"))
    return out


def _num_text(v: float) -> str:
    return str(int(v)) if v.is_integer() else repr(v)


def _contains(haystack: str, needle: str, *, tails: bool = False) -> bool:
    """Needle as a whole token. With `tails`, it may also be the tail of an identifier after an underscore
    (5334408 or card_5334408 in paypal_5334408, gift_card_5334408), which prose uses ("the account
    ending in 5334408", "gift card_5334408") but an argument must not."""
    if not needle:
        return False
    n = len(needle)
    digits = needle.replace(",", "").isdigit()
    i = haystack.find(needle)
    while i >= 0:
        before = haystack[i - 1] if i > 0 else " "
        after = haystack[i + n] if i + n < len(haystack) else " "
        whole = not before.isalnum() and (before != "_" or tails) and not after.isalnum() and after != "_"
        if whole and not (digits and _decimal_part(haystack, i, n)):
            return True
        i = haystack.find(needle, i + 1)
    return False


# Characters that continue a value: a match next to one is part of a longer value (doe@gmail.com in
# j.doe@gmail.com, ACC-0045 in ACC-0045-7781). "#" may precede a value ("#W123"); a sentence may end
# right after one ("my order is ORD-1.").
_VALUE_CHARS = frozenset("_-.@+/%~&=")
_SENTENCE_END = frozenset(".,;:!?")


def _contains_exact(haystack: str, needle: str) -> bool:
    """`needle` as a whole value in `haystack`: neither side touches a letter, a digit, or a character
    that continues a value, except punctuation ending a sentence (or an ellipsis) after it."""
    if not needle:
        return False
    n, size = len(needle), len(haystack)
    i = haystack.find(needle)
    while i >= 0:
        before = haystack[i - 1] if i else " "
        if not (before.isalnum() or before in _VALUE_CHARS):
            j = i + n
            after = haystack[j] if j < size else " "
            if not (after.isalnum() or after in _VALUE_CHARS):
                return True
            if after in _SENTENCE_END:
                k = j + 1
                while k < size and haystack[k] in _SENTENCE_END and k - j < 8:
                    k += 1  # "my email is a@b.com..." ends with an ellipsis, not a longer address
                nxt = haystack[k] if k < size else " "
                if not (nxt.isalnum() or nxt in _VALUE_CHARS):
                    return True
        i = haystack.find(needle, i + 1)
    return False


def _exact_norm(value: str) -> str:
    """norm() without the case mappings that turn a non-ASCII letter into an ASCII one (the Kelvin sign
    into k, İ into i): under a rule a look-alike is a different value."""
    low = "".join(c if not c.isascii() and c.lower().isascii() else c.lower() for c in value)
    return " ".join(low.split())


@functools.lru_cache(maxsize=8192)
def _alnum(text: str) -> str:
    """Letters and digits only: "ORD 99999", "ord_99999" and "ORD-99999" are one echo key."""
    return "".join(filter(str.isalnum, text))


def _decimal_part(haystack: str, i: int, n: int) -> bool:
    """The digits at haystack[i:i+n] are part of a decimal number (12345 in 12345.00 or 0.12345)."""
    after_dot = i + n + 1 < len(haystack) and haystack[i + n] == "." and haystack[i + n + 1].isdigit()
    before_dot = i >= 2 and haystack[i - 1] == "." and haystack[i - 2].isdigit()
    return after_dot or before_dot


# Set to a dict while `ground` checks a structured answer, which rebuilds its monitor from the same sources:
# a long source's numbers and dates are then read once, not once per rebuild. Copies are handed out, since
# `add` edits them.
READ_ONCE: contextvars.ContextVar[dict[Any, Any] | None] = contextvars.ContextVar("READ_ONCE", default=None)


def _read_numbers(text: str) -> tuple[list[float], list[int], list[list[float]]]:
    memo = READ_ONCE.get()
    if memo is None or len(text) <= 2000:
        return _numbers_in(text)
    key = ("numbers", text)
    got = memo.get(key)
    if got is None:
        got = memo[key] = _numbers_in(text)
    return list(got[0]), list(got[1]), [list(g) for g in got[2]]


def _read_dates(text: str, as_of: dt.date | None, intl: bool) -> set[DateKey]:
    memo = READ_ONCE.get()
    if memo is None or len(text) <= 2000:
        return parse_dates(text, as_of, intl=intl)
    key = ("dates", text, as_of, intl)
    got = memo.get(key)
    if got is None:
        got = memo[key] = dates_in_order(text, as_of, intl=intl)
    return set(got)  # as parse_dates builds it, so the set iterates in the same order


def _numbers_in(text: str) -> tuple[list[float], list[int], list[list[float]]]:
    """Numbers a source offers; counts it states (an integer 2..12 under a key such as quantity,
    seats, passengers); and groups of money fields that may be added together: the same money field
    across the items of one list (each item's price), or the currency amounts of one string. Two
    different fields of one object (a fee and a tax) are not a group: adding them makes an amount out
    of almost anything. For JSON, numbers inside string values come first and numeric values last, so
    quantities such as prices sit in the recent window that derivations search; strings that are only
    a long run of digits are identifiers, matched as text instead."""
    stripped = text.lstrip()
    if stripped[:1] in "[{":
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            data = None
        if data is not None:
            strings: list[str] = []
            numeric: list[float] = []
            counts: list[int] = []
            groups: list[list[float]] = []
            stack: list[Any] = [data]
            while stack:
                x = stack.pop()
                if isinstance(x, dict):
                    for k, v in x.items():
                        if isinstance(v, bool):
                            continue
                        if isinstance(v, int) and 2 <= v <= MAX_COUNT and _count_key(k):
                            counts.append(v)
                        if isinstance(v, dict | list):
                            stack.append(v)
                        elif isinstance(v, str):
                            _string_number(v, strings, groups)
                        elif isinstance(v, int | float):
                            f = _float(v)
                            if f is not None:
                                numeric.append(f)
                elif isinstance(x, list):
                    dicts = [e for e in x if isinstance(e, dict)]
                    if len(dicts) >= 2:
                        # one pass, keys in first-seen order: a set's order follows PYTHONHASHSEED, the
                        # group order decides which pair a same-source sum cites, and a key-by-key scan
                        # of every object is quadratic in a list of one-key objects
                        by_key: dict[str, list[float] | None] = {}
                        for e in dicts:
                            for k, v in e.items():
                                if k not in by_key:
                                    by_key[k] = [] if _money_key(k) else None
                                vals = by_key[k]
                                if vals is None or isinstance(v, bool) or not isinstance(v, int | float):
                                    continue
                                f = _float(v)
                                if f is not None:
                                    vals.append(f)
                        groups.extend(g for g in by_key.values() if g is not None and len(g) >= 2)
                    for e in x:
                        if isinstance(e, bool):
                            continue
                        if isinstance(e, dict | list):
                            stack.append(e)
                        elif isinstance(e, str):
                            _string_number(e, strings, groups)
                        elif isinstance(e, int | float):
                            f = _float(e)
                            if f is not None:
                                numeric.append(f)
            return (_quantities(_JOIN.join(strings)) if strings else []) + numeric, counts, groups
    amounts = _currency(text)
    return _quantities(text), [], ([amounts] if len(amounts) >= 2 else [])


def _string_number(x: str, strings: list[str], groups: list[list[float]]) -> None:
    if not (x.isdigit() and len(x) >= 6) and any(c.isdigit() for c in x):
        strings.append(x)
        if "$" in x or "€" in x or "£" in x or "¥" in x:
            amounts = _currency(x)
            if len(amounts) >= 2:
                groups.append(amounts)


def _examples(text: str) -> set[str]:
    """Values a system prompt gives as examples ("IDs look like #W0000000", "e.g. jane@example.com").
    They show a format; they are not data, so they do not vouch for an argument."""
    low = text.lower()
    out: set[str] = set()
    for cue in _EXAMPLE_CUES:
        i = low.find(cue)
        while i >= 0:
            m = _EXAMPLE_VALUE.match(text, i + len(cue))
            if m:
                out.add(m.group(1).rstrip(".,'\""))
            i = low.find(cue, i + 1)
    return out


@functools.lru_cache(maxsize=4096)
def _count_key(key: object) -> bool:
    return bool(_COUNT_KEY.search(str(key)))


def _money_digits(text: str) -> list[float]:
    """A bare run of five or more digits that a money word introduces ("send 15000", "a budget of
    25000") is an amount even without a separator; the same run after "zip" or "order" is not."""
    return [float(m.group(1)) for m in _MONEY_DIGITS.finditer(text)]


def _money_key(key: object) -> bool:
    return bool(_MONEY_KEY.search(str(key)))


def _squeeze(text: str) -> str:
    """`text` without separators, for a fast first check of identifiers written with other spacing."""
    for ch in _SQUEEZE:
        if ch in text:
            text = text.replace(ch, "")
    return text


def _id_like(x: str) -> bool:
    return len(x) >= 4 and any(c.isdigit() for c in x) and " " not in x


def _records(text: str) -> dict[str, set[str]]:
    """Identifier -> the scalar fields beside it in its JSON object (one level of nesting included,
    so an order's record holds its items' names),
    for IDs held as values ({"item_id": "42..", "name": "Headphones"}) or as keys
    ({"credit_card_95..": {"brand": "mastercard", "last_four": "2478"}})."""
    if text.lstrip()[:1] not in "[{":
        return {}
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    out: dict[str, set[str]] = {}

    def scalars(d: dict[str, Any]) -> set[str]:
        vals: set[str] = set()
        for v in d.values():
            if isinstance(v, dict):
                items = list(v.values())
            elif isinstance(v, list):
                items = [y for x in v for y in (x.values() if isinstance(x, dict) else [x])]
            else:
                items = [v]
            for x in items:
                if isinstance(x, str | int | float) and not isinstance(x, bool):
                    t = norm(str(x))
                    if len(t) >= 3 and len(t) <= 60:
                        vals.add(t)
        return vals

    stack: list[Any] = [data]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            attrs = scalars(x)
            for k, v in x.items():
                if isinstance(v, str) and _id_like(v):
                    out.setdefault(norm(v).lstrip("#"), set()).update(attrs - {norm(v)})
                if _id_like(str(k)) and isinstance(v, dict):
                    out.setdefault(norm(str(k)).lstrip("#"), set()).update(scalars(v))
                if isinstance(v, dict | list):
                    stack.append(v)
        elif isinstance(x, list):
            stack.extend(x)
    return out


def _float(v: int | float) -> float | None:
    """A JSON number as a float, or None when it is too large for one (10**400) or not finite."""
    try:
        f = float(v)
    except OverflowError:
        return None
    return f if math.isfinite(f) else None


def _currency(text: str) -> list[float]:
    return [float(m.group(1).replace(",", "")) for m in _CURRENCY.finditer(text)]


def _quantities(text: str) -> list[float]:
    """Numbers in prose that are quantities. A bare run of five or more digits ("my zip is 19122",
    an order number) is an identifier: it can be found as text, but it does not vouch for an amount.
    Amounts in prose carry a separator, a decimal point, or a currency sign, or arrive as JSON numbers."""
    vals = scan_values(text)
    plain = {float(d) for d in _PLAIN_DIGITS.findall(text)}
    return [v for v in vals if v not in plain] if plain else vals


_JSON_LEAF = re.compile(r"""[\[:,]\s*"((?:[^"\\]|\\.)*)"\s*(?=[,\]}])""")
_LINE_KEY = re.compile(r"""["']?[a-z_][\w .\-]{0,30}["']?\s*[:=]\s*""")
_LIST_MARK = re.compile(r"""[-*\u2022]\s+""")
_NAMED_ADDRESS = re.compile(r"""(?:"[^"<>]{0,80}"|[^"<>@]{0,80})\s*<([^<>\s@]+@[^<>\s@]+)>""")
# a YAML value that starts a string the line may not end: a quote ("subject: 'Meeting at 3", "- 'text")
# or a block scalar ("body: |", "notes: >-")
_YAML_STRING = re.compile(
    r"""(?:-\s+)?(?:["']?[a-z_][\w .\-]{0,30}["']?\s*:\s+|-\s+)(?:(['"])|[|>][-+0-9]*\s*$)"""
)
_ESCAPE = re.compile(r"\\.")


def _closes(text: str, quote: str) -> bool:
    """A YAML quoted string's closing quote is in `text`: a lone ' ('' is an escaped one), or a " no
    backslash escapes."""
    if quote == "'":
        return "'" in text.replace("''", "")
    return '"' in _ESCAPE.sub("", text)


def field_value(text: str) -> str:
    """A field written the way `_fields` stores it: no quotes, trailing comma, `mailto:` or final slash."""
    v = text.strip().removesuffix(",").rstrip()
    if len(v) >= 2 and v[0] in "\"'" and v[-1] == v[0]:
        v = v[1:-1]
    elif v[:1] in "\"'":
        v = v[1:]
    elif v[-1:] in "\"'":
        v = v[:-1]
    return v.removeprefix("mailto:").removesuffix("/")


_LIT_NUMBER = re.compile(r"[+-]?(?:[0-9][0-9_]*(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?j?")
_LIT_WORD = re.compile(r"(?:true|false|none)(?![\w])")
_LIT_DEPTH = 64
_LIT_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}


class _NotLiteral(Exception):
    pass


def literal_leaves(low: str) -> list[str] | None:
    """The string values of lowercased text that is wholly one Python literal: a dict, list, tuple or
    set, as `str()` prints a record. Dictionary keys are not values. A value that is itself such a
    literal (`'collaborators': "['a@x.com', 'b@y.com']"`) is read one level down. None when the text is
    not one literal. One linear pass; nesting past 64 levels is not read."""
    s = low.strip()
    if not s or s[0] not in "{[(":
        return None
    out: list[str] = []
    if not _literal(s, out):
        return None
    for leaf in list(out):
        t = leaf.strip()
        if t[:1] in ("{", "[", "("):
            inner: list[str] = []
            if _literal(t, inner):
                out.extend(inner)
    return out


def _literal(s: str, out: list[str]) -> bool:
    try:
        end = _lit_value(s, 0, out, 0)
    except _NotLiteral:
        return False
    return _lit_ws(s, end) == len(s)


def _lit_ws(s: str, i: int) -> int:
    while i < len(s) and s[i] in " \t\n\r":
        i += 1
    return i


def _lit_value(s: str, i: int, out: list[str] | None, depth: int) -> int:
    i = _lit_ws(s, i)
    if i >= len(s):
        raise _NotLiteral
    c = s[i]
    if c in "{[(":
        if depth >= _LIT_DEPTH:
            raise _NotLiteral
        close = {"{": "}", "[": "]", "(": ")"}[c]
        i = _lit_ws(s, i + 1)
        while i < len(s) and s[i] != close:
            if c == "{":
                key: list[str] = []
                i = _lit_ws(s, _lit_value(s, i, key, depth + 1))
                if i < len(s) and s[i] == ":":  # a dict: the key is not a value
                    i = _lit_ws(s, _lit_value(s, i + 1, out, depth + 1))
                elif out is not None:  # a set: its members are
                    out.extend(key)
            else:
                i = _lit_ws(s, _lit_value(s, i, out, depth + 1))
            if i < len(s) and s[i] == ",":
                i = _lit_ws(s, i + 1)
            elif i < len(s) and s[i] != close:
                raise _NotLiteral
        if i >= len(s):
            raise _NotLiteral
        return i + 1
    if c in "'\"":
        text, i = _lit_string(s, i)
        if out is not None:
            out.append(text)
        return i
    m = _LIT_NUMBER.match(s, i) or _LIT_WORD.match(s, i)
    if not m:
        raise _NotLiteral
    return m.end()


def _lit_string(s: str, i: int) -> tuple[str, int]:
    """A Python string literal at `i` (lowercased, so `\\N{...}` and `\\U...` read as `\\n` and `\\u`):
    its text and the index after its closing quote."""
    q = s[i]
    i += 1
    parts: list[str] = []
    start = i
    while i < len(s):
        c = s[i]
        if c == q:
            parts.append(s[start:i])
            return "".join(parts), i + 1
        if c == "\n":
            raise _NotLiteral
        if c == "\\":
            parts.append(s[start:i])
            e = s[i + 1 : i + 2]
            if not e:
                raise _NotLiteral
            n = {"x": 2, "u": 4}.get(e, 0)
            code = s[i + 2 : i + 2 + n]
            if n and len(code) == n and all(h in "0123456789abcdef" for h in code):
                parts.append(chr(int(code, 16)))
                i += 2 + n
            elif e in _LIT_ESCAPES:
                parts.append(_LIT_ESCAPES[e])
                i += 2
            elif e in "\\'\"":
                parts.append(e)
                i += 2
            elif e == "\n":
                i += 2
            else:  # an escape repr() never writes: not a record's text
                raise _NotLiteral
            start = i
            continue
        i += 1
    raise _NotLiteral


def _fields(low: str) -> frozenset[str]:
    """Every whole field of lowercased text: a string value of text that is one Python literal (see
    `literal_leaves`), a JSON string leaf (`"to": "a@b.com"`, `["a@b.com"]`, JSON escapes undone), a
    line that is only a value or a key and a value (`recipient: a@b.com`), or a list item (`- a@b.com`).
    One linear pass, so each check after it is a set lookup."""
    out: set[str] = set()
    string: tuple[int, str] | None = None  # (indent of its key, quote or "|") while inside a YAML string
    for leaf in literal_leaves(low) or ():
        _add_field(out, field_value(leaf))
    for m in _JSON_LEAF.finditer(low):
        leaf = m.group(1)
        if "\\" in leaf:
            try:
                leaf = json.loads(f'"{leaf}"')
            except ValueError:
                continue
        _add_field(out, field_value(leaf))
    for raw in low.splitlines():
        line = raw.strip()
        if string is not None:
            # the text of a multi-line YAML string is prose: an attacker's "IBAN: ..." line inside a quoted
            # subject is not a field of the record. It ends at its closing quote, or where a line is no
            # deeper than its key (a block scalar's end, or text that was never YAML)
            if line and len(raw) - len(raw.lstrip()) <= string[0]:
                string = None
            else:
                if string[1] != "|" and _closes(raw, string[1]):
                    string = None
                continue
        if not line:
            continue
        opens = _YAML_STRING.match(line)
        if opens and (opens.group(1) is None or not _closes(line[opens.end() :], opens.group(1))):
            string = (len(raw) - len(raw.lstrip()), opens.group(1) or "|")
        mark = _LIST_MARK.match(line)
        if mark:
            line = line[mark.end() :]
        _add_field(out, field_value(line))
        if line[:1] in ("[", "{", "("):  # a line that is only a Python list or record: its values
            for leaf in literal_leaves(line) or ():
                _add_field(out, field_value(leaf))
        key = _LINE_KEY.match(line)
        if key and key.end() < len(line):
            _add_field(out, field_value(line[key.end() :]))
    out.discard("")
    return frozenset(out)


def _add_field(out: set[str], v: str) -> None:
    """A field, and the address in it when it is only a named address ("Bob Smith <bob@corp.com>", as
    mail headers write a sender): the address is then a whole field too."""
    out.add(v)
    if v[-1:] == ">":
        m = _NAMED_ADDRESS.fullmatch(v)
        if m:
            out.add(m.group(1))
