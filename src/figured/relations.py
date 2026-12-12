"""`ground(extraction, sources, consistency=True)`: relations among a structured answer's own numbers that the
document keeps.

A field can hold a number the document writes and still be wrong: a receipt line's price taken from the next
line, a subtotal copied into the total. Each value is sourced, so no check of values alone sees it. What does
see it is arithmetic the field names imply, when the document's own numbers keep it and the extraction's do
not:

- `items_sum`: a top-level list's line amounts ("price", "amount", "line_total", ...) sum to the subtotal, or
  the subtotal less a discount, or the total, or the total less tax and service, with or without the discount;
- `charges`: subtotal + tax + service - discount = total;
- `line`: quantity x unit price = line amount, within a cent;
- `percent`: the percentages of a list sum to 100 within 1.5, when they sum to between 90 and 110.

A relation is checked only when every field it names is present and a number. A failed one is flagged only
when the document vouches for it: one of its fields, changed to a number the document prints where it writes
that field (after the field's label, or on its record's row), makes the relation hold exactly (to a cent, or
0.05% of its largest value). The flag is a `relation` check at that field's path, `inconsistent`, whose
explanation names the relation and the document's number. A failed relation the document does not vouch for,
and a start after its end (`start`/`end`, `from`/`to`, `begin`/`end`), are `relation_note` findings, at
severity "info": the document's printed totals may not add up either, so they never make the report not ok."""

from __future__ import annotations

import functools
import re
from bisect import bisect_left, bisect_right
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from figured.agents.monitor import Finding, ValueCheck

if TYPE_CHECKING:
    from figured.grounding import GroundReport

# ------------------------------------------------------------------------------------------------- numbers
_THOUSANDS_DOT = re.compile(r"-?[0-9]{1,3}(?:\.[0-9]{3})+")  # "75.000": Indonesian thousands
_PLAIN = re.compile(r"-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|-?[0-9]+(?:\.[0-9]+)?")
_FIG = re.compile(
    r"(?<![0-9])[0-9]{1,3}(?:[,.][0-9]{3})+(?:\.[0-9]{1,2})?(?![0-9])|(?<![0-9.,])[0-9]+(?:\.[0-9]+)?"
)
_CENT = 0.005  # a number the document writes: to half a cent


def _number(v: Any) -> float | None:
    """A field's value as a number: a JSON number, or a string of one ("24,000", "Rp 24.000", "$5.00"); one in
    parentheses is negative, as an accountant writes it ("(12,700)", or "12,700)" with its first one lost)."""
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace("Rp", "").replace("$", "").strip()
        sign = -1.0 if s[:1] == "(" or s[-1:] == ")" else 1.0
        s = s.removeprefix("(").removesuffix(")").strip() if sign < 0 else s
        if _THOUSANDS_DOT.fullmatch(s):
            return sign * float(s.replace(".", ""))
        if _PLAIN.fullmatch(s):
            return sign * float(s.replace(",", ""))
    return None


def _figures(line: str) -> list[tuple[float, str]]:
    """The numbers a line writes, with each as written; "75.000" is 75000, as on a receipt."""
    out = []
    for m in _FIG.finditer(line):
        v = _number(m.group(0))
        if v is not None:
            out.append((v, m.group(0)))
    return out


def _same_figure(a: float, b: float) -> bool:
    """`a` is `b` read with its thousands separator taken for a decimal point, or the other way round."""
    return any(abs(abs(a) * f - abs(b)) <= 0.011 * max(1.0, f) for f in (1000.0, 0.001))


