# Round 23 review

This is an independent review at fe969cf. It used dev data only, and no `--held` flag was run. No model was called. Nothing under `src/`, `js/` or `tests/` was changed, and nothing was committed. The time box was 30 minutes of work, but the wall clock ran longer: the machine was loaded (load average 169 at one point) while the last runs finished.

Files written:
- `benchmarks/round23_candidates.py`: the prototypes, switched on by `R23_ON` (`shortx`, `numrole`, `mln`). Its modes are `halubench`, `ragtruth`, `ragbench`, `ragbench_x`, `summedits`, `tau2` and `fetaqa`.
- `benchmarks/summedits_suite.py`: copied from the main checkout, as the coordinator asked.
- This file.

Scratch results are in `/private/tmp/claude-501/s/750094035099/scratchpad/r23/`, as `{suite}_{variant}.json`. Each file holds every answer's flag.

**Verdict: no candidate is worth a full round. One small, safe fix is worth one phase, and a second phase is worth it only on fresh data.**

The largest gap where figured loses to a simple baseline is HaluBench's HaluEval subset at the default. There, figured scores 53.17 balanced accuracy, and a substring check scores 97.26. figured already closes this gap with `extractive=True` (94.19). The question was whether something cheap could close it at the default.

A short-answer gate does close it on HaluEval: it gives the default HEAD's extractive check for any answer of 15 words or fewer. HaluEval goes from 53.17 to **85.58**, with no faithful answer flagged. The gain comes from the shape of HaluEval's answers. Its faithful answers are bare spans, and its hallucinated ones are sentences. On other text sets the same gate flags faithful answers heavily:
- RAGBench: 6.6 → 12.51 faithful flagged.
- The ten other RAGBench domains: 0.81 → 7.45. HotpotQA alone reaches 27.3.
- tau2 replies: 0.84 → 4.68.

A narrow version passes nearly every limit. It is limited to bare phrases: at most six words, no first or second person, no "?" or "!". It gains less (HaluEval about 53 → 63), and that gain is from the same artefact. I do not recommend it as a default without fresh short-answer data.

The coordinator's SummEdits question has two answers:
- **Number roles:** a number that the source writes, but in another role, cannot be caught cheaply by context words. The best variant catches 30 more number edits (32.11 → 42.14), but faithful flags rise from 4.17 to 8.03. Its balanced accuracy, 50.38, is below HEAD's.
- **"mln":** this is the one clean win. Reading "mln" and "bln" as scale words takes SummEdits' faithful flags from 4.17 to **2.86** and balanced accuracy from 51.19 to 51.51. No other dev set has either word, so every other report stays byte-identical by construction.

## 1. What figured is worth at fe969cf (text answers, the default)

| Dev set | Faithful flagged | Hallucinated flagged | Balanced accuracy | Simple baseline (substring), balanced accuracy | `extractive=True` |
|---|---|---|---|---|---|
| HaluBench, pooled (6,962) | 1.16 | 6.81 | 52.82 | 86.69 (flags 23.51 of faithful) | |
| HaluEval (4,954) | 0.00 | 6.34 | 53.17 | **97.26** | 94.19 |
| CovidQA (507) | 0.00 | 5.65 | 52.82 | 96.37 | 76.61 |
| DROP (492) | 3.46 | 4.74 | 50.64 | 44.02 | |
| FinanceBench (520) | 11.11 | 19.03 | 53.96 | 50.06 | |
| PubMedQA (489) | 1.63 | 1.23 | 49.80 | 50.00 | |
| SummEdits (3,387 summaries, 113 documents) | 4.17 | 6.55 | 51.19 | | flags everything |
| same, number edits (312; 299 inconsistent) | 7.69 | 32.11 | 62.21 | | |
| RAGTruth | 1.68 | 9.49 | | | |
| RAGBench FinQA and TAT-QA | 6.6 | 26.4 | 59.9 | | |
| RAGBench, ten other domains | 0.81 | 2.63 | 50.91 | | |

