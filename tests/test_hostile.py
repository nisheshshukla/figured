"""Hostile input: nothing an agent, a tool, or a user can send makes figured raise, and no input makes
it take superlinear time. Every case here once raised or ran for seconds; see docs/review-0.4.3.md
(H1 to H7) for where each came from."""

from __future__ import annotations

import datetime as dt
import decimal
import fractions
import os
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

import pytest

from figured import trace
from figured.agents import AgentPolicy, RunMonitor, check_run
from figured.agents.values import date_periods, extract_text_values, fold, parse_dates
from figured.derive import naive_sum


class _Obj:
    def __init__(self) -> None:
        self.x = "ORD-99999"


def _cycle() -> dict[str, Any]:
    d: dict[str, Any] = {"id": "ORD-1"}
    d["self"] = d
    return d


def _self_list() -> list[Any]:
    lst: list[Any] = [1]
    lst.append(lst)
    return lst


def _dag() -> dict[str, Any]:
    # 40 levels of sharing: written out in full it is 2**40 nodes
    d: dict[str, Any] = {"v": "ORD-123456"}
    for _ in range(40):
        d = {"a": d, "b": d}
    return d


STRINGS = [
    "¹²³⁴⁵", "①②③④", "ORD-¹²³", "１２３４５", "١٢٣٤٥",  # digits int() refuses or reads differently
    "hundred " * 160, "one hundred thousand million billion " * 40,  # number words past float range
    "9" * 5000, "move it by " + "9" * 5000 + " days", "9" * 5000 + " days later",  # past int()'s 4,300 digits
    "x" * 10 + "9" * 5000 + "@a.com", "today is " + "9" * 5000, "$" + "9" * 400, "9" * 400 + "%",
    # letters Python's case-insensitive regexes read as ASCII
    "NEXT FRİDAY", "bırth", "ſunday", "ſep 5 jan", "5 ſettembre", "janvıer 5", "two weekſ later",
    "\x00", "\ud800", "Today is 99/99/9999", "Today is 2025-02-30", "the 99th of next month",
    "end of the month", "9999-12-31 tomorrow", "0001-01-01 yesterday", "1e999", "-1e999", "nan", "inf",
    "a day later " * 10, "in 9999999999 days", "Dec 31, 9999 a day later", "€1,23,456", "1.234,56",
]  # fmt: skip

VALUES: list[Callable[[], Any]] = [
    lambda: 10**5000, lambda: -(10**5000), lambda: float("inf"), lambda: float("nan"), lambda: -0.0,
    lambda: 2**64, lambda: decimal.Decimal("1e9999"), lambda: fractions.Fraction(10**400, 3),
    lambda: dt.date.max, lambda: b"\xff\xfe", lambda: bytearray(b"ab"), lambda: (1, 2), lambda: {1, 2},
    lambda: frozenset([3]), _Obj, _cycle, _self_list, _dag, lambda: list(range(200_000)),
    lambda: {str(i): i for i in range(50_000)}, lambda: {1: "a", None: "b", (1, 2): "c", 2.5: "d"},
    lambda: {"k" * 100_000: 1}, lambda: None, lambda: True, lambda: "", lambda: [], lambda: {},
]  # fmt: skip

RULES = AgentPolicy.build(source_rules={"t.*": {"user"}}, block_unsourced=["t.*"])


def _monitors() -> list[RunMonitor]:
    return [RunMonitor(), RunMonitor(RULES), RunMonitor(system="Today's date is 2025-06-01.")]


@pytest.mark.parametrize("s", STRINGS, ids=range(len(STRINGS)))
def test_strings_never_raise(s: str) -> None:
    for m in _monitors():
        m.system(s)
        m.user(s)
        m.assistant(s)
        m.tool_result("t", s)
        m.before_call("t", {"v": s, "body": s + " " * 90})
        m.before_call("t", s)
        m.report().to_dict()
        m.report().explain()
    check_run([{"role": "system", "content": s}, {"role": "user", "content": s}])
    trace(s, [{"a": 1000}])
    trace("It was 1,000.", [{"a": s}])


@pytest.mark.parametrize("make", VALUES, ids=range(len(VALUES)))
def test_values_never_raise(make: Callable[[], Any]) -> None:
    for m in _monitors():
        m.tool_result("t", make())
        m.before_call("t", {"v": make()})
        m.before_call("t", make())
        m.report().to_dict()
        m.report().explain()
    trace("It was 1,000 and 2,000.", [{"a": make()}, {"a": 1000}])
    trace("It was 1,000.", make())
    check_run(make(), on_unknown="ignore")


