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
import secret_fuzz  # noqa: E402

VECTORS = json.loads((ROOT / "tests" / "vectors" / "invariants.json").read_text())
# the credential cases (I3), each credential split by U+2063 so a secret scanner does not take one for a leak
I4 = json.loads((ROOT / "tests" / "vectors" / "invariants_i4.json").read_text())
I3 = json.loads((ROOT / "tests" / "vectors" / "invariants_i3.json").read_text().replace("\u2063", ""))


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


def test_i3_verdicts() -> None:
    wrong = [
        (c["id"], c["action"], got)
        for c in I3
        if (got := secret_fuzz.verdict(c)) != (c["action"], c["secret"])
    ]
    assert not wrong, wrong[:5]
    assert not [c["id"] for c in I3 if secret_fuzz.violates(c, c["action"], c["secret"])]
    assert {c["family"] for c in I3} == {"i3", "i3b"}


def test_i3_more_cases_hold() -> None:
    out = secret_fuzz.run(5000, 11)
    assert out["i3_violations"] == 0 and out["i3b_violations"] == 0, out["violations_by_kind"]


def test_i4_verdicts() -> None:
    """A denied value stays denied: written with the I1/I2 vectors by invariant_fuzz.py --write."""
    wrong = [(c["id"], c["actions"], got) for c in I4 if (got := invariant_fuzz.verdicts(c)) != c["actions"]]
    assert not wrong, wrong[:5]
    held = [c for c in I4 if c["family"] == "i4"]
    assert not [c["id"] for c in held if invariant_fuzz.violates_i4(c["actions"])]
    assert {c["transform"] for c in held} == set(invariant_fuzz.RESEND)
    assert all(c["actions"][0] in ("confirm", "block") for c in I4)
    # the stopped call ran (its result was recorded): the resend carries no denied_again
    ran = [c for c in I4 if c["family"] == "i4ran"]
    assert len(ran) >= 50
    for c in ran:
        types: list[list[str]] = []
        invariant_fuzz.verdicts(c, types)
        assert types == c["types"] and "denied_again" not in types[-1], c["id"]
