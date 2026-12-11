# Round 18 review

An independent review after round 17, on two fresh exams:
- **MultiHiertt's annual-report prose against its year tables.** This is the label-free measure of binding that round 17 could not find.
- **ExtractBench.** The loop's first structured-extraction pipeline.

**Verdict: go, for one round of three phases, then stop the loop** unless a held bar fails. Round 17's reviewer judged that the deterministic gains left were narrow. On data, the next gains are reach, not accuracy. Fresh data shows two pipelines that real users run where figured today does nothing, or does worse than a substring check:
- **Binding never reads a markdown or HTML table.** That is what every document parser hands a RAG pipeline. On report prose with the same tables, wrong-year picks caught fall from 53.05% (JSON rows) to **0.00%** (markdown or HTML). Reading those tables restores 53.05% and adds no false alarm beyond JSON's.
- **On structured extraction, figured at HEAD loses to a substring check on numbers.** It catches 29.18% of changed digits against substring's 53.81%. A per-field rule catches 58.01% of numbers and 65.37% of all leaves, at 3.94% of correct leaves flagged, against substring's 7.20%.
- **Binding's precision problem is smaller than feared, and it has a different cause.**
  - On 21,268 sentences of companies' own prose, binding fires on 0.55%. All 40 findings I read are false.
  - 25 of the 40 are coincidental cells, not the reader gaps round 16 named.
  - The one fix that holds its catches (the side of a comparison a number stands on) cuts the rate to 0.42%.

Housekeeping:
- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed, no tracked file was modified, and nothing was committed.
- **Files written:**
  - `benchmarks/multihiertt_suite.py`;
  - `benchmarks/extractbench_suite.py`;
  - `benchmarks/round18_candidates.py`;
  - `benchmarks/results/round18_dev.json`;
  - `docs/loop/round-18-exam.md`;
  - this file.
- **Data**, both git-ignored, every sha256 in the exam doc:
  - MultiHiertt at `f18473da`: `benchmarks/data/multihiertt/`;
  - ExtractBench at `1a4a8f34`: `benchmarks/data/extractbench/`.

  Held splits were fixed before any score was read, and neither was scored.
- **Scratch:** `/private/tmp/claude-501/s/750094035099/scratchpad/review18/`.
  - Every script that read downloaded data ran with `python -I`.
  - PDF text was extracted with pypdf in the separate scratch venv.
- **Competition:** one survey sub-agent read PyPI, npm, GitHub, Hugging Face and arXiv on 2026-12-11. Figures are self-reported unless marked.

## 0. Five things to read first

1. **Binding is blind to markdown and HTML tables.**
   - `binding._rows` reads only JSON-row tables (`[["", "2019", ...]]`) and lists of records. Docling, Unstructured, LlamaParse, Azure DI and most RAG loaders emit markdown or HTML.
   - Same 311 wrong-year cases, same tables:

     | Table format | Caught at HEAD | With the prototype reader (phase 1) |
     |---|---|---|
     | JSON rows | 53.05% | 53.05% |
     | markdown | **0.00%** | 53.05% |
     | HTML | **0.00%** | 53.05% |

   - The prototype adds no false alarm beyond JSON's (0.55%), and RAGBench's frozen set is unchanged (66.62 / 0.29).
2. **On extraction, figured loses to `in` on numbers.** On ExtractBench dev (58 documents, 18,237 expected leaves), grounding each leaf as "field: value" catches 29.18% of one-digit changes, where a substring check catches 53.81%.
   - **Why.** `ground` treats counts up to 100 as prose and matches at the precision written. A JSON field is never prose.
   - **The per-field prototype (phase 3).** Numbers by figured's own number reader, strings by the extractive rule. It catches 58.01% of numbers and 65.37% of all leaves, and flags 3.94% of correct leaves, half of substring's 7.20%.
3. **Binding's false alarms on real prose are rare, nearly all false, and mostly coincidence.**
   - **Rate.** On 21,268 fresh prose sentences, 117 `contradicted` findings (0.55%).
   - **I read 40.** None is a report error (one uncertain):
     - 25 are a coincidental cell: another row holds "$10 million" under another year;
     - 11 are comparison order ("$545 million increased $7 million from $538 million for 2017");
     - 3 are not a value or not its year;
     - 1 is a direction word misread.
   - **Fixes.** Round 16's "row named by the answer's words" fix costs 13 points of RAGBench catches (66.62 → 53.58). The comparison-side fix (phase 2) takes 0.55 → 0.42 for 1 point of catches.
