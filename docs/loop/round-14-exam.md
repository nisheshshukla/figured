# Round 14 exam: `ground` on real model hallucinations (RAGTruth)

Written before the first score. The round's plan comes from the owner's direction after round 13: measure figured as a check on what an LLM writes, not only on what an agent does, then widen it. Until now `ground` was measured only on synthetic corruptions of tau2-bench replies, the data its rules were tuned on, and `trace` only on answers written by people.

## Data

- **RAGTruth** (Niu et al., ACL 2024), MIT license. Downloaded from github.com/ParticleMedia/RAGTruth at `c103204` into `benchmarks/data/ragtruth/src` (git-ignored).
- 17,790 answers by six models (GPT-4, GPT-3.5, Mistral-7B, Llama-2 7B/13B/70B) to 2,965 sources, in three tasks:
  - **QA**: a question and three retrieved passages;
  - **Summary**: a news article;
  - **Data2txt**: a Yelp business record as JSON.
- Annotators marked every hallucinated span: evident or subtle conflict with the source, and evident or subtle information the source does not hold.
- **Split:** the dataset's own, by source (no source is in both halves). `train` (15,090 answers) is the development half. `test` (2,700) is held out: read only with `--held`, once, after the round, against bars committed before it runs.

## The replay (`benchmarks/ragtruth_suite.py`)

`ground(response, sources, question=prompt)` at the default policy. The question is the whole prompt the model was given, which is what its user said:
- QA: the passages are the sources (one per passage).
- Summary: the article is the source.
- Data2txt: the Yelp record is the source.

**One correction before the targets.** The first replay passed only the QA question, and no question for the other two tasks. Summaries then failed for repeating their own instruction ("within 116 words"), which is the replay's mistake, not figured's. The prompt is now the question in every task. The corrected score below is the baseline.

An answer is **flagged** when `ground` reports any value unsourced. A checked or flagged value is placed in the answer by finding its literal there (every occurrence).

## Measures (dev half; pooled and per task)

| Measure | Meaning |
|---|---|
| `halluc_flagged` | hallucinated answers flagged (response-level recall) |
| `clean_flagged` | answers with no hallucination flagged (false alarms) |
| `precision`, `f1` | response-level, as RAGTruth reports its detectors |
| `spans_with_checked_value` | hallucinated spans that contain at least one value `ground` checks: the share in its reach |
| `spans_caught` | hallucinated spans that contain a flagged value |
| `in_scope_caught` | of the spans with a checked value, the share caught |
| `conflict_spans_caught` | spans marked as a conflict with the source, caught |
| `flagged_value_precision` | flagged values that lie inside a hallucinated span |
| `values_checked_per_answer`, `speed_us_p50` | reach and cost |

`ground` is a value check. It cannot see a claim that carries no value ("the restaurant is popular with families"), so its recall is bounded by `spans_with_checked_value`, and that bound is reported as such. It is never presented as a general hallucination detector.

## Baseline at `5706ba2` (dev, corrected replay)

| | Pooled | QA | Summary | Data2txt |
|---|---|---|---|---|
| Hallucinated answers flagged | 5.15 | 6.91 | 10.46 | 2.26 |
| Clean answers flagged | 2.40 | 1.12 | 4.00 | 1.91 |
| Precision (response level) | 63.25 | 73.47 | 54.20 | 72.81 |
| Hallucinated spans with a value `ground` checks (reach) | 3.65 | 7.88 | 9.19 | 1.04 |
| Hallucinated spans caught | 1.53 | 3.45 | 4.43 | 0.25 |
| Flagged values inside a hallucinated span | 34.62 | 50.92 | 26.97 | 17.21 |

**What this says.** As a hallucination detector, `ground` today reaches 3.65% of the spans and catches 1.53%. Most hallucinated spans carry no value it reads: of all spans, about 64% are plain words, and of the rest, the largest checkable class is times of day (718 Data2txt spans: opening hours the record does not hold), which `ground` skips. Correct answers it flags are mostly hyphenated ages and names read as identifiers ("37-year-old", "COVID-19") and numbers the article writes another way.

## Targets (`LATER_TARGETS`, round 14)

Set after a prototype of phase 2a had been measured on dev, so they are not blind. The held half, with its bars written before it runs, is the check on them.

| Metric | Baseline | Target | Phase |
|---|---|---|---|
| `ragtruth_dev.reach` | 3.65 | ≥ 9.0 | 2a: times of day |
| `ragtruth_dev.halluc_flagged` | 5.15 | ≥ 9.0 | 2a |
| `ragtruth_dev.clean_flagged` | 2.40 | ≤ 2.0 | 2b: false alarms on correct answers |

Phase 3 (the agent gaps) commits its own targets before its first change.

## How the round is judged

- The dev score at `5706ba2`, before any change, is the baseline. The round's targets go into `LATER_TARGETS` (group `ragtruth_dev`) with that baseline, before any change.
- A change counts only if:
  - `clean_flagged` does not rise past 0.5 points, pooled or in any task;
  - no other scorecard group gets worse;
  - speed stays within the loop's limits (`before_call` p50 within +3%).
- The held half's bars are written into `round-14-result.md` before it is run.
