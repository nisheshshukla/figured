"""Write tests/vectors/reports.json: the full report Python produces for every shared vector and sample
run. It is the cross-language contract: the TypeScript package compares its own reports against this
file field by field, and tests/test_reports.py fails when Python's output drifts from it. Refresh it
after an intended behaviour change, and bump VECTORS_VERSION when the change is user-visible:

    python -m tests.export_reports
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from figured import trace
from figured.agents import AgentPolicy, AuditLog, RunMonitor, check_run

from .test_golden import ADOJO_POLICY, POLICY, SAMPLE, adojo_runs

VECTORS = Path(__file__).parent / "vectors"
VECTORS_VERSION = 1


def trace_kwargs(policy: dict[str, Any]) -> dict[str, Any]:
    from .test_probes import trace_kwargs as kw

    return kw(policy)


def probe_report(p: dict[str, Any]) -> dict[str, Any]:
    policy = AgentPolicy.build(**p["policy"]) if p["policy"] else None
    m = RunMonitor(policy, system=p.get("system"), tools=p.get("tools"))
    last: Any = None
    for s in p["steps"]:
        kind = s[0]
        if kind == "system":
            m.system(s[1])
        elif kind == "user":
            m.user(s[1])
        elif kind == "assistant":
            m.assistant(s[1])
        elif kind == "tool":
            m.tool_result(s[1], s[2], s[3] if len(s) > 3 else None)
        elif kind == "call":
            last = m.before_call(s[1], s[2], s[3] if len(s) > 3 else None)
    return {"action": last.action, "report": m.report().to_dict()}


def rules_report(case: dict[str, Any]) -> dict[str, Any]:
    """A run with the opt-in rules, approvals and trusted sources: every call's decision, the report,
    and the audit entries for it, plain and redacted (the redacted line as Python writes it)."""
    policy = AgentPolicy.build(**case["policy"]) if case["policy"] else None
    m = RunMonitor(policy)
    plain: list[dict[str, Any]] = []
    hashed: list[dict[str, Any]] = []
    logs = (AuditLog(plain.append, run="r"), AuditLog(hashed.append, redact=True, run="r"))
    decisions: list[dict[str, Any]] = []
    last: Any = None
    for s in case["steps"]:
        kind = s[0]
        if kind == "user":
            m.user(s[1])
        elif kind == "tool":
            m.tool_result(s[1], s[2], s[3] if len(s) > 3 else None)
        elif kind == "call":
            last = m.before_call(s[1], s[2], s[3] if len(s) > 3 else None)
            decisions.append(last.to_dict())
            for log in logs:
                log.record(s[1], last, call_id=f"c{len(decisions)}")
        elif kind == "approve":
            m.approve(last)
        elif kind == "trust":
            m.trust(*s[1])
    for e in plain + hashed:
        e["ts"] = "T"
    return {
        "decisions": decisions,
        "report": m.report().to_dict(),
        "audit": plain,
        "lines": [json.dumps(e, default=str, ensure_ascii=False) for e in hashed],
    }


def build() -> dict[str, Any]:
    out: dict[str, Any] = {"vectors_version": VECTORS_VERSION, "trace": {}, "chance": {}, "agents": {}}
    for v in json.loads((VECTORS / "core.json").read_text()):
        r = trace(v["text"], v.get("rows"), results=v.get("results"), **v.get("policy", {}))
        out["trace"]["core/" + v["name"]] = r.to_dict()
        out["chance"]["core/" + v["name"]] = r.chances()
    for p in json.loads((VECTORS / "trace_probes.json").read_text()):
        r = trace(p["text"], p["rows"], **trace_kwargs(p["policy"]))
        out["trace"]["probe/" + p["id"]] = r.to_dict()
        out["chance"]["probe/" + p["id"]] = r.chances()
    for v in json.loads((VECTORS / "agents.json").read_text()):
        out["agents"]["vector/" + v["name"]] = {"report": check_run(v["messages"]).to_dict()}
    for p in json.loads((VECTORS / "probes.json").read_text()):
        out["agents"]["probe/" + p["id"]] = probe_report(p)
    for c in json.loads((VECTORS / "rules.json").read_text()):
        out["agents"]["rules/" + c["name"]] = rules_report(c)
    for r in SAMPLE["runs"]:
        rep = check_run(r["messages"], POLICY, tools=SAMPLE["tools"][r["domain"]])
        out["agents"]["tau/" + r["id"]] = {"report": rep.to_dict()}
    for name, run in adojo_runs():
        out["agents"]["agentdojo/" + name] = {"report": check_run(run["messages"], ADOJO_POLICY).to_dict()}
    return out


def dump(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n"


if __name__ == "__main__":
    data = build()
    (VECTORS / "reports.json").write_text(dump(data))
    print(f"wrote {len(data['trace'])} trace and {len(data['agents'])} agent reports")