Sources:
- `benchmarks/results/loop/round-22.json`;
- my HEAD runs, which reproduce it exactly (HaluBench 1.16 / 6.81 / 52.82);
- the scout's SummEdits numbers (4.17 / 6.55 / 51.19).

**Net:** on extractive short-answer QA (HaluEval, CovidQA), a substring check beats figured's default by 44 points of balanced accuracy, and figured's own `extractive=True` nearly matches the substring check. On abstractive answers the substring check is useless: it flags 83 to 100% of faithful DROP, FinanceBench and PubMedQA answers. figured's default is no better than chance either.

## 2. Competition

Round 19's section 2 stands, as rounds 20 to 22 summarised it, and I did not search again.

The points that bear on this round:
- An LLM judge (Lynx, GPT-4o) scores 82 to 97 on HaluBench's subsets, and RAGAS Faithfulness scores 60 to 75. SummEdits' paper puts most non-LLM checkers (NLI and QA-based) near 50 to 60 balanced accuracy. On these semantic sets no deterministic checker competes, and figured's default at about 51 to 53 sits where they do.
- What a deterministic tool can claim is the extractive case. A guard that checks a substring or quote (Instructor's validator, LangExtract's alignment) gets HaluEval's shape for free. figured gets it only when asked (`extractive=True`).
- Normalising scale words is table stakes for every number matcher. "mln" is the common newswire and chat abbreviation that figured lacks.

## 3. The gap, and the candidates measured

### 3.1 Where the HaluBench default loses

The answers' lengths settle it:

| HaluEval dev | ≤ 3 words | 4–6 | 7–10 | 11–15 | > 15 |
|---|---|---|---|---|---|
| faithful (2,509) | 2,210 | 259 | 22 | 7 | 11 |
| hallucinated (2,445) | 99 | 545 | 735 | 579 | 487 |

At the default, figured checks only values: numbers, dates, identifiers and years. A hallucinated HaluEval answer is a sentence naming an entity that the passage does not name. It holds no value, so no check fires. The substring check wins because HaluEval's faithful answers are verbatim spans and its hallucinated ones are not.

In the other datasets, short answers are generated in the model's own words: RAGBench's HotpotQA, HAGRID and MS MARCO; FinanceBench and DROP inside HaluBench; tau2's replies. There a span or word test flags faithful answers.

### 3.2 `shortx`: the extractive check at the default for short answers

**Rule.** This applies to a text answer at the default, not to an extraction field. When the answer has at most N whitespace words, `_extractive` runs on it exactly as `extractive=True` would. The answer passes if it is a span of a source, or if every content word stands in one source sentence. The question does not count.

Variants:
- `MISS`: flag only when a word stands in no source.
- `QOK`: the question's words count as sourced.
- `NOCHAT`: skip an answer with I, you, we, please, thanks and the like, or one ending in "?" or "!".

HaluBench dev, faithful flagged / hallucinated flagged / balanced accuracy:

| Variant | Pooled | HaluEval | CovidQA | DROP | FinanceBench | PubMedQA |
|---|---|---|---|---|---|---|
| HEAD | 1.16 / 6.81 / 52.82 | 0.00 / 6.34 / 53.17 | 0.00 / 5.65 / 52.82 | 3.46 / 4.74 / 50.64 | 11.11 / 19.03 / 53.96 | 1.63 / 1.23 / 49.80 |
| N=6 | 1.39 / 23.17 / 60.89 | 0.00 / 26.83 / 63.42 | 0.00 / 22.18 / 61.09 | 4.62 / 12.93 / 54.16 | 13.10 / 19.40 / 53.15 | unchanged |
| N=15 | 1.84 / 56.72 / **77.44** | 0.00 / 71.17 / **85.58** | 0.00 / 38.31 / 69.15 | 5.38 / 14.22 / 54.42 | 17.86 / 25.75 / 53.94 | 2.44 / 4.94 / 51.25 |
| N=15, MISS | 1.76 / 51.66 / 74.95 | 0.00 / 65.93 / 82.97 | 0.00 / 25.40 / 62.70 | 4.62 / 10.34 / 52.86 | 17.46 / 24.63 / 53.58 | 2.44 / 4.12 / 50.84 |
| N=15, MISS, QOK | | 0.00 / 53.42 / 76.71 | 0.00 / 25.40 / 62.70 | 3.85 / 8.62 / 52.39 | 16.27 / 22.39 / 53.06 | 2.44 / 3.70 / 50.63 |
| N=6, NOCHAT | 1.36 / 23.14 / **60.89** | 0.00 / 26.79 / 63.39 | 0.00 / 22.18 / 61.09 | 4.62 / 12.93 / 54.16 | 12.70 / 19.40 / 53.35 | unchanged |

