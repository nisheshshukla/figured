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