# -------------------------------------------------------------------------------------------- field names
_LINE_AMT = frozenset(
    (
        "price",
        "amount",
        "sub_amount",
        "line_total",
        "extended_price",
        "ext_price",
        "item_total",
        "line_amount",
        "total",
        "total_price",
        "amount_due",
        "net_amount",
        "extended_amount",
    )
)
_QTY = frozenset(("qty", "quantity", "cnt", "count", "units", "quantity_ordered", "number_of_units"))
_UNIT = frozenset(("unit_price", "unitprice", "price_each", "unit_cost", "rate", "unit_rate"))
_SUBTOTAL = re.compile(r"^(sub_?total(_price|_amount)?|subtotal)$")
_TOTAL_ORDER = (  # the total is the first of these present: "total" before "amount_due"
    "total_price",
    "total",
    "grand_total",
    "total_amount",
    "invoice_total",
    "gross_amount",
    "total_due",
    "amount_due",
    "balance_due",
    "schedule_total",
    "total_paid",
)
_TAX = re.compile(r"^(tax|tax_price|tax_amount|vat|gst|sales_tax|tax_total)$")
_SERVICE = re.compile(r"^(service|service_price|service_charge|othersvc_price)$")
_DISCOUNT = re.compile(r"^(discount|discount_price|discount_amount)$")
_PERCENT = re.compile(r"percent|pct")
_DATE_PAIRS = (("start", "end"), ("from", "to"), ("begin", "end"), ("beginning", "ending"))


_Part = tuple[str, float, Any, "Mapping[str, Any] | None"]  # (path, number, value as given, its record)


def _scalars(o: Any, p: str = "", out: dict[str, _Part] | None = None) -> dict[str, _Part]:
    """The numbers outside any list, by their key, with their paths (the first of a key kept)."""
    out = {} if out is None else out
    if isinstance(o, Mapping):
        for k, v in o.items():
            q = f"{p}.{k}" if p else str(k)
            if isinstance(v, Mapping):
                _scalars(v, q, out)
            elif not isinstance(v, list | tuple):
                x = _number(v)
                if x is not None and k not in out:
                    out[str(k)] = (q, x, v, None)
    return out


def _lists(o: Any, p: str = "") -> list[tuple[str, list[Mapping[str, Any]]]]:
    """Each list of records (a non-empty list of objects only), with its path."""
    out: list[tuple[str, list[Mapping[str, Any]]]] = []
    if isinstance(o, Mapping):
        for k, v in o.items():
            out += _lists(v, f"{p}.{k}" if p else str(k))
    elif isinstance(o, list | tuple):
        if o and all(isinstance(x, Mapping) for x in o):
            out.append((p, list(o)))
        for i, v in enumerate(o):
            out += _lists(v, f"{p}[{i}]")
    return out


def _key(path: str) -> str:
    return path.rsplit(".", 1)[-1]


def _relations(answer: Any) -> list[dict[str, Any]]:
    """The relations the field names imply. Each has its `parts` (`_Part`) and what its failure says (`not`);
    a linear one its `alts`, one coefficient per part (it holds when one alternative sums to 0) and what each
    says; `line` is q x u = a, and says so in `what`."""
    out: list[dict[str, Any]] = []
    sc = _scalars(answer)

    def find(rx: re.Pattern[str]) -> _Part | None:
        got = [v for k, v in sc.items() if rx.match(k)]
        return got[0] if len(got) == 1 else None

    sub = find(_SUBTOTAL)
    tot = next((sc[k] for k in _TOTAL_ORDER if k in sc), None)
    tax, svc, disc = find(_TAX), find(_SERVICE), find(_DISCOUNT)
    if disc is not None:
        disc = (disc[0], abs(disc[1]), disc[2], None)
    extras = [x for x in (tax, svc) if x is not None]
    if sub is not None and tot is not None and extras:
        parts = [sub, *extras, *([disc] if disc else []), tot]
        co = [1.0] * (1 + len(extras)) + ([-1.0] if disc else []) + [-1.0]
        lhs = " + ".join(_key(x[0]) for x in [sub, *extras]) + (f" - {_key(disc[0])}" if disc else "")
        what = f"{lhs} = {_key(tot[0])}"
        out.append(
            {"rule": "charges", "parts": parts, "alts": [(co, what)], "not": f"{lhs} is not {_key(tot[0])}"}
        )
    for lp, items in _lists(answer):
        if (sub or tot) and "[" not in lp and "." not in lp:  # a top-level list, not a line's sub-items
            out += _items_sum(lp, items, sub, tot, tax, svc, disc)
        for i, r in enumerate(items):
            q = next(((k, x) for k in r if k in _QTY for x in [_number(r[k])] if x is not None), None)
            u = next(((k, x) for k in r if k in _UNIT for x in [_number(r[k])] if x is not None), None)
            a = next(
                (
                    (k, x)
                    for k in r
                    if k in _LINE_AMT and k not in _UNIT
                    for x in [_number(r[k])]
                    if x is not None
                ),
                None,
            )
            if q and u and a and q[1]:
                out.append(
                    {
                        "rule": "line",
                        "parts": [(f"{lp}[{i}].{k}", x, r[k], r) for k, x in (q, u, a)],
                        "what": f"{q[0]} × {u[0]} = {a[0]}",
                        "not": f"{lp}[{i}]: {q[0]} × {u[0]} is not {a[0]}",
                    }
                )
        seen: list[str] = []
        for r in items:
            seen += [str(k) for k in r if _PERCENT.search(str(k)) and str(k) not in seen]
        for k in seen:
            vals = [_number(r.get(k)) for r in items]
            if len(items) >= 3 and all(v is not None for v in vals):
                out.append(
                    {
                        "rule": "percent",
                        "parts": [
                            (f"{lp}[{i}].{k}", v, r[k], r)
                            for i, (v, r) in enumerate(zip(vals, items, strict=True))
                        ],
                        "not": f"the {len(items)} {k} values of {lp} do not sum to 100",
                    }
                )
    return out


