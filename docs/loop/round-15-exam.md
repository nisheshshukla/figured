# Round 15 exam: `ground` on RAGBench's financial answers

From the round-15 review (`docs/loop/round-15-review.md`, sections 3 and 6). Committed with its baseline and targets before any change to figured.

## Data

RAGBench (Friel et al., 2024; CC-BY-4.0; `galileo-ai/ragbench` at revision `97808f3e`, not gated), FinQA and TAT-QA subsets.
- **What it is:** answers by gpt-3.5-turbo-0125 and claude-3-haiku to questions over 10-K passages and tables.
- **Labels:** every sentence of every answer is labelled supported or not by **GPT-4 Turbo**, not by people. The labeller misses most arithmetic errors (review, section 5.3), so the credited targets for arithmetic do not use the labels.
- **Split:** the dataset's own, by question.
  - `validation` is dev: 1,766 FinQA answers (123 unsupported) and 3,336 TAT-QA answers (127 unsupported).
  - `test` is held: 2,294 FinQA and 3,338 TAT-QA answers. It is not downloaded until the one held read.
- **Getting it:** `benchmarks/ragbench_convert.py` gives the download URLs and sha256 values. It converts parquet to JSONL in a separate environment that has pyarrow. The data sits in `benchmarks/data/ragbench/`, which is git-ignored.

## Replay

`ground(response, documents, question=question)` at the default (`benchmarks/ragbench_suite.py`). An answer is unsupported when `adherence_score` is false. A sentence is unsupported when its key is in `unsupported_response_sentence_keys`.

## Measures

| Measure | Uses labels | Meaning |
|---|---|---|
| `clean_flagged` (and per subset) | yes | supported answers `ground` flags |
| `halluc_flagged`, `precision`, `balanced_accuracy` | yes | answer level. Reported, not targeted: the labels miss arithmetic |
| `reach` | yes | unsupported sentences that hold a value `ground` checks |
| `numbers_checked` | no | of every number the answers write, the share `ground` checks |
| `corrupt_num_7`, `corrupt_num_swap` | no | frozen set: each number `ground` at 58f7931 finds in a source, in supported answers it passes, written 7% off or with two digits swapped. A version is scored on the cases whose original it passes |
| `corrupt_result_7`, `corrupt_result_swap` | no | frozen set: supported answers whose written arithmetic is correct (the review's reader), with the first result corrupted. Share of corrupted answers flagged |
| `arith_originals_flagged` | no | the uncorrupted originals of that set, flagged. Must stay low for the two measures above to mean anything |

Both corruption sets are chosen once, at 58f7931, and stored in `benchmarks/cases/ragbench_dev_corruptions.json` (`benchmarks/ragbench_corruptions.py --freeze`). No version chooses its own cases.

The review sampled the number set from 2,000 answers and kept only cases both the baseline and its prototype pass. The frozen set instead uses every supported answer 58f7931 passes, so it is larger (4,414 and 3,936 cases) and its baseline is lower. Its limits are relative, so they still hold. The result set is the review's exactly: 1,048 originals, 1,484 and 1,336 cases.

## Baseline at 58f7931 (dev)

| | Pooled | FinQA | TAT-QA |
|---|---|---|---|
| Supported answers flagged | **40.02** | 51.19 | 34.31 |
| Unsupported answers flagged | 50.40 | 60.98 | 40.16 |
| Precision | 6.09 | 8.19 | 4.43 |
| Balanced accuracy | 55.19 | 54.89 | 52.92 |
| Reach | 61.03 | 67.46 | 54.27 |
| Numbers checked | 42.86 | 44.85 | 41.27 |

| Frozen corruption sets | 58f7931 |
|---|---|
| Numbers 7% off / swapped, caught | 84.37 / 80.87 |
| Written results 7% off / swapped, caught | 70.62 / 71.26 |
| Their originals, flagged | **51.41** |

Corrected in phase 2. RAGBench gives each question twice, one answer per model, and the phase-0 scorer found
an answer by its id alone, so it laid about a third of the cases on the other model's answer. It first
reported 76.78 / 76.14, 71.09 / 72.01 and 53.53. The cases were chosen correctly: re-frozen at 58f7931 with
each answer's model, they are the same 9,572 and 2,820 cases. Only the lookup changed. Phase 1, re-scored:
82.49 / 79.22 for numbers (limit: 58f7931 − 2.0, met) and 47.04 / 48.28 for results, 12.52 of their
originals flagged.

## Targets (in `benchmarks/scorecard.py`, `LATER_TARGETS`, round 15)

| Phase | Metric | From | Target |
|---|---|---|---|
| 1 | `ragbench_dev.clean_flagged` | 40.02 | ≤ 12.0 |
| 2 | `ragbench_dev.corrupt_result_swap` | 71.26 | ≥ 85.0, with `arith_originals_flagged` ≤ 7.0 |
| 2 | `ragbench_dev.corrupt_result_7` | 70.62 | ≥ 95.0, with `arith_originals_flagged` ≤ 7.0 |
| 2 (labels, reported) | `ragbench_dev.clean_flagged` | 40.02 | ≤ 7.5 |
| 3 (opt-in, no credit) | reach / numbers checked / clean flagged under `kinds` with "percent" | 61.0 / 42.9 / phase 2 | ≥ 74.0 / ≥ 49.0 / ≤ 9.5 |

The limits are those of the review's section 6. They are repeated beside the targets in `scorecard.py`.

## Held read

After the last phase, follow the review's section 7:
1. Download and convert the test split.
2. Freeze its corruption sets with `ragbench_corruptions.py --freeze --held`, run against 58f7931's `ground` in a worktree, so no changed code chooses its cases.
3. Score once with `ragbench_suite.py --held` and `ragbench_corruptions.py --held`, against the bars H1–H6 committed in the review.
