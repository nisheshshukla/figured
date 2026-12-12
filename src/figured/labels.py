"""A structured answer's fields against the labels a document prints.

A field's label is its name as a document would print it: split from snake_case or camelCase ("sub_total"
and "subTotal" both read as "subtotal"), its trailing type word dropped while another word stays
("total_price" reads as "total", "invoice_number" as "invoice" with an optional "No." or "Number" after it).
It is found where it is the whole label of one line, followed on that line by a value of the field's type (an
amount, a number, a date or text, by the name), and printed so exactly once. `ground` reads it twice:

- `omissions(answer, docs)` (`ground(..., omissions=True)`): a null or blank field outside any list whose
  label the document prints with a value ("TOTAL 31,500" while `total` is null); and a list record's null
  field whose neighbours write theirs on their rows, while its own row writes a number none of its fields
  holds;
- `misbound(answer, texts)` (on by default): a field outside any list whose own label's line writes another
  value, while its value stands on another field's label line (`total` holding the number printed after
  "SUB_TOTAL").

Both are pure functions of the answer and the sources' text, and the same in TypeScript (`labels.ts`).
"""

from __future__ import annotations

import functools
import re
import string
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NOT_WORD = re.compile(r"[^a-z0-9]+")
_LETTERS = re.compile(r"[a-z]+")

# a field's type, by the last of its words that names one; failing that, an amount when a word heads one
_TYPES = (
    (
        "amount",
        frozenset(
            ["price", "amount", "amt", "value", "total", "cost", "fee", "fees", "balance", "due", "paid"]
        ),
    ),
    ("number", frozenset(["cnt", "count", "qty", "quantity", "num", "number", "no", "units", "rate"])),
    ("date", frozenset(["date", "dt"])),
)
_AMOUNT_HEADS = frozenset(
    ["total", "subtotal", "tax", "service", "discount", "change", "cash", "balance", "due", "price"]
)
# type words a label does without ("total_price" is printed "Total"), while another word stays
_DROPPABLE = frozenset(
    ["price", "amt", "value", "num", "number", "no", "cnt", "count", "date", "dt", "amount"]
)


def _lower(s: str) -> str:
    return s.lower() if s.isascii() else s.translate(_ASCII_LOWER)


@functools.lru_cache(maxsize=4096)
def _name(key: str) -> tuple[tuple[str, ...], tuple[str, ...], str, str]:
    """A field name's words, its label's words, its type and the type word a label may print after it."""
    ws: list[str] = []
    for w in _NOT_WORD.split(_lower(_CAMEL.sub("_", key))):
        if not w:
            continue
        if w == "total" and ws and ws[-1] == "sub":  # "sub_total" is one word, "subtotal"
            ws[-1] = "subtotal"
        else:
            ws.append(w)
    lab = [w for w in ws if _LETTERS.fullmatch(w) and w != "box"]
    while len(lab) > 1 and lab[-1] in _DROPPABLE:
        lab.pop()
    kind = next((t for w in reversed(ws) for t, s in _TYPES if w in s), "")
    if not kind:
        kind = "amount" if any(w in _AMOUNT_HEADS for w in ws) else "text"
    return tuple(ws), tuple(lab), kind, ws[-1] if ws and ws[-1] not in lab else ""


def _ci(word: str) -> str:
    """A pattern for `word`, ASCII case ignored."""
    return "".join(f"[{c}{c.upper()}]" if "a" <= c <= "z" else re.escape(c) for c in word)


# a section number before a label ("10.3", "(e)", "Section 4", "b.")
_SECTION = (
    rf"(?:(?:{_ci('section')}|{_ci('article')})?[ \t]*[0-9]+(?:\.[0-9]+)*\.?[ \t]+"
    r"|\([a-zA-Z0-9]{1,3}\)[ \t]+|[a-zA-Z]\.[ \t]+)?"
)
_NUMBER_WORD = f"(?:{_ci('number')}[sS]?|{_ci('no')}[sS]?\\.?|{_ci('num')}|#)"


@functools.lru_cache(maxsize=4096)
def _label_re(label: tuple[str, ...], tword: str) -> re.Pattern[str]:
    """A line's label: at the line's start after a section number, or inside it after white space; its words
    joined by nothing, a space, a hyphen, an underscore or a dot ("Sub-Total", "SUB_TOTAL"), and the type word
    after them or not ("Invoice No."); then a separator and the rest of the line."""
    parts = ["[sS][uU][bB][ \\t\\-._]?" + _ci("total") if w == "subtotal" else _ci(w) for w in label]
    body = r"[ \t\-_.]*".join(parts)
    if tword:
        alt = _NUMBER_WORD if tword in ("number", "no", "num") else _ci(tword) + "[sS]?"
        body += rf"(?:[ \t\-_.]*{alt})?"
    return re.compile(
        rf"(?:^[ \t]*{_SECTION}|(?<=[ \t]))(?P<label>{body})[ \t]*(?P<sep>[:.=]|-[ \t])?[ \t]*(?P<rest>.*)$"
    )


