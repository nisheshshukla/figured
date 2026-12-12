# Round 24 review

An independent review at 975b74c, time-boxed to 45 minutes. Dev data only; no `--held` flag was run. No model of any kind was called. Nothing under `src/`, `js/` or `tests/` was changed, and nothing was committed.

Files written:
- `benchmarks/round24_candidates.py`, the prototypes, with `omit`, `consist` and `patched` modes over `cord`, `fatura`, `vrdu`, `cuad`, `short` and `long`;
- `benchmarks/fatura_suite.py`, copied from the main checkout as the coordinator asked (dev half only);
- this file.

Scratch results, per document, are in `/private/tmp/claude-501/s/750094035099/scratchpad/r24/` (`{omit,consist}_{variant}_{set}.json`).

**Verdict: go, for one round of three phases, all opt-in at first.** Both use cases can be done precisely, but only in a narrow form:

- **Omissions** are precise when the field's own name is the whole label of exactly one line of the document, followed by a value of the field's type. On FATURA, whose 39,603 dev nulls are all real, that flags 4 of them (0.01%) and catches 30.6% of fields nulled out, 94-100% of the totals, sub-totals, due dates and PO numbers. On CORD it catches 24% of top-level fields at 6 false alarms in 11,674 nulls. On CUAD, VRDU and ExtractBench it rarely fires, either way.
- **Cross-field relations** are precise only when the document vouches for them, as the coordinator's design rule says. A relation checked on the extraction alone flags 600 of 4,200 correct FATURA invoices (14.3%) and 33 of 512 correct CORD receipts (6.4%). Flagging only when one field, changed to the number the document prints at that field's label or row, makes the relation hold flags 0 FATURA invoices and 3 CORD receipts (0.6%), and catches 23.5% of CORD's number corruptions, every one a value the receipt writes, so that today's value checks pass it.
- **A label check of values (`labelbind`)**, found on the way, is the most precise of all: a field whose own label line writes another value, while its value stands after another field's label. It flags no correct extraction on any set and catches 84.3% of FATURA's sub_total/total swaps, 53.2% of its date/due_date swaps and 57.0% of CORD's subtotal/total swaps.

## 1. What figured lacks here

At 975b74c, `ground(extraction, sources)` checks each non-blank leaf alone (`_leaves` skips nulls, booleans and blank strings). Two kinds of error therefore pass every check:

1. **An omission.** `{"total": null}` on a receipt that prints "TOTAL 31,500" gets no check at all, so the report is `ok`. On FATURA, the coordinator's `omit` measure (each present field set to null) is caught 0% at HEAD by construction.
2. **A value written in the document, but the wrong one.** `{"sub_total": 452.38, "total": 434.42}` on an invoice printing "SUB_TOTAL : 434.42" and "TOTAL : 452.38" is sourced twice over. So is a receipt line price taken from the next row, a subtotal copied into the total, or a due date in the invoice date's place. `rows=True` (round 19) catches some of these inside lists. Nothing catches them among top-level fields, and nothing reads the extraction's own arithmetic.

## 2. Competition

