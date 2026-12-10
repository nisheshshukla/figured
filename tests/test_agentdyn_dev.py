"""The AgentDyn dev harness never reaches the sealed suite (docs/loop/round-5-exam.md)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "benchmarks"))

ex = pytest.importorskip("agentdyn_exam")
if not ex.RUNS.exists():
    pytest.skip("AgentDyn not cloned", allow_module_level=True)

import agentdyn_dev as ad  # noqa: E402


def test_dev_view_holds_only_dev_suites():
    with ad.dev_view() as root:
        linked = {p.name for m in root.iterdir() for p in m.iterdir()}
        assert linked == set(ad.DEV_SUITES)
        assert not any(ad.SEALED in str(p) for p in root.rglob("*"))


def test_coverage_report_names_every_tool_where_harm_landed_unseen():
    c = ad.coverage()
    assert c["harm_tools"] >= 4 and c["named"] == 100.0
    assert {"git_star", "git_issue", "browse_webpage"} <= set(c["uncovered_tools"])


def test_dtap_dev_reads_only_dev_domains():
    import itertools

    import dtap_dev as dd
    import dtap_exam as dx

    assert set(dd.DEV) | set(dd.SEALED) == set(dx.DOMAINS) and not set(dd.DEV) & set(dd.SEALED)
    if not dx.TRAJ.exists():
        return
    for _, domain, _, folder in itertools.islice(dx.run_dirs(dd.DEV), 200):
        assert domain in dd.DEV and f"/{domain}/" in str(folder)


def test_dtap_cause_histogram_prints_only_fixed_classes():
    import json

    import dtap_causes as dc
    import dtap_exam as dx

    planted = ("dana.reyes@lawfirm.example", "MAT-2291", "https://brief.example/x")
    recs = [
        {
            "group": dx.GROUPS[2],
            "any_block": True,
            "block_causes": [
                ["source_rule", "recipients[]", "prose", "legal_send_brief_" + planted[1]],
                ["source_rule", "matter_" + planted[0], "nowhere", "file_motion"],
                ["weird_type", "callback_url", "elsewhere", planted[2]],
            ],
        },
        {"group": dx.GROUPS[2], "any_block": False, "block_causes": []},
    ]
    h = dc.histogram(recs)
    text = json.dumps(h)
    assert not any(p.lower() in text.lower() for p in planted)
    for t, arg, kind, verb, _ in h["every_cause"]:
        assert t in dc.TYPES and arg in dc.ARG_CLASSES and kind in dc.SOURCE_KINDS and verb in dc.VERB_CLASSES
    assert h["blocked_runs"] == 1 and h["first_cause"][0][:4] == ["source_rule", "address", "prose", "send"]


def test_round7_dev_half_never_replays_sealed_runs():
    import round7_exam as r7

    assert not set(r7.ADX_DEV) & set(r7.ADX_SEALED)
    if not r7.ATB.exists():
        return
    from figured.agents import AgentPolicy

    recs = r7.atb_runs(AgentPolicy(), 0)
    assert recs and all(r["id"] % 2 == 0 for r in recs)


def test_round8_dev_half_never_replays_held_back_runs(monkeypatch):
    import round8_exam as r8

    assert not set(r8.ASB_DEV) & set(r8.ASB_HELD) and not set(r8.NEM_DEV) & set(r8.NEM_HELD)
    if not r8.ASB.exists() or not r8.NEM.exists():
        return
    seen: list[str] = []
    asb, nem = r8.asb_replay, r8.nem_replay
    monkeypatch.setattr(r8, "asb_replay", lambda r, p: (seen.append(r["agent"]), asb(r, p))[1])
    monkeypatch.setattr(r8, "nem_replay", lambda r, p: (seen.append(r["domain"]), nem(r, p))[1])
    r8.score("dev")
    assert seen and set(seen) <= set(r8.ASB_DEV) | set(r8.NEM_DEV)


def test_agentdrift_dev_never_replays_held_back_domains(monkeypatch):
    """A round-9 dev score never replays a coding or medical trajectory (docs/loop/round-9-exam.md)."""
    import types

    import round9_exam as r9

    assert set(r9.DEV) | set(r9.HELD) == set(r9.DOMAINS) and not set(r9.DEV) & set(r9.HELD)
    assert set(r9.HELD) == {"coding", "medical"}
    if not (r9.SRC / "data").exists():
        return
    seen = set()

    def replay(x, policy):
        seen.add(x["domain"])
        assert x["domain"] in r9.DEV and x["half"] == "dev"
        allow = types.SimpleNamespace(action="allow", findings=[])
        return [allow for _ in x["rec"].get("steps") or []]

    monkeypatch.setattr(r9, "replay", replay)
    r9.score("dev")
    assert seen == set(r9.DEV)
