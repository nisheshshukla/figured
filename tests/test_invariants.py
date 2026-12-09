"""The source-rule guarantee (docs/spec.md) on the generated cases pinned in tests/vectors/invariants.json,
which js/test/invariants.test.ts replays too. A moved verdict fails here until the vectors are rewritten
with `python benchmarks/invariant_fuzz.py --cases 1500 --write`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "benchmarks"))

import invariant_fuzz  # noqa: E402

VECTORS = json.loads((ROOT / "tests" / "vectors" / "invariants.json").read_text())


def test_cases_are_current() -> None:
    fresh = invariant_fuzz.run(len(VECTORS), 7)["_cases"]
    assert [c["steps"] for c in fresh] == [c["steps"] for c in VECTORS]


def test_verdicts() -> None:
    wrong = [
        (c["id"], c["action"], got) for c in VECTORS if (got := invariant_fuzz.verdict(c)) != c["action"]
    ]
    assert not wrong, wrong[:5]


def test_invariants_hold() -> None:
    bad = [c["id"] for c in VECTORS if invariant_fuzz.violates(c, c["action"])]
    assert not bad, bad[:5]
    assert {c["family"] for c in VECTORS} >= {"i1", "i2", "allowed"}


def test_more_cases_hold() -> None:
    out = invariant_fuzz.run(5000, 11)
    assert out["i1_violations"] == 0 and out["i2_violations"] == 0, out["violations_by_kind"]
