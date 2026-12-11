# Round 19 review

An independent review after round 18, on one fresh exam: ExtractBench's `medium` and `long` documents (`docs/loop/round-19-exam.md`). No round has scored them. They bring what round 18's short documents lack: lists of thousands of records, where the typical extraction error is a value read from the wrong row.

**Verdict: go, for one round of three phases.** Stop the loop after it unless a held bar fails. The leads round 18 left are real but unequal:
- **The leading-zero bug is the largest single defect found in figured's core since the loop began.** On round 18's sets it looked small: 1 report in 52,528 text answers, and 0.44 points of correct fields on ExtractBench short. On longer extractions it is 91% of all false alarms. Check and purchase-order numbers ("001091", "036946") fail to match themselves, and fixing it takes correct fields flagged from 2.21% to 0.19% (substring check: 3.45%).
- **Field-label binding by the field's name does not work on this data.** Correct fields are flagged nearly as often as wrong ones (46% against 55%). 98% of number fields sit in tables, whose labels are column headers far from the value. **What does work is the row.** A record's values stand on one line of the document, so a value that stands on another record's row is caught. That catches 49% of row misreads on the fresh dev set (66% on short), where a substring check and figured today catch none. It adds 0.27 points of false alarms on number fields, so it ships opt-in.
- **A text-layer floor by content cannot be built without reading values.** The two dev documents whose fields are not in their text layer hold as much text per page as valid one-page forms. The fresh exam fixes its scope in advance and prints the worst documents beside a substring check.
- **New, from the fresh data: a whole extraction of a long document takes minutes.** Each string field re-reads every source (the sentence index, the flattened text, binding's table reader), and each rebuilt monitor re-reads its numbers and dates. Reading each source once makes the three largest dev extractions 11.5 times faster (222 s to 19 s), with byte-identical reports.

Housekeeping:
- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed, no tracked file was modified, and nothing was committed.
- **Files written:**
  - `benchmarks/round19_candidates.py`;
  - `benchmarks/extractbench_long_suite.py`;
  - `benchmarks/results/round19_dev.json`;
  - `docs/loop/round-19-exam.md`;
  - this file.
- **Data:** ExtractBench medium and long at `1a4a8f34`, the revision round 18 used: 118 PDFs, each sha256 matching its LFS id, text by pypdf 7.3.1 in the scratch venv. Listed in the exam doc and `benchmarks/data/extractbench/MANIFEST_medium_long.sha256` (git-ignored). The held half was fixed by sha256(id) before any score was read. Its documents were counted by id and tag; their text was extracted with the rest but never inspected or scored.
- **Scratch:** `/private/tmp/claude-501/s/750094035099/scratchpad/review19/`. Every script that read downloaded data ran with `python -I`.
- **Competition:** round 18's survey (2026-12-11), refreshed the same day by one sub-agent on extraction validators, extraction datasets and the numeric benchmarks' release status. Figures are self-reported unless marked.

## 0. Five things to read first

1. **The leading-zero bug, root cause.** `ground("001091", ["001091 10-06-2022 ..."]).ok` is False. The cause is two rules in `agents/store.py`, each sensible alone:
   - **The answer side.** `RunMonitor.assistant` reads the answer's "001091" as the number 1,091 (`extract.extract_numbers`). Over 100, it goes to `SourceStore._find_number`.
   - **The source side.** The store never indexes "001091" as a number. `_quantities` drops every bare run of five or more digits as an identifier (`_PLAIN_DIGITS`).
   - **The fallback.** `_find_number` then searches the text for `str(int(value))`, which has lost its zeros ("1091" is not a token of "001091"). It searches only from 10,000 up, so "07070" (7,070) is not searched at all.

   Any digit run of five or more characters that starts with 0 and is worth more than 100 is therefore unsourced, wherever the source writes it. That covers ZIP codes, CUSIPs, check, PO and account numbers. The TypeScript mirror has the same code (`js/src/agents/store.ts`, `a >= 10_000`).
2. **Its size, on every dev set.** Reports changed by the prototype, which matches such a run as written, as a whole token:

   | Set | Reports | Changed | Effect |
   |---|---|---|---|
   | RAGTruth dev | 15,090 | 0 | |
   | RAGBench finance dev, frozen corruption and wrong-year sets | 5,102 + 14,723 | 0 | |
   | RAGBench ten domains dev | 5,190 | 1 | "08003" (a SQL state) now sourced in a hallucinated answer: `halluc_flagged` 2.71 → 2.63, within tolerance |
   | HaluBench dev, default and extractive | 6,962 + 5,461 | 0 | |
   | MultiHiertt dev, three formats | 3 × 21,579 | 0 | |
   | ExtractBench short dev (per field) | 28,732 | 81 | correct fields flagged 3.94 → **3.50**; corruptions caught unchanged (65.37) |
   | ExtractBench medium and long dev (whole extractions) | 181,345 fields | 3,664 fields | correct fields flagged 2.21 → **0.19**; corruptions caught 39.89 → 39.88 |

   - **Agent decisions:** every untimed scorecard group with the fix is identical to 1254a88 except those 5 metrics, so every agent decision is unchanged.
   - **Speed:** `before_call` p50 26.0 µs at HEAD, 25.95 with every candidate on.
3. **Field-label binding by name fails; row coherence works.** A number moved to another field of the same document passes figured today (0.97% caught on short dev) and passes substring by construction.
   - **Field names.** Matching a field's name to words near its value gives no signal: 46.17% of correct fields flagged against 54.92% of moved ones.
   - **Rows.** Asking whether a record's value stands on its own row, or on another record's row whose same field holds it, does work:

   | Dev set | Row misreads caught (1254a88 → rows check) | Number fields correct, flagged |
   |---|---|---|
   | ExtractBench short (1,107 misreads) | 1.26 → **66.21** | 4.00 → 4.03 |
   | ExtractBench medium and long (11,290) | 0.00 → **49.15** | 0.03 → 0.30 |

   A substring check catches 0.00 on both, by construction.
4. **A whole extraction of a long document takes minutes, and that is figured's code, not the document.** The largest dev document (47,930 fields, 579,205 characters) takes 104 s at 1254a88; the three largest take 222 s together. Per-field re-reads of each source cause it: `support()`'s sentence index, `_flat` for the span test and `binding._rows`, and, each time `_extraction` rebuilds its monitor, the store's number and date reading (`_numbers_in`, `parse_dates`). Caching those five per source gives the same report, byte for byte, on 52,528 text answers, 64,737 MultiHiertt sentences, 28,732 short extractions and 86 whole medium and long extractions. The three largest then take 19.3 s (10.4, 3.7 and 5.3), and the slowest of the other 41 documents 1.0 s instead of 6.3. The median document (0.03 s) does not change: the cost was all in long documents.
5. **On longer documents figured beats `in` on numbers and loses on strings, as on short ones.**

   | Fields | figured | substring |
   |---|---|---|
   | Number digit changes caught | 41.66% | 33.70% |
   | Correct numbers flagged | 0.03% | 0.09% |
   | Correct strings flagged, after the leading-zero fix | 0.26% | 4.83% |
   | Strings from another record caught | 29.71% | 100% (by construction) |

   Strings are where an extraction most often goes wrong and where a deterministic check is weakest: a wrong name that appears elsewhere in a 500,000-character document passes.

## 1. What figured is worth now (my runs at 1254a88)

| Entry point | Measured | My reading |
|---|---|---|
| Scorecard | All 170 accuracy and invariant metrics identical to `round-18.json` (rerun of every untimed group) | Reproducible |
| `before_call` | p50 26.0 µs (`agent_speed.py`, six alternating passes) | Unchanged |
| `ground`, text | p50 2,515 µs RAGTruth, 1,132 RAGBench finance, 607 ten domains, 235 HaluBench, 1,579 MultiHiertt markdown | As round 18 |
| `ground`, one field (round 18's suite) | ExtractBench short dev 3.94 flagged, 65.37 caught; numbers 58.01 against substring's 53.81 | As round 18 |
| `ground`, whole extraction, short dev | Same numbers as field by field (3.94 / 65.37 / 58.01), so the two scorers agree | New scorer validated |
| `ground`, whole extraction, medium and long dev | 2.21 flagged (substring 3.45), 39.89 caught (43.57); numbers 0.03 / 41.66 (0.09 / 33.70); row misreads 0.00 (0.00) | 91% of false alarms are one bug; rows are unchecked |
| `ground`, whole extraction, speed | Median 0.030 s over 41 documents, slowest 6.3 s; the three largest 38, 80 and 104 s | A long extraction is not a runtime check today |

**Net worth.**
- The agent gate and the arithmetic check are unchanged and unique.
- The extraction call shipped in round 18 works on longer documents, with one bug that dominates its false alarms.
- Speed and row errors set its limits there.

## 2. Competition, December 2026

Round 18's table (`round-18-review.md`, section 2) stands. Refresh, 2026-12-11, on what this round targets:

| Tool | Checks an extracted value against the document? | Checks it sits under the right field or row? |
|---|---|---|
| LangExtract 1.7.2 (2026-11-07) | Deterministic: exact, then fuzzy, alignment to character offsets (`char_interval`, or None) | No |
| Instructor | Deterministic for quotes only (`re.finditer(re.escape(quote), context)`) | No |
| Guardrails hub `provenance_*` | Embeddings, NLI or LLM. A snippet says hub installs stopped on 2026-08-25 (unverified) | No |
| LlamaExtract | Per-field citations (page, text, box) and a 0 to 1 confidence. Model-based; the vendor says confidence is uncalibrated (self) | Through the model only |
| Unstract LLMChallenge | A second model judges each field (self); paid | Through the model only |
| Docling / docling-graph | Provenance (page, chunk, span), deterministic; no value check | No |
| Pydantic AI, BAML | Hooks you write (`@check`, validators); docs show a citation-match example | No |
| NeMo Guardrails | `self_check_facts` (LLM) and AlignScore (RoBERTa), whole answers | No |
| TruLens, RAGAS | LLM groundedness; no field-level extraction metric found | No |
| `llmground` (PyPI) | A snippet says it checks that each extracted value appears in the source with date and currency normalisation. The page would not load; unverified | Unknown |

**Numeric benchmarks.**
- **FinVerBench (2605.29586):** data "publicly available" at a URL to come in the camera-ready version; none found.
- **NumTrace (2610.34887):** release "upon publication" (CC BY 4.0 data promised).
- **FinGround (2604.23588):** repo 404; only the detector is to be released.

None is usable yet.

**Extraction datasets with text and gold fields, not gated:**
- **CORD v2** (CC-BY-4.0, 1,000 receipts, OCR words with `is_key` flags, 2.3 GB with images). The best candidate for a later receipt exam.
- **SROIE, FUNSD, Kleister, VRDU, DocILE:** unclear, non-commercial or request-only licences.

So ExtractBench's unscored splits are the best fresh data here.

**Nobody else ships, deterministically:**
- format-aware value grounding of a JSON extraction;
- recomputed arithmetic and wrong-year detection;
- argument provenance;
- after this round, a row check for list extractions.

LangExtract and Instructor check that text exists. Neither knows "22,027" is 22027, or that a value belongs to another row.

## 3. figured's secret sauce, stated so a benchmark can check it

1. **Every value of an extraction is grounded with figured's own reading of formats, and quietly.** After phase 2: on ExtractBench medium and long held, correct fields flagged at most 0.75%, against substring's 3 to 5%. Check: `extractbench_long_suite.py --held`.
2. **A value from the wrong row of a list is caught, which no value-only check can do** (phase 3, opt-in). On held, at least 35% of row misreads caught, at no more than 0.5 points of correct numbers flagged.
3. **Whole extractions of long documents at runtime speed** (phase 1): at least half the time of 1254a88 on held documents, the same reports.
4. **Unchanged:** written arithmetic recomputed; wrong-year binding in any table format; every tool argument's origin in about 25 µs; the same report in Python and TypeScript.

## 4. Where I disagree with earlier rounds

- **Round 18: "the leading-zero bug explains 78 held flags (0.65 points)".** True of short documents. On longer ones it is 3,664 of 4,008 false alarms on dev, so the fix is phase-sized, not a footnote. It also shows that a bug's size depends on the documents you test it on. Round 18 sized it on the one split where it was small.
- **Round 18: "field-label binding (a value must stand near its field's label) is to forms what year binding is to tables".** Not on ExtractBench. Measured, a field's name tells correct from moved values no better than a coin (section 7.2). Labels in these documents are column headers or box numbers, not words near the value. The structure that does carry the signal is the row.
- **Round 18: "a text-layer floor by content" is not worth building** (section 7.4). The documents it would remove are not distinguishable by length or digits, and the case that hurt (a scan holding only page headers) is in a split now spent.
- **Round 18 judged extraction speed "not timed as a phase gate".** It should have been. Per extraction, cost grows with fields × document length, so a 13F filing or a check register is a batch job today.

## 5. What competitors have that figured lacks, and feasibility without a model

| Gap | Who has it | Feasible here? | Measured (dev) |
|---|---|---|---|
| Ground identifiers written with leading zeros | every substring check, LangExtract | **Yes** (phase 2: a bug fix) | medium and long correct flagged 2.21 → 0.19 |
| Whole extractions of long documents in seconds | LangExtract (aligns per extraction) | **Yes** (phase 1: per-source caches) | the three largest dev extractions 222 s → 19.3 s |
| A value under the wrong field or row | LlamaExtract and LLMChallenge, through a model | **Rows, yes** (phase 3); field names, no (section 7.2) | row misreads caught 0.00 → 49.15 (medium and long), 1.26 → 66.21 (short) |
| A wrong string that the document holds elsewhere | judges | No: strings carry no row signal figured can read without layout | strings from another record caught 29.71 |
| Layout (bounding boxes) | LlamaExtract, Azure DI | Out of scope for a text checker | |
| Claim-level verdicts on summaries | MiniCheck, HHEM, judges | No (round 18) | |

## 6. What would take figured to the next level

1. **Fix the core bug** (phase 2). A checker that cannot match "001091" to "001091" fails the first test a user writes.
2. **Make long extractions a runtime call** (phase 1). The extraction API exists. On real filings it takes minutes, which keeps it out of pipelines.
3. **Read the row** (phase 3). It is the first check of an extraction that no substring, alignment or schema tool can make. It ships opt-in until held data says its false alarms stay low.
4. **Then stop the loop** and do integrations, as rounds 17 and 18 said:
   - a LangExtract and Instructor post-validator;
   - promptfoo, Opik and Phoenix adapters;
   - a CORD receipt exam when there is a reason to reopen the loop.

## 7. Candidates measured on dev data

All are in `benchmarks/round19_candidates.py`, as wrappers switched on by name; every number is in `benchmarks/results/round19_dev.json`.

### 7.1 `zeros`: a leading-zero digit run matched as written (phase 2)

**Rule.** In the answer's text path only (`RunMonitor._trace` with `where == "text"`):
- a number whose literal is all digits, starts with 0 and is two characters or more is checked as before;
- if that check finds nothing, it is sourced when a source holds the same characters as a whole token (`SourceStore._search(literal, tails=True)`, the search the ≥ 10,000 fallback already uses).

Tool arguments take another path (`where` is the argument's path), so `before_call` cannot change. A build should do this inside the text number branch rather than wrap `_trace`, and mirror it in TypeScript.

Results are in section 0, items 1 and 2.
- **Field kinds.** On medium and long, 3,198 check numbers and 398 PO numbers in two documents. On short, ZIP codes ("NJ 07070") and CUSIPs ("020002101", "036752103").
- **Corruptions.** One corruption on medium and long is no longer caught (39.89 → 39.88): a replaced string whose zero-led digits the document also holds.
- **Speed.** With all three candidates on, `ground` p50 is −0.9% to +0.2% on RAGTruth, RAGBench, ten domains and HaluBench, and +2.2% on MultiHiertt markdown (interleaved, timed alone).

### 7.2 Field-label binding (the round-18 lead), and the row check that replaced it (phase 3)

**Corruption.** On short dev, each number field takes the value of the nearest other number field of its document (by field order, not the same field name), a value the document writes. Results at 1254a88:
- figured 0.97% caught;
- substring 0.00%, by construction.

**`label`, by field name.** Flag a number when the document writes it, but never within a window of any word of its field's name, while those words do stand before some other number.

| Window | Correct flagged | Moved caught |
|---|---|---|
| 40 characters | 55.15 | 53.36 |
| 80 | 46.17 | 54.92 |
| 160 | 34.59 | 55.09 |

These figures cover 20 short dev documents. There is no signal. 98% of short dev's number fields are list records (13F holdings, 1099-B lots, election pivots, check registers) under column headers; the rest are form boxes labelled by number. **Rejected.**

**Rows.** In a list of records, each record's row is the one line that most of its located fields share. Located fields are numbers, plus strings of six characters or more holding a digit (IDs, dates). A row needs at least two fields, a majority of the located ones, and no tie.

The corruption is round 19's `shift`: record j's number takes record j+1's value for the same field.

| Variant | Short dev: number fields correct flagged / misreads caught | Medium and long dev: same |
|---|---|---|
| 1254a88 | 4.00 / 1.26 | 0.03 / 0.00 |
| `rows`: flag a number not on its record's row (numbers vote) | 4.15 / 48.78 | not run |
| `rows_s`: strings vote too | 7.01 / 81.03 | not run |
| `rows_s`, the row a majority, whole numbers under 100 exempt | 4.08 / 66.94 | **3.40** / 50.56 |
| **`rows2`: flagged only when outside its record's block (its row and the lines after it, to the next record's row) and on another record's row whose same field holds it** | **4.03 / 66.21** | **0.30 / 49.15** |

- **`rows_s` did not transfer.** It was tuned on short and failed on medium and long. Its false alarms there are group attributes copied into each record: "asset class 94.8%" from a section header, a page number, the second line of a split check.
- **`rows2` asks for the signature of a row misread:** the value is another record's own value, on that record's row. It holds on both sets.
- **Its added false alarms** (about 142 of 52,670 numbers on medium and long: 86 in imedia, 36 in the check register, 20 in a BlackRock fund) are coincidences, such as two checks of $240.00 on different rows, where the record's own amount stands on a continuation line.
- **Speed.** It runs only on lists of records in a structured answer: text `ground` cannot change. Its cost is one line index per source, inside phase 1's per-source caches.
- **Ships opt-in.** The loop's rule: a new check that adds false alarms ships opt-in.

### 7.3 `fastsupport`: read each source once per extraction (phase 1)

A whole extraction calls the text check once per string field, and five steps re-read every source each time:
- `support()` re-splits each source into sentences and stems every word (`support._bounds`);
- the span test re-flattens each source (`grounding._flat`, inside `_extractive`);
- binding re-parses each source's tables (`binding._rows`, round 18's markdown and HTML reader; round 18's review had asked for this cache);
- `_extraction` rebuilds its monitor when a string field adds a derived source, and each rebuild re-reads every source's numbers and dates (`store._numbers_in`, `parse_dates`): about 70% of the time on a 300-record slice of the check register, once the first three were cached.

**Rule.** The same functions, memoised per source text:
- support's sentence bounds and stem index;
- `_flat`, `_rows`, `_numbers_in` and `parse_dates` for sources over 2,000 characters (copies returned, since the store edits its lists).

Output is unchanged, byte for byte:
- text answers, including `support()` rows: RAGTruth, RAGBench finance and frozen sets, ten domains, HaluBench default and extractive, 52,528 reports in all;
- MultiHiertt, three formats: 64,737 reports;
- ExtractBench: 28,732 short field reports, and 86 whole medium and long extractions (44 correct, 42 corrupted).

| Speed (timed alone, alternating) | 1254a88 | cached |
|---|---|---|
| Three largest dev documents (35,239, 50,672 and 47,930 fields), one pass each | 38.3, 79.5, 104.4 s (222.3) | 10.4, 3.7, 5.3 s (19.3) |
| Other 41 dev documents, best of 3, alternating: median, slowest | 0.030 s, 6.3 s | 0.029 s, 1.0 s |
| `ground` p50, text sets (`zeros` and `rows2` on too) | as section 1 | −0.9% to +0.2%; MultiHiertt markdown +2.2%, inside the +3% limit but the closest to it |
| `ground` p50, one ExtractBench short field (the timing loop repeats each document's fields, so later calls find it cached) | 8,429 µs | 1,592 µs |
| `before_call` p50 | 26.0 µs | 25.95 µs |

### 7.4 Text-layer floor by content (the round-18 lead)

- **Short dev.** Two documents have fields mostly absent from their text layer: `ca_rad_crossover_inpatient_p5` and `_outpatient_p5`, with 93 of the 96 fields flagged. Each is a manual page whose sample form is an image.
- **Why no floor catches them.**
  - They hold 762 and 818 characters of real prose. Valid one-page documents hold 1,116 (`07021-2016-p0078`).
  - They have 17 to 18 digits.
  - Their text per page is above that of valid county forms (338 to 363 characters per page in `real_wyo_*`).
- **No length or digit rule separates them.** A rule that reads the expected values (share found by substring) would, but it would scope the exam by the baseline it is compared with.

**Rejected as a phase.** The new exam's scope is fixed in advance:
- no perception tag;
- 500 characters;
- one digit per four expected numbers (removes nothing on dev).

It prints the worst documents beside a substring check, and a per-document macro rate.

### 7.5 Rejected or left

| Candidate | Why not |
|---|---|
| `label` (field-name proximity) | No signal (7.2) |
| `rows_s` | Does not transfer: 3.40% of correct numbers flagged on medium and long |
| Strings from another record | No deterministic signal without layout; 29.71% caught is figured's extractive rule |
| CORD v2 receipt exam | CC-BY-4.0 and not gated, but 2.3 GB with images. Worth it only to reopen the loop |
| FinVerBench, NumTrace, FinGround | Not released |
| Agent side | No unspent replayable set found (rounds 17 and 18) |

## 8. Verdict and plan

**Go, for three phases, then stop the loop** unless a held bar fails. The phases are independent. Phase 1 comes first because it makes the new exam's scorecard group affordable.

**Rules for all phases:**
- **Agent groups identical:** AgentDojo, tau2, Toucan, AgentDyn, DTap, exams 7 to 9, TraceSafe, shapes, shell, secrets, invariants.
- **Python and TypeScript agree** through shared vectors:
  - every ExtractBench dev extraction, short (per field) and medium and long (whole, the three versions);
  - all RAG, HaluBench and MultiHiertt dev answers, as in round 18.
- **Speed,** timed alone and interleaved against 1254a88:
  - `before_call` p50 within +3%;
  - `ground` p50 within +3% on RAGTruth, RAGBench, ten domains, HaluBench and MultiHiertt.
- **Default reports byte-identical wherever the change should not reach,** stated per phase.

### Phase 0: the exam

- **Change.** Commit the following before any code change:
  - `extractbench_long_suite.py`, `round19_candidates.py`, the exam doc;
  - the scorecard entries below.

  The new group `extractbench_long_dev` joins `GROUPS` in phase 1. At 1254a88 its three largest documents take 222 s together, so its baseline is this review's run with the caches on, which are proven identical.
- **Check.**
  - `extractbench_long_suite.py --jobs 12` with `fastsupport` on reproduces 2.21 / 39.89 / 0.00.
  - The short-dev whole-extraction scorer reproduces 3.94 / 65.37.

### Phase 1: read each source once per extraction

- **Change.** In Python and TypeScript, per-source caches for:
  - `support`'s sentence index;
  - `_flat`;
  - `binding._rows`;
  - the store's `_numbers_in` and `parse_dates`, or better, a monitor `_extraction` extends instead of rebuilding.

  Also for phase 3's line index. Keyed by source text, bounded (LRU).
- **Credited target:** `speed.extraction_long_largest_s`, the three largest dev extractions timed alone, at most 45 s (1254a88 222.3 s, prototype 19.3 s). The median is not the target: it is 0.03 s and unchanged, since the cost is all in long documents.
- **Limits:**
  - every report byte-identical on every dev set (text, MultiHiertt, ExtractBench short and medium and long), `support()` rows included;
  - text `ground` p50 within +3%; MultiHiertt within +3%;
  - memory: the caches hold at most 64 sources.
- **Falsifier.** Revert if any report differs, or if the target is missed after two attempts.
- **Iteration budget.** Two attempts:
  - first, the five caches of 7.3;
  - then, if short, the monitor's per-field rebuild itself.

### Phase 2: digits written with a leading zero

- **Change.** In the text number branch of `RunMonitor.assistant` (Python and TypeScript), a literal that is all digits, starts with 0, is two characters or more, and is not otherwise sourced is sourced when a source holds it as a whole token. Tool arguments are untouched.
- **Credited target:** `extractbench_long_dev.gold_flagged` ≤ 0.50 (1254a88 2.21, prototype 0.19).
- **Limits:**
  - `extractbench_long_dev.corrupt_caught` ≥ 39.4;
  - `extractbench_dev.gold_flagged` ≤ 3.6, with `corrupt_caught` unchanged;
  - every other default report byte-identical except where the changed value is such a literal (dev: one RAGBench ten-domain answer); RAGBench ten domains within tolerance;
  - agent groups identical;
  - `before_call` and text `ground` p50 within +3%.
- **Falsifier.** Revert if a limit fails.
- **Iteration budget.** One attempt. It is a bug fix with a known size.

### Phase 3: values read from the wrong row (opt-in)

- **Change.** `ground(extraction, sources, rows=True)` (TypeScript `{ rows: true }`):
  - in each list of two records or more, each record's row is found as in 7.2 `rows2`;
  - a number field that stands outside its record's block, and on another record's row whose same field holds that value, becomes `contradicted`, with the row quoted.

  Off by default. Text answers are untouched.
- **Credited target:** `extractbench_long_dev.rows_shift_caught` ≥ 40.0 (1254a88 0.00, prototype 49.15).
- **Limits** (with rows on):
  - `extractbench_long_dev.rows_number_gold_flagged` ≤ 0.45 (prototype 0.30);
  - short dev, whole extractions: misreads caught ≥ 50.0 and number fields flagged ≤ 4.2 (prototype 66.21 and 4.03);
  - default reports byte-identical everywhere;
  - per-extraction p50 with rows on within +10% of phase 1's.
- **Falsifier.** Revert if a limit fails, or if the target is missed after the budget.
- **Iteration budget.** Three attempts, with these levers in order:
  - whether string anchors vote;
  - the block's end;
  - whole numbers under 100.

### Proposed scorecard entries (for the main session; `scorecard.py` not edited)

```python
# METRICS: round 19. ExtractBench medium and long dev (benchmarks/extractbench_long_suite.py; whole extractions)
"extractbench_long_dev.gold_flagged": (False, 0.2),             # 2.21 at 1254a88 (181,345 fields)
"extractbench_long_dev.corrupt_caught": (True, 1.0),            # 39.89 (substring 43.57)
"extractbench_long_dev.number_corrupt_caught": (True, 1.0),     # 41.66 (substring 33.70)
"extractbench_long_dev.macro_gold_flagged": (False, 0.5),       # 5.12 (each of 44 documents once)
"extractbench_long_dev.rows_shift_caught": (True, 2.0),         # 0.00 (rows=True once it exists; substring 0.00)
"extractbench_long_dev.rows_number_gold_flagged": (False, 0.1), # 0.03 (rows=True once it exists)
# speed group
"speed.extraction_long_largest_s": (False, 15.0),               # 222.3 s at 1254a88 (three largest dev extractions, one pass)

# LATER_TARGETS: round 19, committed before any change (docs/loop/round-19-review.md, section 8). Limits: agent
# groups identical; before_call p50 within +3% of 1254a88; ground p50 within +3% on RAGTruth, RAGBench, ten
# domains, HaluBench and MultiHiertt, interleaved. Phase 1: every report byte-identical. Phase 2: corrupt_caught
# >= 39.4; extractbench_dev.gold_flagged <= 3.6. Phase 3 (rows=True): rows_number_gold_flagged <= 0.45; default
# reports identical. Stop the loop after round 19 unless a held bar fails.
("speed.extraction_long_largest_s", 19, 222.3, 45.0),              # phase 1: a fifth of 1254a88
("extractbench_long_dev.gold_flagged", 19, 2.21, 0.50),           # phase 2: leading zeros (a ceiling)
("extractbench_long_dev.rows_shift_caught", 19, 0.00, 40.0),      # phase 3: the row (opt-in)
```

## 9. Held split and bars (commit with phase 0; read once, after the last phase)

**ExtractBench medium and long held:** the first byte of sha256(id) is odd, no perception tag, the exam's text floor. That is 33 medium and 10 long documents before the floor, counted by id and tag only; their text was extracted with the rest, never inspected or scored.

Run once at 1254a88 for context, in a worktree with phase 1's caches applied, since those are proven identical. Then run once on the round's last commit.

| # | Measure (held) | Bar | Prediction | Falsifies |
|---|---|---|---|---|
| H1 | `gold_flagged`, default | ≤ 0.75, and below 1254a88's held value | 0.3 | that phase 2 transfers |
| H2 | `corrupt_caught`, default | ≥ 1254a88's held value − 0.5 | −0.0 | that phase 2 hides no corruption |
| H3 | `rows_shift_caught`, `rows=True` | ≥ 35.0 | 45 | that the row check transfers |
| H4 | number fields' `gold_flagged`, `rows=True` minus default | ≤ 0.50 | +0.3 | that it stays quiet |
| H5 | the three largest held extractions, total seconds, phase 1 against 1254a88 | ≤ 0.25× | 0.1× | that the caches transfer |
| H6 | numbers caught minus substring's, default | > 0 | +8 | that figured beats `in` on numbers in long documents |

Report the substring baseline and the per-document macro in the same table. The held split is then spent.

## 10. Needs the owner (each with my recommended default)

- **Stop the loop after round 19.** Default: **yes**, unless a held bar fails. Then integrations: a LangExtract and Instructor post-validator, promptfoo, Opik and Phoenix adapters.
- **Phase 3 opt-in.** Default: **opt-in** (`rows=True`), by the loop's rule. Turn it on by default for structured answers only if H4 holds, in a later release.
- **The phase-2 fix in the text path only.** Default: **yes.** Tool arguments keep their exact rules. A zero-padded ID passed to a tool is already matched as a string there.
- **The new group's baseline taken with phase 1's caches.** Default: **accept.** They are proven byte-identical on every dev report, and the uncached run takes about four minutes on three documents.
- **ExtractBench medium and long licence** (Apache-2.0). Default: **fine for evaluation.** Vectors are written by hand.
- **README.** Default: **say** that a whole extraction of a long document is fast only from phase 1 on, and that rows are opt-in.

## 11. Files

| File | What it is |
|---|---|
| `docs/loop/round-19-review.md` | This file |
| `docs/loop/round-19-exam.md` | The exam: source, revision, sha256, licence, scope, splits, measures, baseline, targets |
| `benchmarks/extractbench_long_suite.py` | Reader and scorer, whole extractions: dev by default, `--held` (not run), `--parse-only`, `--jobs` |
| `benchmarks/round19_candidates.py` | Prototypes `zeros`, `fastsupport`, `rows`, `rows_s`, `rows2`, `label`; modes `diff`, `card`, `extract`, `long` (`--short`), `speed`, `speed_extraction` |
| `benchmarks/results/round19_dev.json` | Every dev number in this review |
| `benchmarks/data/extractbench/` (git-ignored) | Adds `raw/docs/medium/`, `raw/docs/long/`, `text/medium_text.json`, `text/long_text.json`, `MANIFEST_medium_long.sha256` |
