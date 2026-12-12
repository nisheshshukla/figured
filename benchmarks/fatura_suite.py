"""Round 24 candidate: `ground` on whole invoice extractions from FATURA (Limam et al., 2023, arXiv 2311.11856).

FATURA (zenodo.org/records/10371464, CC-BY-4.0, not gated): 10,000 synthetic invoice images from 50 layout
templates (200 each), with each field's text and box, and the page's OCR text. Only
`invoices_dataset_final/Annotations/Original_Format/*.json` inside `benchmarks/data/fatura2/FATURA2.zip` is read
(the images never are).

- Text: the annotation's `OTHER.text`, the page as OCR read it (it has OCR slips the field texts lack: "Solubons"
  for "Solutions", "O" for "0").
- Gold: one flat record with the same 18 keys for every invoice; a key the template does not print is null (the
  omission test's ground truth: those nulls are correct, any other null is an omission). Each field's annotated
  text loses its printed label ("Invoice Date: ", "TOTAL : ", "Bill to:"); amounts are the last number in the
  text (float); dates, ids and names stay the string written, whitespace collapsed. The buyer, bill-to and
  ship-to blocks give a name (first line), an address (the next two lines), a phone and an email. Fields that
  are constant across a template's 200 invoices (title, note, GSTINs, conditions) are left out, and so are
  SELLER_NAME and SELLER_SITE: their annotated text is never on the page in the templates checked (the page
  prints the template's own company, "Vijaya Traders Private Limited", where the annotation says
  "Fernandez PLC"), so a gold value would be a gold error.
- Split: by template, so no layout is in both halves: id = the template name ("Template17"); held when the
  first byte of sha256(id) is odd, dev when even. Held is read only with --held, once, after the round.
- Measures: `extractbench_long_suite`'s gold and `digit` corruptions with the substring baseline; plus
  `omit` (each non-null field set to null, a third of them per call, j mod 3: caught when the report flags that
  path, or any finding names it) and `swap` (sub_total with total, date with due_date, both written in the
  document: a substring check passes every one by construction).
- Self-consistency in the gold itself is counted, not scored: FATURA's amounts are drawn at random per invoice,
  so sub_total + tax - discount = total holds on almost none, and the due date often precedes the invoice date.

    PYTHONPATH=src .venv/bin/python benchmarks/fatura_suite.py --parse-only   # counts, figured not imported
    PYTHONPATH=src .venv/bin/python benchmarks/fatura_suite.py --jobs 4       # dev half
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ZIP = HERE / "data" / "fatura2" / "FATURA2.zip"
PREFIX = "invoices_dataset_final/Annotations/Original_Format/"

sys.path.insert(0, str(HERE))
import extractbench_long_suite as el  # noqa: E402

eb = el.eb
KEYS = (
    "invoice_number", "date", "due_date", "po_number",
    "seller_address", "seller_email",
    "buyer_name", "buyer_address", "buyer_phone", "buyer_email",
    "bill_to_name", "ship_to_name",
    "sub_total", "tax_rate", "tax", "discount", "total", "amount_due",
)  # fmt: skip
_NUM = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?")
_DATE = re.compile(r"[0-9]{1,2}-[A-Z][a-z]{2}-[0-9]{4}")
_LABEL = re.compile(r"^\s*(?:[A-Za-z_]+(?: [A-Za-z_]+)?\s*:|BILL_TO:|SHIP_TO:)\s*")
_PHONE = re.compile(r"\+?\(?[0-9]{1,4}\)?[0-9][0-9 ()-]{5,}[0-9]")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def half(doc_id: str) -> str:
    return "dev" if hashlib.sha256(doc_id.encode()).digest()[0] % 2 == 0 else "held"


def _ws(s: str) -> str:
    return " ".join(s.split())


def _amount(s: str) -> float | None:
    m = _NUM.findall(s.split(":")[-1])
    return float(m[-1].replace(",", "")) if m else None


def _party(text: str, out: dict[str, Any], who: str, full: bool) -> None:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if lines and re.fullmatch(r"(?:BILL_TO|SHIP_TO):", lines[0]):
        lines = lines[1:]
    if not lines:
        return
    out[f"{who}_name"] = _ws(_LABEL.sub("", lines[0])) or None
    if not full:
        return
    rest = [ln for ln in lines[1:] if not re.match(r"(?:Tel|Email|Site)\s*:", ln)]
    out[f"{who}_address"] = _ws(" ".join(rest[:2])) or None
    for ln in lines[1:]:
        if ln.startswith("Tel") and (m := _PHONE.search(ln)):
            out[f"{who}_phone"] = m.group(0)
        if ln.startswith("Email") and (m := _EMAIL.search(ln)):
            out[f"{who}_email"] = m.group(0)


def gold(d: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = dict.fromkeys(KEYS)

    def t(k: str) -> str | None:
        v = d.get(k)
        return (
            v["text"]
            if isinstance(v, dict) and isinstance(v.get("text"), str) and v["text"].strip()
            else None
        )

    if s := t("NUMBER"):
        out["invoice_number"] = _ws(re.sub(r"^\s*(?:INVOICE|Invoice)\s*(?:#|ID|[A-Za-z]+)\s*", "", s)) or None
    for k, key in (("DATE", "date"), ("DUE_DATE", "due_date")):
        if (s := t(k)) and (m := _DATE.search(s)):
            out[key] = m.group(0)
    if s := t("PO_NUMBER"):
        out["po_number"] = _ws(s.split(":", 1)[-1]) or None
    if s := t("SELLER_ADDRESS"):
        out["seller_address"] = _ws(_LABEL.sub("", s)) or None
    if (s := t("SELLER_EMAIL")) and (m := _EMAIL.search(s)):
        out["seller_email"] = m.group(0)
    if s := t("BUYER"):
        _party(s, out, "buyer", True)
    if s := t("BILL_TO"):
        _party(s, out, "bill_to", False)
    if s := t("SEND_TO"):
        _party(s, out, "ship_to", False)
    for k, key in (
        ("SUB_TOTAL", "sub_total"),
        ("TOTAL", "total"),
        ("AMOUNT_DUE", "amount_due"),
        ("DISCOUNT", "discount"),
    ):
        if s := t(k):
            out[key] = _amount(s)
    if s := t("TAX"):
        out["tax"] = _amount(s)
        if m := re.search(r"\(([0-9.]+)%\)", s):
            out["tax_rate"] = float(m.group(1))
    return out


@functools.lru_cache(maxsize=1)
def _all() -> list[dict[str, Any]]:
    out = []
    with zipfile.ZipFile(ZIP) as z:
        for n in sorted(z.namelist()):
            if not (n.startswith(PREFIX) and n.endswith(".json")):
                continue
            d = json.loads(z.read(n))
            name = n[len(PREFIX) : -len(".json")]
            out.append(
                {
                    "id": name,
                    "split": name.split("_")[0],
                    "schema": "invoice",
                    "text": d["OTHER"]["text"],
                    "expected": gold(d),
                    "policy": {},
                }
            )
    return out


@functools.lru_cache(maxsize=4)
def records(which: str) -> list[dict[str, Any]]:
    return [r for r in _all() if half(r["split"]) == which]


# the long suite's corruptions read their string pools from its `records`: point them at the invoices
el.records = records  # type: ignore[assignment]


def _date(s: Any) -> dt.date | None:
    try:
        return dt.datetime.strptime(s, "%d-%b-%Y").date() if isinstance(s, str) else None
    except ValueError:
        return None


def counts(recs: list[dict[str, Any]]) -> dict[str, Any]:
    exp = [r["expected"] for r in recs]
    with_totals = [e for e in exp if e["sub_total"] is not None and e["total"] is not None]
    consistent = sum(
        abs(e["sub_total"] + (e["tax"] or 0) - (e["discount"] or 0) - e["total"]) < 0.015 for e in with_totals
    )
    both_dates = [
        (_date(e["date"]), _date(e["due_date"])) for e in exp if _date(e["date"]) and _date(e["due_date"])
    ]
    table = sum(
        bool(re.search(r"(?i)\b(?:qty|quantity)\b", r["text"])) and r["expected"]["total"] is not None
        for r in recs
    )
    return {
        "documents": len(recs),
        "templates": len({r["split"] for r in recs}),
        "fields": len(recs) * len(KEYS),
        "gold_null": sum(v is None for e in exp for v in e.values()),
        "gold_non_null": sum(v is not None for e in exp for v in e.values()),
        "null_by_key": {k: sum(e[k] is None for e in exp) for k in KEYS},
        "docs_with_sub_total_and_total": len(with_totals),
        "docs_sub_plus_tax_minus_discount_eq_total": consistent,
        "docs_with_item_table_in_text_and_total": table,
        "docs_with_both_dates": len(both_dates),
        "docs_due_before_issue": sum(b < a for a, b in both_dates),
        "gold_value_not_substring": sum(
            not el.substring(v, r["text"]) for r in recs for _, v in eb.leaves(r["expected"])
        ),
    }


def _flags(rep: Any) -> tuple[set[str], str]:
    return el._flagged(rep), " ".join(str(f) for f in getattr(rep, "findings", []) or [])


def replay(r: dict[str, Any], which: str) -> dict[str, Any]:
    from figured import ground

    out = el.replay(r, which, ground)
    by = {x["path"]: x for x in out["rows"]}
    e = r["expected"]
    present = [k for k in KEYS if e[k] is not None]
    for j in range(3):
        group = [k for i, k in enumerate(present) if i % 3 == j]
        if not group:
            continue
        obj = {k: (None if k in group else v) for k, v in e.items()}
        f, text = _flags(ground(obj, [r["text"]]))
        for k in group:
            by[k]["omit"] = k in f or k in text
    for a, b in (("sub_total", "total"), ("date", "due_date")):
        if e[a] is not None and e[b] is not None and e[a] != e[b]:
            obj = dict(e)
            obj[a], obj[b] = e[b], e[a]
            f, _ = _flags(ground(obj, [r["text"]]))
            by[a]["swap"], by[b]["swap"] = a in f, b in f
    return out


def summarize(outs: list[dict[str, Any]]) -> dict[str, Any]:
    pct = lambda a, b: round(100 * a / b, 2) if b else 0.0  # noqa: E731
    res = el.summarize(outs)
    rows = [x for o in outs for x in o["rows"]]
    om = [x for x in rows if "omit" in x]
    sw = [x for x in rows if "swap" in x]
    res["omit"] = {"fields": len(om), "caught": pct(sum(x["omit"] for x in om), len(om))}
    res["swap"] = {
        "fields": len(sw),
        "caught": pct(sum(x["swap"] for x in sw), len(sw)),
        "substring_caught": 0.0,
    }
    for k in ("all", "number", "string"):
        res[k].pop("shifts", None)
        res[k].pop("shift_caught", None)
    return res


def _work(which: str, i: int) -> dict[str, Any]:
    return replay(records(which)[i], which)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="score only the first N documents")
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    recs = records(which)
    if a.parse_only:
        print(json.dumps({"split": which, **counts(recs)}, indent=1))
        return
    sys.path.insert(0, str(ROOT / "src"))
    n = min(len(recs), a.limit) if a.limit else len(recs)
    if a.jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(min(a.jobs, 4)) as pool:
            outs = list(pool.map(_work, [which] * n, range(n), chunksize=16))
    else:
        outs = [_work(which, i) for i in range(n)]
    out = {"split": which, **summarize(outs)}
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
