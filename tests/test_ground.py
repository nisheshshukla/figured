"""ground(): every value an answer states is in its sources. tests/vectors/ground.json is the shared
contract (python -m tests.export_ground writes it); js/test/ground.test.ts holds TypeScript to it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import figured
from figured.grounding import GroundReport, ground

from .export_ground import CASES, cited, report, support

VECTORS = json.loads((Path(__file__).parent / "vectors" / "ground.json").read_text())


def test_vectors_are_current() -> None:
    current = [{**c, "report": report(c), "cited": cited(c), "support": support(c)} for c in CASES]
    assert current == VECTORS, "run `python -m tests.export_ground`"


@pytest.mark.parametrize("vector", VECTORS, ids=[v["id"] for v in VECTORS])
def test_vector(vector: dict[str, Any]) -> None:
    assert report(vector) == vector["report"]
    assert cited(vector) == vector["cited"]
    assert support(vector) == vector["support"]


def test_top_level_export_and_explain() -> None:
    assert figured.ground is ground
    r = figured.ground("Order ORD-88231 arrives March 15.", [{"order_id": "ORD-88213", "eta": "2025-03-14"}])
    assert isinstance(r, GroundReport)
    assert (r.ok, r.unsourced) == (False, ["ORD-88231", "March 15"])
    assert r.explain().splitlines()[0] == "UNSOURCED · 2 checked · 2 unsourced"


def test_sources_shapes() -> None:
    row = {"id": "ORD-88213"}
    assert ground("ORD-88213", row).ok  # one object is one source
    assert ground("ORD-88213", "see ORD-88213").ok  # one passage
    named = ground("ORD-88213", [("orders", row)])
    assert named.to_dict()["values"][0]["source"] == "orders"
    assert ground("ORD-88213", None, question="ORD-88213").ok
    assert not ground("ORD-88213").ok
    with pytest.raises(ValueError, match="1 labels for 2 sources"):
        ground("x", [row, row], labels=["a"])


def test_answer_does_not_vouch_for_itself() -> None:
    # a value the answer states twice is still unsourced twice; a made-up operand makes no total
    r = ground("Pay $300 + $113 = $413. Again: $413.", [{"note": "no amounts here"}])
    assert r.unsourced == ["$300", "$113", "$413", "$413"]


def test_times_are_checked_in_answers_not_by_default_in_agent_messages() -> None:
    from figured.agents import AgentPolicy, RunMonitor

    hours = {"hours": {"Tuesday": "16:30-21:0"}}
    assert ground("Open 4:30 PM to 9 PM.", [hours]).ok
    assert ground("Open 4:30 AM to 9 PM.", [hours]).unsourced == ["4:30 AM"]
    assert ground("Open 4:30 AM.", [hours], policy=AgentPolicy()).ok  # a policy of your own: no "time"
    m = RunMonitor()
    m.tool_result("hours", hours)
    assert m.assistant("Open 4:30 AM.") == []  # advice and conversions in an agent's messages
    timed = RunMonitor(AgentPolicy(kinds=AgentPolicy().kinds | {"time"}))
    timed.tool_result("hours", hours)
    assert [c.status for c in timed.assistant("Open 4:30 AM.")] == ["unsourced"]


def test_extractive_question_does_not_vouch() -> None:
    src = ["The tower was built by Gustave Eiffel's company for the 1889 World's Fair."]
    q = "Was the tower designed in Lyon?"
    assert ground("The tower was designed in Lyon.", src, question=q).ok  # off by default
    r = ground("The tower was designed in Lyon.", src, question=q, extractive=True)
    assert not r.ok
    assert [c.kind for c in r.checks] == ["sentence"]
    assert [f.type for f in r.findings] == ["unsupported_words"]
    assert 'no source holds "designed", "Lyon"' in r.findings[0].message
    assert ground("built by Gustave Eiffel's company", src, extractive=True).ok


def test_question_scale() -> None:
    src = ["Statement of income (in millions): Net revenues 38,655; Cost of goods sold 15,357"]
    q = "What were net revenues? Answer in USD billions."
    assert not ground("Net revenues were $38.66.", src).ok  # no scale asked
    r = ground("Net revenues were $38.66, costs $15.40.", src, question=q)
    assert [(c.status, c.how) for c in r.checks] == [("sourced", "scaled"), ("unsourced", "")]
    assert r.checks[0].explanation == "38,655 in millions, in billions as the question asks"


def test_structured_answer() -> None:
    doc = "Invoice INV-2041, dated 2024-03-14. Steel bolts x 12. Credit ($1,250). Revenue $412 million."
    r = ground(
        {
            "id": "INV-2041",
            "date": "March 14, 2024",
            "lines": [{"item": "Steel bolts", "qty": 12}],
            "x": None,
        },
        [doc],
    )
    assert r.ok
    assert [c["path"] for c in r.citations()] == ["id", "date", "lines[0].qty"]
    assert "start" not in r.citations()[0]
    # a number must be one the document writes: counts included, sign aside, a scaled figure as written
    assert ground({"credit": -1250, "revenue": 412, "revenue_usd": 412e6}, [doc]).ok
    bad = ground({"qty": 13, "item": "Copper wire", "flag": True}, [doc])
    assert bad.unsourced == ["13", "Copper wire"]
    assert [v["path"] for v in bad.to_dict()["values"]] == ["qty", "item"]
    assert bad.annotated() == "qty: 13 [not in sources]\nitem: Copper wire [not in sources]"
    # a field is checked as the same text would be on its own
    assert ground({"a": "$5 and $7, $12 in all", "b": "$13"}, ["$5 and $7"]).unsourced == ["$13"]
    assert ground({"b": "$12"}, ["$5 and $7"]).ok == ground("$12", ["$5 and $7"]).ok
    # the text path is unchanged: a string is still an answer
    assert ground("Invoice INV-2041.", [doc]).citations()[0]["start"] == 8


def test_digits_with_a_leading_zero_match_as_written() -> None:
    # read as 1,091 or 7,070, they are no number a source holds: a run of five digits or more is an identifier
    # there. The digits as written, as a whole token, source them
    assert ground("Check 001091 cleared.", ["001091 10-06-2022 Northwind $240.00"]).ok
    assert ground("Ship to Rutherford, NJ 07070.", ["Rutherford, NJ 07070"]).ok
    assert ground({"cusip": "020002101", "zip": "07070"}, ["CUSIP 020002101, NJ 07070"]).ok
    assert not ground("Check 001092 cleared.", ["001091 10-06-2022"]).ok  # another number
    assert not ground("Check 001091 cleared.", ["1001091 10-06-2022"]).ok  # inside a longer run
    assert ground("Check 001091 cleared.", ["001091"]).citations()[0]["source"] == "source1"


def test_near_flags_a_string_whose_words_are_far_apart() -> None:
    # one "sentence" of a text layer's table: every word of a name stands in it, but rows apart
    rows = [f"{w} Holdings Senior Notes due {2027 + k} {1000 + k:,}" for k, w in enumerate("abcdefghij")]
    names = [f"{w}{w}stone{k}" for k, w in enumerate("abcdefghij")]
    doc = "Schedule of investments   " + "   ".join(
        r.replace(r[0], n, 1) for r, n in zip(rows, names, strict=True)
    )
    copied = {"holdings": [{"name": f"{names[0]} Holdings Senior Notes due 2027"}, {"name": names[3]}]}
    assert ground(copied, [doc], near=True).ok
    far = {"holdings": [{"name": f"{names[0]} {names[9]}"}]}
    assert ground(far, [doc]).ok
    r = ground(far, [doc], near=True)
    assert [c["status"] for c in r.citations()] == ["unsourced"]
    assert "never near each other" in r.citations()[0]["explanation"]
    # text answers are not affected
    assert ground(f"{names[0]} {names[9]} issued notes.", [doc], near=True).ok


def test_mln_and_bln_are_scale_words() -> None:
    chat = ["Tom: I sold the car for 5 mln bucks!\nAnn: wow. Revenue was 2.3 bln last year."]
    assert ground("Tom sold the car for 5 million dollars; revenue was $2.3 billion.", chat).ok
    assert not ground("Tom sold the car for 6 million dollars.", chat).ok


def test_a_field_read_as_several_sentences_is_checked() -> None:
    src = [
        "This Agreement is between Acme Holdings, LLC and Bob Smith. Either party may terminate on notice."
    ]
    for v in ("JAMES W. NANTZ III", "Glu Mobile, Inc. f/k/a Sorrent, Inc.", "Pharmaceutical Co. LTD."):
        r = ground({"party": v}, src)
        assert [(c.kind, c.status) for c in r.checks] == [("sentence", "unsourced")], v
        assert r.checks[0].explanation.startswith("no source holds")
        assert not ground(v, src, extractive=True).ok, v
    assert ground({"party": "Acme Holdings, LLC", "clause": "Either party may terminate. On notice."}, src).ok
    # a paragraph of real sentences as a text answer is left to support(), as before
    assert ground("Acme signed it. Bob Smith runs a bakery.", src, extractive=True).ok


def test_a_number_typed_as_a_string_must_be_written_as_such() -> None:
    receipt = "Nasi goreng x2 18.000\nEs teh x1 7.000\nperiod 04 to 06\nTOTAL Rp 25.000"
    good = {"lines": [{"price": "18.000", "qty": "x2"}], "total": "Rp 25.000", "paid": "25.000"}
    assert ground(good, [receipt]).ok
    r = ground({"total": "31.500", "qty": "x3", "period": "04/06/"}, [receipt])
    got = {c.value: (c.status, c.explanation) for c in r.checks}
    assert got["31.500"] == ("unsourced", 'no source writes "31.500"')
    assert got["x3"] == ("unsourced", 'no source writes "3"')
    assert got["04/06/"] == ("unsourced", 'no source writes "04", "06" together, in that order')
    # a span of the source with its separators changed, a date, and a text answer are checked as before
    assert ground({"id": "13342B105"}, ["CUSIP 13342B 105"]).ok
    assert ground({"when": "12/17/2009"}, ["on 12/17/2009"]).ok
    assert ground("The total is 31.500", [receipt]).ok


def test_a_value_with_no_content_word_must_be_written_as_such() -> None:
    order = "Order KXYZ\nLine 1 Su 530p-6p\nLine 2 Sa 6p-630p\nLine 3 1230-1p\nLine 4 Buyer: ACME"
    good = {"a": "Su 530p-6p", "b": "SA\n6p-630p", "twice": "Su 530p-6p Su 530p-6p", "initials": "N M"}
    assert ground(good, [order]).ok
    r = ground({"a": "Su 4p-5p", "b": "Sa 7p-730p", "who": "WHO", "q": "Q4"}, [order])
    got = {c.value: (c.status, c.explanation) for c in r.checks}
    why = "no source writes this value, punctuation and spacing aside"
    assert got == {v: ("unsourced", why) for v in ("Su 4p-5p", "Sa 7p-730p", "WHO", "Q4")}
    assert [f.type for f in r.findings] == ["unsourced"] * 4
    # a text answer is checked as before
    assert ground("Su 4p-5p", [order]).ok


def test_near_with_rows_passes_a_name_composed_from_its_heading_and_row() -> None:
    doc = (
        "Issuers include Northwind Capital Inc and Delta Freight, listed below by issuer with par and "
        "value in dollars and each coupon and maturity as written, every holding on its own line of "
        "the schedule, some as senior secured notes, rated where a rating exists and grouped by "
        "sector over the next decade, with the par and the value of each holding in dollars as of the "
        "close of the period and every rating as the agency publishes it, by the order the issuers "
        "appear in the schedule that follows\n"
        "Delta Freight LLC\n"
        "  Notes 5.00% due 2029 CUSIP 247361ZK1 par 500,000 value 480,000\n"
        "Northwind Capital Inc\n"
        + "".join(
            f"  Notes {6 + k}.00% due 203{k} CUSIP 66859{k}AA{k} par {k + 1},000,000 value 9{k}0,000\n"
            for k in range(6)
        )
        + "  Senior Secured Notes 9.50% due 2034 CUSIP 668594AB2 par 1,250,000 value 1,302,500\n"
    )
    rec = lambda n, c, p, v: {"name": n, "cusip": c, "par": p, "value": v}  # noqa: E731
    good = rec("Northwind Capital Inc Senior Secured Notes 9.50% 2034", "668594AB2", 1250000, 1302500)
    wrong = rec("Delta Freight Senior Secured Notes 9.50% 2034", "668594AB2", 1250000, 1302500)
    other = rec("Delta Freight LLC Notes 5.00% 2029", "247361ZK1", 500000, 480000)
    flagged = lambda r: [c["path"] for c in r.citations() if c["status"] != "sourced"]  # noqa: E731
    assert "h[1].name" not in flagged(ground({"h": [other, good]}, [doc]))
    assert "h[1].name" in flagged(ground({"h": [other, good]}, [doc], near=True))
    r = ground({"h": [other, good]}, [doc], near=True, rows=True)
    assert "h[1].name" not in flagged(r)
    assert not any("never near" in f.message for f in r.findings)
    r = ground({"h": [other, wrong]}, [doc], near=True, rows=True)
    assert "h[1].name" in flagged(r)
    assert sum("never near" in f.message for f in r.findings) == 1


def test_rows_catch_a_value_read_from_another_records_row() -> None:
    doc = (
        "Check   Date        Payee              Amount\n"
        "001091  2022-10-06  Northwind Traders  240.00\n"
        "001092  2022-10-07  Harbor Freight     115.25\n"
        "        reissued    Harbor Freight     240.00\n"
        "001093  2022-10-09  Blue Ridge Paper    98.50\n"
    )
    rec = lambda n, d, a: {"no": n, "date": d, "amount": a}  # noqa: E731
    good = {"checks": [rec("001091", "2022-10-06", 240.0), rec("001092", "2022-10-07", 115.25)]}
    good["checks"].append(rec("001093", "2022-10-09", 98.5))
    assert ground(good, [doc], rows=True).ok
    # checks[0] given checks[2]'s amount: written in the document, so only the row check sees it
    bad = {"checks": [rec("001091", "2022-10-06", 98.5), *good["checks"][1:]]}
    assert ground(bad, [doc]).ok
    r = ground(bad, [doc], rows=True)
    assert r.citations()[2]["status"] == "contradicted"
    assert "checks[2]" in r.citations()[2]["explanation"]
    assert [c["status"] for c in r.citations()].count("contradicted") == 1
    # a value on a line of its own block (the line after its row) is its own: checks[1] reissued for 240.00
    moved = {"checks": [good["checks"][0], rec("001092", "2022-10-07", 240.0), good["checks"][2]]}
    assert ground(moved, [doc], rows=True).ok
    # text answers and records with no row are not affected
    assert ground("Check 001091 paid 98.50.", [doc], rows=True).ok
    assert ground({"checks": [{"amount": 98.5}, {"amount": 240.0}]}, [doc], rows=True).ok


def test_rows_find_a_receipt_line_by_its_name() -> None:
    # a receipt's line holds one located value (a count under 100 does not count): its name marks its row
    doc = (
        "CAFE NORTHWIND\n"
        "Iced Americano      2   36,000\n"
        "Chicken Sandwich    1   42,500\n"
        "Lemon Tea           1   18,000\n"
        "TOTAL                   96,500\n"
    )
    item = lambda nm, cnt, price: {"nm": nm, "cnt": cnt, "price": price}  # noqa: E731
    good = [item("Iced Americano", 2, 36000), item("Chicken Sandwich", 1, 42500), item("Lemon Tea", 1, 18000)]
    assert ground({"menu": good}, [doc], rows=True).ok
    # the sandwich given the tea's price: written in the receipt, so only the row check sees it
    bad = {"menu": [good[0], item("Chicken Sandwich", 1, 18000), good[2]]}
    assert ground(bad, [doc]).ok
    r = ground(bad, [doc], rows=True)
    assert [(c["path"], c["status"]) for c in r.citations() if c["status"] != "sourced"] == [
        ("menu[1].price", "contradicted")
    ]
    assert "menu[2]" in next(c for c in r.citations() if c["path"] == "menu[1].price")["explanation"]
    # a name on two lines marks no row: the tea's row is not known, and nothing is flagged
    assert ground(bad, [doc + "Lemon Tea refill    1   18,000\n"], rows=True).ok
    # a value ten records or more hold in one field (their page) is no one record's: "Suite 100" on another
    # record's row does not make a page 100 read from it
    names = ["Alder", "Birch", "Cedar", "Hazel", "Larch", "Maple", "Rowan", "Spruce", "Willow", "Yew Tree"]
    page = "Creditor Matrix\nAcme Supply Suite 100 Main Street\n"
    page += "".join(f"{n} Holdings  Address Redacted\n" for n in names) + "Page 100\n"
    recs = [{"name": f"{n} Holdings", "page": 100} for n in ["Acme Supply", *names]]
    recs[0]["name"] = "Acme Supply"
    assert ground({"creditors": recs}, [page], rows=True).ok


def test_omissions_flag_a_field_left_empty_when_the_document_labels_a_value() -> None:
    receipt = "CAFE NORTHWIND\nCOFFEE 31,500\nTOTAL      31,500\nCASH 50,000"
    assert ground({"total": None}, [receipt]).ok  # off by default: a null is not checked
    r = ground({"store": "Cafe Northwind", "total": None}, [receipt], omissions=True)
    assert not r.ok and r.unsourced == ["null"]
    c = r.citations()[0]
    assert (c["path"], c["kind"], c["status"], c["source"]) == ("total", "field", "omitted", "source1")
    assert c["explanation"] == 'the document writes "TOTAL 31,500" but total is empty'
    assert receipt[c["quote"]["start"] : c["quote"]["end"]] == "TOTAL      31,500"
    assert r.annotated() == "store: Cafe Northwind\ntotal: null [omitted: TOTAL 31,500]"
    assert [(f.type, f.message) for f in r.findings] == [("omitted", c["explanation"])]
    assert "✗ total: null" in r.explain() and r.to_dict()["values"][0]["status"] == "omitted"
    # a blank string is empty too; a label inside a line needs ":"; "sub_total" reads "SUB_TOTAL"
    invoice = (
        "INVOICE INV-2207\nSUB_TOTAL : 434.42 EUR\nTAX : 17.96 EUR Shipping Total 9.00\nTOTAL : 452.38 EUR"
    )
    r = ground({"sub_total": "", "tax": 17.96, "total": 452.38}, [invoice], omissions=True)
    assert [(c["path"], c["status"]) for c in r.citations() if c["status"] != "sourced"] == [
        ("sub_total", "omitted")
    ]
    assert ground({"sub_total": 434.42, "total": None}, [invoice], omissions=True).ok is False
    # a heading and a clause after a section number
    contract = "10.3 Governing Law. This Agreement shall be governed by the laws of Delaware."
    assert not ground({"governing_law": None}, [contract], omissions=True).ok


def test_omissions_need_a_plain_label_with_a_value() -> None:
    def omitted(answer: dict[str, Any], doc: str) -> list[str]:
        r = ground(answer, [doc], omissions=True)
        return [c["path"] for c in r.citations() if c["status"] == "omitted"]

    assert omitted({"total": None}, "TOTAL QTY 2") == []  # a count, not an amount
    assert omitted({"total": None}, "Total in words: thirty one thousand") == []
    assert omitted({"agency": None, "product": None}, "Agency:\nProduct:\n") == []  # a blank form
    assert omitted({"fund_lei": None}, "Fund LEI: \u2014") == []  # a placeholder
    assert omitted({"total": None}, "Total: 5.00\nTotal: 9.00") == []  # printed twice
    assert omitted(
        {"date": "12/03/2020", "due_date": None}, "Invoice Date: 12/03/2020 Due Date : 15/04/2020"
    ) == ["due_date"]
    assert omitted({"date": None, "due_date": "15/04/2020"}, "Due Date : 15/04/2020") == []
    assert omitted({"total": None}, '{"total": 31500}') == []  # a record's key is no printed label


def test_omissions_read_a_list_records_row() -> None:
    doc = (
        "Kopi Susu 1 25,000\nRoti Bakar 1 18,000\nNasi Goreng 2 40,000\nTeh Manis 1 8,000\nEs Jeruk 1 12,000"
    )
    names = ["Kopi Susu", "Roti Bakar", "Nasi Goreng", "Teh Manis", "Es Jeruk"]
    menu = [
        {"nm": n, "cnt": 2 if k == 2 else 1, "price": p}
        for k, (n, p) in enumerate(zip(names, [25000, 18000, None, 8000, 12000], strict=True))
    ]
    r = ground({"menu": menu}, [doc], omissions=True)
    c = next(c for c in r.citations() if c["status"] == "omitted")
    assert (c["path"], c["quote"]["text"]) == ("menu[2].price", "Nasi Goreng 2 40,000")
    assert r.annotated().split("\n")[8] == "menu[2].price: null [omitted: Nasi Goreng 2 40,000]"
    # its row writes no number but its count: nothing to have left out
    assert ground({"menu": menu}, [doc.replace("2 40,000", "2")], omissions=True).ok


def test_a_value_printed_after_another_fields_label_is_misbound() -> None:
    invoice = (
        "INVOICE No. INV-2207\nInvoice Date: 12-Mar-2020 Due Date : 11-Apr-2020\n"
        "SUB_TOTAL : 434.42 EUR\nTAX : 17.96 EUR\nTOTAL : 452.38 EUR"
    )
    good = {
        "date": "12-Mar-2020",
        "due_date": "11-Apr-2020",
        "sub_total": 434.42,
        "tax": 17.96,
        "total": 452.38,
    }
    assert ground(good, [invoice]).ok
    r = ground({**good, "sub_total": 452.38, "total": 434.42}, [invoice])
    bad = {c["path"]: c for c in r.citations() if c["status"] != "sourced"}
    assert sorted(bad) == ["sub_total", "total"] and bad["total"]["status"] == "contradicted"
    assert bad["total"]["explanation"] == 'the document writes 434.42 after "SUB_TOTAL", not after "TOTAL"'
    assert "SUB_TOTAL : 434.42" in bad["total"]["quote"]["text"]
    r = ground({**good, "date": "11-Apr-2020", "due_date": "12-Mar-2020"}, [invoice])
    assert [c["path"] for c in r.citations() if c["status"] != "sourced"] == ["date", "due_date"]
    # a value its own label's line also writes is its own; a field whose label is printed nowhere is not held
    assert ground({"sub_total": 434.42, "total": 434.42}, ["SUB_TOTAL : 434.42\nTOTAL : 434.42"]).ok
    assert ground({"amount": 434.42, "total": 452.38}, [invoice]).ok
    # a list's records are not read for labels
    assert ground({"rows": [{"sub_total": 452.38, "total": 434.42}]}, [invoice]).ok


_RECEIPT = (
    "CAFE NORTHWIND\n"
    "Iced Americano      2 x 18,500   37,000\n"
    "Chicken Sandwich    1            42,500\n"
    "Lemon Tea           1            18,000\n"
    "SUBTOTAL                         97,500\n"
    "PB1 10%                           9,750\n"
    "TOTAL                           107,250\n"
)


def _receipt() -> dict[str, Any]:
    return {
        "menu": [
            {"nm": "Iced Americano", "cnt": "2", "unitprice": "18,500", "price": "37,000"},
            {"nm": "Chicken Sandwich", "cnt": "1", "price": "42,500"},
            {"nm": "Lemon Tea", "cnt": "1", "price": "18,000"},
        ],
        "sub_total": {"subtotal_price": "97,500", "tax_price": "9,750"},
        "total": {"total_price": "107,250"},
    }


def test_consistency_flags_a_price_taken_from_another_line() -> None:
    good = _receipt()
    assert ground(good, [_RECEIPT], consistency=True).to_dict() == ground(good, [_RECEIPT]).to_dict()
    # the sandwich given the tea's price: every value is written in the receipt, so only its sums see it
    bad = _receipt()
    bad["menu"][1]["price"] = "18,000"
    assert ground(bad, [_RECEIPT]).ok
    r = ground(bad, [_RECEIPT], consistency=True)
    assert not r.ok
    flags = [c for c in r.citations() if c["status"] != "sourced"]
    assert [(c["path"], c["kind"], c["status"]) for c in flags] == [
        ("menu[1].price", "relation", "inconsistent")
    ]
    assert flags[0]["explanation"] == (
        "menu[1].price is 18,000, but the document prints 42,500 for it, and with 42,500 the 3 price values "
        "of menu sum to subtotal_price"
    )
    assert [f.type for f in r.findings] == ["inconsistent"]
    assert "menu[1].price: 18,000 [source1] [inconsistent]" in r.annotated()
    assert "✗ menu[1].price: 18,000 relation    menu[1].price is 18,000" in r.explain()
    # the total given the subtotal: the document's TOTAL line repairs it
    bad = _receipt()
    bad["total"]["total_price"] = "97,500"
    r = ground(bad, [_RECEIPT], consistency=True)
    assert [(c["path"], c["explanation"]) for c in r.citations() if c["status"] == "inconsistent"] == [
        (
            "total.total_price",
            "total.total_price is 97,500, but the document prints 107,250 for it, and with 107,250 "
            "subtotal_price + tax_price = total_price",
        )
    ]
    # a line's count: 3 x 18,500 is not 37,000, and its row prints 2
    bad = _receipt()
    bad["menu"][0]["cnt"] = "3"
    r = ground(bad, [_RECEIPT], consistency=True)
    assert [c["path"] for c in r.citations() if c["status"] == "inconsistent"] == ["menu[0].cnt"]
    assert "cnt × unitprice = price" in r.findings[0].message
    # off by default, and text answers are not affected
    assert ground(bad, [_RECEIPT]).ok
    text = "The total is 97,500."
    assert ground(text, [_RECEIPT], consistency=True).to_dict() == ground(text, [_RECEIPT]).to_dict()


def test_consistency_notes_what_the_document_does_not_vouch_for() -> None:
    # an invoice whose printed totals do not add up: the extraction is right, so a note only
    doc = "INVOICE\nInvoice Date: 26-Jan-2000\nSUB_TOTAL : 434.42 $\nTax : 20.00 $\nTOTAL : 452.38 $\n"
    answer = {"date": "26-Jan-2000", "sub_total": 434.42, "tax": 20.0, "total": 452.38}
    r = ground(answer, [doc], consistency=True)
    assert r.ok
    assert [(f.type, f.severity) for f in r.findings] == [("relation_note", "info")]
    assert r.findings[0].message.startswith("sub_total + tax is not total")
    # "6.000" read as 6 is the same figure as the 6000 a receipt means: no repair
    doc = "Nasi goreng   6.000\nEs teh manis 12,000\nTOTAL 18,000\n"
    answer = {
        "menu": [{"nm": "Nasi goreng", "price": 6}, {"nm": "Es teh manis", "price": 12000}],
        "total": 18000,
    }
    r = ground(answer, [doc], consistency=True)
    assert r.ok
    assert [f.type for f in r.findings] == ["relation_note"]
    # a start after its end is a note
    dates = {"flight_from": "03/02/2020", "flight_to": "02/01/2020"}
    r = ground(dates, ["Flight 03/02/2020 to 02/01/2020"], consistency=True)
    assert r.ok
    assert [f.message for f in r.findings] == ["flight_from 03/02/2020 is after flight_to 02/01/2020"]


def test_quotes_are_checked_word_for_word() -> None:
    src = ["The Court held: the contract is void ab initio. Notice must be given in writing, by mail."]
    said = 'The court said "the contract is VOID" and "notice may be given by phone".'
    # off by default: a quotation is read only for its values
    assert ground(said, src).ok and not ground(said, src).checks
    r = ground(said, src, quotes=True)
    assert [(c.kind, c.status) for c in r.checks] == [("quote", "sourced"), ("quote", "unsourced")]
    assert r.unsourced == ['"notice may be given by phone"']
    assert [f.type for f in r.findings] == ["misquoted"]
    assert "the closest, in source1" in r.citations()[1]["explanation"]
    assert r.citations()[0]["quote"]["start"] == src[0].index("the contract")
    # the question counts, after the sources; the answer never vouches for itself
    q = ground(
        'You asked about "late fees in May".', src, question='What about "late fees in May"?', quotes=True
    )
    assert q.ok and q.citations()[0]["source"] == "question"
    assert not ground('"late fees in May", as I said: "late fees in May".', src, quotes=True).ok
    # across an ellipsis or an editor's bracket, in order; a long source is read the same
    long = ["x " * 1500 + src[0]]
    for s in (src, long):
        assert ground('It held "the contract ... void [ab] initio".', s, quotes=True).ok
        assert not ground('It held "void ... the contract".', s, quotes=True).ok


def test_cited_sentences_are_held_by_the_sources_they_cite() -> None:
    src = ["The Eiffel Tower is 330 metres tall.", "The tower opened to the public in 1889."]
    said = "The tower is 330 metres tall [2]. It opened to the public in 1889. [1]"
    # off by default: the report is the same with and without markers, and attribution() is empty
    assert ground(said, src).to_dict() == ground(said.replace(" [2]", "").replace(" [1]", ""), src).to_dict()
    assert ground(said, src).attribution() == []
    r = ground(said, src, cited=True)
    rows = r.attribution()
    assert [(x["cites"], x["verdict"], x.get("instead")) for x in rows] == [
        (["source2"], "misattributed", "source1"),
        (["source1"], "misattributed", "source2"),
    ]
    assert rows[0]["values"] == [{"value": "330", "start": 13, "end": 16, "sources": ["source1"]}]
    assert r.ok and [f.type for f in r.findings] == ["misattributed", "misattributed"]
    assert r.to_dict()["values"] == ground(said, src).to_dict()["values"]  # the values read alike
    ok = ground("The tower is 330 metres tall [1]. It opened to the public in 1889 [Doc 2].", src, cited=True)
    assert [x["verdict"] for x in ok.attribution()] == ["supported", "supported"] and not ok.findings
    gone = ground("It opened in 1889 [3].", src, cited=True)
    assert [f.type for f in gone.findings] == ["dangling"]
    # a quotation must stand in a cited source, whatever the words
    two = [src[0], "Critics: a gigantic black smokestack."]
    q = ground('Critics called it "a gigantic black smokestack" [2].', two, cited=True)
    assert [x["verdict"] for x in q.attribution()] == ["supported"]
    q = ground('Critics called it "a gigantic black smokestack" [1].', two, cited=True)
    assert [(x["verdict"], x.get("instead")) for x in q.attribution()] == [("misattributed", "source2")]