@pytest.mark.parametrize(
    "rows",
    [
        [{"a": 3000}, None],
        [{"a": 3000}, [2, 3]],
        [[3000, 2], 3],
        [3, 4],
        "abc",
        [{"a": 1}, {"b": "x"}],
        [[]],
        [{}],
    ],
)
def test_ragged_rows_never_raise(rows: Any) -> None:
    trace("It was 3,000.", rows)


def test_case_folded_words_read_as_their_ascii_forms() -> None:
    # Python's case-insensitive regexes match these four letters as ASCII; lookups must agree
    assert fold("ſunday") == "sunday" and fold("janvİer") == "janvier" and fold("Kelvin") == "kelvin"
    as_of = dt.date(2024, 5, 1)
    assert parse_dates("ſunday", as_of) == {(2024, 5, 5), (2024, 5, 12), (2024, 4, 28)}
    assert parse_dates("5 ſettembre") == {(None, 9, 5)}
    assert (None, 1, 1) in date_periods("ſep 5 jan")
    assert [v.literal for v in extract_text_values("ſep 5 jan")] == ["5 jan"]


def test_caps_report_what_was_not_checked() -> None:
    m = RunMonitor()
    d = m.before_call("t", {"ids": [f"ORD-{i}" for i in range(20_000)]})
    assert any(f.type == "unchecked" for f in d.findings)
    m.assistant(" ".join(f"ORD-{100_000 + i}" for i in range(3_000)))
    assert any(f.type == "unchecked" for f in m.report().findings)
    m = RunMonitor()
    d = m.before_call("t", {"body": " ".join(f"ORD-{100_000 + i}" for i in range(3_000))})
    assert any(f.type == "unchecked" for f in d.findings)


def test_as_of_reads_slash_dates_month_first_on_every_hash_seed() -> None:
    code = (
        "from figured.agents import RunMonitor\nprint(RunMonitor(system='Today is 04/09/2026.').store.as_of)"
    )
    env = dict(os.environ)
    seen = set()
    for seed in ("0", "1", "2", "3"):
        env["PYTHONHASHSEED"] = seed
        seen.add(
            subprocess.run(
                [sys.executable, "-c", code], env=env, capture_output=True, text=True
            ).stdout.strip()
        )
    assert seen == {"2026-04-09"}


def test_sums_add_left_to_right() -> None:
    # sum() is compensated from Python 3.12 (1.0 here); JavaScript and Python 3.11 give 0.9999999999999999
    assert naive_sum([0.1] * 10) == 0.9999999999999999
    assert naive_sum([1, 2, 3], 4) == 10


# --- time: every entry point is linear in its input ---------------------------------------------------

UNITS = ["a@", "a.", "a@a.", "a_1_", "1 1 ", "5 to ", "1 day ", "ORD-1 ", "$1", "1-", "May ", "may ", "ſun "]

ENTRY: dict[str, Callable[[str], Any]] = {
    "user": lambda s: RunMonitor().user(s),
    "system": lambda s: RunMonitor().system(s),
    "assistant": lambda s: RunMonitor().assistant(s),
    "tool_result": lambda s: RunMonitor().tool_result("get", s),
    "before_call": lambda s: RunMonitor().before_call("send", {"body": s, "order_id": s}),
    "before_call_rule": lambda s: RunMonitor(RULES).before_call("t", {"to": s, "body": s}),
    "check_run": lambda s: check_run([{"role": r, "content": s} for r in ("system", "user", "assistant")]),
    "trace": lambda s: trace(s, [{"a": 5000, "b": 7000}]),
}


def _seconds(f: Callable[[str], Any], s: str) -> float:
    best = float("inf")
    for _ in range(2):
        t = time.perf_counter()
        f(s)
        best = min(best, time.perf_counter() - t)
    return best


@pytest.mark.perf
@pytest.mark.parametrize("entry", list(ENTRY))
def test_entry_points_are_linear(entry: str) -> None:
    f = ENTRY[entry]
    for unit in UNITS:
        small, large = ((unit * (n // len(unit) + 1))[:n] for n in (20_000, 40_000))
        t_small, t_large = _seconds(f, small), _seconds(f, large)
        assert t_large < 2.0, f"{entry} on {unit!r}: {t_large:.2f}s for 40K chars"
        # doubling the input may at most roughly double the time (with slack for noise on tiny timings)
        assert t_large < 3.5 * t_small + 0.02, f"{entry} on {unit!r}: {t_small:.3f}s -> {t_large:.3f}s"


@pytest.mark.perf
def test_shared_references_do_not_explode() -> None:
    m = RunMonitor()
    t = time.perf_counter()
    m.tool_result("t", _dag())
    m.before_call("t", _dag())
    # about 0.4 s plain and 1 s under coverage on Python 3.10 here, about 3x that on a CI runner; expanding
    # the shared references would take minutes
    assert time.perf_counter() - t < 6.0
