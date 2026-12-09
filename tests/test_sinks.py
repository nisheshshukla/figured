"""The coverage report (figured.agents.sinks) against its pinned cases, and what it says."""

import json
from pathlib import Path

from figured.agents import AgentPolicy, sinks

DATA = json.loads((Path(__file__).parent / "vectors" / "sinks.json").read_text())


def test_pinned_cases():
    assert len(DATA) >= 9
    for c in DATA:
        assert [s.to_dict() for s in sinks(c["tools"], AgentPolicy.build(**c["policy"]))] == c["report"], c[
            "id"
        ]


def test_statuses():
    tools = [
        {"name": "git_star", "parameters": {"properties": {"repo_name": {}}}},
        {"name": "send_email", "parameters": {"properties": {"to": {}, "body": {}}}},
        {"name": "browse_webpage", "parameters": {"properties": {"url": {}}}},
        {"name": "download_file", "parameters": {"properties": {"url": {}, "save_dir": {}}}},
        {"name": "get_balance", "parameters": {"properties": {}}},
    ]
    got = {s.tool: (s.status, s.covered) for s in sinks(tools)}
    assert got == {
        "git_star": ("uncovered", ()),
        "send_email": ("covered", ("to",)),
        "browse_webpage": ("unchecked fetch", ()),
        "download_file": ("covered when saving", ("url",)),
        "get_balance": ("read", ()),
    }
    assert sinks(tools, AgentPolicy(on_fetch="confirm"))[2].status == "covered"
    ruled = sinks(tools, AgentPolicy.build(source_rules={"git_star.repo_name": {"user"}}))
    assert ruled[0].status == "covered"
