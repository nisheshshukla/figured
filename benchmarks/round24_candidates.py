"""Round 24 prototypes (docs/loop/round-24-review.md). Nothing in src/ is edited. Two candidates for structured
extractions, `ground(extraction, sources)`, each a pure function of the extraction and the source text:

- `omissions(answer, text)`: a field left null or blank (or, with the schema's keys filled in, out) while the
  document plainly writes a value for it. Two rules:
  - `label`: the field's name, split from snake_case or camelCase, minus a type word ("price", "date", ...), is
    the whole label of one source line ("TOTAL 31,500", "Governing Law: ...", "Sub-Total: 1,346,000"), and the
    label is followed on that line by a value of the field's type (an amount for a price or a total, a date for
    a date, any text for the rest). A label with one word and no type word must be followed by ":".
  - `sibling`: a record in a list has no value in field F, at least 3 other records hold a number in F and
    at least 2/3 of those that have a row (`rows=True`'s anchor: a string of the record written on exactly one
    line) write their F on that row, and this record's row writes a number none of its fields holds.
- `consistency(answer)`: relations among the extraction's own numbers that the field names imply:
  - `items_sum`: a list's line amounts (price, amount, sub_amount, line_total, extended_price, ...) sum to the
    extraction's subtotal or total, or to the total less its tax, service and other charges, or plus a discount;
  - `charges`: subtotal + tax + service (+ other charges) - discount = total;
  - `line`: quantity x unit price = line amount, within a cent;
  - `dates`: start <= end for a pair named start/end, from/to, begin/end (same prefix);
  - `percent`: percentages of a list (a field named *percent* or *pct*) sum to 100 +- 1.5, when they sum to
    more than 90;
  A relation is checked only when every field it needs is present and a number. With the document's text
  (R24_VOUCH=1, the default) a failed relation is flagged only when one of its fields, changed to a number the
  document writes, makes it hold, and (R24_PLACED=1, the default) that number stands on the field's label line or
  its record's row: the document adds up, the extraction does not. R24_VOUCH=0 flags on the extraction alone
  (and adds `dates`).
- `labelbind(answer, text)`: a top-level field whose own label line writes another value, while its value stands
  after another field's label ("total" holding the number printed after "SUB_TOTAL :").

R24_ON (comma-separated) patches `ground` in-process: `omit` adds an `omitted` check per flagged field (status
unsourced, how "omitted", the explanation quoting the label line), `consist` an `inconsistent` check per failed
relation, and `bind` turns a field's sourced check unsourced, how "misbound". Modes measure the functions
directly (no `ground` call is needed: no rule reads a check), so they take seconds (long: minutes):

    PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py omit cord|fatura|vrdu|cuad|short|long
    PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py consist cord|fatura|vrdu|short|long
    R24_ON=omit,consist,bind PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py patched cord

`omit` recall nulls each gold field in turn (each list item's field too) and asks whether that field is flagged;
false alarms are flags on the gold extraction with every key the schema's other dev documents use filled in as
null (and its own nulls kept). `consist` false alarms are relations failed on gold; corruptions replace one
number of the extraction at a time by another number the same document writes (so a value check passes it).
"""

from __future__ import annotations

import argparse
import collections
import functools
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

ON = {x for x in os.environ.get("R24_ON", "").split(",") if x}
_LABEL_ONLY = os.environ.get("R24_OMIT", "label,sibling")

# --------------------------------------------------------------------------------------------- name helpers
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
TYPE_WORDS = {
    "amount": {"price", "amount", "amt", "value", "total", "cost", "fee", "fees", "balance", "due", "paid"},
    "number": {"cnt", "count", "qty", "quantity", "num", "number", "no", "units", "rate"},
    "date": {"date", "dt"},
}
_AMOUNT_HEADS = {
    "total",
    "subtotal",
    "tax",
    "service",
    "discount",
    "change",
    "cash",
    "balance",
    "due",
    "price",
}
_STOP: set[str] = set()  # "flight_to" keeps its "to": the word that tells it from "flight_from"


def words(name: str) -> list[str]:
    name = re.sub(r"\[\]$", "", name)
    ws = [w for w in re.split(r"[^a-z0-9]+", _CAMEL.sub("_", name).lower()) if w]
    out: list[str] = []
    for w in ws:  # "sub_total" is one word, "subtotal"
        if w == "total" and out and out[-1] == "sub":
            out[-1] = "subtotal"
        else:
            out.append(w)
    return out


def ftype(ws: list[str]) -> str:
    for w in reversed(ws):
        for t, s in TYPE_WORDS.items():
            if w in s:
                return t
    if any(w in _AMOUNT_HEADS for w in ws):
        return "amount"
    return "text"


def label_words(ws: list[str]) -> list[str]:
    """The label a document would print: the name's alphabetic words, the trailing type word dropped when
    another word stays ("total_price" -> total; "subtotal_price" -> subtotal; "governing_law" -> governing law)."""
    ws = [w for w in ws if w.isalpha() and w not in _STOP and w != "box"]
    while len(ws) > 1 and ws[-1] in _DROPPABLE:
        ws = ws[:-1]
    return ws


_DROPPABLE = {"price", "amt", "value", "num", "number", "no", "cnt", "count", "date", "dt", "amount"}