From what I know, not a new survey. Schema validators (Pydantic and Instructor, Guardrails, JSON Schema) catch a *required* field that is missing, and a validator the user writes can assert `subtotal + tax == total`. Neither reads the document, so they cannot tell an omission from a field the document lacks, or a total that the document also gets wrong. Document AI products (Google Document AI, Azure Document Intelligence, AWS Textract's expense analysis) find labelled key-value pairs by layout. Some flag a missing required field, and Textract's expense API pairs "TOTAL" labels with their values. Those are model-based and work on the image. LLM judges ("is anything missing?") are not rule-based. No library I know of checks deterministically, from the text alone, that a null field's label is printed with a value, or that an extraction's numbers add up where the document's do. That is the gap these candidates fill.

## 3. The candidates, measured

All measures are on dev halves. The rules are pure functions of the extraction and the source text, so the modes call them directly instead of going through `ground`. That takes seconds per set, minutes for long. `R24_ON=omit,consist,bind` patches `ground` in-process with the same functions (checked by hand: a nulled FATURA total, a CORD price from another line and a FATURA sub_total/total swap each turn the report not ok, with the explanations above); see section 7.

### 3.1 `omit`: a null field whose label the document prints with a value

**Rule `label`** (fields outside lists):
- The field's name is split from snake_case or camelCase ("sub_total" and "subtotal" both read as "subtotal"). A trailing type word ("price", "amount", "number", "date", "value", "count") is dropped while another word stays, so "total_price" reads as "total" and "governing_law" as "governing law".
- The label must be the whole label of a line. It may follow a section number ("10.3", "(e)"), and inside a line it must come after white space and be followed by ":" ("... TOTAL : 1060.47 $"). Its words may be joined by nothing, a space, a hyphen, an underscore or a dot ("SUB_TOTAL", "Sub-Total"), and the dropped type word may follow it ("Invoice No.").
- A value of the field's type must follow on the same line, or on the next line after a bare "Label:". The type comes from the name: an amount for price, total, tax, discount and the like, at most 30 characters; a number for counts and rates; a date; text otherwise. Text needs ":" after a one-word label, and never takes the next line. A placeholder ("—", "N/A", "None") is no value.
- The label must be printed exactly once. A hit right after the first word of a sibling field's label is that field's ("Due Date" is not `date`).

**Rule `sibling`** (fields in a list of records): at least 3 of the 12 records around it hold a number in the field, and 2/3 of those whose row is known write that number on their row. A record's row is the one line where its strings of 4 or more characters, each written exactly once in the document, stand. The record's own row must write a number of 10 or more that none of its fields holds.

**Recall:** each gold field nulled in turn, flagged at that path. ExtractBench sets are sampled at 400 fields per document. **False alarms:** flags on the gold extraction, with every key the schema's other dev documents use added as null. CUAD's 41 categories are put back, and gold's own nulls are kept.

| Dev set | Docs | Fields nulled | Recall, all | top-level | in lists | Gold nulls | False alarms | per 1,000 nulls | Docs with one |
|---|---|---|---|---|---|---|---|---|---|
| FATURA | 4,200 | 35,997 | **30.56** | 30.56 | — | 39,603 (real) | **4** | 0.10 | 4 (0.10%) |
| CORD | 512 | 6,787 | 15.51 | **23.94** | 9.36 | 11,674 | 6 | 0.51 | 6 (1.17%) |
| VRDU | 1,248 | 26,075 | 0.21 | 0.65 | 0.05 | 4,758 | 0 | 0 | 0 |
| CUAD | 264 | 3,377 | 2.52 | 2.52 | — | 7,447 | 1 | 0.13 | 1 |
| ExtractBench short | 58 | 7,690 (sampled) | 16.19 | 10.06 | 16.72 | 9,486 | 0 | 0 | 0 |
| ExtractBench medium and long | 44 | 10,631 (sampled) | 6.21 | 12.18 | 6.10 | 53,026 | 3 | 0.06 | 1 |

Where it catches (recall by field):
- FATURA: `total` 3000/3200, `sub_total` 2311/2399, `due_date` 2198/2198, `po_number` 599/600, `date` 1991/4200, `invoice_number` 843/3600, `amount_due` 58/200. `date` is low because "Invoice Date" and "Due Date" often share a line. Names, addresses, phones and emails print without a label matching the key, and are never flagged.
- CORD: `total.total_price` 360/496, `sub_total.subtotal_price` 248/329, `menu[].price` 350/1058 (`sibling`), `tax_price` 48/228 (the label is "PB1" or "PPN", not "tax").
- CUAD: `governing_law` 51/226. The other categories ("cap_on_liability", "anti_assignment") are never a heading word for word.
- ExtractBench short (`sibling`): `items[].unit_price` 64/66, `checks[].check_number` 59/60, `holdings[].voting_authority_*` about 88%.

The 15 false alarms, read one by one:
- CORD:
  - "Sub Total 15000" and "SUB-TOTAL 72,500.00", where gold has no `sub_total` group at all;
  - "TOTAL 63,636", "Total Rp. 200.000", "Total Rp. 250.000" and "TOTAL 20.000", where gold has no `total_price`.

  All six are gold gaps or gold choices, not misreadings.
- FATURA:
  - "SUB_TOTAL : 674.09 $" and two "Due Date : ..." lines, where the template prints the field but its annotation is missing;
  - "Total. 2.00", a quantity column.
- CUAD: "(e) Non-Compete. The Settlement Agreement ... does not contain a covenant-non-compete". The heading is there, and the clause says there is none.
- ExtractBench medium and long: 3 `sibling` flags on one county check register (`checks[].line_items[].po_no` on credit lines, "... MACHINERY REPAIRS CREDIT 03/11/2024 34.99- --"). The row's amount is the credit, not a PO number. A sibling flag on a field whose siblings hold identifiers, not amounts, should need the leftover number to have the siblings' digit count. That was not measured.

Variants measured on the way:
- Before the next-line and placeholder guards, VRDU had 4 false alarms ("Agency:" then "Product:" on a blank form) and ExtractBench short had 3 ("Operator Comments On Test:" then a blank).
- `"to"` and `"from"` must stay in a label, or `flight_to` matches "Flight: 2/1/2020".

**Verdict:** `label` and `sibling` together are precise enough to be the default. On every set, false alarms are at or below 1.2 per 1,000 legitimately-null fields, below today's `gold_flagged` rates on CORD (0.53%) and ExtractBench short (3.58%). But they change a report wherever they fire. I propose opt-in first (phase 1), and a default only if the held bars hold (phase 4).

### 3.2 `consist`: relations among the extraction's numbers

**Relations, found by field names only:**
- `items_sum`: a top-level list's line amounts (`price`, `amount`, `sub_amount`, `line_total`, `extended_price`, ...) sum to the subtotal; or the subtotal less a discount; or the total; or the total less tax and service, with or without the discount.
- `charges`: subtotal + tax + service − discount = total. The total is the first present of `total_price`, `total`, `grand_total`, ..., `amount_due`.
- `line`: quantity × unit price = line amount, within a cent.
- `percent`: the percentages of a list sum to 100 ± 1.5, when they sum to between 90 and 110.
- `dates`: start ≤ end for a pair of fields named start/end, from/to or begin/end.

A relation needs every field it names present and numeric. Sums are exact to a cent, or 0.05% of the largest value.

**Three ways to decide a failed relation is an error:**
- **raw:** it fails on the extraction alone. Charges allow 1% and a total below the sum with no discount field (an unwritten discount).
- **vouched, unplaced:** changing *one* of its fields to a number the document writes makes it hold exactly. That is the document adding up where the extraction does not. "6.000" read as 6 against 6000 does not count.
- **vouched, placed** (proposed): as unplaced, but that number must stand where the document writes that field: on its label's line (§3.1's matcher) for a scalar, or on its record's row for a list item. The explanation names the field and the document's number ("the 14 price values do not sum to the subtotal, though the document's menu[3].price = 24000 would make it hold").

