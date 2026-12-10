# Round 14: bars for RAGTruth's held split, written before it is read

These bars apply to RAGTruth's `test` split (2,700 answers), which is read once with `benchmarks/ragtruth_suite.py --held` after phases 2, 2c, 3 and 4a. Each bar is set from the dev figure at commit 896538e and allows for a smaller held split from the same six models. The held split was not read for any change in this round.

| # | Measure | Dev (896538e) | Bar |
|---|---|---|---|
| H1 | reach: hallucinated spans holding a value `ground` checks, % | 9.31 | ≥ 7.3 (and ≥ 2× the baseline's dev 3.65) |
| H2 | clean answers flagged, % | 1.52 | ≤ 2.5 |
| H3 | hallucinated answers flagged, % | 8.32 | ≥ 6.3 |
| H4 | precision of a flag, % | 81.49 | ≥ 71.5 |
| H5 | sourced values that come with a quote, % | 95.06 | ≥ 90.0 |

For context only, not as a bar, the baseline code (5706ba2, before round 14) is also run once on the held split. This shows the change on data neither version was built on.