The other text sets, at the default:

| Variant | RAGBench faithful / hallucinated flagged | RAGBench ten domains faithful / hallucinated flagged | tau2 replies flagged | SummEdits |
|---|---|---|---|---|
| HEAD | 6.6 / 26.4 | 0.81 / 2.63 | 0.84 | 4.17 / 6.55 |
| N=15 | **12.51** / 34.4 | **7.45** / 4.35 (HotpotQA 27.34, HAGRID 27.37, CovidQA 17.32 faithful flagged) | **4.68** | unchanged |
| N=6, NOCHAT | 6.6 / 26.4 (unchanged) | 1.01 / 2.87 (HAGRID 1.82, the rest ≤ 2.4) | 1.11 | unchanged (no summary is that short) |

At N=6 and N=15, the new faithful flags in HaluBench are of three kinds:
- answers that echo the question: "second half", "Steelers, neither", "Poles, tatars group";
- number words and refusals: "Four", "There are none";
- FinanceBench paraphrases: "Merchandise margin was lower in FY2023.", "JPM mainly operated in the US.".

`QOK` lets echoes through, but it gives up 12 points of HaluEval catches, because a hallucinated answer reuses the question's entities too. `MISS` costs catches without removing the paraphrase flags.

**Reading.** The N=15 gate's gain is HaluEval's answer shape, and every set whose short answers are written by a model pays for it. The worst are 27% of HotpotQA's faithful answers in RAGBench, the same task as HaluEval. The bare-phrase variant (N=6, NOCHAT) adds very few faithful flags:
- RAGBench's ten domains: +0.20;
- tau2 replies: +0.27;
- HaluBench: +0.20 (DROP +3, FinanceBench +4).

It gains 8.07 points of pooled HaluBench balanced accuracy (52.82 → 60.89). HaluBench's held half was spent in round 17, so there is no clean data on which to confirm that the gain is not HaluEval's artefact. See phase 2.

### 3.3 `numrole`: a number written in the source, but not in the role the summary gives it

**Rule.**
1. For each number in the answer, take its role words: the content words within R23_RW=3 words on either side, in its clause.
2. Look at every place the source writes the same number. If none of those places has a role word within R23_SW words, and some other number in the source does, flag the number as unsourced, how `role`.
3. `ALLNUM` also reads the numbers under 100 that the text check leaves alone. Those are most of SummEdits' swaps ("35" → "32").

SummEdits dev:

| Variant | Faithful flagged | Hallucinated flagged | Balanced accuracy | Number edits caught (299) | Faithful flagged, news / ectsum |
|---|---|---|---|---|---|
| HEAD | 4.17 | 6.55 | 51.19 | 32.11 | 0.00 / 0.72 |
| SW=8, checked numbers only | 4.56 | 6.55 | 51.00 | 32.11 | 2.58 / 0.72 |
| SW=8, ALLNUM | 6.33 | 8.84 | 51.26 | 40.47 | 2.58 / 13.67 |
| SW=3, ALLNUM | 8.03 | 8.80 | 50.38 | **42.14** | 13.55 / 21.58 |

It catches 30 more number edits but flags 50 more faithful summaries. Earnings calls and news write the same small numbers in many roles, so a window of context words cannot tell a role from a coincidence. Round 18's `misbound` works because a table gives every number one row and one column. Prose gives it none. **Not worth a phase.** The number swaps SummEdits holds are 299 of 3,387 summaries, so even a perfect catch moves balanced accuracy by at most about 7 points.

