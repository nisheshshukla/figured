# Round 25 review

An independent review at 975b74c, time-boxed to 45 minutes. Dev data only; no `--held` flag was run. No model of any kind was called. Nothing under `src/`, `js/` or `tests/` was changed, and nothing was committed.

Files written:
- `benchmarks/round25_candidates.py`, the prototypes, with modes `trace` (use case 3), `cite` (use case 4 on HAGRID) and `quotes` (the quote check's false alarms on the RAG dev sets);
- `benchmarks/hagrid_train_suite.py`, my HAGRID loader: the train file only, one record per answer.
  - It uses the same split as the scout's `benchmarks/hagrid_suite.py` in the main checkout: the first byte of sha256(str(query_id)), odd = held. Its dev half is therefore a subset of the scout's dev half.
  - I renamed it from `hagrid_suite.py` when the coordinator said the scout's suite holds that name;
- this file.

Data: HAGRID v1.0 English (Apache-2.0, not gated), `train.jsonl` and `dev.jsonl` at revision b2a0859, in `benchmarks/data/hagrid/`. The held-data scout used the same folder.
- My numbers read only the dev half of `train.jsonl`: 1,568 answers.
- The scout's suite reads both files. HAGRID's `dev.jsonl` likely shares queries with RAGBench's hagrid subset, whose test split is spent. The main session should check that overlap before HAGRID's held half is scored.
- Passages are numbered by position, as in the scout's suite: `[n]` is the n-th passage, whatever its `idx`.

Scratch results are in `/private/tmp/claude-501/s/750094035099/scratchpad/r25/`: `cite.json`, `quotes.json`, and `trace_full.json` (all rows; `trace.json` is a 200-per-domain sample).

**Verdict:**
- **Use case 4 (quotes and citations): go.** It is precise enough to ship opt-in.
  - The quote check catches every altered quotation and 99.5% of fabricated ones of three words or more.
  - A quotation cited to the wrong source is caught 99.3% of the time.
  - On HaluBench dev, 75 of the 77 answers it flags are labelled hallucinated.
  - The citation check catches 72% of swapped citations on HAGRID. It flags 6.2% of the sentences HAGRID's annotators call attributable, and 25.9% of those they call not attributable.
- **Use case 3 (blame): go for attribution and utilization, by words, as a report. No-go for a blame verdict without a reference answer.**
  - Word-based utilization ranks TRACe's utilized sentences at AUROC 88.7. Value-based utilization ranks them at 57.8 overall, and at 73.3 on answers that hold values.
  - Value-based signals reach 57% of RAGBench validation answers overall, but only 22% outside FinQA and TAT-QA.
  - Without a reference, the verdict finds 93 of 1,407 generation errors, at 21% precision, and none of the 194 retrieval misses.
  - With a reference, on synthetic cases, it agrees 77 to 93% of the time.

## 1. What's missing

`ground` already gives each sourced value its source (`citations()`: `source`, `quote`), and `support()` gives each sentence its best source sentence. Three things are missing:

1. **A per-chunk view.**
   - Nothing says which retrieved chunks the answer used, or which chunk held a value that several chunks hold. `citations()` names only the first source to match.
   - Nothing compares a reference answer's values against the chunks (retrieval recall).
   - So there is no "retrieval miss or generation error" verdict.
2. **Quotations.** Text in quotation marks is checked only for its values (numbers, IDs, dates). A made-up quote of words, or an altered one, passes. With `extractive=False` the default never looks at the words.
3. **Citation markers.** `[1]`, `[2,3]`, `[Doc 2]`, `(Source 3)` and `[^1]` are read as nothing, or worse, as numbers. Nothing checks that the cited chunk holds the sentence.

## 2. How competitors do it

Each of these frameworks does these checks with an LLM judge:
- **Ragas.** `context_recall` asks an LLM whether each sentence of the reference can be attributed to the retrieved context; that is retrieval recall. `context_precision` and `context_utilization` ask whether each chunk was useful to the reference or the answer. `faithfulness` splits the answer into claims with an LLM and has the LLM verify each against the context. It has no per-citation or quotation check.
- **TruLens.** Its RAG triad (context relevance, groundedness, answer relevance) is three LLM feedback functions. Groundedness can report the chunk that best supports each statement, but it scores support rather than checking the cited marker.
- **RAGBench's TRACe.** The labels used here are GPT-4's sentence keys.
- **ALCE.** Scores citation recall and precision with an NLI model (TRUE/T5-11B).
- **DeepEval** (`ContextualRecall`, `ContextualPrecision`) and **Phoenix** are LLM judges too.

None of them is deterministic, and none flags a quotation that is not verbatim; each would pass a fluent paraphrase in quotation marks. figured's edge is to give the same answers in milliseconds, with the exact chunk and span: a quotation either stands in a source or it does not.

## 3. The candidates, measured

### 3.1 Quotations (use case 4)

**Rule.** A quotation is text between `"…"` or `“…”` on one line, at most 600 characters. Both it and each source are lowered, and every character but ASCII letters and digits is dropped. Case, white space and punctuation therefore never matter.
- Across `...`, `…` or an editor's `[…]`, the parts must stand in order in one source.
- A quotation that only the question holds is its own status ("question"), not flagged.
- A quotation no source holds is `unquoted`.

**HAGRID dev** (1,568 answers; quotations from gold answers):

| Case | Cases | Caught |
|---|---|---|
| a word of a gold quotation replaced by a word no source holds | 444 | **100.0** |
| quotation replaced by words from another query's passage | 461 | 80.9 |
| same, three words or more | 184 | **99.5** |
| quotation's sentence cited to a source that lacks it | 136 | **99.3** (misattributed, naming the source that holds it) |
| gold quotations flagged | 542 | 72 (13.3%); 61 of the 251 of three words or more |

HAGRID's gold "quotations" that fail are almost all made-up web-page titles. GPT-3.5 wrote reference lists into its answers: "How Capacitors Work.", "Dmitri Mendeleev and the Story of the Periodic Table.". No passage holds them, so they are right to flag, but they are not quotes of the passage.

**False alarms on the RAG dev sets** (answers holding a quotation; "bad" is the set's own hallucination label):

| Dev set | Answers with a quotation (bad) | Flagged | Flagged and bad | Good answers flagged | Bad answers flagged |
|---|---|---|---|---|---|
| HaluBench dev | 358 (280) | 77 | 75 | 2 of 78 (2.6%) | 26.8% |
| RAGTruth train | 2,701 (1,188) | 355 | 235 | 120 of 1,513 (7.9%) | 19.8% |
| same, quotations of three words or more | | 246 | 156 | 90 (5.9%) | 13.1% |
| RAGBench validation, ten domains | 1,427 (404) | 94 | 41 | 53 of 1,023 (5.2%) | 10.1% |
| RAGBench validation, FinQA and TAT-QA | 688 (31) | 33 | 5 | 28 of 657 (4.3%) | 16.1% |

On RAGTruth, 192 of the 481 unquoted quotations lie inside a labelled hallucination span.

The false alarms come from three sources:
- **Titles.** Titles of films and shows the model names from memory ("Pretty in Pink", "The Late Late Show with James Corden"). These are usually right, but no passage writes them.
- **Table labels.** FinQA and TAT-QA answers quote a table header that no single cell writes ("Payments Due by Fiscal Year (in $000s) Less Than 1 Year").
- **Contract paraphrase.** CUAD answers quote a clause they paraphrase. That is a real misquote, but TRACe calls it adherent.

**As a default it is too loud on RAGTruth and RAGBench, at 4 to 8% of good answers. As an opt-in (`quotes=True`) it is precise: 66% of RAGTruth flags and 97% of HaluBench flags are on hallucinated answers.**

### 3.2 Citations (use case 4)

**Rule.** These markers are read:
- `[n]`, `[n, m]`, `[n-m]`, `[Doc n]`, `[Source n]`, `(Source n)` and `[^n]`. They are 1-based: `[1]` names the first source.
- A marker at the head of a sentence belongs to the sentence before.

Each cited sentence, its markers removed, gets one of these verdicts:
- **supported.** At least τ of its content words (support's stems) stand in the union of the cited chunks. Every value `ground` checks in it is held by a cited chunk, and every quotation in it stands in a cited chunk.
- **misattributed.** It is not supported, and another chunk holds at least τ of its words, at least δ more than the cited chunks, and all its values and quotations. That chunk is named. A quotation the cited chunk lacks and another holds is misattributed whatever the words.
- **unsourced.** No chunk holds it: the union of all chunks holds under τ of its words, or a value or quotation stands in none.
- **weak.** The chunks together hold it, no one of them does. It is not flagged.
- **dangling.** It cites a chunk that is not there.

The variant `rel` also flags a sentence whose cited chunks pass when another chunk holds δ more of its words.

**HAGRID dev:**
- 1,358 answers with markers, 2,294 cited sentences;
- 610 cited sentences carry a human `attributable` label: 502 yes, 108 no;
- swap: each cited sentence's markers replaced by one other source, 1,713 cases.

| τ, δ | Gold flagged | Gold attributable flagged | Gold not attributable flagged | Swap caught | Swap named as misattributed |
|---|---|---|---|---|---|
| 0.4, 0.2 | 8.4 | 4.8 | 22.2 | 65.9 | 59.9 |
| **0.5, 0.2** | **9.3** | **6.2** | **25.9** | **71.5** | **65.2** |
| 0.6, 0.2 | 11.7 | 8.2 | 32.4 | 77.3 | 69.7 |
| 0.7, 0.2 | 15.6 | 12.0 | 36.1 | 79.3 | 69.4 |
| 0.8, 0.2 | 21.6 | 17.9 | 39.8 | 79.7 | 64.7 |
| rel 0.4, 0.2 | 10.0 | 6.6 | 25.0 | 84.3 | 78.3 |
| rel 0.5, 0.1 | 11.7 | 9.0 | 29.6 | 88.0 | 81.7 |

Why swaps slip: HAGRID's quotes for one query are passages on one topic ("dead language", "endangered language"), so a swapped-in chunk often holds the sentence's words too. Many slipped swaps are not wrong citations. The `rel` variant takes the swap catch from 71.5 to 84.3 for 0.7 points more on attributable sentences (0.4, 0.2). It is the better trade, though its rule is "a better chunk exists", which is stricter than "the cited chunk lacks it".

**Values against the cited passages.** The scout measured this on HAGRID dev, both files: 0.76% of attributable sentences' values are not found in the passages the sentence cites, against 35.71% for non-attributable ones. That holds for the roughly 40% of sentences that state a value. Phase 2 should therefore decide on the values when a sentence states one and on the words when it does not; I did not measure that split.

The not-attributable sentences are flagged four times as often as the attributable ones. That is a ranking, not a detector: word overlap cannot see the paraphrase of an unattributable claim.

### 3.3 Attribution, utilization and relevance (use case 3)

The data is RAGBench validation: all twelve domains, every labelled row (10,292).
- **Per document:** a document is utilized when TRACe's `all_utilized_sentence_keys` holds one of its sentences, and relevant likewise with `all_relevant_sentence_keys`.
- **Per labelled sentence:** the same two labels, sentence by sentence.

The signals:
- **values:** the answer values `ground(answer, [chunk])` sources in that chunk; for a sentence, whether a value's citation quote falls in it;
- **words:** the share of an answer sentence's content words that the chunk or sentence holds, taking the best answer sentence;
- **question:** the share of the question's content words it holds.

| AUROC vs TRACe | All rows | Rows with values | FinQA | TAT-QA |
|---|---|---|---|---|
| sentence utilized, words | **88.7** | 89.0 | 91.0 | 94.8 |
| sentence utilized, values | 57.8 | 73.3 | 86.4 | 79.3 |
| document utilized, words | 81.5 | 84.1 | 75.7 | 91.9 |
| document utilized, values | 53.6 | 71.0 | 70.9 | 78.4 |
| sentence relevant, question | 74.0 | 76.8 | 87.7 | 89.8 |
| sentence relevant, question + answer words | 81.0 | 82.9 | 90.6 | 93.8 |
| document relevant, question | 75.1 | 79.1 | 69.6 | 88.4 |

| Row level, Spearman vs TRACe's score | All | With values |
|---|---|---|
| utilization, share of sentences at least half held by words | 0.62 | 0.64 |
| utilization, share of sentences holding a sourced value | 0.01 | 0.58 |
| relevance, share of sentences holding half the question's words | 0.37 | 0.51 |

As a set of utilized sentences:
- words at 0.8 give precision 71.0 and recall 32.1;
- values give precision 31.6 and recall 18.4, or 31.6 and 54.0 on answers with values.

The low precision for values comes from FinQA and TAT-QA. A number a table writes in several rows puts every one of those rows in the set.

In the ten general domains, values have AUROC 50 to 62 and words 75 to 89.

**Coverage.** 5,835 of 10,292 answers (57%) state a value `ground` checks. In FinQA and TAT-QA it is 99% and 88%. In the ten general domains it is 1,145 of 5,190 (22%), and from 4% (emanual) to 50% (hagrid, techqa).
- Values alone are not a utilization signal outside finance. Words carry it.
- Value attribution is the exact part: it names the chunk and the span.

### 3.4 Blame (use case 3)

**Without a reference.** TRACe's own verdict:
- `retrieval` when no retrieved sentence is relevant (194 rows);
- `generation` when some is and the answer is not adherent (1,407);
- `ok` otherwise (8,691).

figured can say only `generation` (an unsourced value) or `ok`:

| Label → figured | ok | generation |
|---|---|---|
| ok | 8,339 | 352 |
| generation | 1,314 | **93** |
| retrieval | 189 | 5 |

This is not precise enough to ship as a verdict:
- **Generation.** Precision is 93 of 450 (21%) and recall is 6.6%, the known low RAG recall of value checks at the default.
- **Retrieval.** A miss cannot be told apart without a reference: an answer drawn from no relevant chunk mostly states nothing a value check sees.

**With a reference.** I built synthetic cases from the 4,067 adherent, complete rows that state a sourced value:
- the reference is the response;
- **generation:** the answer has that value one digit off;
- **retrieval:** the same wrong answer, with every chunk that holds the value dropped;
- **right anyway:** the reference itself, over the reduced chunks.

| Case | Cases | Agree | Wrong verdicts |
|---|---|---|---|
| ok | 4,067 | 93.3 | 272 `retrieval`: a reference value figured cannot source. These are figured's own flags on adherent answers (6.7%). |
| generation | 4,067 | 76.8 | 673 `ok`: the changed digit falls within `ground`'s number tolerance or lenient arithmetic. 272 `retrieval`, as above. |
| retrieval | 3,275 | 89.4 | 306 `generation`, 42 `ok` |
| retrieval, right anyway | 3,275 | 89.4 | 348 `ok` |

**This tests the mechanics; it is not a measured precision.** No local dev set has a reference answer beside retrieved chunks and a human blame label. The candidates for a real test:
- FinQA's and TAT-QA's gold answers (`exe_ans`), joined to RAGBench's FinQA and TAT-QA validation rows;
- HotpotQA's gold answers.

Before a phase is built, the `generation` case needs blame to compare values exactly, not within `ground`'s tolerance.

### 3.5 Weighed and left

- **Quotation check by default.** 4 to 8% of good RAG answers flagged; it ships opt-in.
- **NLI or embedding relevance.** Not allowed: no models.
- **Single quotes (`'…'`).** Apostrophes make them ambiguous. Not tried.
- **Reference-title lines** ("Title," followed by a site) in HAGRID-style answers. They could be excluded as a reference list, but they are made up, so flagging them is right.

## 4. Plan

### Phase 1: `quotes=True` checks quotations word for word (new, opt-in)

- **Build.**
  - **Python:** in `grounding._check_text`, when `quotes=True`, each quotation (section 3.1) of at least one word is matched, normalized, against each source, and then the question.
    - One that no source holds is a `quote` check, unsourced, how `verbatim`, with the explanation "no source writes this quotation" and the closest source sentence from `support()`. It also gets a `misquoted` finding.
    - One that a source holds is a sourced `quote` check, whose `citations()` quote is the span.
  - **TypeScript:** the same in `js/src/ground.ts`. The normalization is ASCII-only, so the two languages agree.
  - **Shared vectors:** an exact quote, one differing only in case, spacing or punctuation, an elided quote, an altered word, a fabricated quote, a quote held only by the question, and an unbalanced `"`.
- **Dev targets** (HAGRID dev, measured here with `hagrid_train_suite.py`):
  - altered quotations caught at least 99.0;
  - fabricated quotations of three words or more caught at least 99.0.
- **Limits:**
  - default reports byte-identical on every suite, since the check is opt-in;
  - with `quotes=True`, good answers flagged at most: HaluBench dev 3.0%, RAGTruth train 8.0%, RAGBench validation 5.5%;
  - agent decisions unchanged;
  - `before_call` within +3%;
  - Python/TS parity 0 differences on HAGRID dev and on the quoted answers of the three RAG sets.

### Phase 2: `r.citations()` reads markers; `r.attribution()` per sentence (new, opt-in by markers)

- **Build.**
  - `ground(..., cited=True)` reads markers (section 3.2) and gives each cited sentence a verdict. The defaults are τ = 0.5 and δ = 0.2.
    - A `misattributed` finding names the chunk that holds the sentence.
    - An `unsourced` finding says no chunk holds it.
    - A `dangling` finding is raised for a marker past the last source.
  - `r.attribution()` gives, per answer sentence:
    - the cited chunks;
    - the chunks holding each of its values (all of them, not the first);
    - the best chunk and sentence by words (`support()`'s row);
    - the verdict.
  - Markers are stripped before the value checks, so `[2]` is never read as a number.
  - Both languages, with shared vectors.
- **Dev targets** (HAGRID dev):
  - swapped citations caught at least 70.0;
  - quotations cited to the wrong chunk caught at least 99.0.
- **Limits:**
  - HAGRID dev attributable sentences flagged at most 6.5;
  - default reports byte-identical when `cited` is off;
  - agent decisions unchanged;
  - `before_call` within +3%;
  - parity 0.
- **Option, measured before it is chosen:** the `rel` rule (84.3 caught at 6.6 flagged).

### Phase 3: `r.utilization()` and `blame(question, chunks, answer, reference=None)` (new API, a report, not a verdict without a reference)

- **Build.**
  - `r.utilization()`: per chunk, the values it sources and the share of answer words it holds, with its sentences ranked by the same.
  - `blame()`: section 3.4's rule.
    - `retrieval` lists the reference values no chunk holds, and gives `retrieval_recall`.
    - `generation` lists the answer values no chunk holds, or the reference values the chunks hold that the answer omits.
    - Without a reference, the verdict is `generation` or `unknown`, never `ok` on words alone.
- **Dev targets:**
  - RAGBench validation sentence-utilized AUROC by words at least 88.0, and by values at least 72.0 on the answers that hold values;
  - synthetic blame agreement at least 85 on each case.
- **Limits:**
  - as phase 2;
  - no change to `ground`'s checks;
  - the report is computed on request only.
- **Before building:** join FinQA's gold answers to RAGBench's FinQA validation rows, for a real reference test. If the join cannot be made by id, ship `utilization()` only and leave `blame(reference=...)` documented as mechanics.

## 5. Held split and bars

*Written by the main session before any build was merged.*

**Held split:** HAGRID's held half (`benchmarks/hagrid_suite.py`, miracl/hagrid, Apache-2.0). It is split by query id: held when the first byte of sha256(str(query_id)) is odd, over both of HAGRID's files.
- **Overlap removed.** 503 of the held half's 1,335 questions are also in RAGBench's hagrid subset, whose test split figured has been developed against. They are left out of both halves.
- **What remains:** 832 held questions.
- **Unread:** nobody has scored it. It is read once, after the round's last phase, at HEAD and at 971d120 (round 24's result, the bars' base).

**Measures:** `benchmarks/attribution_suite.py` with `which="held"`, the same corruptions as dev.

| # | Measure | Setting | Bar |
|---|---|---|---|
| H1 | one word of a quotation altered, caught | `quotes=True` | at least 97.0 (dev 100) |
| H2 | fabricated quotations of three words or more, caught | `quotes=True` | at least 97.0 (dev 99.3) |
| H3 | swapped citations caught | `cited=True` | at least 70.0 (dev 79.8) |
| H4 | sentences the annotators label attributable, flagged | `cited=True` | at most 7.5 (dev 5.1; dev limit 6.5) |
| H5 | HAGRID held answers' default reports, base against HEAD | default | byte-identical |

**What the held split cannot test:** `utilization()` and `blame()`. RAGBench's test splits are spent, and HAGRID has no utilization labels. Phase 3 rests on dev (RAGBench validation and synthetic cases) alone, and its reference agreement is reported, not barred.

## 6. Scorecard lines (proposed)

A new group `hagrid_dev` (the dev half, by the scout's or by my loader):
- `quote_alter_caught`, `quote_fabricated3_caught`, `quote_gold_flagged`;
- `cite_swap_caught`, `cite_quote_moved_caught`;
- `cite_attributable_flagged`, `cite_not_attributable_flagged`.

Quotation false alarms, with `quotes=True`, on answers with a quotation:
- `halubench_dev.quote_good_flagged`;
- `ragtruth_dev.quote_good_flagged`;
- `ragbench_x_dev.quote_good_flagged`.

Under `ragbench_x_dev`, reported and not barred:
- `utilization_sentence_auroc_words`;
- `utilization_sentence_auroc_values_with_values`;
- `values_coverage`.

Targets:
- phase 1: alter at least 99.0, fabricated (three words or more) at least 99.0;
- phase 2: swap at least 70.0, moved at least 99.0, attributable flagged at most 6.5.

Limits:
- agent groups identical;
- `before_call` within +3%;
- default reports byte-identical;
- parity 0.

## 7. Commands

```
S=/private/tmp/claude-501/s/750094035099/scratchpad/r25
PYTHONPATH=src .venv/bin/python benchmarks/round25_candidates.py cite --jobs 4 --json $S/cite.json      # 12 s
PYTHONPATH=src .venv/bin/python benchmarks/round25_candidates.py quotes --jobs 4 --json $S/quotes.json  # 2 s
PYTHONPATH=src .venv/bin/python benchmarks/round25_candidates.py trace --jobs 4 --json $S/trace_full.json  # 34 s, all rows
```