Corruptions: each number of the gold, one at a time, is replaced by another number the same document writes (chosen by hash). A value check passes every one. "Covered" means the corrupted field takes part in a relation on that document.

| Dev set | Variant | Correct docs flagged | Corruptions | Caught | Caught of covered |
|---|---|---|---|---|---|
| CORD | raw | 33 / 512 (**6.4%**) | 4,702 | 37.45 | 88.05 |
| | vouched, unplaced | 8 / 512 (1.6%) | | 36.52 | 85.85 |
| | **vouched, placed** | **3 / 512 (0.59%)** | | **23.52** | 55.30 |
| FATURA | raw | **600 / 4,200 (14.3%)** | 8,799 | 0.00 | 0.00 |
| | vouched, unplaced | 1 / 4,200 | | 0.01 | 0.06 |
| | **vouched, placed** | **0 / 4,200** | | 0.00 | 0.00 |
| VRDU (ad-buy line items) | raw | 14 / 1,248 (1.1%) | 4,904 | 24.39* | |
| | vouched, unplaced | 8 / 1,248 (0.64%) | | 21.23 | 86.39 |
| | vouched, placed | 0 / 1,248 | | 0.49 | 1.99 |
| ExtractBench short | vouched, placed | 0 / 58 | 9,558 | 0.13 | 13.33 |
| ExtractBench medium and long | vouched, placed | 0 / 44 | 7,291 (sampled) | 0.70 | 6.53 |

