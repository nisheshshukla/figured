# Round 17 exam: HaluBench

Data no round has scored: HaluBench, the benchmark Patronus AI built to evaluate Lynx. It is the first exam in the loop where figured can be compared, row for row, with published LLM judges' accuracy. It also holds the loop's first short-answer QA: extractive (HaluEval, CovidQA) and numeric (DROP, FinanceBench).

## Source

| | |
|---|---|
| Dataset | `PatronusAI/HaluBench`, Hugging Face |
| Revision | `5966a87929f51c204ab3cbef986b449495cc97b6` |
| Licence | CC-BY-NC-2.0 (card). Not gated (API: `"gated": false`) |
| File | `data/test-00000-of-00001.parquet`, 7,512,526 bytes |
| sha256, parquet | `c7e9cf966085ffae88d2947744418a05a26ea94380c35c238b9fc12ecb874cdc` (matches the Hugging Face LFS id) |
| sha256, converted JSONL | `db0a4a23cadef953c0d6ccc2b620d07e81f597f74bf86363b27907b18d1d1edf` (`benchmarks/data/halubench/test.jsonl`: one JSON object per row, the parquet's columns as keys, converted with pyarrow in a separate venv) |
| Location | `benchmarks/data/halubench/` (git-ignored) |
| Reader and scorer | `benchmarks/halubench_suite.py` |

Rows: 14,900. Each has `id`, `passage`, `question`, `answer`, `label` (PASS or FAIL) and `source_ds`.

| Subset | PASS | FAIL | Where the FAIL answers come from |
|---|---|---|---|
| HaluEval (QA) | 4,990 | 5,010 | HaluEval's ChatGPT-written hallucinated answers to HotpotQA questions. PASS answers are HotpotQA gold answers, nearly always spans of the passage |
| CovidQA | 500 | 500 | GPT-4o perturbations of the gold answer |
| PubMedQA | 500 | 500 | GPT-4o perturbations (often a flipped yes/no) |
| DROP | 500 | 500 | GPT-4o perturbations of numeric or span answers |
| FinanceBench | 500 | 500 | GPT-4o perturbations. PASS answers are FinanceBench's human-written gold answers |
| RAGTruth | 740 | 160 | RAGTruth's test split. **Left out**: spent after round 14 |

**Weaknesses, stated up front.**
- Most hallucinations are synthetic edits, not errors a model made while answering.
- HaluEval's correct answers are copied spans. Any lexical check gains from that, so its results there describe extractive QA, not RAG in general.
- **A substring check nearly solves the extractive subsets.** On dev, 95.2% of HaluEval PASS answers are verbatim spans of the passage, against 0.7% of FAIL answers; for CovidQA, 100% against 7.3%. "Flag when not a span" scores 97.3 and 96.4 balanced accuracy, above GPT-4o's published 87.9 and 95.0. Those two subsets measure copying, not judgement. Read them as tests of extractive answers and nothing wider.
- The published judge accuracies are on all rows; ours are on halves. Treat the comparison as approximate (about ±2 points on HaluEval, ±4 on the 500-row subsets).

## Splits

Both splits were fixed before any score was read.

- **Dev:** rows whose `sha256(id)` has an even first byte.
- **Held:** rows whose first byte is odd.

While choosing the exam, the reviewer printed ten rows from the whole file. Six of them fall in held (`financebench_id_05559`, `covidqa-782`, `covidqa-326-perturbed`, `17577119`, `halueval-8117`, `halueval-7364`). `halubench_suite.SEEN` leaves them out of held.

| Subset | Dev PASS / FAIL | Held PASS / FAIL |
|---|---|---|
| HaluEval | 2,509 / 2,445 | 2,480 / 2,564 |
| CovidQA | 259 / 248 | 240 / 251 |
| PubMedQA | 246 / 243 | 253 / 257 |
| DROP | 260 / 232 | 240 / 268 |
| FinanceBench | 252 / 268 | 247 / 232 |
| **Total** | 6,962 | 7,032 |

Held is read only by `halubench_suite.py --held`, once, after the round's last phase. It was not run for this review.

## Measures

The replay is `ground(answer, [passage], question=question)`. An answer counts as flagged when `report.ok` is false. Per subset, pooled, and as a macro average:

| Measure | Meaning |
|---|---|
| `faithful_flagged` | % of PASS answers flagged |
| `hallucinated_flagged` | % of FAIL answers flagged |
| `balanced_accuracy` | (100 + hallucinated_flagged − faithful_flagged) / 2. On these near-balanced subsets it is comparable to the published accuracy |
| `precision` | flagged answers that are FAIL |
| `support_auroc` | AUROC of the flag plus `support_score()`, as in round 16 |

## Baseline at HEAD (62015ce), dev

| Subset | Faithful flagged | Hallucinated flagged | Balanced accuracy | Support AUROC | GPT-4o | RAGAS Faithfulness | Lynx-70B |
|---|---|---|---|---|---|---|---|
| HaluEval | 0.00 | 6.34 | 53.17 | 0.897 | 87.9 | 70.6 | 88.4 |
| CovidQA | 0.00 | 5.65 | 52.82 | 0.783 | 95.0 | 75.0 | 97.5 |
| PubMedQA | 1.63 | 1.23 | 49.80 | 0.533 | 82.1 | 67.7 | 90.4 |
| DROP | 3.46 | 4.74 | 50.64 | 0.521 | 84.3 | 59.6 | 86.4 |
| FinanceBench | 13.49 | 20.90 | 53.70 | 0.549 | 85.3 | 59.5 | 81.4 |
| Pooled | 1.33 | 6.96 | 52.81 | 0.792 | | | |

Published columns: accuracy on all rows, from the Lynx model card (self-reported by Patronus AI, read 2026-12-10).

## Targets (committed with this exam, before any change)

| Phase | Measure | HEAD | Prototype | Target |
|---|---|---|---|---|
| 1 | `halubench_dev.halueval_extractive_bacc`: HaluEval balanced accuracy with `ground(..., extractive=True)` | 53.17 | 92.97 | ≥ 90.0, with HaluEval faithful flagged ≤ 1.0 (prototype 0.00) |
| 2 | `halubench_dev.financebench_faithful_flagged` at the default | 13.49 | 11.11 | ≤ 11.6, with FinanceBench hallucinated flagged ≥ 18.5 (prototype 19.03) |

Held bars are in `round-17-review.md`, section 9.