_AMOUNT = re.compile(
    r"^[ \t]*(?:(?:rp|idr|usd|rm|s\$|us\$|eur|gbp)\.?[ \t]*|[$€£¥])?[ \t]*"
    r"\(?-?[$]?[0-9][0-9.,]*\)?(?![0-9.,]*[ \t]*%)",
    re.I,
)
_DATE = re.compile(
    r"^[ \t]*(?:[0-9]{1,4}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ \t]+[0-9]{1,2}|[0-9]{1,2}[ \t\-]+"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))",
    re.I,
)
_NUMBER = re.compile(r"^[ \t]*[0-9][0-9.,]*")
_TEXT = re.compile(r"[A-Za-z0-9]{2}")
_DIGIT = re.compile(r"[0-9]")
_NEXT_LABEL = re.compile(r"[ \t]+[A-Za-z][A-Za-z_ ]{1,24}[ \t]*:")  # "... TOTAL : 9.50 Due Date: ..."
_PLACEHOLDER = re.compile(r"[ \t]*(?:[\-\u2013\u2014_*]|n/?a\b|none\b|nil\b)", re.I)  # "—", "N/A": no value
_WORDS = re.compile(r"[A-Za-z]+")
_ENDS_LABEL = re.compile(r":[ \t\n\r\f\v]*$")
_SPACE = re.compile(r"[ \t\n\r\f\v]+")
_QUOTE = 80  # characters of a label line an explanation quotes


class Doc:
    """A source as labels are read in it: its lines, where each starts, and its text ASCII lowercased."""

    __slots__ = ("found", "lines", "low", "raw", "starts")

    def __init__(self, raw: str) -> None:
        self.raw = raw
        self.lines = raw.split("\n")
        self.low = _lower(raw)
        starts = [0]
        for line in self.lines[:-1]:
            starts.append(starts[-1] + len(line) + 1)
        self.starts = starts
        self.found: dict[str, int | None] = {}  # a string's one line, when it is written exactly once

    def once(self, s: str) -> int | None:
        """The line `s` (lowercased) stands on, when the text writes it exactly once."""
        if s in self.found:
            return self.found[s]
        at = self.low.find(s)
        row = bisect_right(self.starts, at) - 1 if at >= 0 and self.low.find(s, at + 1) < 0 else None
        self.found[s] = row
        return row


doc = functools.lru_cache(maxsize=64)(Doc)


class Label(NamedTuple):
    line: int  # the label's line
    label: str  # the label as printed ("SUB_TOTAL")
    value: str  # what follows it on its line, up to the next label (or the next line, after a bare "Label:")
    start: int  # where the label starts in the text (its line's section number with it)
    end: int  # where its value ends


def find(d: Doc, key: str, others: frozenset[str] = frozenset()) -> Label | None:
    """The one line of `d` whose label is `key`'s, followed by a value of its type. A label inside a line
    needs ":" after it; a hit right after the first word of another field's label (`others`) is that field's
    ("Due Date" is not `date`); a label printed twice is no label."""
    _, lab, kind, tword = _name(key)
    if not lab:
        return None
    pat = _label_re(lab, tword)
    needle = "sub" if lab[0] == "subtotal" else lab[0]  # every match holds it: lines without it are skipped
    low, starts, lines = d.low, d.starts, d.lines
    hit: Label | None = None
    at = low.find(needle)
    while at >= 0:
        i = bisect_right(starts, at) - 1
        at = low.find(needle, starts[i + 1]) if i + 1 < len(starts) else -1
        line = lines[i]
        m = pat.search(line)
        if m is None:
            continue
        rest, sep = m.group("rest"), m.group("sep")
        head = line[: m.start()]
        before = _WORDS.findall(head)
        if before and _lower(before[-1]) in others:
            continue
        start = len(line) - len(line.lstrip())
        if m.start() > 0 and head.strip():
            if sep != ":":
                continue  # a label inside a line must be followed by ":"
            cut = _NEXT_LABEL.search(rest)
            rest = rest[: cut.start()] if cut else rest
            start = m.start()
        nxt = False
        if not rest.strip() and i + 1 < len(lines) and sep and kind != "text":
            if ":" in lines[i + 1][:40]:
                continue  # the next line is another label ("Agency:" then "Product:"): a blank form
            rest, nxt = lines[i + 1], True
        if _PLACEHOLDER.match(rest) or not _typed(kind, rest, lab, sep):
            continue
        if hit is not None:
            return None  # a label printed twice (a heading and a column): not plain
        end = starts[i + 1] + len(rest.rstrip()) if nxt else starts[i] + m.start("rest") + len(rest.rstrip())
        hit = Label(i, m.group("label"), rest, starts[i] + start, end)
    return hit


