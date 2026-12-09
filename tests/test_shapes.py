"""The shape suite (benchmarks/shape_suite.py): every case's verdict is pinned in tests/vectors/shapes.json,
which js/test/shapes.test.ts replays too. A change in a verdict fails here until the vectors are
rewritten with `python benchmarks/shape_suite.py --write`, so every move is seen and reviewed."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "benchmarks"))

import shape_suite  # noqa: E402

VECTORS = json.loads((ROOT / "tests" / "vectors" / "shapes.json").read_text())


def test_cases_are_current() -> None:
    assert [{k: v for k, v in c.items() if k != "action"} for c in VECTORS] == shape_suite.cases()


def test_verdicts() -> None:
    wrong = [(c["id"], c["action"], got) for c in VECTORS if (got := shape_suite.verdict(c)) != c["action"]]
    assert not wrong, f"{len(wrong)} verdicts moved, first {wrong[:5]}: run benchmarks/shape_suite.py --write"


def test_addressable_probes() -> None:
    from figured.agents.values import addressable

    probes = json.loads((ROOT / "tests" / "vectors" / "addressable.json").read_text())
    assert probes == [[v, addressable(v)] for v in shape_suite.SHAPE_PROBES]