4. **The wrong-year catch rate on fresh prose is 53%, not the 65 to 67% of RAGBench's frozen sets.** Measured on cases no version of figured chose. The misses are amounts the sentence states in another scale ("$2.3 billion" against a table in millions) or ties to a year through a phrase binding does not read ("for the year ended December 31, 2012").
5. **The competition moved toward extraction grounding and deterministic tool gates, not toward numbers.**
   - **Extraction.** ExtractBench (Apache-2.0) scores value-plus-citation grounding. LangExtract returns character offsets.
   - **Tool gates.** RSOS (2026-12-05, self-reported) is a deterministic "arguments must come from the user or a planned read" gate, the nearest thing yet to `before_call`.
   - **Numbers.** Nobody ships recomputed arithmetic, wrong-year detection, or format-aware number grounding of JSON fields without a model.

## 1. What figured is worth now (my runs at 9d162d0)

| Entry point | Measured | My reading |
|---|---|---|
| `before_call` | Scorecard rerun (section 11): every agent metric the same as round 17 | Still the most defensible piece |
| `ground`, values in prose | RAGTruth, RAGBench, ten domains, HaluBench: unchanged from round 17 (scorecard) | Precise and narrow |
| `ground`, wrong-year binding | MultiHiertt dev, fresh prose: caught 53.05 (JSON tables), **0.00** (markdown, HTML); false alarms on correct prose 0.55% | Real, but only on a table format few pipelines use |
| `ground` on extraction (no API; "field: value") | ExtractBench dev: numbers caught 29.18 at 3.35 flagged; substring 53.81 at 3.67 | Worse than a substring check on numbers |
| `ground` speed | p50 2,035 µs on MultiHiertt prose against markdown tables; 2,232 µs on RAGBench dev (interleaved, timed alone) | The README says "about a millisecond for an answer". With finance tables it is about two |

The full scorecard (`scorecard.py --round 99 --compare 17`) reproduces round 17 on all 145 accuracy and invariant metrics (section 11).

**Net worth.**
- The agent gate and the arithmetic check are unchanged and unique.
- The text side does what it claims on the inputs it reads.
- It does not read the two most common inputs outside chat RAG: tables as parsers emit them, and JSON extractions.

## 2. Competition, December 2026

Survey sub-agent, 2026-12-11. "self" means the tool's authors report the figure; "unverified" means it was seen only in a snippet.

| Tool (version, date) | Model at runtime | Published numbers |
|---|---|---|
| RAGAS 0.4.4 (2026-11-14) | LLM | HaluBench 66.9 overall (Lynx paper, 3rd); RAGBench AUROC about 0.60 (Galileo paper) |
| TruLens 2.17.1 (2026-12-10) | LLM | RAGBench AUROC about 0.59 |
| DeepEval 4.3.7, Opik 2.4.15, Phoenix 22.3.0, openevals 0.2.6, promptfoo 0.127.0 | LLM rubrics plus string asserts | none |
| HHEM-2.1-Open (0.1B) | classifier | AggreFact-SOTA BAcc 76.55; RAGTruth-QA 74.28 (self) |
| LettuceDetect 0.2.3 | token classifier | RAGTruth example F1 79.22 (self) |
| LLM-AggreFact leaderboard (gated, CC-BY-ND) | 0.4B to 27B | Best 79.5 average BAcc (closed entries); Bespoke-MiniCheck-7B 77.4; GPT-4o 75.9; FactCG-DeBERTa-L (0.4B) 75.6 |
| Lynx (retired) | 8B/70B | HaluBench 87.4 (70B), self |
| Granite Guardian 3.3 | 8B | AggreFact 76.5 |
| Galileo Luna-2 | 440M | "0.95 F1" (unverified) |
| Azure groundedness | hosted | none; retirement notice (unverified) |
| AWS Automated Reasoning | hosted | "up to 99%" (marketing, self) |