_AMOUNT = re.compile(
    r"^[ \t]*(?:(?:rp|idr|usd|rm|s\$|us\$|eur|gbp)\.?[ \t]*|[$€£¥])?[ \t]*\(?-?[$]?[0-9][0-9.,]*\)?(?![0-9.,]*[ \t]*%)",
    re.I,
)
_DATE = re.compile(
    r"^[ \t]*(?:[0-9]{1,4}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ \t]+[0-9]{1,2}|[0-9]{1,2}[ \t\-]+"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))",
    re.I,
)
_NUMBER = re.compile(r"^[ \t]*[0-9][0-9.,]*")
_SECTION = (
    r"(?:(?:section|article)?[ \t]*[0-9]+(?:\.[0-9]+)*\.?[ \t]+|\([a-z0-9]{1,3}\)[ \t]+|[a-z]\.[ \t]+)?"
)


@functools.lru_cache(maxsize=4096)
def _label_re(label: tuple[str, ...], tword: str) -> re.Pattern[str]:
    # words joined by nothing, a space, a hyphen or a dot ("Sub-Total", "SUBTOTAL", "Sub Total")
    parts = []
    for w in label:
        if w == "subtotal":
            parts.append(r"sub[ \t\-._]?total")
        else:
            parts.append(re.escape(w))
    body = r"[ \t\-_.]*".join(parts)
    alt = r"(?:numbers?|nos?\.?|num|#)" if tword in ("number", "no", "num") else rf"{re.escape(tword)}s?"
    opt = rf"(?:[ \t\-_.]*{alt})?" if tword else ""
    if _MID:
        return re.compile(
            rf"(?:^[ \t]*{_SECTION}|(?<=[ \t]))(?P<mid>){body}{opt}[ \t]*(?P<sep>[:.=]|-[ \t])?[ \t]*(?P<rest>.*)$",
            re.I,
        )
    return re.compile(rf"^[ \t]*{_SECTION}{body}{opt}[ \t]*(?P<sep>[:.=]|-[ \t])?[ \t]*(?P<rest>.*)$", re.I)


_MID = os.environ.get("R24_MID", "1") == "1"
_NEXT_LABEL = re.compile(r"[ \t]+[A-Za-z][A-Za-z_ ]{1,24}[ \t]*:")


def _lines(text: str) -> list[str]:
    return text.split("\n")


def label_hit(
    key: str, lines: list[str], others: frozenset[str] = frozenset()
) -> tuple[int, str, str] | None:
    """The one line whose label is the field's name, followed by a value of its type. `others`: the first words of
    the other fields' labels; a hit right after one of them is theirs ("Due Date" is not "date")."""
    ws = words(key)
    lab = label_words(ws)
    if not lab:
        return None
    t = ftype(ws)
    tword = ws[-1] if ws and ws[-1] not in lab else ""
    pat = _label_re(tuple(lab), tword)
    hits = []
    for i, line in enumerate(lines):
        m = pat.search(line) if _MID else pat.match(line)
        if not m:
            continue
        rest, sep = m.group("rest"), m.group("sep")
        before = re.findall(r"[A-Za-z]+", line[: m.start()])
        if before and before[-1].lower() in others:
            continue
        if m.start() > 0 and line[: m.start()].strip():
            if sep != ":":
                continue  # a label inside a line must be followed by ":"
            cut = _NEXT_LABEL.search(rest)
            rest = rest[: cut.start()] if cut else rest
        if not rest.strip() and i + 1 < len(lines) and sep and t != "text":
            nxt = lines[i + 1]
            if ":" in nxt[:40]:
                continue  # the next line is another label ("Agency:" then "Product:"): a blank form
            rest = nxt  # "Governing Law:" then the clause on the next line
        if re.match(r"[ \t]*(?:[\-\u2013\u2014_*]|n/?a\b|none\b|nil\b)", rest, re.I):
            continue  # a placeholder: the document writes no value either
        if t == "amount":
            ok = bool(_AMOUNT.match(rest)) and bool(re.search(r"[0-9]", rest[:24]))
            # the amount must end the line or be followed by little ("TOTAL 31,500", "Total: $5.00 USD")
            ok = ok and len(rest.strip()) <= 30
        elif t == "number":
            ok = bool(_NUMBER.match(rest)) and len(rest.strip()) <= 20
        elif t == "date":
            ok = bool(_DATE.match(rest))
        else:
            ok = bool(re.search(r"[A-Za-z0-9]{2}", rest)) and (len(lab) >= 2 or sep == ":")
            ok = ok and sep is not None
        if ok:
            hits.append((i, line.strip(), rest))
    if len(hits) != 1:
        return None  # no label, or a label printed twice (a heading and a column): not plain
    return hits[0]


