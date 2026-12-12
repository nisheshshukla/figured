"""Write tests/vectors/ground.json: answers, their sources, and the report Python's ground() gives each.
tests/test_ground.py fails when Python drifts from it; js/test/ground.test.ts holds TypeScript to it.

    python -m tests.export_ground
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from figured.blame import blame
from figured.grounding import ground

VECTORS = Path(__file__).parent / "vectors"

ORDER = {"order_id": "ORD-88213", "eta": "2025-03-14", "total": 49.99, "email": "ann@example.com"}
FARES = {"flights": [{"flight": "HAT190", "price": 126}, {"flight": "HAT047", "price": 139}]}

# near-holdings: a text layer's table of 60 bonds on one line, each issuer named once
_ISSUERS = [
    a + b
    for b in ("wind", "stone", "field", "brook", "ridge", "gate")
    for a in ("North", "Alder", "Cobalt", "Delta", "Ember", "Fjord", "Granite", "Harbor", "Ivory", "Juniper")
]
_HOLDINGS = "Schedule of investments as of June 30 2025, corporate bonds   " + "   ".join(
    f"{name} Holdings Senior Notes {4 + k % 5}.{k % 4 * 25:02d}% due {2027 + k % 9} {1000 + 37 * k:,}"
    for k, name in enumerate(_ISSUERS)
)

# near-rows-composed: a bond schedule whose names a model composes from the issuer heading and the note's row
_BONDS = (
    "Portfolio summary Lamar is one of the issuers the fund holds, with par and value in dollars and "
    "every coupon shown as written, across advertising, broadcasting and other sectors over the next "
    "decade, rated by Moodys where a rating exists and listed below by issuer with each holding on "
    "its own line of the schedule; Clear Channel Outdoor Holdings Inc and its media affiliates issue "
    "senior secured and unsecured notes\n"
    "Corporate Bonds\n"
    "Lamar Media Corp\n"
    "  Senior Notes 4.00% due 02/15/30 CUSIP 513075BW0 par 750,000 value 690,000 rated Ba1 by Moodys\n"
    "Clear Channel Outdoor Holdings Inc\n"
    "  Senior Notes 7.75% due 04/15/28 CUSIP 18453HAA4 par 2,100,000 value 1,932,000 rated B3 by Moodys\n"
    "  Senior Notes 7.50% due 06/01/29 CUSIP 18453HAB2 par 1,800,000 value 1,611,000 rated B3 by Moodys\n"
    "  Senior Notes 7.875% due 04/01/30 CUSIP 18453HAD8 par 900,000 value 853,000 rated B3 by Moodys\n"
    "  Senior Secured Notes 9.00% due 09/15/28 CUSIP 18453HAF3 par 1,250,000 value 1,302,500 rated B1\n"
)

_TREES = ["Alder", "Birch", "Cedar", "Hazel", "Larch", "Maple", "Rowan", "Spruce", "Willow", "Yew Tree"]

CASES: list[dict[str, Any]] = [
    {"id": "all-sourced", "answer": "Order ORD-88213 arrives March 14; total $49.99.", "sources": [ORDER]},
    {"id": "transposed-id", "answer": "Order ORD-88231 is on its way.", "sources": [ORDER]},
    {"id": "day-off", "answer": "Your order arrives March 15.", "sources": [ORDER]},
    {"id": "amount-off", "answer": "You were charged $53.49.", "sources": [ORDER]},
    {"id": "email", "answer": "We wrote to ann@example.com, not to anne@example.com.", "sources": [ORDER]},
    {
        "id": "from-the-question",
        "answer": "I found order ORD-77100 for you.",
        "sources": [{"orders": []}],
        "question": ["Hi", "Where is ORD-77100?"],
    },
    {
        "id": "format-example",
        "answer": "Could you send the order ID (for example, “#W0001234”) or an email such as a@b.co?",
        "sources": [],
    },
    {
        "id": "written-arithmetic",
        "answer": "HAT190: $126 × 3 passengers = $378. HAT047: $139 × 3 passengers = $417. Total: $795.",
        "sources": [FARES],
    },
    {"id": "result-first", "answer": "Total: $265 ($126 + $139).", "sources": [FARES]},
    {"id": "wrong-arithmetic", "answer": "HAT190: $126 × 3 = $380.", "sources": [FARES]},
    {
        "id": "clock-times",
        "answer": "HAT190 departs 14:00 and arrives 16:30, $126; HAT047 departs 18:00, $139. Total $265.",
        "sources": [FARES],
    },
    {
        "id": "card-ending",
        "answer": "Refunded to your gift card ending in 1863, not the card ending in 4410.",
        "sources": [{"payment_methods": ["gift_card_7991863"]}],
    },
    {
        "id": "per-person",
        "answer": "For 2 passengers at $126 pp, the fare is $252.",
        "sources": [FARES],
        "question": "Book HAT190 for 2 passengers.",
    },
    {"id": "space-thousands", "answer": "The laptop is $2 459.74.", "sources": [{"price": 2459.74}]},
    {
        "id": "saves",
        "answer": "Switch to item 6700049080 at $466.75 (saves $14.75).",
        "sources": [{"item_id": "6700049080", "price": 466.75}, {"current": {"price": 481.50}}],
    },
    {
        "id": "history",
        "answer": "As I said, the difference is $13.",
        "sources": [FARES],
        "history": ["HAT047 is $139 and HAT190 is $126, so HAT047 costs $13 more."],
    },
    {
        "id": "made-up-in-history",
        "answer": "As I said, the fee is $35.",
        "sources": [FARES],
        "history": ["There is a change fee of $35."],
    },
    {
        "id": "labels",
        "answer": "ORD-88213 is $49.99; HAT190 is $126.",
        "sources": [ORDER, FARES],
        "labels": ["get_order", "search_flights"],
    },
    {
        "id": "fare-not-a-year",
        "answer": "Business costs $1859 and economy $140.",
        "sources": [{"fares": [1859, 140]}],
    },
    {
        "id": "system-example",
        "answer": "Order #W0000000 is not yours.",
        "sources": [],
        "system": "Order IDs look like #W0000000.",
    },
    {
        "id": "hours-from-a-record",
        "answer": "Open 4:30 PM to 9 p.m. on Tuesdays, from noon on Sundays, closing at 11 PM.",
        "sources": [{"hours": {"Tuesday": "16:30-21:0", "Sunday": "12:0-23:0"}}],
    },
    {
        "id": "citations",
        "answer": "Café 😀 order ORD-88213 ships March 14 at 4:30 PM; ORD-88213 costs $49.99, not $53.",
        "sources": [{"order_id": "ORD-88213", "eta": "2025-03-14", "slot": "16:30", "total": 49.99}],
    },
    {
        "id": "hours-off",
        "answer": "It opens at 4:30 AM and closes at 10pm. The 9:30 show sells out.",
        "sources": [{"hours": {"Tuesday": "16:30-21:0"}}, "Doors at 9:30."],
    },
    {
        "id": "times-in-prose",
        "answer": "A medic was called at 9:24 a.m. and the forecast for midnight is 21 degrees.",
        "sources": ["At 9:24:10 a.m. a medic was called.", "passage 2:12am:The low is 21 degrees."],
    },
    {
        "id": "ages-and-names",
        "answer": (
            "The 25-year-old and a 31-year-old praised its COVID-19 rules&#160;in room AB-12, not AB-14, "
            "with code DISCOUNT20."
        ),
        "sources": ["John Smith, 25, of Leeds, wrote about the pandemic.", {"rooms": ["AB-14", "AB-15"]}],
    },
    {
        "id": "scaled-amounts",
        "answer": (
            "Revenue was $36,197 million in 2019 against $35,410 million, and costs were $1,250,000. "
            "China brought RMB14,805 million and Hong Kong HK$2,430 million; liabilities were "
            "US$92,364,000, and the fee was $5,000."
        ),
        "sources": [
            "Consolidated results (in millions) | 2019 | 36197 | 2018 | 35,410 | China | 14,805 | HK | 2,430",
            "Costs ($ in thousands): 1,250 | Liabilities: 92,364 | Fee: 5",
        ],
    },
    {
        "id": "scale-not-stated",
        "answer": "Revenue was $36,197 million, and GBP1,500 went to fees.",
        "sources": ["Results | 2019 | 36197 | fees | 1,500"],
    },
    {
        "id": "arithmetic-miscomputed",
        "answer": (
            "🙂 The average is $16,420.33 million.\n\n(14,920 + 15,570 + 17,769) / 3 = $16,420.33 million\n\n"
            "Three tickets: $148 × 3 = $444, and the upgrade $126 × 3 = $380."
        ),
        "sources": ["Net sales (in millions) | 14,920 | 15,570 | 17,769", "Fare $148, upgrade $126"],
    },
    {
        "id": "arithmetic-worked",
        "answer": (
            "The total of $1,234 and $2,461 is $3,695. Spending rose by $4.7 million:\n"
            "Change = $136.4 million - $131.7 million\n"
            "Change = $4.7 million\n"
            "The share was 0.117 x 100 = 11.7%, since [($374 million) / $3173 million] x 100 = 0.117 x 100."
        ),
        "sources": ["Q1 1,234; Q2 2,461", "Revenue: $136.4 million (2019), $131.7 million (2018); 374; 3173"],
    },
    {
        "id": "arithmetic-exact",
        "answer": "The ratio is 208.1 / 193.5 = 1.07, and (240 / 52708) * 100 = 0.45%.",
        "sources": ["S&P 208.1, Citi 193.5; charges 240; revenue 52708"],
        "arithmetic": "exact",
    },
    {
        "id": "arithmetic-off",
        "answer": "Three tickets: $126 × 3 = $380.",
        "sources": ["Upgrade $126"],
        "arithmetic": "off",
    },
    {
        "id": "arithmetic-readings",
        "answer": (
            "Sales were:\n- $3,287.0 million + $2,753.0 million = $6,040.0 million\n"
            "28% of $21 billion = 0.28 x $21 billion = $5.88 billion.\n"
            "Net sales fell by $115,040 - $115,651 = $611,000 (in thousands).\n"
            "EPS rose $2.29 - $(-3.27) = $5.56. Highest (11.4%) - Average (8.87%) = 2.53 points.\n"
            "Return = $19,51 / $109,54 = 0,1782. Binary 1010 is 10 + 2^2 + 2^3 = 10 + 4 + 8 = 12.\n"
            "Next year $19686 (2012) * 1.05 = $20,670.30."
        ),
        "sources": [
            "Net sales ($ in millions): Grocery 3,287.0; Refrigerated 2,753.0; backlog $21 billion, 28%; "
            "Q3 115,651, Q4 115,040 ($ in thousands); EPS 2.29, (3.27); "
            "margins 11.4%, 8.87%; 19,51; 109,54; 19686"
        ],
    },
    {
        "id": "percentages",
        "answer": (
            "Refrigerated sales rose 1.9% (2%), International fell 5.9%, and the margin was up 3.5 points to "
            "44.7%; rain is 35% likely. Share: $672 / $8,109 = 0.0829 or 8.29%, so 8.29% of the cost.\n"
            "Costs rose 12%, and the average was (41.2% + 44.7%) / 2 = 43.95%; 🙂 Pinnacle grew 100 percent."
        ),
        "sources": [
            'Fiscal 2019 [["($ in millions)", ""], ["Segment", "2019", "2018", "% Inc"], '
            '["Refrigerated", "2,804.0", "2,753.0", "2%"], ["International", "793.4", "843.5", "(6)%"], '
            '["Pinnacle Foods", "1,727.6", "\u2014", "100%"]]. Margin was 41.2% in 2018 and 44.7% in 2019.',
            '{"chance_of_rain": 35, "land": 672, "gross": 8109}',
        ],
        "percentages": True,
    },
    {
        "id": "contradictions",
        "answer": (
            "Total deferred tax liabilities were $104 million in 2018 and $89 million in 2019. "
            "Deferred revenue for 2019, 2018 and 2017 was $5, $4 and $3, respectively. "
            "Accounts payable decreased from $9.166 million in 2018 to $18.668 million in 2019. "
            "The change was ($104 - $89) / $89, and 2018 was less than $104 million."
        ),
        "sources": [
            '(in millions) [["", "2019", "2018", "2017"], '
            '["Total deferred tax liabilities", "104", "89", "70"], '
            '["Deferred revenue", "5", "4", "3"], ["Accounts payable", "18.668", "9.166", "8"]]'
        ],
    },
    {
        "id": "years",
        "answer": (
            "Revenue rose in 2019 from 2018, and in fiscal 2021 too; the 2017 Reserve sold out; "
            "on March 3, 2016 a deal closed. 🙂 In 2014 there was none, and $2015 is an amount. "
            "A year looks like 1999. "
            "Results for 2020 and 2022 (FY22)."
        ),
        "sources": [
            "Revenue table 2 0 1 9 and 2018; March 3, 2016 deal; fiscal 2020-21",
            {"tip": "their\u00a02017 Reserve", "note": "report\n2022"},
        ],
    },
    {
        "id": "support",
        "answer": (
            "The Eiffel Tower stands in Paris, France. Gustave Eiffel's company built it for the 1889 fair!\n"
            "Its iron lattice was painted bronze-green in 1968, a paint chosen by Parisians. Yes.\n\n"
            "The tower welcomes 7 million visitors a year?"
        ),
        "sources": [
            "🗼 The Eiffel Tower stands in Paris, France.  Gustave Eiffel's company built it for the 1889 "
            "World's Fair.\nIt is repainted every seven years.",
            {"visitors": "about 7 million visitors a year", "paint": "Eiffel Tower Brown"},
        ],
        "question": "Tell me about the Eiffel Tower in Paris.",
    },
    {
        "id": "percentages-exact",
        "answer": "Sales rose 1.86%, and later 1.9%; the margin was 3.5 points higher.",
        "sources": ["Refrigerated 2,804.0 against 2,753.0. Margin 41.2% then 44.7%."],
        "percentages": True,
        "arithmetic": "exact",
    },
    {
        "id": "question-scale",
        "answer": "Net operating revenues were $38.66, cost of goods sold $15.36 and other costs $2.10.",
        "sources": [
            "Consolidated statement of income (in millions): Net operating revenues 38,655; "
            "Cost of goods sold 15,357; Other operating charges 2,051",
        ],
        "question": "What were FY2021 net operating revenues? Answer in USD billions.",
    },
    {
        "id": "question-scale-whole",
        "answer": "Total assets were $3982.00, and cash was $1,250.",
        "sources": [
            '{"title": "Balance sheet (in thousands)", "total_assets": "3,982,310", "cash": "1,249,600"}'
        ],
        "question": "What were total assets (in USD millions)?",
    },
    {
        "id": "extractive-span",
        "answer": "Gustave Eiffel\u2019s  company.",
        "sources": ["The tower was built by Gustave Eiffel's company for the 1889 World's Fair."],
        "question": "Who built the tower?",
        "extractive": True,
    },
    {
        "id": "extractive-words",
        "answer": "It was built for the World's Fair by Eiffel.",
        "sources": [
            "Lyon is a city.",
            "The tower was built by Gustave Eiffel's company for the 1889 World's Fair.",
        ],
        "question": "Who built the tower?",
        "extractive": True,
    },
    {
        "id": "extractive-missing",
        "answer": "\U0001f5fc The tower was designed by Gustave Eiffel in Lyon in 1889.",
        "sources": [
            "The tower was built by Gustave Eiffel's company for the 1889 World's Fair. "
            "It was designed by Maurice Koechlin.",
            {"city": "Paris"},
        ],
        "question": "Who designed the tower in Lyon?",
        "extractive": True,
    },
    {
        "id": "extractive-scattered",
        "answer": "Koechlin built the World's Fair.",
        "sources": [
            "The tower was built by Gustave Eiffel's company for the 1889 World's Fair. It was designed by "
            "Maurice Koechlin."
        ],
        "extractive": True,
    },
    {
        "id": "extractive-yes",
        "answer": "Yes. It opened in 1889 and drew 2 million visitors, by most accounts.",
        "sources": ["The tower opened in 1889."],
        "extractive": True,
    },
    {
        "id": "extractive-two-sentences",
        "answer": "It opened in 1889. It drew 2 million visitors.",
        "sources": ["The tower opened in 1889."],
        "extractive": True,
    },
    {
        "id": "contradictions-sides",
        "answer": (
            "Rent was $340 in the fourth quarter, up from $315 in 2022. "
            "In 2023, rent was less than $400, specifically $315. "
            "In 2022, income from leasing was $340. "
            "Rent of $340 rose $25 from the year ended 2022."
        ),
        "sources": [
            '(in thousands) [["", "2023", "2022"], ["Rent", "340", "315"], '
            '["Income from leasing", "12", "9"]]'
        ],
    },
    {
        # a source over 2,000 characters, read once for the whole extraction (round 19): its numbers, dates,
        # sentences and flattened text; the summary's sum adds a derived source, which rebuilds the monitor
        "id": "json-long-ledger",
        "answer": {
            "checks": [
                {"number": 1091, "date": "2022-10-06", "amount": 240.0, "payee": "Northwind Traders"},
                {"number": 1107, "date": "2022-11-21", "amount": 115.0, "payee": "Harbor Freight Lines"},
                {"number": 1112, "date": "2022-12-02", "amount": 98.5, "payee": "Blue Ridge Paper"},
            ],
            "summary": "Freight paid: 240 + 115 = 355",
            "note": "Harbor Freight Lines billed the March freight invoice",
            "memo": "Northwind Traders shipped the bolts by air",
        },
        "sources": [
            "Check register, fiscal 2022.\n"
            + "".join(
                f"Check {1000 + 7 * k} dated 2022-{1 + k % 12:02d}-{1 + k % 27:02d} "
                f"paid ${20 + 3.5 * k:,.2f} to Vendor {k} for the {['March', 'April', 'May'][k % 3]} "
                "freight invoice.\n"
                for k in range(40)
            )
            + "Check 1091 dated 2022-10-06 paid $240.00 to Northwind Traders for the March freight "
            "invoice.\nCheck 1107 dated 2022-11-21 paid $115.00 to Harbor Freight Lines for the March "
            "freight invoice.\nCheck 1112 dated 2022-12-02 paid $98.50 to Blue Ridge Paper for copier paper.",
            "Northwind Traders shipped the bolts by sea. Harbor Freight Lines billed the March freight "
            "invoice.",
        ],
    },
    {
        # near=True and rows=True (round 20): holdings[2]'s name is composed from its issuer heading and
        # its row, far apart, so near alone flags it and the row clears it; holdings[3] holds another
        # issuer's name, whose words are not on its row or heading, so it stays flagged; holdings[0] lacks
        # "corp" in any sentence
        "id": "near-rows-composed",
        "near": True,
        "rows": True,
        "answer": {
            "holdings": [
                {"security_name": n, "cusip": c, "par": p, "value": v}
                for n, c, p, v in [
                    ("Lamar Media Corp Senior Notes 4.00% 02/15/30", "513075BW0", 750000, 690000),
                    (
                        "Clear Channel Outdoor Holdings Inc Senior Notes 7.75% 04/15/28",
                        "18453HAA4",
                        2100000,
                        1932000,
                    ),
                    (
                        "Clear Channel Outdoor Holdings Inc Senior Secured Notes 9.00% 09/15/28",
                        "18453HAF3",
                        1250000,
                        1302500,
                    ),
                    ("Lamar Media Senior Secured Notes 7.50% 06/01/29", "18453HAB2", 1800000, 1611000),
                ]
            ]
        },
        "sources": [_BONDS],
    },
    {
        # near=True (round 20): a table on one line of a text layer, one "sentence"; holdings[2].name's words
        # are all in it, but rows apart (a name from another document); holdings[1]'s coupon and maturity are
        # checked on their own, so only its words must be near
        "id": "near-holdings",
        "near": True,
        "answer": {
            "fund": "corporate bonds",
            "holdings": [
                {"name": "Northwind Holdings Senior Notes", "par": 1000},
                {"name": "Alderwind Holdings Senior Notes 5.25% due 2028", "par": 1037},
                {"name": "Cobaltwind Juniperstone Granitegate", "par": 1074},
                {"name": "Ember", "par": 1148},
            ],
        },
        "sources": [_HOLDINGS],
    },
    {
        # round 23: "mln" and "bln" are scale words, as "mn" and "bn" are; a wrong amount is still flagged
        "id": "mln-bln",
        "answer": "Tom sold the car for 5 million dollars, and revenue was $2.3 billion, not 6 million.",
        "sources": ["Tom: I sold the car for 5 mln bucks!\nAnn: wow. Revenue was 2.3 bln last year."],
    },
    {
        # round 22: a field the sentence splitter reads as two sentences or more (initials, "Inc.", a clause
        # of two sentences) was never checked. signer and former are written nowhere; the clause's words all
        # stand (unflagged); company is a span with its spacing changed (unflagged)
        "id": "fields-of-sentences",
        "answer": {
            "signer": "JAMES W. NANTZ III",
            "former": "Glu Mobile, Inc. f/k/a Sorrent, Inc.",
            "company": "Acme   Holdings, LLC",
            "clause": "Either party may terminate. Notice must be in writing.",
        },
        "sources": [
            "This Agreement is between Acme Holdings, LLC and Bob Smith. Either party may terminate on "
            "notice. "
            "Notice must be in writing and signed."
        ],
    },
    {
        # the same names as text answers, extractive: one sentence written with abbreviations, checked
        "id": "extractive-abbreviations",
        "extractive": True,
        "answer": "Scientific Products Pharmaceutical Co. LTD. signed it.",
        "sources": ["This Agreement is between Acme Holdings, LLC and Bob Smith, dated March 3, 2015."],
    },
    {
        # a paragraph of real sentences under extractive=True: support() reads it, as before (no check)
        "id": "extractive-paragraph",
        "extractive": True,
        "answer": "Acme signed it. Bob Smith runs a bakery.",
        "sources": ["This Agreement is between Acme Holdings, LLC and Bob Smith, dated March 3, 2015."],
    },
    {
        # round 21: a number the schema types as a string. receipt.total, lines[0].price and both periods are
        # written as such ("04/06/20"; "06 04"); lines[1].price ("14.545") and lines[1].qty ("x3") are not;
        # receipt.from's digits stand in the receipt, but never together; the cusip is a span with its space
        # taken out; the date and the strings with words are checked as before
        "id": "digits-as-written",
        "answer": {
            "receipt": {"total": "25.000", "cusip": "13342B105", "when": "12/17/2009", "from": "20/04"},
            "lines": [
                {"item": "Nasi goreng", "price": "18.000", "qty": "x2", "period": "04/06/"},
                {"item": "Es teh", "price": "14.545", "qty": "x3", "period": "06/04/"},
            ],
        },
        "sources": [
            "TOKO MAJU 12/17/2009 cusip 13342B 105\nNasi goreng x2 18.000 04/06/20\nEs teh x1 7.000 06 04\n"
            "TOTAL Rp 25.000"
        ],
    },
    {
        # round 22: a string with no content word must be a span of a source, flattened. lines[0] and lines[1]
        # are ("SA" and "6p-630p" on two lines); lines[2] is written twice and one half is a span; the
        # initials are not checked; lines[3], lines[4], buyer ("WHO", a stopword) and quarter are not written
        "id": "wordless-as-written",
        "answer": {
            "lines": ["Su 530p-6p", "SA\n6p-630p", "Su 530p-6p Su 530p-6p", "Su 4p-5p", "Sa 7p-730p"],
            "station": "KXYZ",
            "initials": "N M",
            "buyer": "WHO",
            "quarter": "Q4",
        },
        "sources": ["Order KXYZ\nLine 1 Su 530p-6p\nLine 2 Sa 6p-630p\nLine 3 1230-1p\nLine 4 Buyer: ACME"],
    },
    {
        # rows=True (round 19): checks[1].amount is checks[2]'s, read from the next row; checks[3] has no row
        # (two located values tie on two lines); a quantity under 100 neither votes nor is flagged
        "id": "rows-register",
        "rows": True,
        "answer": {
            "account": "Operating 4471-002",
            "checks": [
                {"number": "001091", "date": "2022-10-06", "payee": "Northwind", "amount": 240.0, "qty": 3},
                {
                    "number": "001092",
                    "date": "2022-10-07",
                    "payee": "Harbor Freight",
                    "amount": 98.5,
                    "qty": 2,
                },
                {"number": "001093", "date": "2022-10-09", "payee": "Blue Ridge", "amount": 98.5, "qty": 4},
                {"number": "001094", "amount": 1250.0},
            ],
            "totals": [{"month": "October", "amount": 1703.75}, {"month": "November", "amount": 115.25}],
        },
        "sources": [
            "Check register, account Operating 4471-002\n"
            "Check   Date        Payee           Qty  Amount\n"
            + "".join(
                f"{1000 + k:06d}  2021-{1 + k % 12:02d}-11  Vendor {k:<8}  {k % 9:>3}  "
                f"{300 + 11.5 * k:,.2f}\n"
                for k in range(40)
            )
            + "001091  2022-10-06  Northwind         3  240.00\n"
            "001092  2022-10-07  Harbor Freight    2  115.25\n"
            "        memo: freight for October\n"
            "001093  2022-10-09  Blue Ridge        4  98.50\n"
            "001094 voided, reissued as 001095 for 1,250.00\n"
            "Total October 1,703.75; November 115.25",
        ],
    },
    {
        # rows=True (round 21): a receipt's line holds one located value, so its name marks its row; menu[1]
        # is given menu[2]'s price; "Tea" is too short to mark a row, and "Lemon Tea" stands on two lines of
        # the second receipt and marks none there
        "id": "rows-receipt-names",
        "rows": True,
        "answer": {
            "menu": [
                {"nm": "Iced Americano", "cnt": 2, "price": 36000},
                {"nm": "Chicken Sandwich", "cnt": 1, "price": 18000},
                {"nm": "Lemon Tea", "cnt": 1, "price": 18000},
                {"nm": "Tea", "cnt": 1, "price": 42500},
            ],
        },
        "sources": [
            "CAFE NORTHWIND\n"
            "Iced Americano      2   36,000\n"
            "Chicken Sandwich    1   42,500\n"
            "Lemon Tea           1   18,000\n"
            "TOTAL                   96,500\n",
            "CAFE ALDERWIND\nLemon Tea  1  18,000\nLemon Tea refill  1  18,000\n"
            "Chicken Sandwich  1  42,500\n",
        ],
    },
    {
        # rows=True (round 21): eleven creditors anchored by their names all hold page 100; "Suite 100" stands
        # on creditors[0]'s row, but a value ten records or more hold is no one record's: nothing is flagged
        "id": "rows-shared-page",
        "rows": True,
        "answer": {
            "creditors": [
                {"name": n, "page": 100} for n in ["Acme Supply", *(f"{w} Holdings" for w in _TREES)]
            ],
        },
        "sources": [
            "Creditor Matrix\nAcme Supply Suite 100 Main Street\n"
            + "".join(f"{w} Holdings  Address Redacted\n" for w in _TREES)
            + "Page 100\n"
        ],
    },
    {
        # digits written with a leading zero: matched as written, as a whole token (round 19)
        "id": "leading-zeros",
        "answer": {
            "check": "001091",
            "po": 36946,
            "note": "Check 001091 for PO 036946 went to Rutherford, NJ 07070; check 001092 did not clear.",
        },
        "sources": ["Check register: 001091 10-06-2022 $240.00 PO 036946. Ship to Rutherford, NJ 07070."],
    },
    {
        "id": "json-invoice",
        "answer": {
            "invoice": {
                "number": "INV-2041",
                "date": "March 14, 2024",
                "total": 22027.0,
                "credit": -1250,
                "lines": [
                    {"item": "Steel bolts", "qty": 12, "unit_price": 3.5},
                    {"item": "Copper wire", "qty": 7, "taxable": True, "note": None},
                ],
            },
            "vendor": {"name": "Acme Supply Co", "email": "billing@acme.example", "fax": "  "},
            "tolerance": 1.5e-07,
            "units": 1e21,
        },
        "sources": [
            "Invoice INV-2041 from Acme Supply Co. (billing@acme.example), dated 2024-03-14.\n"
            "Steel bolts x 12 at $3.50. Credit applied: ($1,250).\nTotal due: $22,027.00",
            {"tolerance": "0.00000015"},
        ],
    },
    {
        "id": "json-list",
        "answer": [{"name": "Freight revenue", "fy2023": 412}, "Fuel costs rose", 2.5],
        "sources": ["Freight revenue was $412 million in 2023; fuel costs fell by 2.5%."],
    },
    {
        "id": "tables-markdown",
        "answer": (
            "Freight revenue was $412 million in 2022 and $389 million in 2023. "
            "Fuel costs for 2023 and 2022 were $97 and $88 million, respectively."
        ),
        "sources": [
            "Segment results (in millions)\n\n"
            "| | 2023 | 2022 |\n"
            "|:---|---:|---:|\n"
            "| Freight revenue | $412 | $389 |\n"
            "|  Fuel costs  | 97 | 88 |\n\n"
            "Freight grew on longer hauls."
        ],
    },
    {
        "id": "tables-html",
        "answer": "Net sales in 2021 were $1,540; R&D was 212 in 2022, and the margin 31.5% in 2022.",
        "sources": [
            "<p>Results</p><TABLE class='t'><tr><th>(in thousands)</th><th>2022</th><th>2021</th></tr>"
            "<tr><td><b>Net&nbsp;sales</b></td><td>$1,540</td><td>$1,385</td></tr>"
            "<tr><td>R&amp;D</td><td> 212 </td><td>198</td></tr>"
            "<tr>\n<td>Gross&#160;margin</td><td>31.5%</td><td>&#x33;0.2%</td></tr></TABLE>"
        ],
    },
    {
        "id": "tables-not-a-table",
        "answer": "Revenue was $412 in 2022 and $389 in 2023.",
        "sources": [
            "Revenue | 2023 | 2022 | $412 | $389 (one line, not a table)\n"
            "| Revenue 2023 2022 |\n<tr><td>Revenue</td><td>2023</td><td>2022</td></tr>"
        ],
    },
    {
        # omissions=True (round 24): a field left null or blank while its label is printed with a value; the
        # quote's place counts code points (the receipt opens with an emoji)
        "id": "omit-label",
        "omissions": True,
        "answer": {"store": "Cafe Northwind", "total": None, "cash": "", "change": 18500},
        "sources": [
            "\U0001f9fe Cafe Northwind\nCOFFEE 31,500\nTOTAL      31,500\nCASH 50,000\nCHANGE 18,500"
        ],
    },
    {
        "id": "omit-subtotal",
        "omissions": True,
        "answer": {"invoice_number": "INV-2207", "sub_total": None, "total": 452.38},
        "sources": ["INVOICE No. INV-2207\nSUB_TOTAL : 434.42 EUR\nTAX : 17.96 EUR\nTOTAL : 452.38 EUR"],
    },
    {
        "id": "omit-governing-law",
        "omissions": True,
        "answer": {"parties": "Acme Corp and Beta LLC", "governing_law": None},
        "sources": [
            "This Agreement is made between Acme Corp and Beta LLC.\n"
            "10.3 Governing Law. This Agreement shall be governed by the laws of the State of Delaware, "
            "without regard to its conflict of laws principles."
        ],
    },
    {
        # not flagged: a quantity after "TOTAL", an amount in words, a blank form, a placeholder
        "id": "omit-not-plain",
        "omissions": True,
        "answer": {"total": None, "agency": None, "product": None, "fund_lei": None},
        "sources": [
            "TOTAL QTY 2\nTotal in words: thirty one thousand five hundred\n"
            "Agency:\nProduct:\nFund LEI: \u2014"
        ],
    },
    {
        # "Due Date" is due_date's label, not date's: only due_date is flagged
        "id": "omit-due-date",
        "omissions": True,
        "answer": {"date": "12/03/2020", "due_date": None},
        "sources": ["Invoice Date: 12/03/2020 Due Date : 15/04/2020"],
    },
    {
        # a record's price left null: its neighbours write theirs on their rows, and its row writes 40,000
        "id": "omit-sibling",
        "omissions": True,
        "answer": {
            "menu": [
                {"nm": "Kopi Susu", "cnt": 1, "price": 25000},
                {"nm": "Roti Bakar", "cnt": 1, "price": 18000},
                {"nm": "Nasi Goreng", "cnt": 2, "price": None},
                {"nm": "Teh Manis", "cnt": 1, "price": 8000},
                {"nm": "Es Jeruk", "cnt": 1, "price": 12000},
            ],
            "total": 103000,
        },
        "sources": [
            "Kopi Susu 1 25,000\nRoti Bakar 1 18,000\nNasi Goreng 2 40,000\nTeh Manis 1 8,000\n"
            "Es Jeruk 1 12,000\nTOTAL 103,000"
        ],
    },
    {
        # round 24: a value printed after another field's label, not its own, is contradicted (misbound)
        # by default; the extraction as the invoice prints it is not flagged
        "id": "labels-invoice",
        "answer": {
            "invoice_number": "INV-2207",
            "date": "12-Mar-2020",
            "due_date": "11-Apr-2020",
            "sub_total": 434.42,
            "total": 452.38,
        },
        "sources": [
            "INVOICE No. INV-2207\nInvoice Date: 12-Mar-2020 Due Date : 11-Apr-2020\n"
            "SUB_TOTAL : 434.42 EUR\nTAX : 17.96 EUR\nTOTAL : 452.38 EUR"
        ],
    },
    {
        "id": "labels-swapped-totals",
        "answer": {"invoice_number": "INV-2207", "date": "12-Mar-2020", "sub_total": 452.38, "total": 434.42},
        "sources": [
            "INVOICE No. INV-2207\nInvoice Date: 12-Mar-2020 Due Date : 11-Apr-2020\n"
            "SUB_TOTAL : 434.42 EUR\nTAX : 17.96 EUR\nTOTAL : 452.38 EUR"
        ],
    },
    {
        "id": "labels-swapped-dates",
        "answer": {"date": "11-Apr-2020", "due_date": "12-Mar-2020", "total": 452.38},
        "sources": [
            "INVOICE No. INV-2207\nInvoice Date: 12-Mar-2020 Due Date : 11-Apr-2020\n"
            "SUB_TOTAL : 434.42 EUR\nTAX : 17.96 EUR\nTOTAL : 452.38 EUR"
        ],
    },
    {
        # a receipt's nested groups: CORD's subtotal_price and total_price
        "id": "labels-swapped-receipt",
        "answer": {
            "sub_total": {"subtotal_price": "31,500"},
            "total": {"total_price": "28,350", "cashprice": "50,000"},
        },
        "sources": ["COFFEE 31,500\nSUBTOTAL 28,350\nDISCOUNT 3,150\nTOTAL 31,500\nCASH 50,000"],
    },
    {
        # consistency=True (round 24): menu[1].price is the tea's 18,000, written in the receipt, so sourced;
        # the sandwich's row prints 42,500, and with it the prices sum to the subtotal. menu[0]'s count is 3,
        # not the 2 its row prints (3 x 18,500 is not 37,000). The total, tax, service and discount add up
        # (the discount in parentheses, its first one lost, is negative).
        "id": "consistency-receipt",
        "consistency": True,
        "answer": {
            "menu": [
                {"nm": "Iced Americano", "cnt": "3", "unitprice": "18,500", "price": "37,000"},
                {"nm": "Chicken Sandwich", "cnt": "1", "price": "18,000"},
                {"nm": "Lemon Tea", "cnt": "1", "price": "18,000"},
            ],
            "sub_total": {
                "subtotal_price": "97,500",
                "tax_price": "9,750",
                "service_price": 4875,
                "discount_price": "5,000)",
            },
            "total": {"total_price": "107,125"},
        },
        "sources": [
            "CAFE NORTHWIND\n"
            "Iced Americano      2 x 18,500   37,000\n"
            "Chicken Sandwich    1            42,500\n"
            "Lemon Tea           1            18,000\n"
            "SUBTOTAL                         97,500\n"
            "PB1 10%                           9,750\n"
            "Service 5%                        4,875\n"
            "PROMO MEMBER                     (5,000)\n"
            "TOTAL                           107,125\n"
        ],
    },
    {
        # consistency=True: total copied from the subtotal; the TOTAL label's line prints the one that adds up
        "id": "consistency-total-label",
        "consistency": True,
        "answer": {"invoice_number": "INV-4471", "sub_total": 921.57, "tax": 15.94, "total": 921.57},
        "sources": [
            "COMMERCIAL INVOICE\nINVOICE ID INV-4471\nSUB_TOTAL : 921.57 $\nTax : 15.94 $\n\n"
            "TOTAL :\n937.51 $\n"
        ],
    },
    {
        # consistency=True: an invoice whose printed totals do not add up (a FATURA template) is right as
        # extracted: a note, not a check; so is a start after its end
        "id": "consistency-notes",
        "consistency": True,
        "answer": {
            "sub_total": 434.42,
            "tax": 20.0,
            "total": 452.38,
            "period_start": "2024-03-31",
            "period_end": "2024-03-01",
        },
        "sources": [
            "INVOICE\nSUB_TOTAL : 434.42 $\nTax : 20.00 $\nTOTAL : 452.38 $\n"
            "Period 2024-03-31 to 2024-03-01\n"
        ],
    },
    {
        # consistency=True: "6.000" read as 6 is the 6000 the receipt means, a thousands dot, not a repair;
        # the prices do not sum to the total, and the note says so
        "id": "consistency-separator",
        "consistency": True,
        "answer": {
            "menu": [{"nm": "Nasi goreng", "price": 6}, {"nm": "Es teh manis", "price": 12000}],
            "total": 18000,
        },
        "sources": ["Nasi goreng   6.000\nEs teh manis 12,000\nTOTAL 18,000\n"],
    },
    {
        # quotes=True (round 25): a quotation as written, and one differing in case, spacing and punctuation
        "id": "quotes-verbatim",
        "quotes": True,
        "answer": 'The court said "the contract is void", then “Notice must be given in WRITING, by mail”.',
        "sources": [
            "The Court held: the contract is void ab initio. Notice must be given in writing by mail."
        ],
    },
    {
        # quotes=True: across an ellipsis and an editor's bracket, the parts stand in order in one source
        "id": "quotes-elided",
        "quotes": True,
        "answer": 'The judge called it "a fair ... bargain [for] both sides" in 2019.',
        "sources": ["Filed 2019.", "It was a fair and open bargain for both sides, the judge wrote in 2019."],
    },
    {
        # quotes=True: one word altered, and a quotation no source writes; each names the closest sentence
        "id": "quotes-altered-fabricated",
        "quotes": True,
        "answer": 'Smith called it "a fair and closed bargain" and "a triumph of modern law".',
        "sources": ["It was a fair and open bargain for both sides, the judge wrote.", "Smith appealed."],
    },
    {
        # quotes=True: a quotation only the question holds is sourced there; positions count code points
        "id": "quotes-question",
        "quotes": True,
        "answer": 'You asked about “late fees in March” 🙂; the policy says "no late fees apply".',
        "sources": ["📄 Policy 🙂: no late fees apply after 30 days."],
        "question": 'What about "Late Fees in March"?',
    },
    {
        # quotes=True: an unbalanced mark, and marks on two lines, make no quotation
        "id": "quotes-unbalanced",
        "quotes": True,
        "answer": 'He said "maybe.\nShe said "no, I left early.',
        "sources": ["He left early."],
    },
    {
        # cited=True (round 25; "markers" here, as "cited" names the citations): each sentence cites the
        # source that holds it, in two forms of marker
        "id": "cited-exact",
        "markers": True,
        "answer": "The tower is 330 metres tall [1]. It opened to the public in 1889 [Doc 2].",
        "sources": ["The Eiffel Tower is 330 metres tall.", "The tower opened to the public in 1889."],
    },
    {
        # cited=True: the citations swapped; each is misattributed, and the finding names the one holding it
        "id": "cited-swapped",
        "markers": True,
        "answer": "The tower is 330 metres tall [2]. It opened to the public in 1889 (Source 1).",
        "sources": ["The Eiffel Tower is 330 metres tall.", "The tower opened to the public in 1889."],
    },
    {
        # cited=True: a marker at the head of a sentence cites for the one before; one names a source not
        # there, and one cites a source that holds none of it while no other does either
        "id": "cited-head-dangling",
        "markers": True,
        "labels": ["tower", "opening"],
        "answer": "The tower is 330 metres tall. [1] It opened in 1889. [3] It cost 7 million francs [^2].",
        "sources": ["The Eiffel Tower is 330 metres tall.", "The tower opened to the public in 1889."],
    },
    {
        # cited=True with quotes=True: a quotation cited to a source not writing it, and one cited by a range
        "id": "cited-quote-wrong",
        "markers": True,
        "quotes": True,
        "answer": (
            'Eiffel called it "a monument to industry" [1]. '
            'Critics called it "a gigantic black smokestack" [1-2].'
        ),
        "sources": [
            "Critics called the tower a gigantic black smokestack.",
            "Gustave Eiffel said the tower would be a monument to industry and science.",
        ],
    },
    {
        # cited=True: markers beside values are blanked, not read, and the values keep their positions; a
        # sentence citing two sources is held when each value stands in one of them
        "id": "cited-beside-values",
        "markers": True,
        "answer": "Revenue rose to 12 million in 2023 [2], while costs held at 4 million [1, 2].",
        "sources": [
            "Costs held at 4 million.",
            "In 2023 revenue rose to 12 million; costs held at 4 million.",
        ],
    },
]


def _ground(case: dict[str, Any]) -> Any:
    kw = {
        k: case[k]
        for k in (
            "question",
            "system",
            "history",
            "labels",
            "arithmetic",
            "percentages",
            "extractive",
            "rows",
            "near",
            "omissions",
            "consistency",
            "quotes",
        )
        if k in case
    }
    if case.get("markers"):
        kw["cited"] = True
    return ground(case["answer"], case["sources"], **kw)


def report(case: dict[str, Any]) -> dict[str, Any]:
    return _ground(case).to_dict()


def cited(case: dict[str, Any]) -> dict[str, Any]:
    r = _ground(case)
    out = {"citations": r.citations(), "annotated": r.annotated()}
    if case.get("markers"):
        out["attribution"] = r.attribution()
    return out


def support(case: dict[str, Any]) -> dict[str, Any]:
    r = _ground(case)
    return {"sentences": r.support(), "score": r.support_score()}


_PAYROLL = "Payroll was $2,907,000 in 2023, against $2,512,000 in 2022."

# r.utilization() (figured.blame): per chunk, the values it holds alone, its share of answer words, its
# sentences
UTILIZATION_CASES: list[dict[str, Any]] = [
    {
        "id": "util-two-chunks",
        "answer": "Revenue was $1.5 million in 2024, up from $1.2 million. The company shipped 22,027 units.",
        "sources": [
            "Annual report. Revenue was $1,500,000 in 2024. Costs fell.",
            "Prior revenue was 1.2 million. Units shipped in 2024: 22027 across all regions.",
        ],
        "question": "What was revenue in 2024?",
    },
    {
        # a value both chunks hold is listed under each; one only the question holds under none
        "id": "util-shared-and-question",
        "answer": "Order ORD-88213 was refunded $49.99 on ticket T-4410.",
        "sources": [{"order_id": "ORD-88213", "total": 49.99}, "Refund log: ORD-88213 refunded in full."],
        "question": "Why was ORD-88213 refunded under T-4410?",
    },
    {
        # positions count code points: emoji before the sentences
        "id": "util-astral",
        "answer": "🚀 Order ORD-88213 left the dock on March 14 by truck.",
        "sources": [
            "🚀🚀 Shipping log. Nothing else today. Order ORD-88213 left the dock on 2025-03-14 by truck."
        ],
    },
    {
        # no values: words alone rank the sentences; a short answer is read as one sentence
        "id": "util-words-only",
        "answer": "Mendeleev arranged elements by atomic weight.",
        "sources": [
            "Dmitri Mendeleev published a periodic table. He arranged the elements by atomic weight. "
            "Chemistry is old.",
            "Lothar Meyer worked on elements too.",
        ],
    },
    {
        "id": "util-short-answer",
        "answer": "Atomic weight.",
        "sources": ["Sorted by atomic weight, then by valence."],
    },
    {
        # an unsourced value is no chunk's; a labelled source keeps its label
        "id": "util-unsourced-labelled",
        "answer": "The fund returned 7.4% and holds $812 million.",
        "sources": ["The fund holds $812 million in assets.", "Returns are reported quarterly."],
        "labels": ["factsheet", "notes"],
        "percentages": True,
    },
]

# blame(question, chunks, answer, reference): retrieval's fault or generation's, from the values
BLAME_CASES: list[dict[str, Any]] = [
    {"id": "blame-no-reference-unsourced", "answer": "Payroll was $3.1 million.", "sources": [_PAYROLL]},
    {"id": "blame-no-reference-unknown", "answer": "Payroll was $2,907,000.", "sources": [_PAYROLL]},
    {
        "id": "blame-ok",
        "answer": "Payroll was $2.907 million.",
        "sources": [_PAYROLL],
        "reference": "$2,907,000",
    },
    {
        # one digit off: within ground's tolerance, so sourced, but not the reference's value
        "id": "blame-generation-digit",
        "answer": "Payroll was $2,907,800.",
        "sources": [_PAYROLL],
        "reference": "Payroll was $2,907,000.",
    },
    {
        "id": "blame-generation-misstated",
        "answer": "Payroll was $2,907,000, or $2,907,007 with fees.",
        "sources": [_PAYROLL],
        "reference": "Payroll was $2,907,000.",
    },
    {
        # a coarser rounding is not misstated, but the reference's exact value is still omitted
        "id": "blame-rounded-omitted",
        "answer": "Payroll was about $2.9 million.",
        "sources": [_PAYROLL],
        "reference": "Payroll was $2,907,000.",
    },
    {
        "id": "blame-generation-omitted",
        "answer": "Payroll grew in 2023.",
        "sources": [_PAYROLL],
        "reference": "Payroll was $2,907,000 in 2023 and $2,512,000 in 2022.",
    },
    {
        "id": "blame-retrieval",
        "answer": "Payroll was $2,907,000.",
        "sources": ["Headcount rose in 2023."],
        "reference": "Payroll was $2,907,000.",
    },
    {
        "id": "blame-reference-from-question",
        "question": "Was payroll $2,907,000?",
        "answer": "Yes, $2,907,000.",
        "sources": ["Headcount rose in 2023."],
        "reference": "$2,907,000",
    },
    {
        "id": "blame-dates-times-ids",
        "question": "When does ORD 88213 ship?",
        "answer": "ORD-88213 ships March 14 at 4:30 PM.",
        "sources": [{"order": "ORD-88213", "ship": "2025-03-14 16:30"}],
        "reference": "ord 88213 ships 2025-03-14, 16:30",
    },
    {
        "id": "blame-reference-no-values",
        "answer": "It rose.",
        "sources": [_PAYROLL],
        "reference": "It went up.",
    },
    {
        "id": "blame-percentages",
        "answer": "Margin rose 2.5 points to 14.5%.",
        "sources": ["Margin rose from 12.0% to 14.5%."],
        "reference": "14.5%",
        "percentages": True,
    },
]


def utilized(case: dict[str, Any]) -> list[dict[str, Any]]:
    return _ground(case).utilization()


def blamed(case: dict[str, Any]) -> dict[str, Any]:
    kw = {k: case[k] for k in ("labels", "percentages") if k in case}
    return blame(case.get("question"), case["sources"], case["answer"], case.get("reference"), **kw)


def blame_vectors() -> dict[str, Any]:
    return {
        "utilization": [{**c, "utilization": utilized(c)} for c in UTILIZATION_CASES],
        "blame": [{**c, "blame": blamed(c)} for c in BLAME_CASES],
    }


def main() -> None:
    out = [{**case, "report": report(case), "cited": cited(case), "support": support(case)} for case in CASES]
    (VECTORS / "ground.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(out)} ground vectors")
    b = blame_vectors()
    (VECTORS / "blame.json").write_text(json.dumps(b, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(b['utilization'])} utilization and {len(b['blame'])} blame vectors")


if __name__ == "__main__":
    main()