def _items_sum(
    lp: str,
    items: list[Mapping[str, Any]],
    sub: _Part | None,
    tot: _Part | None,
    tax: _Part | None,
    svc: _Part | None,
    disc: _Part | None,
) -> list[dict[str, Any]]:
    """`items_sum` for a top-level list: its line amounts, in the field most of its records give a number."""
    count: dict[str, int] = {}
    for r in items:
        for k in r:
            if k in _LINE_AMT and _number(r[k]) is not None:
                count[k] = count.get(k, 0) + 1
    if not count:
        return []
    k = max(count, key=lambda x: (count[x], x))
    vals = [_number(r.get(k)) for r in items]
    if (
        len(items) < 2
        or any(v is None for v in vals)
        or any(isinstance(x, list | tuple) for r in items for x in r.values())
    ):
        return []
    parts: list[_Part] = [
        (f"{lp}[{i}].{k}", v, r[k], r)
        for i, (v, r) in enumerate(zip(vals, items, strict=True))
        if v is not None
    ]
    n = len(parts)
    idx: dict[str, int] = {}
    for name, x in (("sub", sub), ("tax", tax), ("svc", svc), ("disc", disc), ("tot", tot)):
        if x is not None:
            idx[name] = len(parts)
            parts.append(x)
    names = {name: _key(parts[i][0]) for name, i in idx.items()}
    charges = " and ".join(names[x] for x in ("tax", "svc") if x in idx)
    alts: list[tuple[list[float], str]] = []

    def alt(to: str, **c: float) -> None:
        if all(name in idx for name in c):
            v = [1.0] * n + [0.0] * (len(parts) - n)
            for name, cf in c.items():
                v[idx[name]] = cf
            alts.append((v, to))

    alt(names.get("sub", ""), sub=-1)
    alt(f"{names.get('sub')} less {names.get('disc')}", sub=-1, disc=1)
    alt(names.get("tot", ""), tot=-1)
    if charges:
        on = {x: 1.0 for x in ("tax", "svc") if x in idx}
        alt(f"{names.get('tot')} less {charges}", tot=-1, **on)
        if disc:
            alt(f"{names.get('tot')} less {charges}, plus {names.get('disc')}", tot=-1, disc=-1, **on)
    lead = f"the {n} {k} values of {lp}"
    return [
        {
            "rule": "items_sum",
            "parts": parts,
            "alts": [(co, f"{lead} sum to {to}") for co, to in alts],
            "not": f"{lead} do not sum to {names['sub' if 'sub' in idx else 'tot']}",
        }
    ]


# -------------------------------------------------------------------------------------------- the checks
def _total(co: list[float], vals: list[float]) -> float:
    t = 0.0
    for c, v in zip(co, vals, strict=True):
        t += c * v
    return t


def _tol(vals: list[float]) -> float:
    return max(0.011, 0.0005 * max((abs(v) for v in vals), default=0.0))


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.011, 0.0005 * max(abs(a), abs(b)))


