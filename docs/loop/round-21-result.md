# Round 21 result: improved; VRDU forms held read once, 5 of 5 bars pass

Round 21 found a gap that round 20 did not name. A schema often types a number as a string: a receipt's "25.000", "Rp 25.000", a quantity "x2", a date cut short as "04/06/". figured gave such a field no check at all. The text check leaves numbers up to 100 alone and reads "25.000" as 25, and the word check finds no words to check. On CORD receipts, 811 of the 985 strings from another receipt that slipped through (82%) were these. The review (`docs/loop/round-21-review.md`, by an independent agent) proposed one default change and one opt-in. A second agent found a fresh held source, VRDU, while the review ran. The targets, limits and held bars were committed before any change (6d488e5).

- **Scorecard:** `benchmarks/scorecard.py --round 21 --compare 20`, results in `benchmarks/results/loop/round-21.json`. The verdict is **IMPROVED**: all three round 21 targets are met (`cord_dev.string_corrupt_caught` 95.15 against 90; `vrdu_dev.corrupt_caught` 94.93 against 93; `cord_dev.rows_shift_caught` 41.14 against 40), and no metric is worse than round 20. Every speed metric reads better (`before_call` 16.7 µs against 25.4), but that is the machine: the round-end check timed round 20's code and round 21's at the same 16.8 µs in one quiet window. `near`'s strings caught on long dev rose from 48.70 to 49.03, since a number-like string is now checked under it too.
- **Held split:** `benchmarks/results/round21_held.json`. The VRDU forms were read once after the last phase (acbd2f8), and at 5c89b6d for the bars' base.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`6d488e5`) | Review, VRDU suite (`benchmarks/vrdu_suite.py`), scorecard groups `cord_dev` and `vrdu_dev`, targets, held bars | before any change | committed |
| 1 (`5408c8d`) | A string field with digits, at most three letters and no other check must have its digits written as such in a source; two or more runs side by side, in order | CORD dev strings caught ≥ 90; VRDU dev corruptions caught ≥ 93 | **66.37 → 95.15; 87.14 → 94.93.** Correct fields flagged unchanged on both (0.53, 1.42) |
| 2 (`acbd2f8`, built by a parallel agent) | `rows=True`: a record with at most one located value has its row where its names stand | CORD dev row misreads caught ≥ 40, correct numbers flagged ≤ 0.10 | **0.74 → 41.14, at 0.00** |

**The rule was stricter than the review's.** The review asked only that each run of digits stand in the source somewhere. On VRDU's ad-buy forms, a date fragment taken from another form ("04/06/") then passes, because a "04" and a "06" stand in almost every form. Phase 1 also requires the runs to stand together and in order. VRDU dev corruptions caught: 91.77 with the review's rule, **94.93** with the order rule, at the same 1.42% of correct fields flagged.

**Phase 1's cost:**
- ExtractBench short dev correct fields flagged rose from 3.50 to 3.58 (limit 3.65).
- Medium and long were unchanged at 0.19.
- All 117,265 text-answer reports (RAGTruth, RAGBench, HaluBench, MultiHiertt) stayed byte-identical. Of the extraction reports, 128 changed.
- With the rule switched off, every report was byte-identical to round 20.

**Phase 2's limits:**
- Long filings with rows on: row misreads caught 49.15 → 49.21, correct numbers flagged 0.30 → 0.31 (ceiling 0.45).
- With near and rows on, correct fields flagged stayed at 0.48 (ceiling 0.5).
- VRDU with rows on: correct numbers flagged 0.00 either way.

**A tuned constant, named here.** Phase 2 as prototyped pushed near-with-rows to 0.51. All 45 new false alarms came from one dev filing: a creditor list where every creditor holds its page number (100, 101, 111) and some addresses read "Suite 100". The fix is that a record placed by its names is not flagged for a value 10 or more records of its list hold in that field. The threshold of 10 was chosen on that one document. On CORD, 5 gives 40.77 and 3 gives 37.27. Two rules that need no constant both missed the CORD target (36.72 and 35.06).

At every phase:
- Python and TypeScript agreed on every report: 4,789 whole extractions (ExtractBench, CORD and VRDU dev, right, corrupted and row-shifted), with the default, rows, and near with rows.
- Agent decisions were unchanged.

## Held split, once

VRDU (Wang et al., KDD 2023; CC BY 4.0), the forms as released with their OCR text:
- FCC political ad-buy invoices: 9 fields and a list of line items;
- DOJ FARA registration forms: 6 fields.

A form is held when the first byte of sha256("{corpus}/{file}") is odd: 1,308 forms, 25,941 fields.

| # | Measure | Bar | 5c89b6d | Round 21 | |
|---|---|---|---|---|---|
| H1 | correct fields flagged, default | ≤ base + 0.10 | 1.16 | **1.16** | pass |
| H2 | corruptions caught, default | ≥ base + 4.0 | 86.87 | **95.31 (+8.44)** | pass |
| H3 | strings from another form caught, default | ≥ base + 5.0 | 85.22 | **95.17 (+9.95)** | pass |
| H4 | numbers caught, default | ≥ base − 0.2 | 96.11 | **96.11** | pass |
| H5 | correct numbers flagged, `rows=True` | ≤ default + 0.3 | 0.00 | **0.00** | pass |

- **Against a substring check:** it catches 97.56% of the same corruptions but flags 6.49% of correct fields. figured now catches 95.31% at 1.16%: 2.25 points behind on catching, with about one sixth the false alarms. Before the round it was 10.69 points behind.
- **Each corpus:** ad-buy forms (329) went from 86.32% to 96.12% caught, at 1.08% flagged. Registration forms (979) went from 89.50% to 91.51%, at 1.59% flagged. FARA OCR is poor, and its dates are written out ("17th day of March 1948").
- **Row misreads with rows on:** 0.09% of 2,288 (reported, not barred). VRDU's text has one table cell per line, so a line item has no row; phase 2 neither helps nor harms there.
- **The five worst forms** are ad-buy invoices with 12 to 18 correct fields flagged out of 49 to 195. The substring check flags 26 to 37 on each of them: program descriptions joined from pieces and addresses across lines.

## How the round ran

Under the parallel process, as in round 20:
- Two agents worked at once: the review with its prototypes (15 min) and the held-data search (6 min).
- Phase 2 was built by a third agent in its own worktree (24 min) while I built phase 1 in the main checkout. The two met in one cherry-pick, with one conflict, in the changelog.
- Each phase's limits ran as one job graph: identity, dev numbers, and parity across three suites and three option sets, in 4 to 15 minutes.
- The round-end check took 192 s and the scorecard 270 s.

From the review's launch (about 13:08) to this result took about 75 minutes, the same as round 20. Two harness bugs of mine cost two parity reruns: node was given no options, and an output folder named "pc_" was rewritten by the path substitution. Neither touched figured. Both made a parity job fail rather than pass.
