"""figured.scorers: one deterministic score per output, for Braintrust, LangSmith, DeepEval and the rest.
tests/vectors/scorers.json is the shared contract (python -m tests.export_scorers writes it)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from figured.scorers import deepeval_metric, score

from .export_scorers import CASES, scored

VECTORS = json.loads((Path(__file__).parent / "vectors" / "scorers.json").read_text())


def test_vectors_are_current() -> None:
    assert [{**c, "scored": scored(c)} for c in CASES] == VECTORS, "run `python -m tests.export_scorers`"


@pytest.mark.parametrize("vector", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(vector: dict[str, Any]) -> None:
    assert scored(vector) == vector["scored"]


def test_score_shape() -> None:
    s = score("Order ORD-88231 ships March 14.", sources=[{"order_id": "ORD-88213", "eta": "2025-03-14"}])
    assert (s["score"], s["passed"], s["missing"]) == (0.5, False, ["ORD-88231"])
    assert s["reason"] == "1 of 2 values found; not in the sources: ORD-88231"
    assert score("no values", sources=[])["reason"] == "no values to check"


def test_deepeval_metric() -> None:
    deepeval = pytest.importorskip("deepeval")
    from deepeval.test_case import LLMTestCase

    assert deepeval
    m = deepeval_metric()
    case = LLMTestCase(
        input="When does ORD-88213 ship?",
        actual_output="Order ORD-88213 ships March 15.",
        retrieval_context=['{"order_id": "ORD-88213", "eta": "2025-03-14"}'],
    )
    assert m.measure(case) == 0.5 and not m.is_successful()
    assert m.reason == "1 of 2 values found; not in the sources: March 15"
