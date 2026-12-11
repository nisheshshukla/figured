# Round 20 result: improved; CORD receipts held read once, 5 of 5 bars pass

Round 20 went after the largest gap left in round 19's numbers, strings. On ExtractBench's medium and long dev documents figured caught 29.71% of string fields taken from another document, which a substring check catches by construction. The cause: a string passes when every word of it stands in one source "sentence", and a table in a PDF text layer has no full stops, so a sentence can hold thousands of words. The review (`docs/loop/round-20-review.md`) proposed two opt-in phases. Its held bars were reworked from CORD dev before any change, and committed with the targets (6267de1).

It is also the first round run under the new process (section "How the round ran"): reviews and prototypes by parallel agents, checks spread over all 12 cores, and the full check once, at the end.

- **Scorecard:** `benchmarks/scorecard.py --round 20 --compare 19`, results in `benchmarks/results/loop/round-20.json`. The verdict is **IMPROVED**: both round-20 targets are met (`near_string_corrupt_caught` 48.70 against 45; `near_rows_gold_flagged` 0.48 against 0.5), and no metric is worse than round 19. Speed is the same everywhere: `before_call` 25.4 µs, the three largest long extractions 19.6 s.
- **Held split:** `benchmarks/results/round20_held.json`, CORD v2 receipts read once after the last phase (5aa5b2f), with the default also at aa2195e for the bars' base. All five bars pass.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`6267de1`) | Held bars on CORD receipts, reworked from CORD dev; scorecard targets | before any change | committed |
| 1 (`aa6a98c`) | `near=True` (opt-in): a string field that is not a span must have its words near each other, each within W = max(200, 3 × length) characters of one place its rarest word is written | long dev strings caught ≥ 45; correct flagged ≤ 1.2 | **29.71 → 48.70, at 1.05.** Short dev: strings 77.25 → 79.56, correct flagged 3.50 → 3.51 (limit 3.6) |
| 2 (`5aa5b2f`) | With `near` and `rows` on, a record's string passes when every word of it stands on or beside its row, or on the nearest line above it that holds no digit (its group's heading) | long dev correct flagged with near and rows ≤ 0.5 | **1.13 → 0.48, met.** Strings caught unchanged at 48.70 |

At every phase:
- default reports were byte-identical on every dev set (about 165,000 reports: RAGTruth, RAGBench, HaluBench, MultiHiertt in three formats, ExtractBench short, medium and long);
- Python and TypeScript agreed on all 329 ExtractBench extractions with `near` on, alone and with rows (right, corrupted and row-shifted);
- agent decisions did not change.

**Phase 2 shipped stricter than its prototype.** The prototype agent took the two nearest number-free lines above a record's row as its heading, and reached 0.31% correct flagged. Writing the shared test, I found the second line can be the heading of the group before: a bond put under the previous issuer's name then passed. That is a plausible model error, and the review's exam could not see it, because its corruptions take strings from other documents. With one heading line, correct flagged is 0.48%, still inside the target, and that case stays flagged (a test and a shared vector cover it). An exam added for the phase swaps one string per record with another document's value and keeps the rest of the record, so the record keeps its row. It catches 44.36% with or without the rule, so the rule lets none of those through.

## Held split, once

CORD v2 (CC-BY-4.0): 1,000 Indonesian receipts, text from the OCR words one line per row, gold from `gt_parse`. Held is the first byte of sha256("{split}/{index}") odd: 488 receipts, 6,614 fields.

| # | Measure | Bar | aa2195e | Round 20 | |
|---|---|---|---|---|---|
| H1 | correct fields flagged, default | ≤ substring's (1.12) and ≤ base + 0.1 | 0.79 | **0.79** | pass |
| H2 | strings from another receipt caught, `near` | ≥ base + 3.0 | 63.13 | **69.10 (+5.97)** | pass |
| H3 | correct fields flagged, `near` | ≤ base + 0.3 | 0.79 | **0.79** | pass |
| H4 | correct numbers flagged, `rows` | ≤ default + 0.5 | 0.00 | **0.00** | pass |
| H5 | correct fields flagged, near and rows | ≤ H3's | | **0.79** | pass |

- **Defaults:** the default's held report at round 20 is byte-identical to aa2195e's.
- **All corruptions caught:** 75.54% at the default and 78.08% with `near`, against 82.67% for a substring check. Numbers are caught well ahead of substring; strings are not.
- **Row misreads caught on receipts (`rows=True`, reported, not barred):** 1.19% of 588. A receipt's records hold too few located values for a row, as CORD dev showed (0.74%) before any change.
- **What the held split does not test:** `near`'s full gain. Receipts are short, so its window covers most of a receipt; that gain is measured on ExtractBench long dev only.

## How the round ran

This was the first round under the process agreed after round 19 ("use the CPU and memory to their limits, without giving up quality"):

| Step | Round 19 | Round 20 |
|---|---|---|
| Review | 132 min, one agent | 7 min draft; the phase 2 prototype by a second agent, in parallel with the phase 1 build (15 min) |
| Per-phase check | about 25 min, repeated after each fix | fast check 13–60 s; phase limits as one job graph on 12 cores |
| Round-end check | 416 s, the agent groups computed twice | 283 s, with lint, types and vectors added and the agent groups left to the scorecard |
| Scorecard untimed groups | 314 s | 225 s; 384 s with the timed groups, against 428 s (the slowest groups split into parallel parts; the card identical to round 19's) |
| Whole round | about 8.8 hours | **about 75 minutes** from the phase 0 commit (11:55) to this result, after about 40 minutes retooling the checks |

The quality gates are the ones round 19 used, plus lint on every file and a parity check per job's exit code. The full check found three problems the old one could not: a lint failure in a draft, and three parity sets my first job graph skipped.
