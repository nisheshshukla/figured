"""`ground(..., percentages=True)`: percentages an answer states, found in or worked out from the sources."""

from __future__ import annotations

import pytest

from figured.arithmetic import Mode
from figured.grounding import ground

TABLE = (
    'Fiscal 2019 [["($ in millions)", ""], ["Segment", "2019", "2018", "% Inc"], '
    '["Refrigerated", "2,804.0", "2,753.0", "2%"], ["International", "793.4", "843.5", "(6)%"]]. '
    "Margin was 41.2% in 2018 and 44.7% in 2019."
)


def _percents(answer: str, sources: list[str], arithmetic: Mode = "lenient") -> dict[str, tuple[str, str]]:
    r = ground(answer, sources, percentages=True, arithmetic=arithmetic)
    return {str(c.value): (c.status, c.how) for c in r.checks if c.kind == "percent"}


def test_off_by_default() -> None:
    r = ground("Costs rose 12%.", [TABLE])
    assert r.ok and not [c for c in r.checks if c.kind == "percent"]


@pytest.mark.parametrize(
    ("answer", "how"),
    [
        ("Refrigerated grew 2%.", "exact"),  # as a source writes it
        ("Refrigerated grew 1.9%.", "derived:ratio"),  # one row: (2,804.0 - 2,753.0) / 2,753.0
        ("International fell 5.9%.", "derived:ratio"),
        ("The margin rose 3.5 percent.", "derived:points"),  # 44.7% - 41.2%
        ("The margin averaged 42.95%.", "derived:points"),
        ("International was 28.3% of Refrigerated in 2019.", "derived:ratio"),  # one column: 793.4 / 2,804.0
    ],
)
def test_found(answer: str, how: str) -> None:
    [(status, got)] = _percents(answer, [TABLE]).values()
    assert (status, got) == ("sourced", how)


def test_not_found() -> None:
    assert _percents("Costs rose 12%.", [TABLE]) == {"12%": ("unsourced", "")}


def test_a_number_a_source_writes_without_the_sign() -> None:
    assert _percents("Rain is 35% likely.", ['{"chance_of_rain": 35}'])["35%"][0] == "sourced"
    # to the digit written, with no slack
    assert _percents("Rain is 35.1% likely.", ['{"chance_of_rain": 35}'])["35.1%"][0] == "unsourced"


def test_the_answers_arithmetic() -> None:
    answer = "Share = $672 / $8,109 = 0.0829 or 8.29%. So 8.29% of the cost was land."
    got = _percents(answer, ["land 672, gross 8109"])
    assert got == {"8.29%": ("sourced", "derived:arithmetic")}


def test_arithmetic_on_values_no_source_gives_does_not_vouch() -> None:
    answer = "Share = $700 / $8,000 = 0.0875 or 8.75%."
    assert _percents(answer, ["land 672, gross 8109"])["8.75%"][0] == "unsourced"


def test_points_between_percentages_the_answer_states() -> None:
    sources = ['[["Item", "2019", "2018"], ["Gross profit", "40.0", "50.9"]]']
    got = _percents("Gross profit fell from 50.9% to 40.0%, a drop of 10.9%.", sources)
    assert got["50.9%"][0] == got["40.0%"][0] == "sourced"
    assert got["10.9%"] == ("sourced", "derived:points")


def test_a_miscomputed_percentage_is_one_finding() -> None:
    r = ground("The mean is (41.2% + 44.7%) / 2 = 43.95%.", [TABLE], percentages=True)
    assert [c.how for c in r.checks if str(c.value) == "43.95%"] == ["arithmetic"]


def test_exact_mode_holds_the_last_digit() -> None:
    sources = ["Refrigerated 2,804.0 against 2,753.0."]
    assert _percents("Sales rose 1.86%.", sources)["1.86%"][0] == "sourced"  # 1.8525, within 0.5%
    assert _percents("Sales rose 1.86%.", sources, arithmetic="exact")["1.86%"][0] == "unsourced"


def test_quotes() -> None:
    r = ground("Refrigerated grew 2%, or 1.9% unrounded.", [TABLE], percentages=True)
    quoted = {c["value"]: "quote" in c for c in r.citations() if c["kind"] == "percent"}
    # a percentage worked out from the source's numbers has nothing there to quote
    assert quoted == {"2%": True, "1.9%": False}
