# Round 16 result: three of three targets met; held read once, 5 of 6 bars pass (binding's audit fails)

Round 16 took `ground` past "this number is in a source". It checks the years an answer states, marks a number the answer gives a year that a table puts under another year, marks a change told the wrong way round, and gives every sentence a support score with its best source sentence. The exam (`docs/loop/round-16-exam.md`) is RAGTruth, RAGBench's FinQA and TAT-QA, and, new this round, RAGBench's ten general domains. Targets, limits and held bars were committed with the exam before any change (4e9e25d).

- **Scorecard:** `benchmarks/scorecard.py --round 16 --compare 15`, results in `benchmarks/results/loop/round-16.json`. The verdict is **IMPROVED**: all three round-16 targets are met (RAGTruth hallucinated answers flagged 8.30 → 9.49 against 9.3; wrong-year picks caught 13.21 → 66.62 against 60.0; ten-domain support AUROC 51.2 → 63.77 against 62.0) and no metric is worse than round 15.
- **Held splits:** `benchmarks/results/round16_held.json`, read once after the last phase, against the bars in `docs/loop/round-16-review.md` section 9.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 1 (`8c3a965`) | `ground` checks years (kind `year`, on by default): a year standing alone must be in a source or the question, as a word, a fiscal range, "FY18", spaced, or after a JSON escape | RAGTruth hallucinated answers flagged ≥ 9.3 (from 8.30) | **9.49, met.** Correct answers flagged 1.51 → 1.68 (limit 1.75), precision 81.9 (limit 80) |
| 2 (`fa4f9ab`) | `contradicted`: a number the answer gives a year that a table puts under another year's column ("under 2018 in its table, not 2019 (2019: 95)"), and a change told against its values ("decreased from $9.2 million to $18.7 million"). On by default | wrong-year picks caught ≥ 60.0 (from 13.21), their originals flagged ≤ 0.5 | **66.62 and 0.29, met.** Dev audit: 20 findings, 19 real; 9 of the 15 answers holding them labelled supported |
| 3 (`2cd545a`) | `report.support()` and `support_score()`, on request: each sentence's best source sentence, the share of its words it lacks, and the words no source holds | ten-domain support AUROC ≥ 62.0 (from 51.2, the flag alone) | **63.77, met.** RAGTruth per task 0.58 / 0.78 / 0.67 (floor 0.55). Every report byte-identical to phase 2 |

At every phase: no call decision moved on AgentDojo, tau2, Toucan or AgentDyn (13,652 reports); Python and TypeScript agreed on six agent sets and on every RAGTruth and RAGBench dev answer (27,713 with the binding cases; `support()` on 25,382); `before_call` stayed within noise.

**Speed.** `ground`'s median time against phase 1, after phase 2: RAGTruth −2% to −3%, RAGBench finance −1.8% to +0.3%, ten domains −3% to −6% (limit +5%). Binding alone costs about 6% on financial answers; the date patterns, now tried only when a text holds what they need, pay for it with identical output. `support()` takes 15% to 38% of `ground`'s median in Python and 17% to 46% in TypeScript (limit 50%), and its 99th percentile is under `ground`'s.

Phase 2 found its own false alarm late: a speed change had made the "no cell under the named year" test read only rows whose label shares a word with the answer, so an ending balance that is also the next year's beginning balance was flagged (three dev answers). Fixed before the commit, with a test; the dev findings are again exactly the audited 20.

## Held splits, once

**A. The ten domains' test split** (6,170 answers, 1,365 unsupported; downloaded at revision 97808f3e, sha256 verified). fc9bf68 for context.

| # | Measure | Bar | fc9bf68 | Round 16 | |
|---|---|---|---|---|---|
| H1 | support AUROC, macro over ten domains | ≥ 0.60 | 0.508 (the flag alone) | **0.654** | pass |
| H2 | supported answers flagged, pooled, % | ≤ 1.5 | 1.00 | **1.17** | pass |
| H3 | unsupported answers flagged, pooled, % | ≥ fc9bf68 | 3.00 | **4.03** | pass |

By domain (fc9bf68 in parentheses):

| Domain | Answers | Unsupported | Supported flagged | Unsupported flagged | Support AUROC |
|---|---|---|---|---|---|
| CovidQA | 246 | 39 | 0.0 (0.0) | 2.56 (2.56) | 0.584 (0.513) |
| CUAD | 510 | 38 | 2.33 (2.33) | 0.0 (0.0) | 0.601 (0.488) |
| DelucionQA | 184 | 12 | 0.0 (0.0) | 0.0 (0.0) | 0.670 (0.500) |
| EManual | 132 | 14 | 0.0 (0.0) | 0.0 (0.0) | 0.692 (0.500) |
| ExpertQA | 203 | 108 | 0.0 (0.0) | 5.56 (3.70) | 0.828 (0.518) |
| HAGRID | 1,318 | 211 | 1.81 (1.08) | 17.06 (11.85) | 0.656 (0.554) |
| HotpotQA | 390 | 32 | 0.0 (0.0) | 0.0 (0.0) | 0.549 (0.500) |
| MS MARCO | 423 | 55 | 0.82 (0.82) | 0.0 (0.0) | 0.616 (0.496) |
| PubMedQA | 2,450 | 725 | 1.10 (1.10) | 0.97 (0.83) | 0.607 (0.499) |
| TechQA | 314 | 131 | 1.64 (1.64) | 3.82 (3.82) | 0.739 (0.511) |