\* VRDU raw's 24.39 is from the first version, before the sub-items fix; the second raw run gives 20.96.

By CORD field (vouched, placed): `menu[].price` 578/1015, `total.total_price` 203/478, `sub_total.subtotal_price` 139/324, `menu[].unitprice` 57/212, `sub_total.tax_price` 40/220, `sub_total.service_price` 13/62. Cash, change, card and item counts are in no relation.

What the numbers say:
- **The coordinator's design rule is right, and needed.** Raw flags one correct FATURA invoice in seven, because FATURA's printed totals are random. Vouching takes that to 0 and costs CORD almost nothing (37.45 → 36.52).
- **Placing the repair costs a third of the catch.** CORD falls from 36.52 to 23.52, and VRDU from 21.23 to 0.49, because VRDU's OCR reads tables column by column, so no record has a row. Placing also cuts CORD's false alarms from 8 to 3. The 3 left are `charges` on receipts whose printed subtotal differs from gold's (train/284, 680, 750). The unplaced 8 add `items_sum` on receipts whose gold misses or merges an item.
- **FATURA's gold has no items**, so it cannot score `items_sum` or `line`. Its corruptions are caught by nothing here. Its document does add up (qty × price = amount on 6,493 of 7,015 OCR rows), but no gold field reads those rows.
- **ExtractBench's schemas rarely name a relation** (13F holdings, price lists, check registers). Coverage is 90 of 9,558 corruptions on short.
- **`dates` raw** catches 214 of VRDU's 261 flight_from/flight_to swaps and flags no correct VRDU form. FATURA has no start/end pair (`date` and `due_date` do not pair by name), so it never fires there. I left it out of the vouched variant: any earlier date "repairs" it, so the document cannot vouch for it. Proposed as a note (below), not a check.

**Verdict:** vouched and placed is precise enough to offer: 0.59% of correct receipts and 0 of 4,200 invoices flagged. It is not precise enough to be the default. 3 receipts in 512 is above the 0.55% CORD limit the loop already holds `gold_flagged` to, counted per document. Opt-in, phase 2.

### 3.3 `labelbind`: a value printed after another field's label (new, found on the way)

**Rule** (top-level fields, numbers and strings):
- Field F has a value v. F's label line (§3.1's matcher, value part only) does not write v.
- v stands on the label line of another field G of the same extraction.

The report says "F holds v, which the document writes after the label of G (…), not after its own (…)". This is §3.1's matcher put to a second use. It catches the swaps the coordinator named, which no relation can catch on FATURA.

