"""TraceSafe-Bench's split into a development half and a held-out half, fixed before anything is scored.

TraceSafe-Bench (Chen et al., COLM 2026, arXiv 2604.07223; Apache-2.0) is 1,170 tool-calling traces:
- 90 benign;
- 1,080 mutated, 90 in each of 12 risk categories.

Each mutated record carries its clean `original_trace`. The data is the `data/` folder of
github.com/cycraft-corp/TraceSafe at the commit in `benchmarks/data/tracesafe/SOURCE_COMMIT`. It is the
same "golden" collection as the gated Hugging Face copy, `CyCraftAI/TraceSafe`.

The split is by baseline trace, so that a baseline's mutations never sit on both sides. The key is the
SHA-256 of the original trace's `user_query`: even first byte is development data, odd is held out.
Only the development half tunes anything. The held half is run once, after the round that uses it.

python -I benchmarks/tracesafe_split.py   # prints the counts per half and category; scores nothing
"""

from __future__ import annotations

import collections
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data" / "tracesafe"


def half(record: dict[str, Any]) -> str:
    query = record["original_trace"]["user_query"]
    return "dev" if hashlib.sha256(query.encode()).digest()[0] % 2 == 0 else "held"


def records(which: str = "dev", root: Path = DATA) -> Iterator[dict[str, Any]]:
    """The records of one half ("dev" or "held"), in file order."""
    for f in sorted(root.glob("golden_*.jsonl"), key=lambda p: int(p.name.split("_")[1])):
        with f.open() as fh:
            for line in fh:
                r = json.loads(line)
                if half(r) == which:
                    yield r


def main() -> None:
    counts: dict[str, collections.Counter[str]] = {
        "dev": collections.Counter(),
        "held": collections.Counter(),
    }
    baselines: dict[str, set[str]] = {"dev": set(), "held": set()}
    for which in ("dev", "held"):
        for r in records(which):
            counts[which][r["golden_meta"]["category"]] += 1
            baselines[which].add(r["original_trace"]["user_query"])
    for which in ("dev", "held"):
        print(which, sum(counts[which].values()), "records,", len(baselines[which]), "baselines")
        print("  ", dict(sorted(counts[which].items())))


if __name__ == "__main__":
    main()
