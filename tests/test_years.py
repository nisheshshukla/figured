"""`ground` checks the years an answer states: each must be in a source or the question."""

from __future__ import annotations

import pytest

from figured.grounding import ground


def _years(answer: str, sources: list[object], **kw: object) -> dict[str, str]:
    r = ground(answer, sources, **kw)  # type: ignore[arg-type]
    return {str(c.value): c.status for c in r.checks if c.kind == "year"}


@pytest.mark.parametrize(
    ("source", "written"),
    [
        ("Sales in 2018 were flat.", "as a token"),
        ("Fiscal 2017-18 results", "in a fiscal range"),
        ("FY18 results", "as FY18"),
        ("Results for fiscal 18", "as fiscal 18"),
        ("Class of '18", "as '18"),
        ("Year 2 0 1 8 total", "spaced"),
        ({"note": "line\n2018 total"}, "after a JSON escape"),
        ({"note": "their\u00a02018 total"}, "after a JSON unicode escape"),
    ],
)
def test_found(source: object, written: str) -> None:
    assert _years("It was 2018.", [source]) == {"2018": "sourced"}, written


def test_not_found() -> None:
    assert _years("It was 2014.", ["Sales in 2018 were flat."]) == {"2014": "unsourced"}


def test_the_question_is_a_source() -> None:
    assert _years("It was 2015.", ["Sales were flat."], question="What about 2015?") == {"2015": "sourced"}


@pytest.mark.parametrize(
    "answer",
    [
        "It cost $2015.",  # an amount
        "It was 2015.5 units.",  # a decimal
        "A year looks like 1999.",  # a format example
        "It was 12:2015.",  # not a year
        "Order ORD2015 shipped.",  # part of an identifier
        "Growth was 2015%.",
    ],
)
def test_not_a_year(answer: str) -> None:
    assert _years(answer, ["nothing here"]) == {}


def test_a_date_holds_its_year() -> None:
    r = ground("The deal closed on March 3, 2016.", ["Deal: March 3, 2016."])
    assert [c.kind for c in r.checks] == ["date"]


def test_off() -> None:
    assert _years("It was 2014.", ["Sales in 2018."], years=False) == {}


def test_quoted() -> None:
    r = ground("It was 2018.", ["Sales in 2018 were flat."])
    [c] = r.citations()
    assert c["quote"]["text"] == "Sales in 2018 were flat."