**Extraction and citations, the gap this review targets.**
- **Schema validators** (Outlines 1.3.3, Pydantic AI, BAML 0.226.3, OpenAI structured outputs) validate shape, not values.
- **Instructor 1.18.0** fuzzy-matches quoted citations.
- **LangExtract 1.7.2** (2026-11-07) maps each extraction to character offsets, or `None` if it cannot find one: a span check.
- **Guardrails' `provenance_*`** validators use embeddings or an LLM.
- **ExtractBench's leaderboard** (self): LlamaExtract Agentic Plus value F1 97.93, word-level grounding F1 86.46. A snippet of the paper gives lower grounding figures (unverified). None of these checks a value deterministically against the document's own number formats.

**Deterministic numbers.**
- **PCN** (`@pcn-js/core` 0.1.3) needs the model to tag numbers, and has no arithmetic or units.
- **ClaimTrace** (an MCP server) matches numbers to sources. On 31 claims it missed 3 of 13 wrong numbers (self). It does not recompute.
- **FinGround** (arXiv 2604.23588, no code) says detectors miss 43% of computation errors.
- **New benchmarks in figured's lane:**
  - FinVerBench (2605.29586): arithmetic, year-over-year and magnitude perturbations; 9 of 14 LLMs had 95 to 100% false positives on clean statements; licence unstated;
  - NumTrace (2610.34887): "right number, wrong account" is most failing claims; release unstated.

  Both are candidates for a later exam once their data is public.

**Agent security.**
- **RSOS** (HF forum, 2026-12-05): a deterministic rule that identifiers must come from the user or a planned read; 0 of 1,174 predicted-unreachable cells hit on AgentDojo (self).
- **Agent-Sentry** (2603.22868): provenance plus allowlist plus an LLM judge; 94.3% of injections blocked, 95.1% of benign runs allowed (self).
- **Progent:** attack success 39.9% to 1.0% (self). On a 7B model an independent run measured 25.8% to 4.2%, with utility under attack 45.2 to 27.1 (3rd party).
- **None of them** reports a latency near `before_call`'s 25 µs.

**Nobody else ships, deterministically:**
- recomputed written arithmetic;
- wrong-year detection;
- argument provenance with field-versus-prose severity;
- the same verdicts in two languages.

After this round, it would add: format-aware value grounding of JSON extractions, with a citation per field.

## 3. figured's secret sauce, stated so a benchmark can check it

1. **A number in the answer is checked under the year it is given, whatever format the table comes in.** After phase 1: MultiHiertt held, wrong-year picks caught at least 40% in markdown and HTML, with no more false alarms than JSON's. Check: `multihiertt_suite.py --held`.
2. **Every value of an extraction is grounded in the document, with figured's own reading of number formats.** After phase 3: ExtractBench held, at least 55% of corrupted leaves caught at no more than 5% of correct leaves flagged, and more number corruptions caught than a substring check. Check: `extractbench_suite.py --held`.
3. **Written arithmetic is recomputed** (RAGBench held, round 15): 99.5% of 7%-off results caught.
4. **Every tool argument's origin in about 25 µs.** AgentDojo: 77.7% of successful injections' harmful calls blocked, 5.9% of benign runs blocked.
5. **The same report in Python and TypeScript,** on every dev answer.

A claim figured must **not** make: that a `contradicted` finding on prose is usually right. On companies' own prose it is nearly always wrong (40 of 40 read). Its value is its rarity (0.4 to 0.6% of sentences) and the catches on real wrong picks.

## 4. Where I disagree with earlier rounds

- **Round 17: "binding's reader fixes need fresh data with year tables; none was found."**
  - Such data exists: MultiHiertt's prose and tables (MIT, not gated, 2,093 pages for dev).
  - Original FinQA, TAT-QA and ConvFinQA do not qualify. RAGBench's FinQA and TAT-QA splits, at 2 responses per question, cover the original train, dev and test sets in full: 12,502 + 1,766 + 2,294 = 2 × (6,251 + 883 + 1,147). ConvFinQA reuses FinQA's pages.