# ------------------------------------------------------------------------------------------- tree helpers
def nulls(o: Any, p: str = "") -> list[str]:
    out: list[str] = []
    if isinstance(o, dict):
        for k, v in o.items():
            out += nulls(v, f"{p}.{k}" if p else k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += nulls(v, f"{p}[{i}]")
    elif o is None or (isinstance(o, str) and not o.strip()) or o == []:
        out.append(p)
    return out


def _get_parent(obj: Any, path: str) -> tuple[Any, str]:
    keys = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    for k in keys[:-1]:
        obj = obj[int(k[1:-1])] if k.startswith("[") else obj[k]
    return obj, keys[-1]


def _num(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _numval(v: Any) -> float | None:
    if _num(v):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace("Rp", "").replace("$", "").strip()
        if re.fullmatch(r"-?[0-9]{1,3}(?:\.[0-9]{3})+", s):  # 75.000 (Indonesian thousands)
            return float(s.replace(".", ""))
        if re.fullmatch(r"-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|-?[0-9]+(?:\.[0-9]+)?", s):
            return float(s.replace(",", ""))
        if re.fullmatch(r"-?[0-9]{1,3}(?:\.[0-9]{3})+", s):  # 75.000 (Indonesian thousands)
            return float(s.replace(".", ""))
    return None


_FIG = re.compile(
    r"(?<![0-9])[0-9]{1,3}(?:[,.][0-9]{3})+(?:\.[0-9]{1,2})?(?![0-9])|(?<![0-9.,])[0-9]+(?:\.[0-9]+)?"
)


def _line_numbers(line: str) -> list[float]:
    out = []
    for m in _FIG.finditer(line):
        v = _numval(m.group(0))
        if v is not None:
            out.append(v)
    return out


# ------------------------------------------------------------------------------------------------- omissions
def _firsts(parent: Any, key: str) -> frozenset[str]:
    if not isinstance(parent, dict):
        return frozenset()
    return frozenset(
        w for k in parent if k != key for w in label_words(words(str(k)))[:1] if w not in words(key)
    )


def omissions(answer: Any, text: str, only: set[str] | None = None) -> list[dict[str, Any]]:
    """The null or blank fields of `answer` that `text` plainly writes a value for. `only`: check these paths."""
    lines = _lines(text)
    out = []
    rules = set(_LABEL_ONLY.split(","))
    targets = [p for p in nulls(answer) if only is None or p in only]
    for p in targets:
        parent, last = _get_parent(answer, p)
        if last.startswith("["):
            continue  # a blank list item: no name
        in_list = bool(re.search(r"\[\d+\]\.[^.\[\]]+$", p))
        if not in_list and "label" in rules:
            hit = label_hit(last, lines, _firsts(parent, last))
            if hit is not None:
                out.append({"path": p, "rule": "label", "line": hit[0], "quote": hit[1]})
                continue
        if in_list and "sibling" in rules:
            hit2 = _sibling(answer, p, lines, text)
            if hit2 is not None:
                out.append({"path": p, "rule": "sibling", "line": hit2[0], "quote": hit2[1]})
    return out


@functools.lru_cache(maxsize=4)
def _index(text: str) -> tuple[str, list[int]]:
    low = text.lower()
    starts = [0] + [i + 1 for i, c in enumerate(low) if c == "\n"]
    return low, starts


def _row(rec: dict[str, Any], lines: list[str], text: str) -> int | None:
    """A record's row: the one line its strings of 4 characters or more, each written once in the document, share."""
    import bisect

    low, starts = _index(text)
    rows = set()
    for v in rec.values():
        if isinstance(v, str) and len(v.strip()) >= 4 and "\n" not in v:
            s = v.strip().lower()
            at = low.find(s)
            if at >= 0 and low.find(s, at + 1) < 0:
                rows.add(bisect.bisect_right(starts, at) - 1)
    return rows.pop() if len(rows) == 1 else None


def _sibling(answer: Any, p: str, lines: list[str], text: str) -> tuple[int, str] | None:
    m = re.match(r"^(.*)\[(\d+)\]\.([^.\[\]]+)$", p)
    if not m:
        return None
    lst, _ = _get_parent(answer, m.group(1) + "[0]")
    j, key = int(m.group(2)), m.group(3)
    if not isinstance(lst, list):
        return None
    near = lst[max(0, j - 6) : j] + lst[j + 1 : j + 7]  # the records around it: a list's local pattern
    have = [(i, r) for i, r in enumerate(near) if isinstance(r, dict) and _numval(r.get(key)) is not None]
    if len(have) < 3 or len(have) < 0.6 * len(near):
        return None
    on_row = rowed = 0
    for _, r in have:
        row = _row(r, lines, text)
        if row is None:
            continue
        rowed += 1
        on_row += any(abs(x - _numval(r[key])) < 1e-9 for x in _line_numbers(lines[row]))  # type: ignore[operator]
    if rowed < 3 or on_row < 2 / 3 * rowed:
        return None
    rec = lst[j]
    if not isinstance(rec, dict):
        return None
    row = _row(rec, lines, text)
    if row is None:
        return None
    held = {x for v in rec.values() for x in [_numval(v)] if x is not None}
    held |= {float(t) for v in rec.values() if isinstance(v, str) for t in re.findall(r"[0-9]+", v)}
    left = [x for x in _line_numbers(lines[row]) if x not in held and x >= 10]
    if not left:
        return None
    return row, lines[row].strip()


# ----------------------------------------------------------------------------------------------- consistency
_LINE_AMT = {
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
}
_QTY = {"qty", "quantity", "cnt", "count", "units", "quantity_ordered", "number_of_units"}
_UNIT = {"unit_price", "unitprice", "price_each", "unit_cost", "rate", "unit_rate"}
_SUBTOTAL = re.compile(r"^(sub_?total(_price|_amount)?|subtotal)$")
_TOTAL = re.compile(
    r"^(total|total_price|total_amount|grand_total|gross_amount|invoice_total|amount_due|"
    r"total_due|balance_due|schedule_total|total_paid)$"
)
_TOTAL_ORDER = (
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
_PAIRS = (("start", "end"), ("from", "to"), ("begin", "end"), ("beginning", "ending"))


def _scalars(o: Any, p: str = "", out: dict[str, Any] | None = None) -> dict[str, Any]:
    """Number-like scalars outside any list, by their key, with their paths (first one kept)."""
    out = {} if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            q = f"{p}.{k}" if p else k
            if isinstance(v, dict):
                _scalars(v, q, out)
            elif not isinstance(v, list):
                x = _numval(v)
                if x is not None and k not in out:
                    out[k] = (q, x)
    return out


def _lists(o: Any, p: str = "") -> list[tuple[str, list[dict[str, Any]]]]:
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            out += _lists(v, f"{p}.{k}" if p else k)
    elif isinstance(o, list):
        if o and sum(isinstance(x, dict) for x in o) >= 1 and all(isinstance(x, dict) for x in o):
            out.append((p, o))
        for i, v in enumerate(o):
            out += _lists(v, f"{p}[{i}]")
    return out


def _close(a: float, b: float, cents: bool = True) -> bool:
    return abs(a - b) <= max(0.011 if cents else 0.0, 0.0005 * max(abs(a), abs(b)))


_DATE_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_DATE_US = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})$")


def _date(v: Any) -> tuple[int, int, int] | None:
    if not isinstance(v, str):
        return None
    m = _DATE_ISO.match(v.strip())
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = _DATE_US.match(v.strip())
    if m:
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        return y, int(m.group(1)), int(m.group(2))
    return None


_VOUCH = os.environ.get("R24_VOUCH", "1") == "1"


def _tol(vals: list[float]) -> float:
    return max(0.011, 0.0005 * max((abs(v) for v in vals), default=0.0))


def relations(answer: Any) -> list[dict[str, Any]]:
    """The relations the field names imply, each with its parts [(path, value)] and its linear alternatives
    (coefficient per part index; the relation holds when one alternative sums to 0), or `line` (q x u = a)."""
    out: list[dict[str, Any]] = []
    sc = _scalars(answer)

    def find(rx: re.Pattern[str]) -> tuple[str, float] | None:
        got = [(k, v) for k, v in sc.items() if rx.match(k)]
        return got[0][1] if len(got) == 1 else None

    sub = find(_SUBTOTAL)
    tot = next((sc[k] for k in _TOTAL_ORDER if k in sc), None)  # "total" before "amount_due"
    tax, svc, disc = find(_TAX), find(_SERVICE), find(_DISCOUNT)
    if disc is not None:
        disc = (disc[0], abs(disc[1]))
    extras = [x for x in (tax, svc) if x is not None]
    if sub is not None and tot is not None and extras:
        parts = [sub, *extras, *([disc] if disc else []), tot]
        co = [1.0] + [1.0] * len(extras) + ([-1.0] if disc else []) + [-1.0]
        out.append(
            {
                "rule": "charges",
                "parts": parts,
                "alts": [co],
                "why": "subtotal + charges - discount is not the total",
            }
        )
    for lp, items in _lists(answer):
        if (sub or tot) and "[" not in lp and "." not in lp:  # a top-level list, not a line's sub-items
            keys = collections.Counter(
                k for r in items for k in r if k in _LINE_AMT and _numval(r[k]) is not None
            )
            if keys:
                k = max(keys, key=lambda x: (keys[x], x))
                vals = [_numval(r.get(k)) for r in items]
                if (
                    len(items) >= 2
                    and all(v is not None for v in vals)
                    and not any(isinstance(r.get(x), list) for r in items for x in r)
                ):
                    parts = [(f"{lp}[{i}].{k}", v) for i, v in enumerate(vals)]
                    n = len(parts)
                    idx = {}
                    for name, x in (("sub", sub), ("tax", tax), ("svc", svc), ("disc", disc), ("tot", tot)):
                        if x is not None:
                            idx[name] = len(parts)
                            parts.append(x)
                    alts = []

                    def alt(**c: float) -> None:
                        if all(name in idx for name in c):  # noqa: B023 (called at once)
                            v = [1.0] * n + [0.0] * (len(parts) - n)  # noqa: B023
                            for name, cf in c.items():
                                v[idx[name]] = cf  # noqa: B023
                            alts.append(v)  # noqa: B023

                    alt(sub=-1)
                    alt(sub=-1, disc=1)
                    alt(tot=-1)
                    if extras:
                        alt(tot=-1, **{nm: 1 for nm in ("tax", "svc") if nm in idx})
                        if disc:
                            alt(tot=-1, disc=-1, **{nm: 1 for nm in ("tax", "svc") if nm in idx})
                    out.append(
                        {
                            "rule": "items_sum",
                            "parts": parts,
                            "alts": alts,
                            "why": f"the {n} {k} values do not sum to the {'subtotal' if sub else 'total'}",
                        }
                    )
        for i, r in enumerate(items):
            q = next(((k, _numval(r[k])) for k in r if k in _QTY and _numval(r[k]) is not None), None)
            u = next(((k, _numval(r[k])) for k in r if k in _UNIT and _numval(r[k]) is not None), None)
            a = next(
                (
                    (k, _numval(r[k]))
                    for k in r
                    if k in _LINE_AMT and k not in _UNIT and _numval(r[k]) is not None
                ),
                None,
            )
            if q and u and a and q[1]:
                out.append(
                    {
                        "rule": "line",
                        "parts": [(f"{lp}[{i}].{x[0]}", x[1]) for x in (q, u, a)],
                        "why": "quantity x unit price is not the line amount",
                    }
                )
        pk = collections.Counter(k for r in items for k in r if re.search(r"percent|pct", k))
        for k in pk:
            vals = [_numval(r.get(k)) for r in items]
            if len(items) >= 3 and all(v is not None for v in vals):
                out.append(
                    {
                        "rule": "percent",
                        "parts": [(f"{lp}[{i}].{k}", v) for i, v in enumerate(vals)],
                        "why": f"the {k} values do not sum to 100",
                    }
                )
    return out


def _holds(rel: dict[str, Any], vals: list[float], strict: bool) -> bool:
    if rel["rule"] == "line":
        q, u, a = vals
        return _close(q * u, a)
    if rel["rule"] == "percent":
        s = sum(vals)
        return not (90 < s < 110 and abs(s - 100) > 1.5)
    t = _tol(vals)
    if any(abs(sum(c * v for c, v in zip(co, vals, strict=True))) <= t for co in rel["alts"]):
        return True
    if rel["rule"] == "charges" and not strict:
        # rounding lines and a discount written without its field: within 1%, or a total below the sum
        co = rel["alts"][0]
        want = -sum(c * v for c, v in zip(co[:-1], vals[:-1], strict=True))
        return abs(want - vals[-1]) <= 0.01 * abs(vals[-1]) or (
            len(co) == len(vals) and vals[-1] < want and not any(c < 0 for c in co[:-1])
        )
    return False


def _repairs(rel: dict[str, Any], vals: list[float], doc: set[float]) -> list[tuple[int, float]]:
    """One field changed to a number the document writes that makes the relation hold: (part, value)."""
    out = []
    if rel["rule"] == "line":
        q, u, a = vals
        for k, y in ((0, a / u if u else None), (1, a / q if q else None), (2, q * u)):
            if (
                y is not None
                and round(abs(y), 2) in doc
                and abs(y - vals[k]) > 1e-9
                and not _same_figure(y, vals[k])
            ):
                out.append((k, y))
        return out
    if rel["rule"] == "percent":
        return []
    for co in rel["alts"]:
        tot = sum(c * v for c, v in zip(co, vals, strict=True))
        for k, c in enumerate(co):
            if not c:
                continue
            y = vals[k] - tot / c
            if abs(y - vals[k]) > 1e-9 and round(abs(y), 2) in doc and not _same_figure(y, vals[k]):
                out.append((k, y))
    return out


_PLACED = os.environ.get("R24_PLACED", "1") == "1"


def _label_line(key: str, lines: list[str], others: frozenset[str] = frozenset()) -> tuple[int, str] | None:
    """The line a field's label stands on, with the next line when the label ends its line ("TOTAL :")."""
    hit = label_hit(key, lines, others)
    if hit is None:
        return None
    i, _, line = hit
    if i + 1 < len(lines) and re.search(r"[:]\s*$", line):
        line = line + " " + lines[i + 1]
    return i, line


@functools.lru_cache(maxsize=4096)
def _label_line_t(key: str, text: str, others: frozenset[str] = frozenset()) -> tuple[int, str] | None:
    """`_label_line` on a whole text, cached: a label's place does not depend on the extraction."""
    return _label_line(key, _lines(text), others)


def _placed(answer: Any, path: str, y: float, text: str) -> bool:
    """`y` stands where the document writes `path`'s value: on its label's line (a scalar) or its record's row."""
    lines = _lines(text)
    m = re.match(r"^(.*)\[(\d+)\]\.([^.\[\]]+)$", path)
    line = None
    if m:
        lst, _ = _get_parent(answer, m.group(1) + "[0]")
        rec = lst[int(m.group(2))] if isinstance(lst, list) else None
        row = _row(rec, lines, text) if isinstance(rec, dict) else None
        line = lines[row] if row is not None else None
    else:
        hit = _label_line_t(path.rsplit(".", 1)[-1], text)
        line = hit[1] if hit else None
    return line is not None and any(abs(abs(x) - abs(y)) <= 0.011 for x in _line_numbers(line))


def _same_figure(a: float, b: float) -> bool:
    return any(abs(abs(a) * f - abs(b)) <= 0.011 * max(1, f) for f in (1000.0, 0.001))


@functools.lru_cache(maxsize=4)
def doc_numbers(text: str) -> set[float]:
    return {round(abs(x), 2) for line in _lines(text) for x in _line_numbers(line)}


def consistency(answer: Any, which: set[str] | None = None, text: str | None = None) -> list[dict[str, Any]]:
    """Failed relations. With `text` (vouched): only those that one field changed to a number the document
    writes would satisfy - the document adds up, the extraction does not; the fields that repair it are named."""
    which = which or {"items_sum", "charges", "line", "dates", "percent"}
    out: list[dict[str, Any]] = []
    doc = doc_numbers(text) if text is not None else None
    for rel in relations(answer):
        if rel["rule"] not in which:
            continue
        vals = [v for _, v in rel["parts"]]
        if _holds(rel, vals, strict=doc is not None):
            continue
        paths = [p for p, _ in rel["parts"]]
        if doc is None:
            out.append({"rule": rel["rule"], "paths": paths, "why": rel["why"]})
            continue
        fix = _repairs(rel, vals, doc)
        if _PLACED:
            fix = [(k, y) for k, y in fix if _placed(answer, paths[k], y, text)]  # type: ignore[arg-type]
        if not fix:
            continue
        culprits = sorted({paths[k] for k, _ in fix})
        shown = list(dict.fromkeys(f"{paths[k]} = {y:g}" for k, y in fix))[:3]
        out.append(
            {
                "rule": rel["rule"],
                "paths": culprits,
                "why": rel["why"] + ", though the document's " + "; ".join(shown) + " would make it hold",
            }
        )
    if "dates" in which and doc is None:
        for p, d in _date_pairs(answer):
            out.append({"rule": "dates", "paths": p, "why": d})
    return out


def _date_pairs(o: Any, p: str = "") -> list[tuple[list[str], str]]:
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, dict | list):
                out += _date_pairs(v, f"{p}.{k}" if p else k)
        for a, b in _PAIRS:
            for k in o:
                ws = words(k)
                if a not in ws:
                    continue
                k2 = "_".join(b if w == a else w for w in ws)
                other = next((x for x in o if "_".join(words(x)) == k2), None)
                if other is None:
                    continue
                d1, d2 = _date(o[k]), _date(o[other])
                if d1 and d2 and d1 > d2:
                    q = f"{p}." if p else ""
                    out.append(([q + k, q + other], f"{k} {o[k]} is after {other} {o[other]}"))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += _date_pairs(v, f"{p}[{i}]")
    return out


