# Round 22 result: improved; CUAD contracts held read once, 4 of 4 bars pass

Round 22 started from a bug that the round's data scout found while loading CUAD contracts. A string field that the sentence splitter reads as two sentences or more got no check at all. That covers a name with initials ("JAMES W. NANTZ III"), one with abbreviations ("Glu Mobile, Inc. f/k/a Sorrent, Inc.", "Co. LTD.") and any clause of two sentences. `ground({"party": "JAMES W. NANTZ III"}, [a contract that never names him])` returned `ok` with an empty report. The word check took only one-sentence values. Every corruption figured missed on CUAD dev (7.4%) was this case. The independent review (`docs/loop/round-22-review.md`) measured a fix, found a second unchecked kind (values with no content word, such as "Q4" or "1 X"), and proposed two phases. The targets, limits and held bars were committed before any change (6c29fef).

- **Scorecard:** `benchmarks/scorecard.py --round 22 --compare 21`, results in `benchmarks/results/loop/round-22.json`. The verdict is **IMPROVED**: all four round 22 targets are met, five metrics are better than round 21 past their tolerance, and none is worse.
- **Held split:** `benchmarks/results/round22_held.json`. The CUAD contracts were read once after the last phase (073833f), and at 0affdb7 for the bars' base. All four bars pass.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`6c29fef`) | Review, CUAD suite (`benchmarks/cuad_suite.py`), scorecard group `cuad_dev`, targets, held bars | before any change | committed |
| 1 (`876af12`) | A field read as several sentences, not a span: flagged when a word of it stands in no source. With `extractive=True`, a text answer whose breaks all follow an initial or abbreviation is checked part by part | CUAD dev ≥ 97.0; VRDU dev ≥ 95.9; HaluEval extractive balanced accuracy ≥ 93.8 | **92.60 → 97.76; 94.93 → 96.14; 92.84 → 94.19.** Correct fields flagged unchanged on all six extraction sets |
| 2 (`073833f`, built by a parallel agent) | A field with letters but no content word and no other check must be a span of a source (initials, and a value written twice, exempt) | CORD dev strings caught ≥ 97.0 | **95.15 → 97.68** (both phases). VRDU 96.64 at 1.43 flagged (limit 1.45) |

**The phases' cost:**
- **False alarms:** correct fields flagged moved on one set only, VRDU, from 1.42 to 1.43 (two fields).
  - CUAD stayed at 0.07, CORD at 0.53, ExtractBench short at 3.58 and medium and long at 0.19.
  - ExtractBench short `computed_or_inferred` went from 1.65 to 1.66 (limit 1.70).
- **Reports:**
  - Every default text answer's report is byte-identical: 117,265 RAGTruth, RAGBench, HaluBench and MultiHiertt reports.
  - With phase 1 switched off, every report matched round 21's.
  - Only extraction reports changed, and in corrupted extractions only. I diffed the 86 correct long extractions with phase 2 on and off: no check changed.
- **Speed:** `before_call` 16.5 µs against 16.8 in one quiet window. The agent path never reaches either rule.

**Phase 2's exemptions, from the review's rule:**
- The review's rule flagged 18 more correct VRDU fields (1.49, over the limit).
- Seven of them were "N M", initials the form does not contain, so a value made only of single letters is exempt.
- Eight were time slots written twice ("Su 8a-930a -Su 8a-930a"), so a value that is one string repeated, with either half a span, is exempt.
- Restricting the rule to fields with no other check removed the long filings' "Q4 FY2025" flags.
- No numeric constant was tuned. The two exemptions come from one VRDU form and five ad-buy forms.

At every phase, Python and TypeScript agreed on every report:
- ExtractBench, CORD, VRDU and CUAD dev whole extractions (right, corrupted, row-shifted), with the default and with near and rows;
- HaluBench dev in both modes.

Agent decisions were unchanged.

## Held split, once

CUAD v1 (Hendrycks et al., NeurIPS 2021; CC BY 4.0): 510 commercial contracts filed with the SEC, as plain text, with expert spans in 41 categories. A contract is held when the first byte of sha256(title) is odd: **246 contracts, 6,954 fields**.

| # | Measure | Bar | 0affdb7 | Round 22 | |
|---|---|---|---|---|---|
| H1 | correct fields flagged, default | ≤ base + 0.05 | 0.00 | **0.00** | pass |
| H2 | corruptions caught, default | ≥ base + 3.0 | 93.02 | **97.82 (+4.80)** | pass |
| H3 | corruptions caught, `near=True` | ≥ base's − 0.2 | 98.32 | **98.48** | pass |
| H4 | correct fields flagged, `near=True` | ≤ base's + 0.05 | 0.00 | **0.00** | pass |

- **Against a substring check:** it catches every corruption but flags 17.75% of correct fields, because a filing's text keeps the PDF's line breaks and runs of spaces. figured flags none, and catches 97.82%.
- **Names and dates against clauses:** names and dates went from 93.70% to 95.15%, clauses from 92.75% to 98.88%. With `near`, they reach 96.39% and 99.31%.
- **Worst contracts:** none of the 246 has a correct field flagged. Where the substring check is worst, it flags 38 of 46 fields (a distributor agreement) and 20 of 27 (a promotion agreement); figured flags 0 on each.

## How the round ran

Under the parallel process:
- The review and the held-data scout ran as two agents at once (27 and 3 minutes).
- The scout's lead reached the reviewer mid-run.
- Phase 2 was built by a third agent in its own worktree while I built phase 1, and the two met in one cherry-pick (conflicts in CHANGELOG and README only).
- Each phase's limits ran as one job graph: dev numbers on six sets, identity with the rule on and off, and parity on five suites in two option sets. Each graph took 9 to 12 minutes.
- The round-end check took 186 s and the scorecard 283 s.

From round 21's result (14:20) to this one took about 75 minutes, the same as rounds 20 and 21.