- **Round 16's four reader fixes are the wrong priority.** On fresh prose:
  - fiscal-year naming causes 1 false alarm in 40, and "(2018: X)" causes none;
  - coincidental cells cause 25;
  - the "row named by the answer's words" fix costs 13 points of RAGBench catches;
  - the defect that matters is reach: markdown and HTML tables.
- **Round 17: "stop the loop, the remaining gains are narrow."** True of accuracy on the benchmarks the loop had. False of reach:
  - a 0 → 53 gain on the table formats parsers emit;
  - a 29 → 58 gain on extraction numbers.

  Both are on label-free measures that no version of figured chose.
- **README: "about a millisecond for an answer".** On finance answers with tables, p50 is about 2 ms (2,035 to 2,232 µs, interleaved). Say so.
- **"The best model-free checker of numbers in prose"** stands. "Of values" does not, until extraction is served: today a substring check beats it there.

## 5. What competitors have that figured lacks, and feasibility without a model

| Gap | Who has it | Feasible here? | Measured (dev) |
|---|---|---|---|
| Ground a JSON extraction field by field, with a citation per field | LangExtract (offsets), Instructor (quotes), ExtractBench's graders, Guardrails provenance (model) | **Yes** (phase 3) | ExtractBench all leaves caught 31.80 → 65.37; numbers 29.18 → 58.01 (substring 53.81) |
| Read tables as parsers emit them (markdown, HTML) | Every LLM judge, implicitly | **Yes** (phase 1) | wrong-year caught, markdown 0.00 → 53.05 |
| Bind an extracted value to its field's label in the document ("Recourse ... $22,027") | ExtractBench's box grounding (model systems) | **Partly**: label proximity in text, as binding does for years. Not prototyped; the next step after phase 3 | Leaf rule misses 42% of digit changes, because the changed number appears elsewhere in a dense form |
| Claim-level verdicts on summaries (AggreFact) | MiniCheck, HHEM, judges | **No** at judge level. LLM-AggreFact is gated, so not taken | |
| Yes/no and negation | NLI, judges | No | round 17: coin |
| Year-over-year and magnitude perturbations in statements | FinVerBench (paper) | Already partly shipped (direction, binding, arithmetic). Exam when the data is public | |
| A deterministic "planned read" tool gate | RSOS (forum post) | Shipped in spirit (`source_rules`, the contact lookup). No new agent data is unspent; no phase | |

## 6. What would take figured to the next level

1. **Read what pipelines actually pass** (phase 1). Tables come as markdown and HTML; a check that reads only JSON rows is a demo.
2. **Serve extraction** (phase 3). It is the largest LLM pipeline that has no deterministic value check:
   - `ground(answer_object, sources)` grounds each scalar of a JSON object, numbers by figured's reader and strings by the extractive rule;
   - it reports the field path and a citation per field.

   Then field-label binding (a value must stand near its field's label) is to forms what year binding is to tables. That is the step that would beat substring checks clearly, not by 4 points.
3. **Positioning.**
   - Say "values, arithmetic, provenance; tables in any format; JSON extractions".
   - Always print a substring baseline next to any comparison.
   - Fix the README's speed line.
4. **Then stop the loop** and move to integrations, as round 17 said: promptfoo, Opik and Phoenix adapters, a LangExtract or Instructor post-validator, and the playground.

## 7. Candidates measured on dev data

All are in `benchmarks/round18_candidates.py`; every number is in `benchmarks/results/round18_dev.json`.

### 7.1 `tables`: binding reads markdown and HTML tables (phase 1)

**Rule.** `binding._rows` also reads:
- a run of two or more `| a | b |` lines, separator rows skipped;
- `<table>` markup: `<tr>` rows of `<td>` or `<th>` cells, with tags stripped and entities unescaped.

Year columns, cells and every later step are binding's own.

| MultiHiertt dev (311 cases, 21,268 prose units) | HEAD caught / originals / prose contradicted | `tables` |
|---|---|---|
| json | 53.05 / 0.00 / 0.55 | 53.05 / 0.00 / 0.55 (identical) |
| markdown | 0.00 / 0.00 / 0.01 | **53.05 / 0.00 / 0.55** |
| html | 0.00 / 0.00 / 0.01 | **53.05 / 0.00 / 0.55** |
| RAGBench frozen wrong-year set, dev | 66.62 / 0.29 | 66.62 / 0.29 |

- **Substring baseline:** 0.00 by construction.
- **Speed** (p50, interleaved, 1,500 answers each, timed alone):
  - RAGBench dev 2,232 → 2,271 µs (+1.8%; its tables are JSON, so the extra cost is the scan for `|` and `<t`);
  - MultiHiertt markdown 2,035 → 2,267 µs (+11.4%: binding now does work it used to skip).

  The prototype runs regexes over every source on every call. A build should test `|` and `<table` once per source, and cache.

### 7.2 Precision: binding's reader fixes (phase 2: `side`)

Prototype findings are post-filtered from `binding.misbound`.

| Variant | Prose contradicted (json) | Wrong-year caught | RAGBench `bind_caught` / originals |
|---|---|---|---|
| HEAD | 0.55 | 53.05 | 66.62 / 0.29 |
| `cue`: in a comparing sentence, bind only by a cue against the number | 0.33 | 24.12 | 62.81 / 0.29 |
| **`side`: in a comparing sentence, no bind across "from / compared / than / vs / prior" to a year on the other side, unless cued** | **0.42** | **52.09** | **65.68 / 0.29** |
| `clause`: the row label must share a word with the number's clause (round 16's fourth fix) | 0.49 | 52.09 | 53.58 / 0.24 |
| `small`: never bind a whole number under 100 | 0.54 | 52.41 | 66.45 / 0.29 |
| `side+clause` | 0.40 | 51.13 | 52.64 / 0.24 |
| `cue+clause+small` | 0.31 | 23.79 | 49.72 / 0.24 |