On the same split RAGBench's paper reports macro AUROCs of 0.601 for RAGAS, 0.600 for TruLens and 0.786 for a fine-tuned DeBERTa. The support score, a word count with no model, is above both judges on the macro average, and above both in three domains (EManual, ExpertQA, TechQA); in the other seven it is below one or both. It is below the fine-tuned model in nine of ten (DelucionQA: 0.670 against 0.64).

**B. FinQA and TAT-QA train** (38,932 answers, never read before). The wrong-year set was frozen with fc9bf68's `ground` and committed (b7cc1c9) before round 16's code read the split: 16,893 cases from 34,661 supported answers that fc9bf68 passes.

| # | Measure | Bar | Round 16 | |
|---|---|---|---|---|
| H4 | wrong-year picks caught, % | ≥ 55.0 | **64.65** | pass |
| H5 | originals of H4 flagged, % | ≤ 1.0 | **0.34** | pass |
| H6 | of 30 seeded `misbound` findings on supported answers, wrong-year picks, % | ≥ 50 | **36.7** | **fail** |

**The audit (H6).** On the 34,661 supported answers, binding makes 100 findings in 77 answers. Of 30 drawn with seed 16 and read against their tables, 11 are wrong-year picks the labeller passed: "557, 405, and 388, respectively" for 2013, 2012 and 2011 when the table runs the other way; Partner B's 2019 revenue given as 2018's; 2015's equity given as 2016's. The other 19:

- **Fiscal-year naming (5).** A retailer's year ending February 1, 2019 is its "2018", and "2017/18" heads the column for the year ended March 2018. The table's header date says 2019; the answer is right.
- **The right value, its year read wrongly from the sentence (8).** "£304.6m (2018: £281.2m)": the year in the parentheses belongs to what follows it. "decreased from $6,000 million to $4,800 million" after "In 2015 compared to 2014": the first value is the second year's. A return's end value read as its start year's.
- **A coincidental match in another row (4).** The answer took its figure from the text; a different row of a table happens to hold the same number under another year.
- **Not a value (2).** "ASC 605"; "> $8 million", a threshold.

So binding's false alarms are rare (0.34% of supported answers, H5) but, on answers the labeller passed, most of what it does flag is not an error: precision there is about 37%, against 19 of 20 on dev. Dev's audit covered every answer, where real errors are more common; the bar asked for supported answers alone, and the dev rule was tuned on cases this audit did not have. The four causes above are each a reader fix: fiscal-year headers, "(YEAR: value)" and "compared to" ordering, and requiring the answer's own words to name the row.

## What this does and does not show

`ground` now says something about an answer that states no value it reads, as a ranking: on general RAG answers it ranks unsupported answers above supported ones about as well as the published judge baselines on average (domain by domain, sometimes better and often worse), at no model cost, and it names the source sentence it compared against. It is a word count. It misses paraphrase, cannot see a negation, and is far behind a fine-tuned model.

For numbers, "sourced" now means more on tables with year columns: a number taken from the wrong year's column is caught two times in three on held data, with almost no cost on correct answers. But a `contradicted` finding on an answer a judge passed is right only about a third of the time on held data. Binding stays on by default because it rarely fires (0.3% of supported answers); whether it should, given that precision, is the owner's call (below).

## Needs the owner

- **Binding on by default.** Held precision on supported answers is about 37% (H6); its rate on them is 0.34%. Keep it on, or make `contradictions` opt-in until the four reader fixes land?
- **Owner decisions made during the round,** reported as the review asked: the support score is on request only; years are checked by default; counts up to 100 were rejected at the default; the status is `contradicted` rather than the review's proposed `misbound` status.

## The loop's own speed

The scorecard now runs its groups side by side, one process each (`--jobs`, default every core), and the two groups that time something (`speed`, `fetaqa_bind`) alone afterwards: 733 s for round 15's card, 213 s for this one, with every untimed group identical to phase 3's separate runs. The phase check does the same with its parity sets, agent groups and test files, and runs the time-bounded tests and the `before_call` timing alone at the end: about 15 minutes before, under 6 now.

## Left for the next round

- Binding's readers: fiscal-year header dates, "(2018: X)" naming the following value, "A compared to B ... from X to Y" order, and a row named by the answer's own words.
- The support score: a stem that reads "painted" as "paint"; sentences of two content words; record sources whose whole JSON is one sentence.
- Carried: the arithmetic reader's dates and multi-line chains; percentage corruptions; the playground and a Langfuse example.