# ------------------------------------------------------------------------------------------------ labelbind
def _flatv(v: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(v).lower())


def _on_line(v: Any, line: str) -> bool:
    if _num(v):
        return any(abs(abs(y) - abs(float(v))) <= 0.011 for y in _line_numbers(line))
    f = _flatv(v)
    return bool(f) and f in _flatv(line)


def _top_scalars(
    o: Any, p: str = "", out: dict[str, tuple[str, Any]] | None = None
) -> dict[str, tuple[str, Any]]:
    out = {} if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            q = f"{p}.{k}" if p else str(k)
            if isinstance(v, dict):
                _top_scalars(v, q, out)
            elif v is not None and not isinstance(v, list | bool) and str(v).strip():
                out[q] = (str(k), v)
    return out


def labelbind(answer: Any, text: str) -> list[dict[str, Any]]:
    """A field outside any list whose own label's line writes another value, while its value stands on the label
    line of another field of the extraction ("total" holding the number printed after "Sub Total")."""
    sc = _top_scalars(answer)
    keys = {k for k, _ in sc.values()}
    firsts = {
        k: frozenset(w for o in keys if o != k for w in label_words(words(o))[:1] if w not in words(k))
        for k in keys
    }
    hits = {q: h for q, (k, _) in sc.items() for h in [_label_line_t(k, text, firsts[k])] if h is not None}
    out = []
    for q, (_, v) in sc.items():
        if q not in hits or _on_line(v, hits[q][1]):
            continue
        others = [o for o in hits if o != q and hits[o][1] != hits[q][1] and _on_line(v, hits[o][1])]
        if others:
            out.append(
                {
                    "rule": "labelbind",
                    "paths": [q],
                    "why": f"{q} holds {v}, which the document writes "
                    f'after the label of {others[0]} ("{hits[others[0]][1].strip()[:60]}"), not after its own '
                    f'("{hits[q][1].strip()[:60]}")',
                }
            )
    return out