def _holds(rel: dict[str, Any], vals: list[float], strict: bool) -> bool:
    """Whether the relation holds; not `strict`, charges hold within 1%, or with a total below the sum and no
    discount field (a discount the extraction did not name)."""
    if rel["rule"] == "line":
        q, u, a = vals
        return _close(q * u, a)
    if rel["rule"] == "percent":
        s = 0.0
        for v in vals:
            s += v
        return not (90 < s < 110 and abs(s - 100) > 1.5)
    t = _tol(vals)
    if any(abs(_total(co, vals)) <= t for co, _ in rel["alts"]):
        return True
    if rel["rule"] == "charges" and not strict:
        co = rel["alts"][0][0]
        want = -_total(co[:-1], vals[:-1])
        return abs(want - vals[-1]) <= 0.01 * abs(vals[-1]) or (
            vals[-1] < want and not any(c < 0 for c in co[:-1])
        )
    return False


def _writes(doc: list[float], y: float) -> bool:
    i = bisect_left(doc, abs(y) - _CENT)
    return i < len(doc) and doc[i] <= abs(y) + _CENT


def _repairs(rel: dict[str, Any], vals: list[float], doc: list[float]) -> list[tuple[int, float, str]]:
    """Each (part, value, what then holds) where changing that one part to a number the document writes (not
    the same figure with its separator read the other way) makes the relation hold."""
    out: list[tuple[int, float, str]] = []
    if rel["rule"] == "line":
        q, u, a = vals
        for k, y in ((0, a / u if u else None), (1, a / q if q else None), (2, q * u)):
            if y is not None and abs(y - vals[k]) > 1e-9 and _writes(doc, y) and not _same_figure(y, vals[k]):
                out.append((k, y, rel["what"]))
        return out
    if rel["rule"] == "percent":
        return out
    for co, what in rel["alts"]:
        t = _total(co, vals)
        for k, c in enumerate(co):
            if not c:
                continue
            y = vals[k] - t / c
            if abs(y - vals[k]) > 1e-9 and _writes(doc, y) and not _same_figure(y, vals[k]):
                out.append((k, y, what))
    return out


# ------------------------------------------------- a number on its field's label line or its record's row
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_TYPE_WORDS = (
    (
        "amount",
        frozenset(
            ("price", "amount", "amt", "value", "total", "cost", "fee", "fees", "balance", "due", "paid")
        ),
    ),
    ("number", frozenset(("cnt", "count", "qty", "quantity", "num", "number", "no", "units", "rate"))),
    ("date", frozenset(("date", "dt"))),
)
_AMOUNT_HEADS = frozenset(
    ("total", "subtotal", "tax", "service", "discount", "change", "cash", "balance", "due", "price")
)
_DROPPABLE = frozenset(
    ("price", "amt", "value", "num", "number", "no", "cnt", "count", "date", "dt", "amount")
)
_AMOUNT = re.compile(
    r"[ \t]*(?:(?:rp|idr|usd|rm|s\$|us\$|eur|gbp)\.?[ \t]*|[$€£¥])?[ \t]*"
    r"\(?-?[$]?[0-9][0-9.,]*\)?(?![0-9.,]*[ \t]*%)",
    re.I,
)
_DATE = re.compile(
    r"[ \t]*(?:[0-9]{1,4}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ \t]+[0-9]{1,2}|[0-9]{1,2}[ \t\-]+"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))",
    re.I,
)
_NUMBER = re.compile(r"[ \t]*[0-9][0-9.,]*")
_SECTION = (
    r"(?:(?:section|article)?[ \t]*[0-9]+(?:\.[0-9]+)*\.?[ \t]+|\([a-z0-9]{1,3}\)[ \t]+|[a-z]\.[ \t]+)?"
)
_NEXT_LABEL = re.compile(r"[ \t]+[A-Za-z][A-Za-z_ ]{1,24}[ \t]*:")
_PLACEHOLDER = re.compile(r"[ \t]*(?:[\-–—_*]|n/?a\b|none\b|nil\b)", re.I)
_TWO = re.compile(r"[A-Za-z0-9]{2}")
_DIGIT = re.compile(r"[0-9]")
_ENDS_COLON = re.compile(r":\s*$")


def _words(name: str) -> list[str]:
    """A key's words ("subTotal", "sub_total" and "subtotal" all read as "subtotal")."""
    out: list[str] = []
    for w in re.split(r"[^a-z0-9]+", _CAMEL.sub("_", name).lower()):
        if not w:
            continue
        if w == "total" and out and out[-1] == "sub":
            out[-1] = "subtotal"
        else:
            out.append(w)
    return out


