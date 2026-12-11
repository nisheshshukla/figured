"""Round 21 candidate: `ground` on whole form extractions from VRDU (Wang et al., KDD 2023, arXiv 2211.15421).

VRDU (github.com/google-research-datasets/vrdu, released by Google Research under CC-BY-4.0, not gated): two
corpora of US government filings with their OCR text and human span annotations.

- Ad-buy forms (FCC political ad invoices and orders, 641 documents): nine top-level fields (advertiser, agency,
  contract_num, flight_from, flight_to, gross_amount, product, property, tv_address) and a list of line items
  (channel, program_desc, program_start_date, program_end_date, sub_amount), dozens of layouts.
- Registration forms (DOJ FARA filings, 1,915 documents): six flat fields (file_date, foreign_principle_name,
  registrant_name, registration_num, signer_name, signer_title), three layouts.

Only `filename`, `ocr.text` and `annotations` of `benchmarks/data/vrdu/{corpus}/dataset.jsonl.gz` are read (the
PDFs are never fetched).

- Text: `ocr.text`, unchanged (the OCR's reading order, one line per OCR line).
- Gold: every annotation is a span of `ocr.text` (checked: no segment differs from its mention). A field mentioned
  more than once takes its most frequent mention, ties to the longest. Whitespace inside a value (a multi-line
  address) is collapsed to one space, as an extraction would write it. Line items become `line_items`, in the
  order of their first character in the text. A price field (`gross_amount`, `sub_amount`) that is a plain
  amount ("$5,625.00", "1,200", "-350.00") is that number (float if it has a decimal point); every other value,
  IDs and dates included, stays the string written.
- Split: id = "{corpus}/{filename}"; held when the first byte of sha256(id) is odd, dev when even. Held is read
  only with --held, once, at the end of the round that uses it.
- Corruptions and scoring: `extractbench_long_suite`'s, unchanged (`digit`, `shift`, the substring baseline);
  the string pool is the same field from other documents of the same corpus.

    .venv/bin/python -I benchmarks/vrdu_suite.py --jobs 6
"""

from __future__ import annotations

import argparse
import collections
import functools
import gzip
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "vrdu"
CORPORA = {"ad-buy-form": "ad-buy", "registration-form": "registration"}
PRICES = ("gross_amount", "sub_amount")
ITEM_ORDER = ("channel", "program_desc", "program_start_date", "program_end_date", "sub_amount")
_PRICE = re.compile(r"(-?)\$?\s*(-?)([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(\.[0-9]+)?")

sys.path.insert(0, str(HERE))
import extractbench_long_suite as el  # noqa: E402


def half(doc_id: str) -> str:
    return "dev" if hashlib.sha256(doc_id.encode()).digest()[0] % 2 == 0 else "held"


def _clean(s: str) -> str:
    return " ".join(s.split())


def _value(name: str, s: str) -> Any:
    if name in PRICES:
        m = _PRICE.fullmatch(s)
        if m:
            sign = "-" if (m.group(1) or m.group(2)) else ""
            whole = m.group(3).replace(",", "")
            return float(sign + whole + m.group(4)) if m.group(4) else int(sign + whole)
    return s


def _pick(mentions: list[Any]) -> tuple[str, int] | None:
    """The most frequent mention (ties to the longest), and where its first copy starts in the text."""
    texts = [(_clean(m[0]), m[2][0][0] if m[2] else 0) for m in mentions if _clean(m[0])]
    if not texts:
        return None
    count = collections.Counter(t for t, _ in texts)
    best = max(count, key=lambda t: (count[t], len(t)))
    return best, min(at for t, at in texts if t == best)


def _expected(annotations: list[Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    items: list[tuple[int, dict[str, Any]]] = []
    for name, mentions in annotations:
        if isinstance(name, list):
            for group in mentions:
                item: dict[str, Any] = {}
                first = None
                for n, m in zip(name, group, strict=True):
                    got = _pick([m])
                    if got is None:
                        continue
                    item[n] = _value(n, got[0])
                    first = got[1] if first is None else min(first, got[1])
                if item:
                    order = {k: i for i, k in enumerate(ITEM_ORDER)}
                    items.append(
                        (first or 0, dict(sorted(item.items(), key=lambda kv: order.get(kv[0], 99))))
                    )
        else:
            got = _pick(mentions)
            if got is not None:
                out[name] = _value(name, got[0])
    out = dict(sorted(out.items()))
    if items:
        out["line_items"] = [it for _, it in sorted(items, key=lambda x: x[0])]
    return out


@functools.lru_cache(maxsize=4)
def records(which: str) -> list[dict[str, Any]]:
    out = []
    for corpus, schema in CORPORA.items():
        with gzip.open(DATA / corpus / "dataset.jsonl.gz", "rt") as f:
            for line in f:
                r = json.loads(line)
                doc_id = f"{corpus}/{r['filename']}"
                if half(doc_id) != which:
                    continue
                expected = _expected(r["annotations"])
                if not expected:
                    continue
                out.append(
                    {
                        "id": doc_id,
                        "split": schema,
                        "schema": schema,
                        "text": r["ocr"]["text"],
                        "expected": expected,
                        "policy": {},
                    }
                )
    return out


# the long suite's corruptions read their string pools from its `records`: point them at the forms
el.records = records  # type: ignore[assignment]


def _ground(rows: bool, near: bool) -> Any:
    from figured import ground

    kw = {k: True for k, on in (("rows", rows), ("near", near)) if on}
    return functools.partial(ground, **kw) if kw else ground


def _work(which: str, i: int, rows: bool, near: bool) -> dict[str, Any]:
    return el.replay(records(which)[i], which, _ground(rows, near))


def score(which: str = "dev", jobs: int = 1, rows: bool = False, near: bool = False) -> dict[str, Any]:
    recs = records(which)
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(jobs) as pool:
            outs = list(
                pool.map(
                    _work,
                    [which] * len(recs),
                    range(len(recs)),
                    [rows] * len(recs),
                    [near] * len(recs),
                    chunksize=8,
                )
            )
    else:
        outs = [_work(which, i, rows, near) for i in range(len(recs))]
    res: dict[str, Any] = {"split": which, **el.summarize(outs)}
    res["by_corpus"] = {}
    for schema in CORPORA.values():
        part = [o for o in outs if o["split"] == schema]
        s = el.summarize(part)
        s.pop("worst", None)
        res["by_corpus"][schema] = s
    return res


def _counts(recs: list[dict[str, Any]]) -> dict[str, Any]:
    leaves = [x for r in recs for x in el.eb.leaves(r["expected"])]
    return {
        "documents": len(recs),
        "leaves": len(leaves),
        "numbers": sum(not isinstance(v, str) for _, v in leaves),
        "lists_of_records": sum(len(el._lists(r["expected"])) for r in recs),
        "line_items": sum(len(r["expected"].get("line_items", [])) for r in recs),
        "substring_gold_flagged": sum(
            not el.substring(v, r["text"]) for r in recs for _, v in el.eb.leaves(r["expected"])
        ),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    ap.add_argument("--json")
    ap.add_argument("--rows", action="store_true", help="check with ground(..., rows=True)")
    ap.add_argument("--near", action="store_true", help="check with ground(..., near=True)")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    sys.path.insert(0, str(ROOT / "src"))
    if a.parse_only:
        recs = records(which)
        out = {"all": _counts(recs)}
        for schema in CORPORA.values():
            out[schema] = _counts([r for r in recs if r["schema"] == schema])
        print(json.dumps(out, indent=1))
        return
    out = score(which, jobs=a.jobs, rows=a.rows, near=a.near)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