# ------------------------------------------------------------------------------------------------- patches
def _patch() -> None:
    import figured.grounding as G
    from figured.agents.monitor import Finding, ValueCheck

    orig = G._extraction

    def _extraction(answer: Any, monitor: Any, opts: Any, rows: bool = False, near: bool = False) -> Any:
        rep = orig(answer, monitor, opts, rows, near)
        text = "\n".join(raw for ref, raw in rep.given if not ref.startswith("user"))
        if "omit" in ON:
            for o in omissions(answer, text):
                why = f'the document writes "{o["quote"][:80]}" but {o["path"]} is empty'
                rep.checks.append(ValueCheck(0, "text", "", "field", "unsourced", None, "omitted", why))
                rep.paths.append(o["path"])
                rep.findings.append(Finding("omitted", "warn", 0, why, "text"))
        if "consist" in ON:
            for c in consistency(answer, text=text if _VOUCH else None):
                why = c["why"]
                rep.checks.append(
                    ValueCheck(0, "text", "", "relation", "unsourced", None, "inconsistent", why)
                )
                rep.paths.append(c["paths"][-1])
                rep.findings.append(Finding("inconsistent", "warn", 0, why, "text"))
        if "bind" in ON:  # labelbind: the field's sourced check becomes unsourced, how "misbound"
            for c in labelbind(answer, text):
                p = c["paths"][0]
                for i, q in enumerate(rep.paths):
                    if q == p and rep.checks[i].status == "sourced":
                        old = rep.checks[i]
                        rep.checks[i] = ValueCheck(
                            old.step,
                            old.where,
                            old.value,
                            old.kind,
                            "unsourced",
                            old.source,
                            "misbound",
                            c["why"],
                        )
        return rep

    G._extraction = _extraction