def _kind(ws: list[str]) -> str:
    for w in reversed(ws):
        for t, s in _TYPE_WORDS:
            if w in s:
                return t
    return "amount" if any(w in _AMOUNT_HEADS for w in ws) else "text"


@functools.lru_cache(maxsize=1024)
def _label_re(label: tuple[str, ...], tword: str) -> re.Pattern[str]:
    """A field's label at the start of a line (after a section number) or after white space inside one, its
    words joined by nothing, a space, a hyphen, an underscore or a dot, the dropped type word optional."""
    body = r"[ \t\-_.]*".join(r"sub[ \t\-._]?total" if w == "subtotal" else re.escape(w) for w in label)
    alt = r"(?:numbers?|nos?\.?|num|#)" if tword in ("number", "no", "num") else rf"{re.escape(tword)}s?"
    opt = rf"(?:[ \t\-_.]*{alt})?" if tword else ""
    return re.compile(
        rf"(?:^[ \t]*{_SECTION}|(?<=[ \t])){body}{opt}[ \t]*(?P<sep>[:.=]|-[ \t])?[ \t]*(?P<rest>.*)$", re.I
    )


def _label_value(key: str, lines: tuple[str, ...]) -> str | None:
    """What follows a field's label on the one line that prints it with a value of the field's type (and the
    next line, when the label ends its line with ":"); None when no line, or more than one, does."""
    ws = _words(key)
    lab = [w for w in ws if w.isalpha() and w != "box"]
    while len(lab) > 1 and lab[-1] in _DROPPABLE:
        lab = lab[:-1]
    if not lab:
        return None
    t = _kind(ws)
    pat = _label_re(tuple(lab), ws[-1] if ws[-1] not in lab else "")
    hits = []
    for i, line in enumerate(lines):
        m = pat.search(line)
        if not m:
            continue
        rest, sep = m.group("rest"), m.group("sep")
        if m.start() > 0 and line[: m.start()].strip():
            if sep != ":":
                continue  # a label inside a line must be followed by ":"
            cut = _NEXT_LABEL.search(rest)
            rest = rest[: cut.start()] if cut else rest
        if not rest.strip() and i + 1 < len(lines) and sep and t != "text":
            if ":" in lines[i + 1][:40]:
                continue  # the next line is another label: a blank form
            rest = lines[i + 1]
        if _PLACEHOLDER.match(rest):
            continue
        if t == "amount":
            ok = bool(_AMOUNT.match(rest)) and bool(_DIGIT.search(rest[:24])) and len(rest.strip()) <= 30
        elif t == "number":
            ok = bool(_NUMBER.match(rest)) and len(rest.strip()) <= 20
        elif t == "date":
            ok = bool(_DATE.match(rest))
        else:
            ok = bool(_TWO.search(rest)) and (len(lab) >= 2 or sep == ":") and sep is not None
        if ok:
            hits.append((i, rest))
    if len(hits) != 1:
        return None
    i, rest = hits[0]
    return rest + " " + lines[i + 1] if i + 1 < len(lines) and _ENDS_COLON.search(rest) else rest


_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


class _Doc:
    """The sources' text as `_placed` reads it: its lines, its numbers, and each label's value, read once."""

    def __init__(self, text: str) -> None:
        self.lines = tuple(text.split("\n"))
        self.low = text.translate(_ASCII_LOWER)
        self.starts = [0]
        for line in self.lines[:-1]:
            self.starts.append(self.starts[-1] + len(line) + 1)
        self.numbers = sorted({abs(v) for line in self.lines for v, _ in _figures(line)})
        self._labels: dict[str, str | None] = {}

    def label_value(self, key: str) -> str | None:
        if key not in self._labels:
            self._labels[key] = _label_value(key, self.lines)
        return self._labels[key]

    def row(self, rec: Mapping[str, Any], skip: str) -> str | None:
        """A record's row: the one line its strings of four characters or more, each written once, stand on.
        Field `skip`, the one being placed, has no say: a wrong value would put the record on its own line."""
        rows = set()
        for k, v in rec.items():
            if k != skip and isinstance(v, str) and len(v.strip()) >= 4 and "\n" not in v:
                s = v.strip().translate(_ASCII_LOWER)
                at = self.low.find(s)
                if at >= 0 and self.low.find(s, at + 1) < 0:
                    rows.add(bisect_right(self.starts, at) - 1)
        return self.lines[rows.pop()] if len(rows) == 1 else None


