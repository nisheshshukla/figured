# Round 19 result: improved; ExtractBench medium and long held read once, 6 of 6 bars pass

Round 19 took structured extraction to longer documents: ExtractBench's `medium` and `long` splits, up to 579,000 characters and 47,930 fields per extraction. The review (`docs/loop/round-19-review.md`) found three gaps. Long extractions re-read their document per field (222 s for the three largest dev extractions). Digits written with a leading zero ("02115") did not match as written. And a value read from the next row of a table passes every value-only check, since the document writes it. Three phases followed, with targets, limits and held bars committed first (d7850d2).

- **Scorecard:** `benchmarks/scorecard.py --round 19 --compare 18`, results in `benchmarks/results/loop/round-19.json`. The verdict is **IMPROVED**: three round-19 targets are met and no metric is worse than round 18.
- **Held split:** `benchmarks/results/round19_held.json`, read once after the last phase (7eab320), and once at d7850d2 with phase 1's caches for context. All six bars pass.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`d7850d2`) | ExtractBench medium and long exam (`benchmarks/extractbench_long_suite.py`), scorecard group `extractbench_long_dev`, a speed entry, targets, held bars | baselines as the exam states | matched |
| 1 (`c896e18`) | A long source is indexed once per extraction, and the last 64 stay read: its sentences, flattened text, tables, numbers and dates | three largest dev extractions ≤ 45 s; every report byte-identical | **19.4 s against 222.3 s; 146,183 reports identical, support rows included** |
| 2 (`cee9d84`) | Digits written with a leading zero match as written, as a whole token | long dev correct fields flagged ≤ 0.50 | **2.21 → 0.19.** Short dev 3.94 → 3.50; corruptions caught unchanged |
| 3 (`7eab320`) | `rows=True` (opt-in): a record's number that stands on another record's row, in that record's field, is `contradicted`, naming the record it belongs to | long dev row misreads caught ≥ 40.0; correct numbers flagged ≤ 0.45 | **49.15 and 0.30, met.** Short dev 1.26 → 66.03 caught, 4.00 → 4.03 flagged |

At every phase:
- Every agent decision was unchanged: AgentDojo, tau2, Toucan, AgentDyn, DTap, exams 7 to 9.
- Python and TypeScript agreed on every report, as in round 18. New this round: 287 whole medium, long and short extractions with rows on, each document right and with each row misread.
- Default reports were byte-identical after phases 1 and 3. Phase 2 changed only reports holding a leading-zero value, and agent decisions did not change.
- `before_call` stayed at 26 µs.

**Phase 3's cost, a limit missed.** With rows on, the median extraction takes 12% longer (0.0299 s → 0.0336 s), against a limit of +10%. The total over the 41 dev extractions is +9%, and the three largest +5%. It is opt-in, and I stopped tuning it after the first hour.

**A bug found on the way: quoting a large report.** `citations()` and `annotated()` lowercased the whole source once per field quoted, and in TypeScript also split it into code points. On the 47,930-field filing that took 208 s in TypeScript (and by estimate about 24 minutes in Python). Each source is now read once per report: 0.65 s and 2.3 s, with quotes unchanged. It shipped with phase 3.

## Held split, once

ExtractBench medium and long held: the first byte of sha256(id) odd, 43 documents in scope.

| # | Measure | Bar | d7850d2 + caches (context) | Round 19 | |
|---|---|---|---|---|---|
| H1 | correct fields flagged | ≤ 0.75 and below context | 0.89 | **0.72** | pass |
| H2 | corruptions caught | ≥ context − 0.5 | 38.69 | **38.69** | pass |
| H3 | row misreads caught, `rows=True` | ≥ 35.0 | 0.00 | **52.62** | pass |
| H4 | correct numbers flagged, rows on minus off | ≤ 0.50 | | **+0.00** (0.02 both) | pass |
| H5 | three largest held extractions, phase 1 against 1254a88 | ≤ 0.25× | 266.2 s | **30.2 s, 0.11×** | pass |
| H6 | numbers caught minus substring's | > 0 | | **31.14 − 26.27 = +4.87** | pass |

Beside the substring baseline: the substring check flags 6.82% of correct fields here and catches 48.25% of corruptions (all of them strings from another document, by construction). figured flags 0.72% and catches 38.69%. Averaged per document (macro), figured flags 3.99% of correct fields, against 4.26% at context.

## What this does and does not show

**Long documents are practical.** The held filings check in seconds, not minutes, and the caches carried over to held data (0.11×, as on dev).

**Leading zeros transfer.** Held correct fields flagged fell from 0.89% to 0.72%, with no corruption lost. The bar was 0.75, met with little room.

**The row check transfers on filings.** It caught 53% of held row misreads, more than dev's 49%, with no added false alarm on held numbers. No value-only check, and no substring check, catches any of them.

**It does not transfer to receipts.** Round 20's exam (CORD v2 receipts, dev half) shows the row check catching 0.74% of row misreads. A receipt line holds a name, a count under 100, and one price. The check needs three located values to find a row, and the names hold no digit. This is the first thing round 20 should take up.

**Strings remain the weak side.** On the held documents figured catches 56.46% of strings taken from another document, where a substring check catches every one (dev: 29.71%). Round 20's review proposes `near`: a string's words must stand close together in one source.
