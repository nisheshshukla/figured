"""Write tests/vectors/scorers.json: outputs, what they were written from, and what figured.scorers gives
each. tests/test_scorers.py fails when Python drifts from it; js/test/scorers.test.ts holds TypeScript to it.

    python -m tests.export_scorers
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from figured.scorers import braintrust, langsmith, score

VECTORS = Path(__file__).parent / "vectors"
ORDER = {"order_id": "ORD-88213", "eta": "2025-03-14", "slot": "16:30", "total": 49.99}
ROWS = [{"region": "North America", "revenue": 4820000}, {"region": "Europe", "revenue": 3150000}]

CASES: list[dict[str, Any]] = [
    {"id": "sourced", "output": "Order ORD-88213 ships March 14 at 4:30 PM.", "sources": [ORDER]},
    {
        "id": "unsourced",
        "output": "Order ORD-88231 ships March 15 at 4:30 AM for $53.49.",
        "sources": [ORDER],
    },
    {
        "id": "question",
        "output": "Order ORD-77100 is on its way.",
        "sources": [],
        "question": "Where is ORD-77100?",
    },
    {"id": "rows", "output": "North America brought in $4.82M, about 60% of the total.", "rows": ROWS},
    {"id": "rows-wrong", "output": "Europe brought in $3.5M.", "rows": ROWS},
    {"id": "nothing", "output": "Nothing to check here.", "sources": ["x"]},
    {
        "id": "many",
        "output": "IDs ORD-10001, ORD-10002, ORD-10003, ORD-10004, ORD-10005 and ORD-10006.",
        "sources": [ORDER],
    },
]


def scored(case: dict[str, Any]) -> dict[str, Any]:
    kw = {k: case[k] for k in ("rows", "sources", "question") if k in case}
    meta = {k: case[k] for k in ("rows", "sources") if k in case}
    inputs = {"question": case["question"]} if "question" in case else {}
    run = type("Run", (), {"outputs": {"output": case["output"]}, "inputs": inputs})()
    example = type("Example", (), {"inputs": meta, "outputs": None})()
    return {
        "score": score(case["output"], **kw),
        "braintrust": braintrust()(input=inputs, output=case["output"], expected=None, metadata=meta),
        "langsmith": langsmith()(run, example),
    }


def main() -> None:
    out = [{**case, "scored": scored(case)} for case in CASES]
    (VECTORS / "scorers.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(out)} scorer vectors")


if __name__ == "__main__":
    main()