### 3.4 `mln`: "mln" and "bln" are scale words

**Rule.** `extract.SCALES` gains `mln` (1e6) and `bln` (1e9), and the number regex's word list gains them before `mn`. "5 mln bucks" is read as 5,000,000, as "5 mn" already is.

| SummEdits dev | Faithful flagged | Hallucinated flagged | Balanced accuracy |
|---|---|---|---|
| HEAD | 4.17 | 6.55 | 51.19 |
| `mln` | **2.86** | 5.88 | **51.51** |
| same, samsum | 19.88 → **9.94** | 11.83 → 6.81 | 45.97 → 48.43 |

The fix removes 17 false flags on faithful summaries, all edits of one samsum chat ("5 mln bucks" against "5 million dollars"). The hallucinated flags that drop (14 of 2,092) are inconsistent edits of the same chat. They were flagged for the wrong reason: the false "5 million" alarm, not their real error. It is a true catch-rate loss of zero.

`grep -w "mln\|bln"` finds neither word in the dev data of RAGTruth, RAGBench (both), HaluBench, FeTaQA, tau2, MultiHiertt, ExtractBench, CORD, VRDU or CUAD. Every report there is byte-identical by construction.

The other SummEdits faithful flags are:
- billsum "1972": 19 edits of one bill, a gold error (the bill writes 1974);
- samsum "7 pm" against "Let's make it 7.": 17 edits of one chat;
- one ectsum "$6.90".

A bare "7" as a time is not worth a rule.

### 3.5 Weighed and left

- **ExtractBench medium and long strings** (31.16 at the default after round 22; `near` 49.18). Round 22 sorted the 4,471 slips: they are security names composed from several columns ("Walmart, Inc., 4.10%, 04/15/33"), worded the same as the correct ones. Nothing has changed since, and I did not re-run it.
- **Hidden harm in the agent suites** (AgentDyn dev 34.9, DTap 28.5, AgentDojo 7.3). These are actions taken with values the run's own tools supplied. Each has been an agent-policy question since round 14, not a cheap deterministic one. Not measured.
- **RAGTruth recall** (9.49). Its answers are 15 words or more in 14,852 of 15,090 cases, so no short-answer rule reaches it. Its hallucinations that figured misses are semantic, as rounds 14 to 22 found.

## 4. Plan

### Phase 1: "mln" and "bln" are scale words (changes a default on purpose)

- **Build:**
  - **Python:** add `mln` and `bln` to `extract.SCALES` and to `_NUMBER`'s word alternation, before `mn`.
  - **TypeScript:** the same in `js/src/extract.ts`.
  - **Tests:** shared vectors in `tests/vectors/`:
    - "5 million dollars" against "we may lose 5 mln bucks": sourced;
    - "3 million" against "4 mln": unsourced;
    - "3 bln" against "3 billion": sourced;
    - "kiln" and "mlnx" are not read as scales.
- **Dev target:** SummEdits dev faithful flagged **4.17 → at most 3.0**, and balanced accuracy at least 51.4.
- **Limits:**
  - default reports byte-identical on every other suite. No other dev set writes either word, and the diff mode must show 0 changed reports;
  - agent decisions unchanged;
  - `before_call` p50 within +3% (one more alternative in a regex the agent path also runs: measure it);
  - Python/TS parity 0 differences on SummEdits dev, HaluBench dev and the numfmt suite.

### Phase 2 (only if fresh data exists): bare-phrase answers get the extractive check at the default

