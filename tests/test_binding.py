"""`ground` marks numbers a source holds that the answer contradicts: the wrong year or direction."""

from __future__ import annotations

import json

from figured.grounding import ground

TABLE = "(in millions) " + json.dumps(
    [
        ["", "2019", "2018", "2017"],
        ["Total deferred tax liabilities", "104", "89", "70"],
        ["Deferred revenue", "5", "4", "3"],
        ["Stock options", "17", "21", "24"],
    ]
)


def _contradicted(answer: str, sources: list[object] | None = None, **kw: object) -> dict[str, str]:
    r = ground(answer, sources or [TABLE], **kw)  # type: ignore[arg-type]
    return {c["value"]: c["explanation"] for c in r.citations() if c["status"] == "contradicted"}


def test_wrong_year() -> None:
    got = _contradicted("Total deferred tax liabilities were $104 million in 2018 and $89 million in 2019.")
    assert got == {
        "$104 million": "under 2019 in its table, not 2018 (2018: 89)",
        "$89 million": "under 2018 in its table, not 2019 (2019: 104)",
    }


def test_right_year() -> None:
    answer = "Total deferred tax liabilities were $104 million in 2019 and $89 million in 2018."
    assert _contradicted(answer) == {}


def test_under_its_year_in_another_row() -> None:
    # 2018's ending balance is 2019's beginning balance: the value is under the year the answer gives it, in
    # a row whose label ("Balance at the end of the fiscal year") is all common words
    table = json.dumps(
        [
            ["", "2019", "2018"],
            ["Balance at the beginning of the fiscal year", "$1,264", "$1,626"],
            ["Balance at the end of the fiscal year", "$1,258", "$1,264"],
        ]
    )
    answer = "At the end of fiscal year 2018, the ending balance of the beginning amounts was $1,264,000."
    assert _contradicted(answer, [table]) == {}


def test_respectively() -> None:
    assert _contradicted("Deferred revenue for 2019, 2018 and 2017 was $5, $4 and $3, respectively.") == {}
    got = _contradicted("Deferred revenue for 2019, 2018 and 2017 was $4, $5 and $3, respectively.")
    assert set(got) == {"$4", "$5"}


def test_year_on_its_line() -> None:
    assert _contradicted("Stock options:\n2019: $17 million\n2018: $21 million") == {}
    got = _contradicted("Stock options:\n2019: $21 million\n2018: $17 million")
    assert set(got) == {"$21 million", "$17 million"}


def test_arithmetic_and_bounds_are_not_bound() -> None:
    assert _contradicted("Stock options in 2019 changed by ($17 - $21) million.") == {}
    assert _contradicted("Stock option expense in 2019 was less than $21 million.") == {}


def test_the_row_must_be_named() -> None:
    # 21 is under 2018, but nothing in the answer names the stock options row
    assert _contradicted("Rent in 2019 was $21 million.") == {}


def test_a_row_of_dashes_is_no_header() -> None:
    # FinQA prints a dash as "2014"
    src = json.dumps([["period", "shares"], ["august 2013", "6640563"], ["september 2013", "2014", "2014"]])
    assert _contradicted("Shares bought in August 2013 were 6,640,563.", [src]) == {}


def test_records() -> None:
    src = json.dumps([{"item": "Stock options", "2019": 17, "2018": 21}])
    assert set(_contradicted("Stock options were $21 in 2019.", [src])) == {"$21"}


def test_direction() -> None:
    got = _contradicted("Stock options decreased from $21 million in 2018 to $24 million in 2017.")
    assert got == {"$24 million": "decreased from $21 million to $24 million"}
    assert _contradicted("Stock options fell from $21 million in 2018 to $17 million in 2019.") == {}
    assert _contradicted("Maturities ranging from 3 to 10 years.", ["3 to 10 years"]) == {}


def test_off() -> None:
    answer = "Total deferred tax liabilities were $104 million in 2018."
    assert ground(answer, [TABLE], contradictions=False).ok
    assert not ground(answer, [TABLE]).ok


def test_cited_where_the_value_is() -> None:
    r = ground("Total deferred tax liabilities were $104 million in 2018.", [TABLE])
    [c] = [c for c in r.citations() if c["status"] == "contradicted"]
    assert c["source"] == "source1"
    assert "104" in c["quote"]["text"]
    assert "[contradicted]" in r.annotated()
    assert "under 2019 in its table, not 2018" in r.explain()


def test_markdown_and_html_tables() -> None:
    md = "(in millions)\n| | 2019 | 2018 |\n|---|---|---|\n| Total deferred tax liabilities | 104 | 89 |\n"
    html = (
        "<table><tr><th>(in millions)</th><th>2019</th><th>2018</th></tr>"
        "<tr><td>Total deferred tax <i>liabilities</i></td><td>$104</td><td>$89</td></tr></table>"
    )
    answer = "Total deferred tax liabilities were $104 million in 2018."
    for source in (md, html):
        want = {"$104 million": "under 2019 in its table, not 2018 (2018: 89)"}
        assert _contradicted(answer, [source]) == want
        assert _contradicted("Total deferred tax liabilities were $104 million in 2019.", [source]) == {}


def test_table_reader() -> None:
    from figured.binding import _rows

    md = "| a | b |\n| :--- | ---: |\n|  c  | d |\n\nprose | with | pipes\n| e | f |"
    assert _rows(md) == [[["a", "b"], ["c", "d"]]]  # the rule row is skipped; a lone row is no table
    html = (
        "<TABLE><tr><td>R&amp;D&nbsp;costs</td><td>&#50;&#x30;19</td></tr><tr><td></td><td></td></tr>"
        "<tr><td>&#0; &#xD800; &bogus;</td><td><b>x</b>\n y</td></tr></TABLE>"
    )
    assert _rows(html) == [[["R&D costs", "2019"], ["&#0; &#xD800; &bogus;", "x y"]]]
    assert _rows("<table><tr><td>one row</td></tr></table>") == []


def test_comparing_sentences() -> None:
    table = (
        '(in thousands) [["", "2023", "2022"], ["Rent", "340", "315"], ["Income from leasing", "12", "9"]]'
    )
    # a year across "from", "than", "compared" from the number is the other side's
    assert _contradicted("Rent was $340 in the fourth quarter, up from $315 in 2022.", [table]) == {}
    assert _contradicted("Rent of $340 rose $25 from the year ended 2022.", [table]) == {}
    assert _contradicted("Rent was $340 this year, higher than in 2022.", [table]) == {}
    # a bound's "than", closed by a comma, and a noun's "from" set nothing against the number
    assert set(_contradicted("In 2023, rent was less than $400, specifically $315.", [table])) == {"$315"}
    assert set(_contradicted("In 2022, income from leasing and rent was $340.", [table])) == {"$340"}
    # a cue ties the number to its year across the comparing word
    assert set(_contradicted("Rent compared with 2022 was $315 in 2023.", [table])) == {"$315"}