def _typed(kind: str, rest: str, lab: tuple[str, ...], sep: str | None) -> bool:
    """`rest` starts with a value of the field's type: an amount ending the line or followed by little ("TOTAL
    31,500", "Total: $5.00 USD"), a number, a date, or text after ":" (or after a label of two words)."""
    if kind == "amount":
        return bool(_AMOUNT.match(rest)) and bool(_DIGIT.search(rest[:24])) and len(rest.strip()) <= 30
    if kind == "number":
        return bool(_NUMBER.match(rest)) and len(rest.strip()) <= 20
    if kind == "date":
        return bool(_DATE.match(rest))
    return sep is not None and (len(lab) >= 2 or sep == ":") and bool(_TEXT.search(rest))


def quote(d: Doc, start: int, end: int) -> str:
    """The text between `start` and `end`, its white space runs one space, cut at `_QUOTE` characters."""
    text = _SPACE.sub(" ", d.raw[start:end]).strip(" ")
    return text if len(text) <= _QUOTE else text[:_QUOTE] + "…"


# ------------------------------------------------------------------------------------------------ numbers
_FIG = re.compile(
    r"(?<![0-9])[0-9]{1,3}(?:[,.][0-9]{3})+(?:\.[0-9]{1,2})?(?![0-9])|(?<![0-9.,])[0-9]+(?:\.[0-9]+)?"
)
_DOT_THOUSANDS = re.compile(r"-?[0-9]{1,3}(?:\.[0-9]{3})+")  # "75.000": Indonesian thousands
_PLAIN = re.compile(r"-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|-?[0-9]+(?:\.[0-9]+)?")
_DIGITS = re.compile(r"[0-9]+")


def _numval(v: Any) -> float | None:
    """A field's value as a number: a JSON number, or a string that is one ("75.000", "Rp 12,500", "$5")."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace("Rp", "").replace("$", "").strip()
        if _DOT_THOUSANDS.fullmatch(s):
            return float(s.replace(".", ""))
        if _PLAIN.fullmatch(s):
            return float(s.replace(",", ""))
    return None


def _line_numbers(line: str) -> list[float]:
    return [x for m in _FIG.finditer(line) for x in [_numval(m.group(0))] if x is not None]


# ---------------------------------------------------------------------------------------------- omissions
class Omission(NamedTuple):
    path: str
    value: str | None  # null, or the blank string
    how: str  # "label" or "sibling"
    source: int  # the index of the source in `docs`
    start: int  # the label line (or the record's row) in that source, stripped
    end: int


def omissions(answer: Any, docs: list[Doc]) -> list[Omission]:
    """The null or blank fields of `answer` that a source plainly writes a value for, in the answer's order: a
    field outside any list by its label (`find`); a list record's field by its neighbours (`_sibling`). The
    first source that writes one is named."""
    out: list[Omission] = []
    for path, value, parent, key, lst, j in _blanks(answer):
        for k, d in enumerate(docs):
            if lst is None:
                hit = find(d, key, _firsts(parent, key))
                if hit is not None:
                    out.append(Omission(path, value, "label", k, hit.start, hit.end))
                    break
            else:
                row = _sibling(lst, j, key, d)
                if row is not None:
                    line = d.lines[row]
                    start = d.starts[row] + len(line) - len(line.lstrip())
                    out.append(Omission(path, value, "sibling", k, start, d.starts[row] + len(line.rstrip())))
                    break
    return out


def _blanks(
    x: Any, path: str = "", lst: Sequence[Any] | None = None, j: int = -1
) -> list[tuple[str, str | None, Mapping[str, Any], str, Sequence[Any] | None, int]]:
    """(path, value, parent, key, list, index) for each null or blank field of a JSON value; `list` and
    `index` are the list and place of a record the field is directly in, else None and -1."""
    out: list[tuple[str, str | None, Mapping[str, Any], str, Sequence[Any] | None, int]] = []
    if isinstance(x, Mapping):
        for k, v in x.items():
            p = f"{path}.{k}" if path else str(k)
            if v is None or (isinstance(v, str) and not v.strip(" \t\n\r\f\v")):
                out.append((p, v, x, str(k), lst, j))
            elif isinstance(v, Mapping | list | tuple):
                out += _blanks(v, p)
    elif isinstance(x, list | tuple):
        for i, v in enumerate(x):
            if isinstance(v, Mapping | list | tuple):
                out += _blanks(v, f"{path}[{i}]", x if isinstance(v, Mapping) else None, i)
    return out


def _firsts(parent: Mapping[str, Any], key: str) -> frozenset[str]:
    """The first word of the labels of `key`'s sibling fields, but for words of its own name."""
    own = _name(key)[0]
    return frozenset(
        lab[0] for k in parent if str(k) != key for lab in [_name(str(k))[1]] if lab and lab[0] not in own
    )