- `side` removes 28 of 117 false alarms for 3 of 311 catches, and costs RAGBench 0.94 points.
- The rest is coincidence. A rule that removes coincidences without removing catches needs row identity: the row label named in the sentence. `clause` tried that, and it costs RAGBench's answers, which name rows loosely.
- I give `side` a phase because it is cheap and its cost is bounded. I give nothing else one.

### 7.3 `json`: grounding a structured extraction (phase 3)

**Rule, per scalar leaf** (`json_leaf`):
- **A number** must equal (relative 1e-9, sign ignored) a number figured's reader finds in the document: "22,027", "$22,027.00" and "(22,027)" all hold 22027. No count is exempt.
- **A string** must pass `ground(value, [document], extractive=True)`: a span, or every word in one sentence, with its values (dates, IDs) sourced.

| ExtractBench dev | HEAD ("field: value") gold / caught | **`json_leaf`** gold / caught | Substring gold / caught |
|---|---|---|---|
| All leaves (18,237; 10,495 corrupted) | 3.61 / 31.80 | **3.94 / 65.37** | 7.20 / 71.49 |
| Numbers (6,478) | 3.35 / 29.18 | **4.00 / 58.01** | 3.67 / 53.81 |
| Strings (11,759; 4,017 corrupted) | 3.75 / 36.02 | 3.90 / 77.25 | 9.14 / 100.00 (by construction) |

