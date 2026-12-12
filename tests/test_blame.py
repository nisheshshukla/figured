"""r.utilization() and blame() (figured.blame): which chunks an answer used, and whether a fault is
retrieval's or generation's. tests/vectors/blame.json is the shared contract (python -m tests.export_ground
writes it); js/test/blame.test.ts holds TypeScript to it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import figured
from figured import blame, ground

from .export_ground import BLAME_CASES, UTILIZATION_CASES, blame_vectors, blamed, utilized

VECTORS = json.loads((Path(__file__).parent / "vectors" / "blame.json").read_text())


def test_vectors_are_current() -> None:
    assert blame_vectors() == VECTORS, "run `python -m tests.export_ground`"
    assert [c["id"] for c in VECTORS["utilization"]] == [c["id"] for c in UTILIZATION_CASES]
    assert [c["id"] for c in VECTORS["blame"]] == [c["id"] for c in BLAME_CASES]


@pytest.mark.parametrize("vector", VECTORS["utilization"], ids=[v["id"] for v in VECTORS["utilization"]])
def test_utilization_vector(vector: dict[str, Any]) -> None:
    assert utilized(vector) == vector["utilization"]


@pytest.mark.parametrize("vector", VECTORS["blame"], ids=[v["id"] for v in VECTORS["blame"]])
def test_blame_vector(vector: dict[str, Any]) -> None:
    assert blamed(vector) == vector["blame"]


def test_exported() -> None:
    assert figured.blame is blame
    assert callable(figured.blame)  # not the module of the same name


def test_utilization_names_every_chunk_holding_a_value() -> None:
    r = ground(
        "Order ORD-88213 was refunded $49.99.",
        [{"order_id": "ORD-88213", "total": 49.99}, "Refund log: ORD-88213 refunded in full."],
    )
    u = r.utilization()
    assert [c["source"] for c in u] == ["source1", "source2"]
    assert [v["value"] for v in u[0]["values"]] == ["ORD-88213", "$49.99"]
    assert [v["value"] for v in u[1]["values"]] == ["ORD-88213"]
    assert [c["source"] for c in r.citations()] == ["source2", "source1"]  # one source per value


def test_utilization_sentences_ranked_and_positions_in_code_points() -> None:
    src = "🚀 Intro line. Order ORD-88213 left the dock on 2025-03-14 by truck. Weather was fine."
    u = ground("Order ORD-88213 left the dock on March 14.", [src]).utilization()[0]
    top = u["sentences"][0]
    assert top["values"] == ["ORD-88213", "March 14"]
    assert (
        src[top["start"] : top["end"]]
        == top["text"]
        == "Order ORD-88213 left the dock on 2025-03-14 by truck."
    )
    assert all(v["quote"]["start"] >= top["start"] for v in u["values"])
    assert "Weather was fine." not in [s["text"] for s in u["sentences"]]  # holds no answer word or value


def test_utilization_is_on_request_and_leaves_the_report_alone() -> None:
    r = ground("Revenue was $1.5 million.", ["Revenue was $1,500,000."])
    before = (r.to_dict(), r.citations(), r.support())
    r.utilization()
    assert (r.to_dict(), r.citations(), r.support()) == before


def test_utilization_reads_text_answers_only() -> None:
    with pytest.raises(ValueError, match="text answer"):
        ground({"total": 5}, ["total 5"]).utilization()


def test_blame_without_a_reference_never_says_ok() -> None:
    assert blame("q", ["Revenue was $5."], "Revenue was $5.")["verdict"] == "unknown"
    assert blame("q", ["Revenue was $5."], "Revenue was $9.")["verdict"] == "generation"
    assert blame("q", ["Paris is in France."], "Paris is in Spain.")["verdict"] == "unknown"  # words alone


def test_blame_compares_exactly_not_within_tolerance() -> None:
    src = ["Payroll was $2,907,000 in 2023."]
    assert ground("Payroll was $2,907,800.", src).ok  # within ground's rounding tolerance
    b = blame(None, src, "Payroll was $2,907,800.", "Payroll was $2,907,000.")
    assert b["verdict"] == "generation" and b["reference_omitted"] == ["$2,907,000"]
    # however written: scale words, separators, currency, sign
    assert blame(None, src, "Payroll: 2.907 million.", "$2,907,000")["verdict"] == "ok"
    assert blame(None, ["Loss of (4,190)."], "A loss of -4,190.", "4190")["verdict"] == "ok"


def test_blame_retrieval_recall() -> None:
    b = blame(
        None,
        ["Revenue was $5 million."],
        "Revenue was $5 million.",
        "Revenue was $5 million; costs $3 million.",
    )
    assert b["verdict"] == "retrieval"
    assert b["reference_unretrieved"] == ["$3 million"]
    assert b["retrieval_recall"] == 0.5


def test_blame_passes_options_to_ground() -> None:
    src, ans = ["Margin rose from 12.0% to 14.5%."], "Margin rose 2.5 points to 14.5%."
    assert blame(None, src, ans, "14.5%")["verdict"] == "unknown"  # percentages are not checked by default
    assert blame(None, src, ans, "14.5%", percentages=True)["verdict"] == "ok"
