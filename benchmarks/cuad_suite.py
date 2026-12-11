"""Round 22 candidate: `ground` on whole contract extractions from CUAD (Hendrycks et al., NeurIPS 2021,
arXiv 2103.06268).

CUAD v1 (the Atticus Project; github.com/TheAtticusProject/cuad `data.zip`, also Zenodo record 4595826, CC-BY-4.0,
not gated): 510 commercial contracts from SEC EDGAR filings, as plain text (no OCR), with expert span annotations
for 41 categories in SQuAD form (`CUADv1.json`; one paragraph per contract, every answer a span of the context:
checked, no `answer_start` differs from its text).

Only `title`, `context` and the `qas` answers of `benchmarks/data/cuad/CUADv1.json` are read.

- Text: `context`, unchanged.
- Gold, one object per contract (a contract with no answer at all is skipped):
  - `document_name`, `agreement_date`: the first span in the text (one string);
  - `parties`: every distinct span, in text order (a list of strings: the names and the defined terms the
    annotators marked, "Electric City Corp." and "Company" alike);
  - the 38 other categories (`governing_law`, `expiration_date`, `cap_on_liability`, ...): every distinct span in
    text order (a list of clause excerpts, often a sentence or more).
  Whitespace inside a value is collapsed to one space, as an extraction would write it (the filings' text keeps
  the PDF's runs of spaces and line breaks, so the substring baseline misses many collapsed clauses). Keys are
  the category names in snake case; no value is a number, so `shift` makes no case here.
- Split: id = the contract's `title`; held when the first byte of sha256(id) is odd, dev when even. Held is read
  only with --held, once, at the end of the round that uses it.
- Corruptions and scoring: `extractbench_long_suite`'s, unchanged (`digit`, the substring baseline); the string
  pool is the same field from other contracts. Results are also given by group: `names_dates` (document name,
  parties, agreement and effective dates: the short fields) and `clauses` (everything else).

    PYTHONPATH=src .venv/bin/python benchmarks/cuad_suite.py --parse-only
    PYTHONPATH=src .venv/bin/python benchmarks/cuad_suite.py --jobs 6 [--near] [--rows]
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "cuad" / "CUADv1.json"
SINGLE = ("document_name", "agreement_date")
NAMES_DATES = ("document_name", "parties", "agreement_date", "effective_date")

sys.path.insert(0, str(HERE))
import extractbench_long_suite as el  # noqa: E402


def half(doc_id: str) -> str:
    return "dev" if hashlib.sha256(doc_id.encode()).digest()[0] % 2 == 0 else "held"


def _clean(s: str) -> str:
    return " ".join(s.split())


def _key(category: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_")


def _expected(qas: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for q in qas:
        key = _key(q["id"].split("__")[-1])
        spans = sorted((a["answer_start"], _clean(a["text"])) for a in q["answers"] if _clean(a["text"]))
        values: list[str] = []
        for _, v in spans:
            if v not in values:
                values.append(v)
        if not values:
            continue
        out[key] = values[0] if key in SINGLE else values
    return out


@functools.lru_cache(maxsize=1)
def _data() -> list[dict[str, Any]]:
    return json.loads(DATA.read_text())["data"]


@functools.lru_cache(maxsize=4)
def records(which: str) -> list[dict[str, Any]]:
    out = []
    for doc in _data():
        doc_id = doc["title"]
        if half(doc_id) != which:
            continue
        (para,) = doc["paragraphs"]
        expected = _expected(para["qas"])
        if not expected:
            continue
        out.append(
            {
                "id": doc_id,
                "split": "cuad",
                "schema": "contract",
                "text": para["context"],
                "expected": expected,
                "policy": {},
            }
        )
    return out


# the long suite's corruptions read their string pools from its `records`: point them at the contracts
el.records = records  # type: ignore[assignment]


def _ground(rows: bool, near: bool) -> Any:
    from figured import ground

    kw = {k: True for k, on in (("rows", rows), ("near", near)) if on}
    return functools.partial(ground, **kw) if kw else ground


def _work(which: str, i: int, rows: bool, near: bool) -> dict[str, Any]:
    return el.replay(records(which)[i], which, _ground(rows, near))


def _group(path: str) -> str:
    return "names_dates" if re.split(r"[.\[]", path)[0] in NAMES_DATES else "clauses"


def score(which: str = "dev", jobs: int = 1, rows: bool = False, near: bool = False) -> dict[str, Any]:
    recs = records(which)
    order = sorted(range(len(recs)), key=lambda i: -len(recs[i]["text"]))  # longest first, for the pool
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(jobs) as pool:
            got = list(pool.map(_work, [which] * len(order), order, [rows] * len(order), [near] * len(order)))
        by = dict(zip(order, got, strict=True))
        outs = [by[i] for i in range(len(recs))]
    else:
        outs = [_work(which, i, rows, near) for i in range(len(recs))]
    res: dict[str, Any] = {"split": which, **el.summarize(outs)}
    for k in ("number", "verbatim", "computed_or_inferred"):
        res.pop(k, None)
    res["by_group"] = {}
    for g in ("names_dates", "clauses"):
        part = [{**o, "rows": [x for x in o["rows"] if _group(x["path"]) == g]} for o in outs]
        s = el.summarize([o for o in part if o["rows"]])
        res["by_group"][g] = {"documents": s["documents"], **s["all"]}
    by_field: dict[str, list[dict[str, Any]]] = {}
    for o in outs:
        for x in o["rows"]:
            by_field.setdefault(re.split(r"[.\[]", x["path"])[0], []).append(x)
    pct = lambda a, b: round(100 * a / b, 2) if b else 0.0  # noqa: E731
    res["by_field"] = {
        f: {
            "leaves": len(xs),
            "gold_flagged": pct(sum(x["gold"] for x in xs), len(xs)),
            "substring_gold_flagged": pct(sum(x["sub_gold"] for x in xs), len(xs)),
            "corrupt_caught": pct(sum(x["bad"] for x in xs if "bad" in x), sum("bad" in x for x in xs)),
        }
        for f, xs in sorted(by_field.items())
    }
    return res


def _counts(recs: list[dict[str, Any]]) -> dict[str, Any]:
    leaves = [(p, v) for r in recs for p, v in el.eb.leaves(r["expected"])]
    return {
        "documents": len(recs),
        "leaves": len(leaves),
        "names_dates_leaves": sum(_group(p) == "names_dates" for p, _ in leaves),
        "clause_leaves": sum(_group(p) == "clauses" for p, _ in leaves),
        "chars_median": sorted(len(r["text"]) for r in recs)[len(recs) // 2] if recs else 0,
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
        print(json.dumps(_counts(records(which)), indent=1))
        return
    out = score(which, jobs=min(a.jobs, 6), rows=a.rows, near=a.near)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
