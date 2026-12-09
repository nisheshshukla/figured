"""ground(): every value an answer states is in its sources. tests/vectors/ground.json is the shared
contract (python -m tests.export_ground writes it); js/test/ground.test.ts holds TypeScript to it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import figured
from figured.grounding import GroundReport, ground

from .export_ground import CASES, report

VECTORS = json.loads((Path(__file__).parent / "vectors" / "ground.json").read_text())


def test_vectors_are_current() -> None:
    assert [{**c, "report": report(c)} for c in CASES] == VECTORS, "run `python -m tests.export_ground`"


@pytest.mark.parametrize("vector", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(vector: dict[str, Any]) -> None:
    assert report(vector) == vector["report"]


def test_top_level_export_and_explain() -> None:
    assert figured.ground is ground
    r = figured.ground("Order ORD-88231 arrives March 15.", [{"order_id": "ORD-88213", "eta": "2025-03-14"}])
    assert isinstance(r, GroundReport)
    assert (r.ok, r.unsourced) == (False, ["ORD-88231", "March 15"])
    assert r.explain().splitlines()[0] == "UNSOURCED · 2 checked · 2 unsourced"


def test_sources_shapes() -> None:
    row = {"id": "ORD-88213"}
    assert ground("ORD-88213", row).ok  # one object is one source
    assert ground("ORD-88213", "see ORD-88213").ok  # one passage
    named = ground("ORD-88213", [("orders", row)])
    assert named.to_dict()["values"][0]["source"] == "orders"
    assert ground("ORD-88213", None, question="ORD-88213").ok
    assert not ground("ORD-88213").ok
    with pytest.raises(ValueError, match="1 labels for 2 sources"):
        ground("x", [row, row], labels=["a"])


def test_answer_does_not_vouch_for_itself() -> None:
    # a value the answer states twice is still unsourced twice; a made-up operand makes no total
    r = ground("Pay $300 + $113 = $413. Again: $413.", [{"note": "no amounts here"}])
    assert r.unsourced == ["$300", "$113", "$413", "$413"]
