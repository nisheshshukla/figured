"""HAGRID: answers with citation markers ([1], [2][5]) over the passages (quotes) they were written from.

HAGRID (Kamalloo et al., 2023; Apache-2.0; https://huggingface.co/datasets/miracl/hagrid) is built on MIRACL's
English Wikipedia queries: each query has a few human-labelled relevant passages ("quotes"), and GPT-3.5 wrote one
or two answers that cite them by number, 1-based ([1] is quote idx 0). Some sentences carry a human
`attributable` label (1: the cited quotes support it; 0: they do not).

Only HAGRID's own train file is read. Its dev file overlaps RAGBench's hagrid subset, whose test split is spent.
Split (fixed before any score was read): a query is dev when the first byte of sha256(str(query_id)) is even,
held when it is odd. The held half is read only with --held, once.

Download (revision pinned):
    https://huggingface.co/datasets/miracl/hagrid/resolve/b2a085913606be3c4f2f1a8bff1810e38bade8fa/hagrid-v1.0-en/train.jsonl
into benchmarks/data/hagrid/train.jsonl. The file is read as data only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "hagrid" / "train.jsonl"


def half(query_id: Any) -> str:
    return "dev" if hashlib.sha256(str(query_id).encode("utf-8")).digest()[0] % 2 == 0 else "held"


def records(which: str = "dev", root: Path = DATA) -> list[dict[str, Any]]:
    """One record per answer: `id` ("{query_id}/{k}"), `question`, `sources` (the quotes, in order, so that
    marker [n] names sources[n-1]), `answer`, and `sentences` as (text, attributable or None)."""
    out = []
    with open(root, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if half(r["query_id"]) != which:
                continue
            quotes = sorted(r["quotes"], key=lambda q: q["idx"])
            for k, a in enumerate(r["answers"]):
                out.append({
                    "id": f"{r['query_id']}/{k}", "question": r["query"],
                    "sources": [q["text"] for q in quotes], "answer": a["answer"],
                    "sentences": [(s["text"], s.get("attributable")) for s in a["sentences"]],
                })  # fmt: skip
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    a = ap.parse_args()
    recs = records("held" if a.held else "dev")
    print(json.dumps({"answers": len(recs), "sentences": sum(len(r["sentences"]) for r in recs)}))


if __name__ == "__main__":
    main()
