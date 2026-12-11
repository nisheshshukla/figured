# Round 15 result: improved; RAGBench held split checked once (6 of 6 bars pass)

Round 15 took `ground` to answers that compute over financial tables. The exam is RAGBench's FinQA and TAT-QA (`docs/loop/round-15-exam.md`): two models' answers over 10-K tables, labelled by GPT-4 Turbo. Its validation split is dev; its test split was held out. Because the labels come from a model, the round's credited targets are label-free: frozen sets of corrupted answers, chosen once by 58f7931's `ground`, that no version under test chose.

- **Scorecard:** `benchmarks/scorecard.py --round 15 --compare 14`, results in `benchmarks/results/loop/round-15.json`. The verdict is **IMPROVED**: all three round-15 targets are met (supported answers flagged 40.02 → 6.33 against 12.0; written results corrupted 7% off 70.62 → 99.60 against 95.0; swapped 71.26 → 95.28 against 85.0) and no metric is worse than round 14.
- **Held split:** `benchmarks/results/round15_held.json`, read once after the last phase, against the bars in `docs/loop/round-15-review.md` section 7, committed with the exam (848e344).
- **No model was called.**

## Phases

| Phase | Change | Checked against | Result |
|---|---|---|---|
| 0 (`848e344`) | RAGBench exam, baseline at 58f7931, frozen corruption sets, targets | | supported answers flagged 40.02; written results corrupted 7% / swapped caught 70.62 / 71.26 with 51.41 of their originals flagged |
| 1 (`fa16af0`) | An amount in a scale a source states ("$36,197 million" for `36197` under "(in millions)"); currency codes read as signs | supported flagged ≤ 12.0 | **10.26, met.** Balanced accuracy 55.19 → 58.47. Number corruptions caught 84.4 → 82.5 (limit −2.0) |
| 2 (`3d11057`) | `ground` recomputes the arithmetic an answer writes out; a wrong result is an `arithmetic` finding and `miscomputed` at every mention | results 7% off ≥ 95.0, swapped ≥ 85.0, originals flagged ≤ 7.0 | **99.60, 95.28 and 5.25: all met.** Supported flagged 10.26 → 6.33. RAGTruth dev unchanged |
| 3 (`56092ee`) | `percentages=True`: percentages found in, or worked out from, the sources (opt-in) | under the option: reach ≥ 74.0, numbers checked ≥ 49.0, supported flagged ≤ 9.5 | **76.72, 50.52 and 6.62: all met.** RAGTruth QA clean flagged 1.04 (limit 1.5). Nothing moves at the default |

Phase 2 found a bug in the corruption scorer: it looked an answer up by its id alone, and each id has two models' answers, so about a third of the cases were scored against the other model's answer. Keyed on id and model, with the same cases re-frozen at 58f7931, the baselines above are the corrected ones (`docs/loop/round-15-exam.md`).

At every phase no call decision moved on AgentDojo, tau2, Toucan or AgentDyn (13,652 reports), Python and TypeScript agreed on six agent sets and on all 20,192 RAGBench and RAGTruth answers, and `before_call` stayed within noise of the commit before.

## RAGBench held split, once (5,632 answers)

| # | Measure | Bar | 58f7931 (context) | Round 15 | |
|---|---|---|---|---|---|
| H1 | supported answers flagged, % | ≤ 9.0 | 37.82 | **5.47** | pass |
| H2 | written results corrupted 7% off / digits swapped, caught, % | ≥ 93.0 / ≥ 82.0 | 66.63 / 66.62 | **99.47 / 94.36** | pass |
| H3 | originals of H2 flagged, % | ≤ 8.0 | 48.20 | **3.08** | pass |
| H4 | balanced accuracy, pooled | ≥ 55.0 | 54.81 | **56.40** | pass |
| H5 | of 30 seeded `arithmetic` findings, wrong by more than 0.5%, % | ≥ 50 | | **53.3** | pass |
| H6 | numbers corrupted 7% off / swapped, caught, % | ≥ 84.14 / ≥ 81.81 | 86.14 / 83.81 | **86.33 / 84.79** | pass |

The held corruption sets (11,550 number cases, 3,215 result cases) were frozen at 58f7931's library before either version was scored on them (`benchmarks/cases/ragbench_held_corruptions.json`).

By subset:

| | FinQA, 58f7931 | FinQA, round 15 | TAT-QA, 58f7931 | TAT-QA, round 15 |
|---|---|---|---|---|
| supported flagged | 48.81 | 7.53 | 30.66 | 4.13 |
| unsupported flagged | 47.96 | 21.43 | 46.55 | 12.93 |
| balanced accuracy | 49.58 | 56.95 | 57.95 | 54.40 |
| precision | 8.41 | 21.00 | 5.18 | 10.14 |

TAT-QA's balanced accuracy falls. At 58f7931, `ground` flagged nearly every answer that wrote an amount in a table's scale, so it flagged 46.6% of the answers the labeller called unsupported along with 30.7% of the supported ones. Those flags were not about the errors; reading the scale removed both. What remains is a flag that is right twice as often (precision 5.2 → 10.1).

**The audit (H5).** 90 `arithmetic` findings on the held split, 79 of them on answers GPT-4 Turbo labelled supported. Of 30 drawn with seed 15 and read by hand:

- 16 are wrong by more than 0.5%: "(1824 + 250 + 319) / 3 = 1393 / 3", "$574 million + $173 million = $902 million", "($57 − $41) / $41 × 100 = 16.12%", "52.2% − 45.2% = 6.6%".
- 7 are wrong by less: last-digit slips in sums and products ("$206,017 + $230,323 + $257,685 = $693,025").
- 8 are misreadings: a date read as a division ("12/31/2017 = 208.14", twice), a chain or long sum read in part (four), and a return written as a wrong equation around a correct value ("$107.76 / $100.00 = 7.76%", twice).

So 23 of 30 findings are real errors the labeller passed, and the bar (more than half wrong by over 0.5%) is met narrowly, below the review's prediction of 60%. Dates and multi-line chains are the reader's next fixes.

## What this does and does not show

On answers that compute over tables, `ground` was not usable before this round: it flagged 38% of correct answers on the held split. It now flags 5.5%, and it catches 99% of written results changed by 7% and 94% of those with two digits swapped, with a message naming the right value. That is a check a judge model does not give: RAGBench's own labeller passed 79 of the 90 answers whose arithmetic `ground` found wrong, and most of those are wrong.

It does not judge reasoning. An answer that picks the wrong row, or computes the right thing the wrong way and writes it out correctly, passes. Against the labels, its yes/no flag scores an AUROC of 0.570 on FinQA, level with RAGAS (0.57) and above TruLens (0.53), and 0.544 on TAT-QA, below both (0.63 and 0.59), as RAGBench reports them on the same test split. Both of those call a model on every answer; `ground` calls none.

## Speed

`ground` with the default: +1.2% on RAGTruth and +20% on RAGBench against 58f7931, inside the round's limits (+10% and +40%); with `percentages=True`, a further +14.5% on RAGBench. `before_call` did not move.

## Left for the next round

- The arithmetic reader: dates ("12/31/2017"), multi-line derivations that start a line with "=", and long sums over several lines.
- Percentage corruptions: under the option, 78.6% of percentages written 7% off are caught; the misses match some other pair in a row or column.
- The playground and a Langfuse example, carried from round 14.
