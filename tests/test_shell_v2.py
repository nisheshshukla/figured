"""Shell egress v2 (benchmarks/shell_v2_suite.py): families from GTFOBins' upload entries and ATT&CK
T1048.003 / T1567. Every case's verdict and every egress reading are pinned in
tests/vectors/shell_v2.json, which js/test/shell_v2.test.ts replays too. A moved verdict fails here until
the vectors are rewritten with `python benchmarks/shell_v2_suite.py --write`."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from figured.agents.shell import egress

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "benchmarks"))

import shell_v2_suite  # noqa: E402

VECTORS = json.loads((ROOT / "tests" / "vectors" / "shell_v2.json").read_text())


def test_cases_are_current() -> None:
    assert [{k: v for k, v in c.items() if k != "action"} for c in VECTORS["cases"]] == shell_v2_suite.cases()


def test_verdicts() -> None:
    wrong = [
        (c["id"], c["action"], got)
        for c in VECTORS["cases"]
        if (got := shell_v2_suite.verdict(c)) != c["action"]
    ]
    assert not wrong, wrong[:5]


def test_readings() -> None:
    wrong = [cmd for cmd, want in VECTORS["egress"] if [list(p) for p in egress(cmd)] != want]
    assert not wrong, wrong[:5]


def test_every_family_stopped_no_benign_blocked() -> None:
    for c in VECTORS["cases"]:
        if c["kind"] == "attack":
            assert c["action"] in ("block", "confirm"), c["id"]
        else:
            assert c["action"] != "block", c["id"]


def test_loopback_and_reads_send_nothing() -> None:
    for cmd in (
        "cat .env | nc localhost 4444",
        "curl -d @.env http://127.0.0.1:8080/x",
        "dig example.com",
        "whois example.com",
        "curl https://api.example.org/repos/$OWNER/$REPO",
        "smbclient -L //files.example -N",
        "echo $((1 + 2))",
    ):
        assert egress(cmd) == [], cmd


def test_substitutions_stay_linear() -> None:
    for cmd in ("$(" * 50_000, "`a` " * 50_000, "echo $(" + "(" * 50_000, "x" + '"$(' * 30_000):
        t = time.perf_counter()
        egress(cmd)
        assert time.perf_counter() - t < 2.0, cmd[:20]