if ON:
    _patch()


# ------------------------------------------------------------------------------------------------- data
def _recs(name: str) -> list[dict[str, Any]]:
    import extractbench_long_suite as el

    if name == "cord":
        import cord_suite as m

        return m.records("dev")
    if name == "vrdu":
        import vrdu_suite as m

        return m.records("dev")
    if name == "cuad":
        import cuad_suite as m

        recs = m.records("dev")
        # CUAD's 41 categories: a category with no answer is out of the gold; the schema puts it back as null
        return recs
    if name == "fatura":
        import fatura_suite as m

        return m.records("dev")
    if name == "short":
        import extractbench_suite as eb

        return eb.records("dev")
    return el.records("dev")


def _pattern(p: str) -> str:
    return re.sub(r"\[\d+\]", "[]", p)


def schema_keys(recs: list[dict[str, Any]]) -> dict[tuple[str, str], set[str]]:
    """Per (schema, dict path pattern), every key a dev document of the schema uses there."""
    keys: dict[tuple[str, str], set[str]] = collections.defaultdict(set)

    def walk(o: Any, p: str, s: str) -> None:
        if isinstance(o, dict):
            keys[s, _pattern(p)].update(o)
            for k, v in o.items():
                walk(v, f"{p}.{k}" if p else k, s)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{p}[{i}]", s)

    for r in recs:
        walk(r["expected"], "", r.get("schema", ""))
    return keys