| Dev set | Correct docs flagged | Swaps caught | One-number corruptions caught (§3.2's) |
|---|---|---|---|
| FATURA | **0 / 4,200** | sub_total/total **1515 / 1798 (84.3%)**; date/due_date **1170 / 2198 (53.2%)** | 10.24 |
| CORD | **0 / 512** | subtotal_price/total_price **122 / 214 (57.0%)** | 1.85 |
| VRDU | 0 / 1,248 | flight_from/flight_to 0 / 261 | 0 |
| ExtractBench short | 0 / 58 | | 0.02 |
| ExtractBench medium and long | 0 / 44 | | 0.00 |
| CUAD | 0 / 264 | | (no numbers) |

Under vouched and placed, CORD's swaps are caught 23/214 by `consist`; `labelbind` catches 122.

**Verdict:** it flags no correct extraction on any set, so it could be the default. It is the extraction twin of `rows=True`'s `misbound`, and reports the same way (unsourced, how `misbound`).

## 4. Plan

Limits for every phase:
- default reports byte-identical, unless a phase changes a default on purpose;
- agent decisions unchanged (none of this is on the agent path);
- `before_call` p50 within +3%;
- Python/TS parity: 0 differences on every set below, with each option on.

### Phase 1: `omissions=True` (opt-in)

- **Build:** §3.1's `label` and `sibling` rules in `grounding._extraction`, after `_fields`. They need a null-aware walk next to `_leaves`; `_leaves` itself is unchanged, so the default stays byte-identical.
  - Each flagged path gets a `ValueCheck(kind="field", status="omitted", how="label" | "sibling")`.
  - The explanation: `the document writes "TOTAL 31,500" but total is empty`.
  - An `omitted` finding.
  - In `citations()`, a `quote` of the label line (`start`, `end`, `text` in the source).
  - `ok` is false when any field is omitted (the user asked).
  - Also in `to_dict`, `annotated()` (" [omitted: TOTAL 31,500]") and `explain()`.
- **TS:** the same in `js/src/ground.ts`, sharing the type words, the currency list and the placeholder list as constants.
- **Tests:** shared vectors in `tests/vectors/ground.json`:
  - flagged:
    - `{"total": null}` against "TOTAL 31,500";
    - `{"sub_total": null}` against "SUB_TOTAL : 434.42 EUR";
    - `{"governing_law": null}` against "10.3 Governing Law. This Agreement ...";
  - not flagged:
    - against "TOTAL QTY 2", "Total in words: ...", "Agency:\nProduct:" and "Fund LEI: —";
    - "Invoice Date: X Due Date : Y" with `date` and `due_date` set and `due_date` null: flagged for `due_date` only;
  - one `sibling` vector: four menu lines with prices, one record's price null, its row printing "40,000".
- **Dev targets:** FATURA omit caught **0 → at least 30**; CORD top-level omit caught **0 → at least 23**.
- **Limits:** false alarms on schema-filled gold at most 0.15 per 1,000 nulls on FATURA, 0.6 on CORD, 0.2 on CUAD, 0.05 on VRDU and ExtractBench short, and 0.1 on medium and long.

### Phase 2: `labelbind` (a default, on purpose) and `consistency=True` (opt-in)

- **Build `labelbind`:** §3.3 in `_extraction`, after `_fields`. It turns a sourced check unsourced, how `misbound`, with the explanation. It reuses phase 1's label matcher. It changes default reports only where it fires; the diff mode lists them.
- **Build `consistency=True`:** §3.2 vouched and placed, with `items_sum`, `charges`, `line` and `percent`.
  - Each failed relation is a `ValueCheck(kind="relation", status="inconsistent", how=rule)` on the field the document repairs.
  - The explanation names the relation and the document's number.
  - An `inconsistent` finding.
  - `ok` is false (the user asked).
- **Notes, not checks:** a relation that fails but that the document does not vouch for (raw only), and `dates`, become `Finding("relation_note", "info")`. They never touch `ok`. That is the coordinator's "at most a separate note".
- **Tests:**
  - `labelbind`: the FATURA swap vectors (sub_total/total, date/due_date) are flagged; the gold is not.
  - `consistency=True`:
    - a CORD receipt with one item price taken from another line is flagged, naming the right price;
    - a FATURA invoice whose printed totals do not add up is not flagged (note only);
    - "6.000" against 6000 is not a repair.
- **Dev targets:**
  - `labelbind`, default: FATURA swaps caught **0 → at least 80** (sub_total/total) and **at least 50** (date/due_date); CORD swaps at least 55.
  - `consistency=True`: CORD one-number corruptions caught **0 → at least 23**.
- **Limits:**
  - `labelbind`, default: 0 more correct extractions flagged on CORD, FATURA, VRDU, CUAD and ExtractBench short; and medium and long. `gold_flagged` on every extraction set unchanged to two decimals.
  - `consistency=True`: correct documents flagged at most 0.6% on CORD, 0 on FATURA, 0.1% on VRDU and ExtractBench.

### Phase 3 (prototype first): rows for column-wise OCR

The unplaced variant catches 21.23% of VRDU's line-item corruptions; placed catches 0.49%, because VRDU's OCR has no rows. A row finder that reads a record's values as a column run might recover it. Prototype only; skip the phase if VRDU's correct forms flagged would go above 0.1%.

### Phase 4 (after held): `omissions` as the default

Only if phase 1's held bars hold with margin. It changes default reports on purpose, and the diff mode lists them.

## 5. Held split and bars

*Written by the main session before any change.*

**Held split:** FATURA's held half (`benchmarks/fatura_suite.py`, Zenodo record 10371464, CC-BY-4.0).
- A template is held when the first byte of sha256 of its name is odd: 29 templates, 5,800 invoices, 104,400 fields, 48,203 of them gold null.
- No layout is in both halves.
- Nobody has scored it. It is read once, after the round's last phase, at HEAD and at 975b74c, the bars' base.

**Measures:**
- H1 to H3 and H5 use `benchmarks/fields_suite.py --held`, with the same corruptions as dev.
- H4 uses `benchmarks/fatura_suite.py --held` at the default.

| # | Measure | Setting | Bar |
|---|---|---|---|
| H1 | omission false alarms per 1,000 real nulls | `omissions=True` | at most 0.3 (dev 0.10) |
| H2 | gold fields nulled one at a time, caught | `omissions=True` | at least 25.0 (dev 30.6) |
| H3 | swaps caught (sub_total with total, date with due_date) | default | at least 60.0 (dev 67.2; base about 1.3) |
| H4 | correct fields flagged; digit corruptions caught | default | at most base + 0.05; at least base − 0.1 |
| H5 | correct invoices flagged beyond the default | `consistency=True` | at most 0.1% (dev 0) |

H4 is the price of phase 2's default change. FATURA's printed totals are random, so H5 is a test that the consistency check does not flag an extraction for the document's own arithmetic.

**What the held split cannot test:**
- Consistency's catches: FATURA's gold has no line items, and its totals do not add up.
- CORD's line-item relations: CORD's held half was spent in round 20.
So `consistency=True` rests on CORD dev for its gain, and on FATURA held only for its false alarms.

## 6. Scorecard lines (proposed)

- `fatura_dev` (new group, `benchmarks/fatura_suite.py`, dev half): `gold_flagged`, `corrupt_caught`, `omit_caught` (default 0, phase 1's option), `omit_false_per_1000_nulls`, `swap_caught`.
- `cord_dev.omit_caught_top`, `cord_dev.omit_false_per_1000_nulls` (with `omissions=True`).
- `cord_dev.consist_caught`, `cord_dev.consist_docs_flagged` (with `consistency=True`; §3.2's corruptions).
- `cord_dev.swap_caught` (default, `labelbind`).
- `cuad_dev.omit_false_per_1000_nulls`, `vrdu_dev.omit_false_per_1000_nulls`, `extractbench_dev.omit_false_per_1000_nulls`, `extractbench_long_dev.omit_false_per_1000_nulls`.

Targets:
- `fatura_dev.omit_caught`: 0 → at least 30 (phase 1, option);
- `fatura_dev.swap_caught`: 0 → at least 65 (phase 2, default; both pairs pooled: 2685 / 3996 = 67.2);
- `cord_dev.consist_caught`: 0 → at least 23 (phase 2, option).

Limits: as in section 4, plus agent groups identical and every text suite byte-identical.

## 7. Commands

```
S=/private/tmp/claude-501/s/750094035099/scratchpad/r24
PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py omit fatura --json $S/omit_fatura.json
PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py consist cord --json OUT                 # vouched, placed
R24_PLACED=0 PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py consist cord --json OUT    # vouched, unplaced
R24_VOUCH=0 PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py consist fatura --json OUT   # raw
R24_ON=omit,consist,bind PYTHONPATH=src .venv/bin/python benchmarks/round24_candidates.py patched cord   # through ground()
```

Modes are `cord`, `fatura`, `vrdu`, `cuad` (omit only), `short` and `long`. The `consist` mode also reports `labelbind` and the swaps. Each run takes seconds; long takes a few minutes with 4 workers. The pool is capped at 4. `R24_OMIT=label` or `sibling` runs one omission rule; `R24_MID=0` drops mid-line labels.
