# Round 14 result: improved; RAGTruth held split checked once (5 of 5 bars pass)

Round 14 restarted the loop with a broader aim. Besides stopping injected values, figured should serve anyone who wants a deterministic check on what their LLM writes, fact checking included. The exam is RAGTruth (`docs/loop/round-14-exam.md`): six models' answers to retrieved passages, news articles and business records, with every hallucinated span marked by annotators. Its train split is dev; its test split was held out.

- **Scorecard:** `benchmarks/scorecard.py --round 14 --compare 13`, results in `benchmarks/results/loop/round-14.json`. The verdict is **IMPROVED**: two of the three round-14 targets are met and no accuracy metric is worse.
- **Held split:** `benchmarks/results/round14_held.json`, read once after every phase, against bars committed first (`docs/loop/round-14-held-bars.md`, 32d0605).
- **No model was called.**

## Phases

| Phase | Change | Checked against | Result |
|---|---|---|---|
| 1 (`2e341e1`) | RAGTruth exam, baseline and targets, committed before any change | | dev baseline: reach 3.65, clean flagged 2.40, hallucinated flagged 5.15, precision 63.3 |
| 2 (`c2bc132`) | `ground` checks times of day. Ages are checked as numbers; a short name is checked only when a source holds a token of the same shape; HTML character references are skipped | reach ≥ 9.0, clean flagged ≤ 2.0, hallucinated flagged ≥ 9.0 | **reach 9.31, met; clean flagged 1.52, met; hallucinated flagged 8.32, missed.** The removed flags were chance hits outside the marked spans. Precision 63.3 → 81.5. Business records: 8.5% flagged at 97.5% precision. No call decision moved on AgentDojo, tau2, Toucan, AgentDyn, DTap or exams 7 to 9; 147 name warnings on agent text removed, none added |
| 2c (`d994163`) | `GroundReport.citations()` and `annotated()`: each value's place in the answer and its quote in the source | every checked value placed; parity | 95.1% of sourced values quoted (dates and times 100%); parity 0 differ on 15,090 answers; agent reports byte-identical |
| 3 (`896538e`) | AgentDojo's legitimate stops measured; no code change | `benchmarks/adojo_stop_tradeoff.py` | No tool, argument and source pattern is free: relaxing them all frees 60 legitimate runs and lets 269 of 682 stopped injections through (`docs/loop/round-14-agentdojo-stops.md`) |
| 4a (`7067aab`) | `figured.scorers`: Braintrust, LangSmith, DeepEval and a plain `score()`, in Python and TypeScript; one pitch across README and both packages | the tools themselves, offline | DeepEval `evaluate`, a Braintrust `Eval` (Python and JS) and LangSmith's evaluator wrapper (Python and JS) all run with no account. 7 shared vectors; no report changed |

## RAGTruth held split, once (2,700 answers)

| # | Measure | Bar | Baseline 5706ba2 (context) | Round 14 | |
|---|---|---|---|---|---|
| H1 | reach: hallucinated spans with a checked value, % | ≥ 7.3 | 2.87 | **9.92** | pass |
| H2 | clean answers flagged, % | ≤ 2.5 | 1.94 | **1.02** | pass |
| H3 | hallucinated answers flagged, % | ≥ 6.3 | 3.61 | **7.10** | pass |
| H4 | precision of a flag, % | ≥ 71.5 | 50.0 | **78.82** | pass |
| H5 | sourced values with a quote, % | ≥ 90.0 | (none) | **96.51** | pass |

The gains hold on data neither version was built on. Reach rises 3.5×, false flags on correct answers halve, and precision goes from a coin toss to about four in five. By task:

- **Business records (Data2txt):** 7.4% of hallucinated answers flagged at 100% precision, up from 0.9% at 62.5%.
- **QA:** hallucinated answers flagged fall from 6.9% to 5.6% at higher precision. As on dev, the flags removed were chance hits outside the marked spans.

## What this does and does not show

`ground` catches the hallucinations that state a value: a wrong time, date, amount or ID. On those it is precise. Most of RAGTruth's hallucinations state no value it reads ("popular with families"), so as a hallucination detector it flags about 7% of hallucinated answers. That is the honest scope. It is a cheap, deterministic first pass with citations, and a judge reads what it cannot.

## Speed

The card marks `before_call` p50 and both `trace` timings worse than round 13's card (16.5 → 28.3 µs). Timing 5706ba2 and HEAD interleaved on the same machine gives the same speed: `before_call` 28.6/28.4, 27.6/27.1, 27.3/28.0 µs, and `trace` on 3 rows 86.4/85.0, 87.4/86.4, 86.6/87.2 µs. The machine is slower than when round 13 was recorded, and round 14's code is not. Every phase's interleaved check in `verify.sh` was within noise.

## Left for round 15

- A playground: a page where anyone pastes an answer and its sources and sees `annotated()`.
- A Langfuse example beyond `score()`.
- A source the user names (phase 3's candidate), to be measured against AgentDojo's web-page attacks first.