- **Build:** section 3.2's N=6, NOCHAT gate, in both languages, as a default for text answers.
- **Condition:** the held-data agent must find a short-answer QA set whose faithful answers are written by a model, not copied spans, and that nobody has scored. Examples are HotpotQA or Natural Questions answers from a model, with labels. Without one, the gain cannot be told apart from HaluEval's shape, and the phase is skipped.
- **Dev target:** HaluBench dev pooled balanced accuracy **52.82 → at least 59**.
- **Limits:**
  - HaluBench pooled faithful flagged at most 1.45;
  - RAGBench ten domains faithful flagged at most 1.05;
  - RAGBench faithful flagged unchanged (6.6);
  - `ground_tau2.replies_flagged` at most 1.15;
  - SummEdits and MultiHiertt reports byte-identical;
  - RAGTruth (3 answers reach the gate) and FeTaQA (1 answer) changed only on those answers, and the diff mode lists them;
  - extraction suites byte-identical (the gate is for text answers only);
  - agent decisions unchanged;
  - `before_call` p50 within +3%;
  - Python/TS parity 0 differences on HaluBench, RAGBench (both) and the tau2 replies.

No third phase is proposed. `numrole` is section 3.3's no.

## 5. Held split and bars

*Written by the main session before any change.*

**Only phase 1 is run.** Phase 2 needs an unscored short-answer QA set with model-written faithful answers. Without one, nothing would show its gain is not HaluEval's answer shape, and HaluBench's held half was spent in round 17. The scout found none.

**Held split: SummEdits** (Laban et al., 2023; CC BY 4.0; `benchmarks/summedits_suite.py`). Each item is a summary of a document, labelled consistent or not, in 10 domains. A document is held when the first byte of sha256(document text) is odd, and every summary of it goes with it: **103 documents, 2,961 summaries** (1,092 consistent). Nobody has scored the held half. It is read once, after the phase, at the round's head and at fe969cf (the base).

Phase 1 only moves summaries that write "mln" or "bln", so the bars mainly ask that nothing else moves.

| # | Measure | Bar |
|---|---|---|
| H1 | faithful summaries flagged, default | ≤ base |
| H2 | balanced accuracy, default | ≥ base − 0.3 |
| H3 | summaries whose report changes | only ones whose summary or document writes "mln" or "bln" |

Reported, not barred: each domain, and how many held summaries write "mln" or "bln".

## 6. Scorecard lines (proposed)

A new group `summedits_dev` (`benchmarks/summedits_suite.py`, dev half, default) with:
- `faithful_flagged`, `hallucinated_flagged` and `balanced_accuracy`;
- `samsum_faithful_flagged`;
- `number_edits_caught`: hallucinated flagged among summaries whose digits differ from the seed's.

Targets:
- `summedits_dev.faithful_flagged`: 4.17 → at most 3.0 (phase 1);
- `summedits_dev.balanced_accuracy`: 51.19 → at least 51.4 (phase 1);
- `halubench_dev.balanced_accuracy`: 52.82 → at least 59 (phase 2; missed and recorded if the phase is skipped).

Limits:
- agent groups identical;
- `before_call` p50 within +3% of fe969cf;
- `halubench_dev.faithful_flagged` at most 1.45;
- `ragbench_x_dev.clean_flagged` at most 1.05;
- `ragbench_dev.clean_flagged` unchanged;
- `ground_tau2.replies_flagged` at most 1.15;
- every extraction group unchanged.

## 7. Commands

```
S=/private/tmp/claude-501/s/750094035099/scratchpad/r23
PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py halubench --jobs 6 --json $S/hb_head.json     # HEAD
R23_ON=shortx R23_N=15 PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py ragbench_x --json OUT
R23_ON=shortx R23_N=6 R23_NOCHAT=1 PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py tau2 --json OUT
R23_ON=numrole R23_ALLNUM=1 R23_SW=3 PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py summedits --json OUT
R23_ON=mln PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py summedits --json OUT
```

Run without `-I`, with `PYTHONPATH=src`. The script caps its pool at 6 workers.

The cost of each run:
- HaluBench, RAGBench and SummEdits take seconds at HEAD.
- `shortx` on HaluBench takes about 90 s with 6 workers, because FinanceBench's long passages are re-split for every short answer.
- RAGTruth and FeTaQA were not run under `shortx`, because the gate barely reaches them:
  - RAGTruth: 3 of 15,090 dev responses are 6 words or fewer, and 238 are 15 or fewer.
  - FeTaQA: 1 of 1,001 dev answers is 6 words or fewer.

  Phase 2's diff mode must confirm them.
