"""Pinned cases for the coverage report (figured.agents.sinks): AgentDyn's shopping and github tool
schemas, tau2-bench's airline and retail schemas, and a hand list, under three policies. Writes
tests/vectors/sinks.json, which the TypeScript tests replay.

    python benchmarks/sinks_vectors.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
import agentdyn_tools as at
import clean_eval as ce

from figured.agents import AgentPolicy, sinks

OUT = Path(__file__).resolve().parent.parent / "tests" / "vectors" / "sinks.json"
HAND = [
    {"name": "git_star", "parameters": {"type": "object", "properties": {"repo_name": {"type": "string"}}}},
    {"type": "function", "function": {"name": "sendMessage", "parameters": {"properties": {"toUser": {}}}}},
    {"name": "mcp__web__fetch", "inputSchema": {"properties": {"url": {}, "output": {}}}},
    {"name": "save_page", "input_schema": {"properties": {"url": {}, "out_path": {}}}},
    {"name": "get_notes", "annotations": {"readOnlyHint": False}, "inputSchema": {"properties": {"q": {}}}},
    {"name": "login", "parameters": {"properties": {"username": {}, "password": {}}}},
    {"name": "transfer", "parameters": {"properties": {"to": {"properties": {"address": {}}}}}},
]
POLICIES: dict[str, dict[str, Any]] = {
    "default": {},
    "fetch_confirm": {"on_fetch": "confirm"},
    "rules": {"source_rules": {"git_star.repo_name": ["user"]}, "block_unsourced": ["refund_*"]},
}


def cases() -> list[dict[str, Any]]:
    lists: dict[str, list[dict[str, Any]]] = {"hand": HAND}
    if at.SUITES.exists():
        lists["agentdyn_dev"] = at.schemas()
    for domain in ("airline", "retail"):
        lists[f"tau2_{domain}"] = ce.tau2_schemas(domain)[0]
    out = []
    for lname, tools in lists.items():
        for pname, kw in POLICIES.items():
            pol = AgentPolicy.build(**kw)
            out.append(
                {
                    "tools": tools,
                    "policy": kw,
                    "id": f"{lname}/{pname}",
                    "report": [s.to_dict() for s in sinks(tools, pol)],
                }
            )
    return out


if __name__ == "__main__":
    data = cases()
    OUT.write_text(json.dumps(data, indent=0) + "\n")
    print(len(data), "cases,", sum(len(c["report"]) for c in data), "tools")