def filled(o: Any, keys: dict[tuple[str, str], set[str]], s: str, p: str = "") -> Any:
    if isinstance(o, dict):
        d = {k: filled(v, keys, s, f"{p}.{k}" if p else k) for k, v in o.items()}
        for k in sorted(keys.get((s, _pattern(p)), ())):
            d.setdefault(k, None)
        return d
    if isinstance(o, list):
        return [filled(v, keys, s, f"{p}[{i}]") for i, v in enumerate(o)]
    return o


def _set(obj: Any, path: str, value: Any) -> None:
    parent, last = _get_parent(obj, path)
    if last.startswith("["):
        parent[int(last[1:-1])] = value
    else:
        parent[last] = value


def _gold_leaves(o: Any, p: str = "") -> list[tuple[str, Any]]:
    """Every non-null field value with a key: scalars, and whole lists of strings (CUAD's clause lists)."""
    out: list[tuple[str, Any]] = []
    if isinstance(o, dict):
        for k, v in o.items():
            q = f"{p}.{k}" if p else k
            if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
                out.append((q, v))
            elif isinstance(v, dict | list):
                out += _gold_leaves(v, q)
            elif v is not None and not isinstance(v, bool) and str(v).strip():
                out.append((q, v))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += _gold_leaves(v, f"{p}[{i}]")
    return out


def _omit_one(args: tuple[str, int, dict[tuple[str, str], set[str]]]) -> dict[str, Any]:
    name, i, keys = args
    r = _recs(name)[i]
    s = r.get("schema", "")
    gold = filled(json.loads(json.dumps(r["expected"])), keys, s)
    fa = omissions(gold, r["text"])
    nul = nulls(gold)
    rec = []
    leaves = _gold_leaves(r["expected"])
    if len(leaves) > 400:  # a long list: a deterministic sample of 400 fields
        leaves = sorted(leaves, key=lambda x: hashlib.sha256(f"{r['id']}|{x[0]}".encode()).digest())[:400]
    for p, _ in leaves:
        obj = json.loads(json.dumps(gold))
        _set(obj, p, None)
        got = omissions(obj, r["text"], only={p})
        rec.append(
            {
                "path": p,
                "list": bool(re.search(r"\[\d+\]\.", p)),
                "hit": bool(got),
                "rule": got[0]["rule"] if got else "",
            }
        )
    return {"id": r["id"], "nulls": len(nul), "false": fa, "recall": rec}


