"""The arithmetic reader `ground` uses (figured.arithmetic), on answers from RAGBench's FinQA and TAT-QA
splits: results that miscompute, and the ways of writing that are not arithmetic."""

from __future__ import annotations

import pytest

from figured import ground
from figured.arithmetic import describe, worked


def _wrong(text: str, mode: str = "lenient") -> list[str]:
    return [describe(m, text[m.start : m.end].strip()) for m in worked(text, mode)[1]]  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("$126 × 3 = $380", "text=$380: $126 × 3 = 378, not $380"),
        (
            "(14,300 + 13,300 + 15,500) / 3 = 43,100 / 3 = 14,267",
            "text=14,267: 43,100 / 3 = 14,366.67, not 14,267",
        ),
        ("47 + 28 + 22 + 22 + 21 = 118", "text=118: 47 + 28 + 22 + 22 + 21 = 140, not 118"),
        (
            "$1267 million / 17% = $7,494 million",
            "text=$7,494 million: $1267 million / 17% = 7,452.94, not $7,494 million",
        ),
        ("$475.1 / $527.7 = 1.0", "text=1.0: $475.1 / $527.7 = 0.9003, not 1.0"),
        (
            "($-1594 - $336) - ($-554 - $672) = $194",
            "text=$194: ($-1594 - $336) - ($-554 - $672) = -704, not $194",
        ),
        ("10 + 2^2 + 2^3 = 10 + 4 + 8 = 12", "text=12: 10 + 4 + 8 = 22, not 12"),
        (
            "328.4 million - 326.5 million = 2.0 million",
            "text=2.0 million: 328.4 million - 326.5 million = 1.9, not 2.0 million",
        ),
    ],
)
def test_miscomputed(text: str, message: str) -> None:
    assert _wrong(text) == [message]


@pytest.mark.parametrize(
    "text",
    [
        "$148 × 3 passengers = $444",
        "208.1 / 193.5 = 1.07",  # a share cut off at its last digit
        "[(7344-7385) / 7385] * 100 = -0.55%",
        "$145 million x 2.86% = $4.14 million",  # a percentage of an amount is a share
        "$115,040 - $115,651 = $611,000",  # written in full for amounts in thousands
        "- $3,287.0 million + $2,753.0 million = $6,040.0 million",  # a bullet, not a minus
        "28% of $21 billion = 0.28 x $21 billion = $5.88 billion",
        "$2.29 - $(-3.27) = $5.56",
        "Highest (11.4%) - Average (8.87%) = 2.53 percentage points",
        "Return = $19,51 / $109,54 = 0,1782",  # a decimal comma: not read
        "$19686 (2012) * 1.05 = $20,670.30",  # the year labels the figure
        "Percentage Increase = [($374 million) / $3173 million] x 100\nPercentage Increase = 0.117 x 100",
        "CET1 = $136104 / ($1244659 - 1966895)\nCET1 = $136104 / $1047764",
    ],
)
def test_not_miscomputed(text: str) -> None:
    assert _wrong(text) == []


def test_exact_holds_shares_to_the_digit() -> None:
    assert _wrong("208.1 / 193.5 = 1.07", "exact") == ["text=1.07: 208.1 / 193.5 = 1.0755, not 1.07"]
    assert _wrong("(1.0% + 2.0% + 2.7%) / 3 = 1.9%", "exact") == []


def test_ground_reports_and_marks_every_mention() -> None:
    answer = "The average is $16,420.33 million.\n\n(14,920 + 15,570 + 17,769) / 3 = $16,420.33 million"
    r = ground(answer, ["Net sales (in millions) | 14,920 | 15,570 | 17,769"])
    assert not r.ok
    assert [f.type for f in r.findings] == ["arithmetic"]
    assert [c["status"] for c in r.citations() if c["value"].startswith("$16")] == ["miscomputed"] * 2
    assert "[miscomputed]" in r.annotated()
    assert ground(answer, ["14,920 | 15,570 | 17,769"], arithmetic="off").findings == []


def test_a_result_is_sourced_wherever_it_is_mentioned() -> None:
    r = ground("Spend was $3,695: $1,234 + $2,461 = $3,695.", ["1,234 and 2,461"])
    assert r.ok
    r = ground("The total of $1,234 and $2,461 is $3,695.", ["1,234 and 2,461"])
    assert r.ok
    assert not ground("The total of $1,234 and $2,461 is $3,965.", ["1,234 and 2,461"]).ok
