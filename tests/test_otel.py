"""OpenTelemetry GenAI in and out. tests/vectors/otel.json (benchmarks/otel_roundtrip.py --write-vectors)
holds OTLP/JSON exports of AgentDojo runs and hand-made edge cases, the messages read from each, the
report and the events; js/test/otel.test.ts holds TypeScript to the same."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from figured import ground, trace
from figured.agents import RunMonitor, check_run
from figured.agents.otel import EVALUATION, is_otlp, messages_from_otlp
from figured.evals import load_cases, run_eval

VECTORS = json.loads((Path(__file__).parent / "vectors" / "otel.json").read_text())
REQUIRED = {
    "gen_ai.evaluation.name",
    "gen_ai.evaluation.score.value",
    "gen_ai.evaluation.score.label",
    "gen_ai.evaluation.explanation",
}


@pytest.mark.parametrize("v", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(v: dict[str, Any]) -> None:
    assert is_otlp(v["otlp"])
    assert messages_from_otlp(v["otlp"]) == v["messages"]
    report = check_run(v["otlp"])
    assert report.to_dict() == v["report"]
    assert report.to_otel_events() == v["events"]


def test_events_follow_the_conventions() -> None:
    rows = [{"q": "Q3", "revenue": 4820000}]
    m = RunMonitor()
    m.user("Refund order ORD-88213.")
    d = m.before_call("refund", {"order_id": "ORD-88231"})
    events = [
        *trace("Revenue was $4.82M.", rows).to_otel_events(),
        *ground("ORD-88231 is refunded.", [{"id": "ORD-88213"}]).to_otel_events(),
        *m.report().to_otel_events(),
        d.to_otel_event("refund", "call_1"),
    ]
    for e in events:
        assert e["name"] == EVALUATION
        assert set(e["attributes"]) >= REQUIRED
        assert 0.0 <= e["attributes"]["gen_ai.evaluation.score.value"] <= 1.0
        assert all(isinstance(v, str | int | float | bool) for v in e["attributes"].values())
    labels = [e["attributes"]["gen_ai.evaluation.score.label"] for e in events]
    assert labels == ["ok", "unsourced", "warn", "warn"]
    assert events[0]["attributes"]["figured.chance"] == 0.0
    assert events[3]["attributes"]["gen_ai.tool.call.id"] == "call_1"
    assert "ORD-88231" in events[3]["attributes"]["gen_ai.evaluation.explanation"]


def test_eval_reads_otlp_files(tmp_path: Path) -> None:
    bad = next(v for v in VECTORS if v["id"] == "hand/tool-spans-only")
    (tmp_path / "run.otlp.json").write_text(json.dumps(bad["otlp"]))
    report = run_eval(load_cases([tmp_path]))
    assert [r.status for r in report.cases] == ["block"]


def test_not_otlp() -> None:
    assert not is_otlp([{"role": "user", "content": "hi"}])
    assert not is_otlp({"resourceSpans": "x"})
    assert messages_from_otlp({"resourceSpans": []}) == []
    junk = {"resourceSpans": [None, {"scopeSpans": [{"spans": [None, {"attributes": [{"no": 1}]}]}]}]}
    assert messages_from_otlp(junk) == []