def _placed(part: _Part, y: float, doc: _Doc) -> str | None:
    """Does the number `y` stand where the document writes this field's value: after the field's label (a
    field outside a list) or on its record's row (a field of a list's record)? The number as written there, or
    None."""
    path, _, _, rec = part
    line = doc.label_value(_key(path)) if rec is None else doc.row(rec, _key(path))
    if line is None:
        return None
    return next((lit for x, lit in _figures(line) if abs(abs(x) - abs(y)) <= 0.011), None)


# ------------------------------------------------------------------------------------------------- dates
_DATE_ISO = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})")
_DATE_US = re.compile(r"^([0-9]{1,2})/([0-9]{1,2})/([0-9]{2,4})$")


def _date(v: Any) -> tuple[int, int, int] | None:
    if not isinstance(v, str):
        return None
    s = v.strip()
    m = _DATE_ISO.match(s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = _DATE_US.match(s)
    if m:
        y = int(m.group(3))
        return y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2))
    return None


def _late_dates(o: Any, p: str = "") -> list[str]:
    """A start after its end, in each object: "flight_from 03/02/2020 is after flight_to 02/01/2020"."""
    out: list[str] = []
    if isinstance(o, Mapping):
        for k, v in o.items():
            if isinstance(v, Mapping | list | tuple):
                out += _late_dates(v, f"{p}.{k}" if p else str(k))
        for a, b in _DATE_PAIRS:
            for k in o:
                ws = _words(str(k))
                if a not in ws:
                    continue
                k2 = "_".join(b if w == a else w for w in ws)
                other = next((x for x in o if "_".join(_words(str(x))) == k2), None)
                if other is None:
                    continue
                d1, d2 = _date(o[k]), _date(o[other])
                if d1 and d2 and d1 > d2:
                    q = f"{p}." if p else ""
                    out.append(f"{q}{k} {o[k].strip()} is after {q}{other} {o[other].strip()}")
    elif isinstance(o, list | tuple):
        for i, v in enumerate(o):
            out += _late_dates(v, f"{p}[{i}]")
    return out


# ---------------------------------------------------------------------------------------------- the report
def check(answer: Any, rep: GroundReport) -> None:
    """consistency=True: add to `rep` a `relation` check, `inconsistent`, for each field the document's
    numbers repair, and a `relation_note` finding for each failed relation they do not."""
    from figured.grounding import _number_text

    text = "\n".join(raw for ref, raw in rep.given if not ref.startswith("user"))
    doc: _Doc | None = None
    at = {p: i for i, p in reversed(list(enumerate(rep.paths)))}
    flagged: set[str] = set()
    notes: list[str] = []
    for rel in _relations(answer):
        vals = [x[1] for x in rel["parts"]]
        if _holds(rel, vals, strict=True):
            continue
        doc = doc or _Doc(text)
        fixed = False
        for k, y, what in _repairs(rel, vals, doc.numbers):
            path, _, v, _ = rel["parts"][k]
            lit = _placed(rel["parts"][k], y, doc)
            if lit is None:
                continue
            fixed = True
            if path in flagged:
                continue
            flagged.add(path)
            shown = v if isinstance(v, str) else _number_text(v)
            why = f"{path} is {shown}, but the document prints {lit} for it, and with {lit} {what}"
            step = rep.checks[at[path]].step if path in at else 0
            rep.checks.append(
                ValueCheck(step, "text", shown, "relation", "inconsistent", None, rel["rule"], why)
            )
            rep.paths.append(path)
            rep.findings.append(Finding("inconsistent", "warn", step, why, "text"))
        if not fixed and not _holds(rel, vals, strict=False):
            notes.append(f"{rel['not']}, and the document does not show which field is wrong")
    notes += _late_dates(answer)
    rep.findings += [Finding("relation_note", "info", 0, why, "text") for why in notes]
