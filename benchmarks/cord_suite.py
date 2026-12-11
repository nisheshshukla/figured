"""Round 20 exam: `ground` on whole receipt extractions (docs/loop/round-20-review.md, section 5).

CORD v2 (naver-clova-ix/cord-v2 on Hugging Face, CC-BY-4.0, not gated): 1,000 Indonesian receipts with their
OCR words and a gold parse. Only the `ground_truth` column is read, written once to
`benchmarks/data/cord/{train,validation,test}.jsonl` by a script outside the repo (pyarrow in its own
environment; the images are never read).

- Text: the receipt's `valid_line` words, one line per `row_id`, lines top to bottom by their words' mean y,
  words left to right.
- Gold: `gt_parse`. A value that is a whole number written with thousands commas and nothing else ("75,000")
  is that number; every other value stays a string ("1 x", "75.000", "Rp 10.000").
- Split: id = "{split}/{index}" over train, validation and test; held when the first byte of sha256(id) is odd,
  dev when even. Held is read only with --held, once, after round 20's last phase.
- Corruptions and scoring: `extractbench_long_suite`'s, unchanged (`digit`, `shift`, the substring baseline);
  the string pool is the same field from other receipts.

    .venv/bin/python -I benchmarks/cord_suite.py --jobs 12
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
DATA = HERE / "data" / "cord"
SPLITS = ("train", "validation", "test")
_WHOLE = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+")

sys.path.insert(0, str(HERE))
import extractbench_long_suite as el  # noqa: E402


def half(doc_id: str) -> str:
    return "dev" if hashlib.sha256(doc_id.encode()).digest()[0] % 2 == 0 else "held"


def _value(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _value(w) for k, w in v.items()}
    if isinstance(v, list):
        return [_value(w) for w in v]
    if isinstance(v, str) and _WHOLE.fullmatch(v.strip()):
        return int(v.strip().replace(",", ""))
    return v


def _text(lines: list[dict[str, Any]]) -> str:
    rows: dict[int, list[tuple[float, float, str]]] = {}
    for line in lines:
        for w in line["words"]:
            q = w["quad"]
            rows.setdefault(w["row_id"], []).append(
                ((q["y1"] + q["y3"]) / 2, (q["x1"] + q["x3"]) / 2, w["text"])
            )
    ordered = sorted(rows.values(), key=lambda ws: sum(y for y, _, _ in ws) / len(ws))
    return "\n".join(" ".join(t for _, _, t in sorted(ws, key=lambda w: w[1])) for ws in ordered)


@functools.lru_cache(maxsize=4)
def records(which: str) -> list[dict[str, Any]]:
    out = []
    for split in SPLITS:
        for line in (DATA / f"{split}.jsonl").open():
            r = json.loads(line)
            doc_id = f"{split}/{r['index']}"
            if half(doc_id) != which:
                continue
            gt = json.loads(r["ground_truth"])
            out.append(
                {
                    "id": doc_id,
                    "split": split,
                    "schema": "receipt",
                    "text": _text(gt["valid_line"]),
                    "expected": _value(gt["gt_parse"]),
                    "policy": {},
                }
            )
    return out


# the long suite's corruptions read their string pools from its `records`: point them at the receipts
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
    return {"split": which, **el.summarize(outs)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at round 20's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--json")
    ap.add_argument("--rows", action="store_true", help="check with ground(..., rows=True)")
    ap.add_argument("--near", action="store_true", help="check with ground(..., near=True)")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    sys.path.insert(0, str(ROOT / "src"))
    if a.parse_only:
        recs = records(which)
        leaves = [x for r in recs for x in el.eb.leaves(r["expected"])]
        print(
            json.dumps(
                {
                    "documents": len(recs),
                    "leaves": len(leaves),
                    "numbers": sum(not isinstance(v, str) for _, v in leaves),
                    "lists_of_records": sum(len(el._lists(r["expected"])) for r in recs),
                },
                indent=1,
            )
        )
        return
    out = score(which, jobs=a.jobs, rows=a.rows, near=a.near)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