def _row(rec: Mapping[str, Any], d: Doc) -> int | None:
    """A record's row: the one line its strings of 4 characters or more, each written once in the document,
    share."""
    rows = set()
    for v in rec.values():
        if isinstance(v, str) and "\n" not in v:
            s = v.strip()
            if len(s) >= 4:
                row = d.once(_lower(s))
                if row is not None:
                    rows.add(row)
    return rows.pop() if len(rows) == 1 else None


def _sibling(lst: Sequence[Any], j: int, key: str, d: Doc) -> int | None:
    """The row of `lst[j]`, whose `key` is empty, when at least 3 of the 12 records around it hold a number
    in `key`, 2/3 of those with a row write it there, and its own row writes a number of 10 or more that none
    of its fields holds."""
    near = [*lst[max(0, j - 6) : j], *lst[j + 1 : j + 7]]
    have = [(r, x) for r in near if isinstance(r, Mapping) for x in [_numval(r.get(key))] if x is not None]
    if len(have) < 3 or len(have) < 0.6 * len(near):
        return None
    on_row = rowed = 0
    for r, x in have:
        row = _row(r, d)
        if row is None:
            continue
        rowed += 1
        on_row += any(abs(y - x) < 1e-9 for y in _line_numbers(d.lines[row]))
    if rowed < 3 or on_row < 2 / 3 * rowed:
        return None
    rec = lst[j]
    row = _row(rec, d)
    if row is None:
        return None
    held = {x for v in rec.values() for x in [_numval(v)] if x is not None}
    held |= {float(t) for v in rec.values() if isinstance(v, str) for t in _DIGITS.findall(v)}
    if any(x not in held and x >= 10 for x in _line_numbers(d.lines[row])):
        return row
    return None


# ----------------------------------------------------------------------------------------------- misbound
def _scalars(x: Any, path: str = "") -> list[tuple[str, str, Any]]:
    """(path, key, value) for each number and non-blank string of a JSON value outside any list."""
    out: list[tuple[str, str, Any]] = []
    if isinstance(x, Mapping):
        for k, v in x.items():
            p = f"{path}.{k}" if path else str(k)
            if isinstance(v, Mapping):
                out += _scalars(v, p)
            elif (isinstance(v, int | float) and not isinstance(v, bool)) or (
                isinstance(v, str) and v.strip()
            ):
                out.append((p, str(k), v))
    return out


def _flat(s: str) -> str:
    return _NOT_WORD.sub("", _lower(s))


def _on(v: Any, text: str) -> bool:
    """`text` writes `v`: a number among its figures, or a string's letters and digits in its own."""
    if isinstance(v, int | float):
        return any(abs(abs(y) - abs(float(v))) <= 0.011 for y in _line_numbers(text))
    f = _flat(v)
    return bool(f) and f in _flat(text)


def misbound(answer: Any, texts: list[str]) -> dict[str, tuple[Any, str, str]]:
    """For each field outside any list whose own label's line writes another value, while its value stands on
    the label line of another field of the answer: (its value, the other label, its own label), the labels as
    printed. The first source that shows it is read."""
    sc = _scalars(answer)
    if len(sc) < 2:
        return {}
    keys = list(dict.fromkeys(k for _, k, _ in sc))
    firsts = {
        k: frozenset(
            lab[0] for o in keys if o != k for lab in [_name(o)[1]] if lab and lab[0] not in _name(k)[0]
        )
        for k in keys
    }
    out: dict[str, tuple[Any, str, str]] = {}
    for raw in texts:
        d = doc(raw)
        labels: dict[str, Label | None] = {k: find(d, k, firsts[k]) for k in keys}
        values = {
            k: h.value + " " + d.lines[h.line + 1]
            if _ENDS_LABEL.search(h.value) and h.line + 1 < len(d.lines)
            else h.value
            for k, h in labels.items()
            if h is not None
        }
        if len(values) < 2:
            continue
        hits = [(p, k) for p, k, _ in sc if k in values]
        for p, k, v in sc:
            if p in out or k not in values or _on(v, values[k]):
                continue
            other = next(
                (o for q, o in hits if q != p and values[o] != values[k] and _on(v, values[o])), None
            )
            if other is not None:
                out[p] = (v, labels[other].label, labels[k].label)  # type: ignore[union-attr]
    return out