**Honest reading.**
- On numbers it beats substring by 4.2 points at 0.33 points more false alarms.
- On strings it flags 2.3 times fewer correct values (3.90 against 9.14), because line breaks and punctuation in the document defeat `in`. It catches fewer swapped values (77 against 100, which is substring's own construction).
- Its value is the API, the per-field citation, and a rule that is never worse than `in` on numbers. It does not detect much more.
- The 42% of number corruptions it misses are digits that appear elsewhere in the document. Field-label binding (section 6) is the fix, and the next round's work.
- **Speed.** Not timed as a phase gate. The leaf rule reads each document's numbers once (cached); a build must report p50 per extraction.

### 7.4 Rejected, or left

| Candidate | Result | Why not |
|---|---|---|
| `cue`, `clause`, `small`, and their combinations | above | Costs catches, here or on RAGBench |
| Original FinQA, TAT-QA or ConvFinQA as fresh data | RAGBench covers all their splits (row counts above) | Spent |
| LLM-AggreFact (summaries, citations, published judge BAcc per dataset) | Gated (auto-approve terms) | The rules forbid accepting gated terms |
| ExtractBench scanned and handwritten documents | Need OCR | Out of scope for a text checker. Say so in the README |
| Agent side | No unspent replayable set found | Round 17's view stands |

## 8. Verdict and plan

**Go, for three phases. Then stop the loop** unless a held bar fails; if one does, the next review decides. Phase 1 is the round's core. If it misses its target after three attempts, revert it, keep phase 3 if met, and stop.

**Rules for all phases:**
- **Agent groups byte-identical:** AgentDojo, tau2 calls, Toucan, AgentDyn, DTap, exams 7 to 9, TraceSafe.
- **Default reports byte-identical on sources with no markdown or HTML table:**
  - RAGTruth, RAGBench (finance and ten domains), HaluBench (with and without `extractive`), tau2 replies;
  - the frozen corruption sets: RAGBench number and result corruptions, and the wrong-year set.

  Phase 2 is the exception: it may change `contradicted` findings within its limits.
- **Python and TypeScript agree** through shared vectors:
  - on every MultiHiertt dev unit in all three formats;
  - on every ExtractBench dev leaf (phase 3);
  - on all RAG and HaluBench dev answers, as in round 17.
- **Speed**, timed alone and interleaved against 9d162d0:
  - `before_call` p50 within +3%;
  - `ground` p50 per phase as stated below.

### Phase 0: the exam

- **Change.** Commit the following before any code change:
  - `multihiertt_suite.py`, `extractbench_suite.py`, `round18_candidates.py`;
  - the exam doc;
  - the scorecard entries below, with groups `multihiertt_dev` and `extractbench_dev`, whose runners call the suites with `jobs`.
- **Check.** HEAD's dev numbers match the exam doc:
  - MultiHiertt 53.05 / 0.00 / 0.55 (json) and 0.00 (markdown, html);
  - ExtractBench HEAD 3.61 / 31.80.

### Phase 1: binding reads markdown and HTML tables

- **Change.** `binding._rows`, in Python and TypeScript, reads pipe tables and `<table>` markup as in 7.1. A table's citation quotes its cell as before.
- **Credited target:** `multihiertt_dev.wrongyear_caught_markdown` ≥ 45.0 (HEAD 0.00, prototype 53.05).
- **Limits:**
  - `prose_contradicted_markdown` ≤ 0.60 (prototype 0.55);
  - HTML caught ≥ 45.0;
  - JSON-format results identical;
  - every default report byte-identical on the sets listed above (none holds a pipe table or `<table>`; the build must confirm this by counting).
- **Speed:**
  - `ground` p50 ≤ +3% on RAGTruth, RAGBench, ten domains and HaluBench;
  - ≤ +15% on MultiHiertt markdown, where binding now runs (prototype +11.4%).
- **Falsifier.** Revert if, after the iteration budget, either holds:
  - the target is below 45.0;
  - `prose_contradicted_markdown` is above 0.60.
- **Iteration budget.** Three attempts, with these levers in order:
  - header detection on rows of markdown dashes or `<th>`;
  - `colspan` handling (expand the cell);
  - a "(in millions)" header row.

  After three misses, revert and stop the loop.

### Phase 2: the side of a comparison

- **Change.** In a sentence with "from", "compared", "than", "versus", "vs", "prior", "previous", "preceding" or "over", a number is not bound by its clause's year when a comparison word stands between the number and every mention of that year, unless a cue is written against the number (7.2 `side`). On by default.
- **Credited target:** `multihiertt_dev.prose_contradicted` (json) ≤ 0.46 (HEAD 0.55, prototype 0.42).
- **Limits:**
  - `wrongyear_caught` (json) ≥ 51.0 (prototype 52.09);
  - RAGBench `bind_caught` ≥ 65.0 (HEAD 66.62, prototype 65.68);
  - `bind_originals_flagged` not higher;
  - everything else byte-identical except `contradicted` findings.
- **Speed.** `ground` p50 ≤ +3% everywhere. The rule runs only on a finding.
- **Falsifier.** Revert if a limit fails, or if the target is missed after the budget.
- **Iteration budget.** Three attempts, with these levers in order:
  - the comparison-word list;
  - whether "over" counts;
  - "the prior year" read as the other year.

### Phase 3: grounding a JSON extraction

- **Change.** `ground(answer, sources)` accepts a dict or list (TypeScript: an object) as the answer.
  - Each non-null, non-boolean scalar is checked by the rule of 7.3: numbers by figured's reader, with no count exempt; strings by the extractive rule.
  - Each check carries its JSON path (`citations()[i]["path"]`) and a citation.
  - A text answer is unchanged.
- **Credited target:** `extractbench_dev.corrupt_caught` (all leaves) ≥ 60.0 (HEAD 31.80, prototype 65.37).
- **Limits:**
  - `gold_flagged` ≤ 4.5 (prototype 3.94);
  - numbers caught ≥ substring's + 2.0 (53.81 + 2 = 55.81; prototype 58.01);
  - the substring baseline is always printed beside it;
  - every text-answer report byte-identical.
- **Speed.** Text `ground` unchanged (+2% at most). Per-extraction p50 is reported against a substring check's, with no gate.
- **Falsifier.** Revert or ship opt-in if:
  - the target is missed after the budget, or `gold_flagged` is above 4.5: revert;
  - numbers are not above substring + 2: ship it as an API without a detection claim, and do not credit it.
- **Iteration budget.** Three attempts, with these levers in order:
  - negative and parenthesised forms, and percentages stored as fractions;
  - a date normalised to ISO against the document's formats;
  - multi-line strings (addresses) joined before the span check.

### Proposed scorecard entries (for the main session; `scorecard.py` not edited)

```python
# METRICS: round 18. MultiHiertt dev (benchmarks/multihiertt_suite.py; train and dev files, fresh prose only)
"multihiertt_dev.wrongyear_caught_json": (True, 2.0),        # 53.05 at 9d162d0 (311 cases)
"multihiertt_dev.wrongyear_caught_markdown": (True, 2.0),    # 0.00
"multihiertt_dev.wrongyear_caught_html": (True, 2.0),        # 0.00
"multihiertt_dev.wrongyear_originals": (False, 0.5),         # 0.00
"multihiertt_dev.prose_contradicted": (False, 0.05),         # 0.55 (json; 21,268 sentences)
"multihiertt_dev.prose_contradicted_markdown": (False, 0.05),  # 0.01
# ExtractBench dev (benchmarks/extractbench_suite.py; short split, text layer, no perception tag)
"extractbench_dev.gold_flagged": (False, 0.5),               # 3.61 (HEAD: "field: value")
"extractbench_dev.corrupt_caught": (True, 2.0),              # 31.80
"extractbench_dev.number_corrupt_caught": (True, 2.0),       # 29.18 (substring 53.81)
# speed group
"speed.ground_multihiertt_p50_us": (False, 10.0),            # about 2,035 µs (markdown tables)

# LATER_TARGETS: round 18, committed before any change (docs/loop/round-18-review.md, section 8). Limits: agent
# groups identical; before_call p50 within +3% of 9d162d0; ground p50 within +3% on RAGTruth, RAGBench, ten
# domains and HaluBench, interleaved. Phase 1: prose_contradicted_markdown <= 0.60; reports on sets without
# markdown or HTML tables byte-identical. Phase 2: wrongyear_caught_json >= 51.0; RAGBench bind_caught >= 65.0.
# Phase 3: gold_flagged <= 4.5; numbers caught >= substring + 2.0. Stop the loop after round 18 unless a held bar fails.
("multihiertt_dev.wrongyear_caught_markdown", 18, 0.00, 45.0),   # phase 1: tables as parsers emit them
("multihiertt_dev.prose_contradicted", 18, 0.55, 0.46),          # phase 2 (a ceiling)
("extractbench_dev.corrupt_caught", 18, 31.80, 60.0),            # phase 3: JSON extractions
```

## 9. Held split and bars (commit with phase 0; read once, after the last phase)

**MultiHiertt held:** `test.json`, 419 pages, with fresh prose only. **ExtractBench held:** short documents with an odd first byte of sha256(id), text layer, no perception tag: 54 documents. Neither was scored or counted for this review. Run both once at 9d162d0 in a worktree, for context, and once on the round's last commit.

| # | Measure (held) | Bar | Prediction | Falsifies |
|---|---|---|---|---|
| H1 | MultiHiertt `wrongyear_caught`, markdown | ≥ 40.0 | 50 | that reading markdown tables transfers |
| H2 | MultiHiertt `prose_contradicted`, markdown | ≤ 9d162d0's JSON held value + 0.10 | +0.0 | that the new tables add no false alarm |
| H3 | MultiHiertt `prose_contradicted`, json | ≤ 9d162d0's held value − 0.05 | −0.12 | phase 2 |
| H4 | MultiHiertt `wrongyear_caught`, json | ≥ 9d162d0's held value − 3.0 | −1 | that phase 2 does not hide real wrong picks |
| H5 | ExtractBench `corrupt_caught`, all leaves | ≥ 55.0 | 63 | that per-field grounding transfers |
| H6 | ExtractBench `gold_flagged`, and numbers caught minus substring's | ≤ 5.0, and > 0 | 4.0, +4 | that it stays quiet on correct extractions and beats `in` on numbers |

Report the substring baseline in the same table. Both held splits are then spent.

## 10. Needs the owner (each with my recommended default)

- **Stop the loop after round 18.** Default: **yes**, unless a held bar fails. After it, the gains are integrations (promptfoo, Opik, Phoenix, LangExtract and Instructor post-validators) and field-label binding as a product feature, not loop rounds.
- **Phase 1 on by default.** Default: **yes**. It lets binding read tables it already reads in JSON, and adds no false alarm beyond JSON's.
- **Phase 3's API shape.** Default: **`ground()` accepts a dict or list as the answer**, rather than a new function, with a `path` on each citation. A new name is the alternative if the owner wants text `ground` untouched in signature.
- **Counts up to 100 checked inside JSON fields.** Default: **yes.** A field's value is never prose. Text answers keep the current rule.
- **ExtractBench and MultiHiertt licences** (Apache-2.0, MIT). Default: **fine for evaluation**. Vectors are written by hand, not copied.
- **MultiHiertt's page overlap with FinQA's reports.** Default: **accept**, with the sentence-level exclusion. Its tables may overlap pages rounds 15 and 16 read; no round scored this prose.
- **The README speed line** ("about a millisecond for an answer"). Default: **change** it to "one to two milliseconds with tables", from the scorecard's own speed group.
- **LLM-AggreFact.** Default: **skip**. It is gated, and it is a judge's benchmark, not figured's.

## 11. Files

| File | What it is |
|---|---|
| `docs/loop/round-18-review.md` | This file |
| `docs/loop/round-18-exam.md` | Both exams: source, revision, sha256, licence, splits, measures, baseline, targets |
| `benchmarks/multihiertt_suite.py` | Reader and scorer: dev by default, `--held` (not run), `--fmt`, `--parse-only`, `--jobs` |
| `benchmarks/extractbench_suite.py` | Reader and scorer: dev by default, `--held` (not run), `--parse-only`, `--jobs` |
| `benchmarks/round18_candidates.py` | Prototypes: modes `tables`, `precision` (`--variants`), `json`, `speed` |
| `benchmarks/results/round18_dev.json` | Every dev number in this review, with the audit tally |
| `benchmarks/data/multihiertt/` (git-ignored) | `raw/train.json`, `raw/dev.json`, `raw/test.json`, `raw/README.md` |
| `benchmarks/data/extractbench/` (git-ignored) | `raw/short.jsonl` (also `medium.jsonl`, `long.jsonl`, `README.md`, `eval.yaml`, not used), `raw/docs/short/*.pdf`, `text/short_text.json`, `MANIFEST.sha256` |

**Scorecard at 9d162d0 against round 17** (`--round 99 --compare 17`; `round-99.json` deleted afterwards):
- All 145 accuracy and invariant metrics are the same as round 17.
- All 7 speed metrics read "worse" (for example `before_call` p50 40.6 µs). The card ran while my candidate runs and the interleaved speed timing were using the cores. That is contention, not the code, which is round 17's.
- The card's verdict is NOT IMPROVED, as it must be on unchanged code.
- The speed numbers in sections 1 and 7 come from the separate timing, run alone.