def _consist_one(args: tuple[str, int]) -> dict[str, Any]:
    name, i = args
    r = _recs(name)[i]
    gold = r["expected"]
    text = r["text"] if _VOUCH else None
    g = consistency(gold, text=text)
    lb = labelbind(gold, r["text"])
    swaps = []
    for a_, b_ in (
        ("sub_total", "total"),
        ("date", "due_date"),
        ("subtotal_price", "total_price"),
        ("flight_from", "flight_to"),
    ):
        pa = next((q for q, (k, _) in _top_scalars(gold).items() if k == a_), None)
        pb = next((q for q, (k, _) in _top_scalars(gold).items() if k == b_), None)
        if pa and pb:
            obj = json.loads(json.dumps(gold))
            va, vb = _get_parent(gold, pa), _get_parent(gold, pb)
            x, y = va[0][va[1]], vb[0][vb[1]]
            if x == y:
                continue
            _set(obj, pa, y)
            _set(obj, pb, x)
            got_lb = {q for c in labelbind(obj, r["text"]) for q in c["paths"]} - {
                q for c in lb for q in c["paths"]
            }
            got_c = consistency(obj, text=text)
            swaps.append(
                {
                    "pair": f"{a_}/{b_}",
                    "labelbind": bool(got_lb & {pa, pb}),
                    "consist": any(c not in g for c in got_c),
                }
            )
    nums = sorted({x for line in _lines(r["text"]) for x in _line_numbers(line)})
    cor = []
    nleaves = [(p, v) for p, v in _gold_leaves(gold) if not isinstance(v, list) and _numval(v) is not None]
    if len(nleaves) > 300:  # a long list: a deterministic sample of 300 numbers
        nleaves = sorted(nleaves, key=lambda t: hashlib.sha256(f"{r['id']}|{t[0]}".encode()).digest())[:300]
    for p, v in nleaves:
        x = _numval(v)
        others = [y for y in nums if abs(y - x) > 1e-9 and y != 0]
        if not others:
            continue
        h = int(hashlib.sha256(f"{r['id']}|{p}".encode()).hexdigest(), 16)
        y = others[h % len(others)]
        obj = json.loads(json.dumps(gold))
        _set(obj, p, int(y) if float(y).is_integer() and isinstance(v, int) else y)
        got = consistency(obj, text=text)
        new = [c for c in got if c not in g]
        lbn = [c for c in labelbind(obj, r["text"]) if c not in lb and p in c["paths"]]
        rel_paths = {q for rel in relations(gold) for q, _ in rel["parts"]}
        cor.append(
            {
                "path": p,
                "field": _pattern(p),
                "covered": p in rel_paths,
                "caught": bool(new),
                "at": any(p in c["paths"] for c in new),
                "lb": bool(lbn),
            }
        )
    # relations that hold on gold: what the rule could check here
    return {"id": r["id"], "gold": g, "corr": cor, "lb_gold": lb, "swaps": swaps}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["omit", "consist", "patched"])
    ap.add_argument("mode", choices=["cord", "vrdu", "cuad", "short", "long", "fatura"])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json")
    a = ap.parse_args()
    recs = _recs(a.mode)
    pct = lambda x, y: round(100 * x / y, 2) if y else 0.0  # noqa: E731
    if a.what == "patched":
        from figured import ground

        # through ground(): gold with the schema's keys filled as null, the first 200 documents
        keys = schema_keys(recs)
        reps = [ground(filled(r["expected"], keys, r.get("schema", "")), [r["text"]]) for r in recs[:200]]
        hows = collections.Counter(
            c.how for rep in reps for c in rep.checks if c.how in ("omitted", "inconsistent")
        )
        print(
            json.dumps(
                {
                    "on": sorted(ON),
                    "documents": len(reps),
                    "not_ok": sum(not rep.ok for rep in reps),
                    "added": hows,
                }
            )
        )
        example = next((rep for rep in reps if any(c.how == "omitted" for c in rep.checks)), None)
        if example is not None:
            print(example.explain().splitlines()[-1])
        return
    with ProcessPoolExecutor(min(a.jobs, 4)) as pool:
        if a.what == "omit":
            keys = schema_keys(recs)
            if a.mode == "cuad":
                import cuad_suite as cu

                cats = {
                    cu._key(q["id"].split("__")[-1]) for d in cu._data() for q in d["paragraphs"][0]["qas"]
                }
                keys["contract", ""] = cats
            outs = list(pool.map(_omit_one, [(a.mode, i, keys) for i in range(len(recs))], chunksize=4))
            rows = [x for o in outs for x in o["recall"]]
            fl = [f for o in outs for f in o["false"]]
            res = {
                "mode": a.mode,
                "documents": len(outs),
                "recall_all": pct(sum(x["hit"] for x in rows), len(rows)),
                "fields": len(rows),
                "recall_scalar": pct(
                    sum(x["hit"] for x in rows if not x["list"]), sum(not x["list"] for x in rows)
                ),
                "recall_in_list": pct(sum(x["hit"] for x in rows if x["list"]), sum(x["list"] for x in rows)),
                "recall_by_rule": collections.Counter(x["rule"] for x in rows if x["hit"]),
                "null_fields_on_gold": sum(o["nulls"] for o in outs),
                "false_alarms": len(fl),
                "false_alarm_rate_of_nulls": pct(len(fl), sum(o["nulls"] for o in outs)),
                "docs_with_false_alarm": sum(bool(o["false"]) for o in outs),
                "false_by_rule": collections.Counter(f["rule"] for f in fl),
                "recall_by_field": {
                    k: f"{sum(x['hit'] for x in rows if _pattern(x['path']) == k)}/"
                    f"{sum(_pattern(x['path']) == k for x in rows)}"
                    for k, _ in collections.Counter(
                        _pattern(x["path"]) for x in rows if x["hit"]
                    ).most_common(15)
                },
                "false_examples": [{"id": o["id"], **f} for o in outs for f in o["false"]][:25],
            }
        else:
            outs = list(pool.map(_consist_one, [(a.mode, i) for i in range(len(recs))], chunksize=4))
            cor = [x for o in outs for x in o["corr"]]
            res = {
                "mode": a.mode,
                "documents": len(outs),
                "docs_flagged_on_gold": sum(bool(o["gold"]) for o in outs),
                "gold_flags_by_rule": collections.Counter(c["rule"] for o in outs for c in o["gold"]),
                "corruptions": len(cor),
                "caught": pct(sum(x["caught"] for x in cor), len(cor)),
                "caught_at_field": pct(sum(x["at"] for x in cor), len(cor)),
                "covered": sum(x["covered"] for x in cor),
                "caught_of_covered": pct(
                    sum(x["caught"] for x in cor if x["covered"]), sum(x["covered"] for x in cor)
                ),
                "docs_clean_gold": sum(not o["gold"] for o in outs),
                "caught_on_clean_docs": pct(
                    sum(x["caught"] for o in outs if not o["gold"] for x in o["corr"]),
                    sum(len(o["corr"]) for o in outs if not o["gold"]),
                ),
                "by_field": {
                    k: f"{sum(x['caught'] for x in cor if x['field'] == k)}/{n}"
                    for k, n in collections.Counter(x["field"] for x in cor).most_common(14)
                },
                "labelbind_docs_flagged_on_gold": sum(bool(o["lb_gold"]) for o in outs),
                "labelbind_caught": pct(sum(x["lb"] for x in cor), len(cor)),
                "either_caught": pct(sum(x["lb"] or x["caught"] for x in cor), len(cor)),
                "swaps": {
                    k: {
                        "n": sum(1 for o in outs for x in o["swaps"] if x["pair"] == k),
                        "labelbind": sum(x["labelbind"] for o in outs for x in o["swaps"] if x["pair"] == k),
                        "consist": sum(x["consist"] for o in outs for x in o["swaps"] if x["pair"] == k),
                    }
                    for k in sorted({x["pair"] for o in outs for x in o["swaps"]})
                },
                "labelbind_gold_examples": [{"id": o["id"], **c} for o in outs for c in o["lb_gold"]][:12],
                "gold_examples": [
                    {"id": o["id"], **c, "paths": c["paths"][-3:]} for o in outs for c in o["gold"]
                ][:20],
            }
    print(json.dumps(res, indent=1, default=str))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": res, "outs": outs}, default=str))


if __name__ == "__main__":
    main()
