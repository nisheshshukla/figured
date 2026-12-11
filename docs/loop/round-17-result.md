# Round 17 result: improved; HaluBench held half read once, 6 of 6 bars pass

Round 17 took `ground` to a new exam, HaluBench (Patronus AI's benchmark for Lynx): short answers over one passage, in five subsets, with published accuracy for GPT-4o, RAGAS, Lynx and others. The review (`docs/loop/round-17-review.md`) found that at the default `ground` is a coin flip on short-answer QA. It also found that a word check helps a great deal where answers are copied from the passage, and that the question's own unit caused most of `ground`'s false alarms on FinanceBench. Two phases followed, with targets, limits and held bars committed first (762a171).

- **Scorecard:** `benchmarks/scorecard.py --round 17 --compare 16`, results in `benchmarks/results/loop/round-17.json`. The verdict is **IMPROVED**: both round-17 targets are met (HaluEval balanced accuracy with `extractive=True` 53.17 → 92.84 against 90.0; FinanceBench correct answers flagged 13.49 → 11.11 against 11.6), and no metric is worse than round 16. The card took 211 s.
- **Held split:** `benchmarks/results/round17_held.json`, read once after the last phase, against the bars in the review's section 9.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`762a171`) | HaluBench exam (`halubench_suite.py`), scorecard group `halubench_dev`, targets, held bars | baseline as the exam doc states | matched: pooled 1.33 / 6.96 / 52.81, HaluEval 53.17, FinanceBench correct flagged 13.49 |
| 1 (`b0fe3d7`) | `extractive=True`: a one-sentence answer must be a span of a source, or every word of it must stand in one source sentence (the question does not count); otherwise a `sentence` check and an `unsupported_words` finding naming the missing words and quoting the closest sentence | HaluEval balanced accuracy ≥ 90.0, correct answers flagged ≤ 1.0 | **92.84 and 0.00, met.** CovidQA 76.41 (limit 72.0). DROP and FinanceBench above their defaults |
| 2 (`781ab1b`) | When the question asks for a scale ("Answer in USD billions") and a source states its own ("in millions"), an unsourced figure is matched in the question's scale at the precision written | FinanceBench correct answers flagged ≤ 11.6, perturbed ≥ 18.5 | **11.11 and 19.03, met.** 11 of 32,344 default dev reports change, all HaluBench |

At both phases:
- Every agent decision was unchanged: AgentDojo, tau2, Toucan, AgentDyn, DTap, exams 7 to 9.
- Python and TypeScript agreed on every dev answer: 25,382 RAG answers, and 6,962 HaluBench answers with the mode on and off.
- RAGTruth, RAGBench (with its frozen corruption sets), the ten domains and tau2 replies were unchanged.
- `before_call` stayed within noise.

In phase 1, every default report, `support()` included, was byte-identical to phase 0.

**Speed.**
- **Default.** `ground` is within 0.6% of phase 0 on RAGTruth, RAGBench, the ten domains and HaluBench. Phase 2 first cost up to +2.3%, because it read the question before looking for an unsourced number; reordering removed that.
- **Extractive mode.** It adds 18% in Python and 16% in TypeScript (budget 35%).
- **The loop's own checks.** The phase check now also runs the RAG parity sets, and still finishes in about 5 minutes. DTap parity runs split across cores: 224 s down to 113 s.

**One change from the prototype.** The extractive reader ends a word at an apostrophe, so "Eiffel" in an answer matches "Eiffel's" in a source. It costs 0.2 points of catches on dev (HaluEval 92.97 → 92.84) and flags no more correct answers. It is right for users even where the benchmark does not reward it.

## HaluBench held half, once (7,032 answers)

| # | Measure | Bar | 62015ce (context) | Round 17 | |
|---|---|---|---|---|---|
| H1 | HaluEval balanced accuracy, `extractive=True` | ≥ 90.0 | 53.53 (default) | **92.75** | pass |
| H2 | HaluEval correct answers flagged, `extractive=True` | ≤ 1.0 | 0.00 | **0.00** | pass |
| H3 | CovidQA balanced accuracy, `extractive=True` | ≥ 72.0 | 53.39 | **79.48** | pass |
| H4 | FinanceBench correct answers flagged, default | ≤ 14.79 | 15.79 | **12.96** | pass |
| H5 | FinanceBench perturbed answers flagged, default | ≥ 16.90 | 19.40 | **18.10** | pass |
| H6 | pooled correct answers flagged, default | ≤ 1.81 | 1.71 | **1.50** | pass |

Balanced accuracy by subset, beside the published judges (accuracy on all rows, Lynx model card) and the substring baseline the review asked to print with them:

| Subset | Answers | `ground` default | `extractive=True` | Flag when not a span | GPT-4o | RAGAS | Lynx-70B |
|---|---|---|---|---|---|---|---|
| HaluEval | 5,044 | 53.53 | **92.75** | 97.43 | 87.9 | 70.6 | 88.4 |
| CovidQA | 491 | 53.39 | **79.48** | 95.82 | 95.0 | 75.0 | 97.5 |
| PubMedQA | 510 | 49.00 | 51.41 | 50.00 | 82.1 | 67.7 | 90.4 |
| DROP | 508 | 50.51 | 53.32 | 43.26 | 84.3 | 59.6 | 86.4 |
| FinanceBench | 479 | 52.57 | 52.07 | 50.16 | 85.3 | 59.5 | 81.4 |

## What this does and does not show

For extraction and extractive QA, `ground` now has a check that works: on held HaluEval answers it scores 92.75 balanced accuracy and flags none of the correct ones. That is above the published GPT-4o (87.9) and Lynx-70B (88.4) figures, at no model cost, in about 280 µs. The substring row says why. HaluEval's correct answers are copied spans, so copying is what this subset measures, and the plain substring check scores higher still (97.43). The mode's value over a substring check lies elsewhere. It accepts an answer whose words all stand in one source sentence but not in order, it names the missing words and quotes the closest sentence, and it ships in a library that already checks the answer's values. On CovidQA the substring check is better by 16 points: the mode accepts perturbations that keep the passage's words. Choosing between them by subset would be fitting to this benchmark, so the mode stays as the review specified.

The default is still near a coin on short-answer QA that computes or reasons (DROP, FinanceBench, PubMedQA). Those answers are wrong in ways no value or word check sees: the wrong formula, a wrong yes or no, a reasoning slip. The question-scale rule removes a real class of false alarm, figures written in the unit the question asks for. It is small: 3 points of FinanceBench's correct answers on held data.

## Needs the owner

- **Whether to keep looping.** The review recommends stopping after this round. It judged that what remains to gain without a model is narrow: binding's reader fixes need fresh data with year tables, and computed or yes/no answers need judgement a deterministic check cannot give. Round 17 improved, so the loop's own stop rule (two rounds without improvement) has not triggered. Round 18's review will be asked to judge again on fresh data.
- **Decisions taken by default during the round,** as the review recommended:
  - `extractive` is opt-in;
  - the question-scale rule is on by default;
  - binding stays on by default;
  - HaluBench rows are not copied into the repo's vectors (they are handwritten);
  - the substring baseline is printed beside every HaluBench comparison.

## Left for the next round

- Binding's four reader fixes (fiscal-year headers, "(2018: X)", "compared to" order, a row named by the answer's words), once data with year tables is found.
- The extractive mode's misses on HaluEval: wrong answers built from the passage's own words, and answers that restate the question.
- Carried: the arithmetic reader's dates and multi-line chains; percentage corruptions; the playground and a Langfuse example.
