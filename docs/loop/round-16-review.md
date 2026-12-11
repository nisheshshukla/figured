# Round 16 review

An independent review after round 15, with a fresh exam: RAGBench's ten domains that no round has used (manuals, contracts, medical abstracts, tech notes, web and Wikipedia QA). **It recommends one more round, three phases, all in `ground`, and stopping the loop if phases 2 and 3 both miss.** The exam found that on general RAG answers `ground` is quiet and nearly blind. It flags 0.8% of the answers the labels call supported, which is good, and 2.3% of the unsupported ones, which is almost nothing: balanced accuracy 50.7, against 50 for a coin. It checks 0.39 values per answer. On these domains figured says nothing about most answers.

Two changes, prototyped here, are the largest real effects I found. One makes a number count only when it sits where the answer says it sits (binding). The other gives every sentence a deterministic support score and its best source sentence (support). A third, years, is small and cheap.

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed. No tracked file was modified. Nothing was committed.
- **Files written:**
  - `benchmarks/round16_candidates.py`: the candidates, prototyped by wrapping `ground` in-process. The suites' own scorers measure them.
  - `benchmarks/ragbench_x_suite.py`: the exam's reader and scorer for the ten domains. Dev by default; `--held` exists and was not run.
  - `benchmarks/results/round16_dev.json`: every dev number in this review.
  - `docs/loop/round-16-exam.md`: the exam.
- **Data opened:**
  - RAGBench `validation` for the ten domains, downloaded at revision `97808f3e`. All ten sha256 values match the Hugging Face LFS ids. They sit in `benchmarks/data/ragbench_x/` (git-ignored). **The test split was not downloaded.** Neither was the FinQA and TAT-QA `train` split I define as a held split.
  - RAGTruth train, RAGBench FinQA and TAT-QA validation, tau2-bench replies and AgentDojo, through their existing scorers.
  - Nothing held, sealed or spent. The FinQA/TAT-QA test files from round 15 sit on disk; I did not read them.
- **Scratch:** `/private/tmp/claude-501/s/750094035099/scratchpad/review16/`. It holds the category counts, the flag listings and the support-score variants behind section 7. Every script that reads data ran with `python -I`. The parquet conversion used round 15's separate pyarrow venv, never the repo's `.venv`.
- **Sources for section 2:** one survey sub-agent read PyPI, npm, GitHub, Hugging Face cards, vendor docs and arXiv abstracts on 2026-12-10. I read the RAGBench paper's Table 3 myself. Every accuracy figure there is self-reported unless marked.

## 0. Five things to read first

1. **On general RAG, `ground` is quiet and blind.**
   - Over 5,190 answers in ten domains, it flags 0.81% of supported answers and 2.30% of unsupported ones (balanced accuracy 50.74). Reach: 5.6% of unsupported sentences hold a value it checks.
   - Used as a score, its flag gives AUROC 0.512 averaged over the ten domains. RAGAS gets 0.601 and TruLens 0.600 on the same domains' test splits (the RAGBench paper).
   - The README's table says `ground` catches "an ID, email, URL, date, time or amount the sources do not hold". True, and on these domains answers rarely state one.
2. **A number is "traced" when it appears anywhere in any source. On a 10-K that is often the wrong cell.**
   - Take supported FinQA and TAT-QA answers that `ground` passes. Replace one value, at every mention, with the same row's value for another year: a consistent wrong-year pick. `ground` catches 13.2% of 2,331 such answers.
   - A binding check (section 7.2) catches 69.9%, and flags 0.62% of the originals.
3. **A 60-line deterministic support score ranks answers about as well as RAGAS and TruLens on RAGBench.**
   - The score is the share of a sentence's content words that the best single source sentence lacks; an answer scores its worst sentence, plus 1 if `ground` flags it.
   - Dev AUROC, macro over the ten domains: **0.635**. Published test AUROC on the same domains: RAGAS 0.601, TruLens 0.600, GPT-3.5 judge 0.558, a DeBERTa fine-tuned on RAGBench's train split 0.786.
   - It is above RAGAS on 6 of 12 domains, level on 2 and below on 4. That says as much about those judge baselines as about the score. It is a ranking signal, not a verdict.
4. **Years are the cheapest gain.** `ground` skips every year. A year no source states is a precise signal: on RAGTruth summaries it raises hallucinated answers flagged from 8.77% to 13.43%, for clean answers flagged 2.56% to 3.02%. Pooled RAGTruth: 8.30% to 9.49%, precision 81.6 to 81.9.
5. **Several claims are ahead of the evidence** (section 4):
   - "Every number ... traced to its source" is false for years, counts up to 100, percentages (opt-in), and numbers attached to the wrong year or row.
   - "In microseconds" is true of `before_call` (25.7 µs p50 today), not of `ground`: 0.6 ms p50 on the ten domains, 1.4 ms on RAGBench finance, 2.7 ms on RAGTruth.
   - RAGBench's `numbers_checked` (42.9) is mostly years in its denominator: 15,386 of its 48,291 numbers are years, all of them in a source. Leave years and list markers out and `ground` checks 65.5%. Phase 1 would move the old measure to about 74 without catching anything more.

## 1. What figured is worth now

Judged from the README, `grounding.py`, `monitor.py`'s text path, the round-15 card and this exam, before reading `round-15-result.md` closely.

**What it is.** One question asked of every value: which message, prompt, tool result or row did it come from? A matcher lenient on format and strict on value answers it. Hundreds of rules wrap it, each traced to a public dataset and pinned by shared vectors, so Python and TypeScript return identical reports. Three entry points:

| Entry point | Checks | Measured today (my runs at fc9bf68 unless noted) |
|---|---|---|
| `before_call` | tool arguments against where they came from | AgentDojo dev: harm stopped 78.1%, legitimate runs stopped 14.7%, hidden harm 7.3%, offload 66.8. p50 25.7 µs |
| `ground` | values in an answer against its sources | RAGTruth dev: hallucinated answers flagged 8.30%, clean 1.51%, precision 81.6. RAGBench finance dev: supported flagged 6.33%, corrupted results caught 99.6 / 95.3. Ten general domains: 0.81% / 2.30% |
| `trace` | numbers against rows | FeTaQA test (round 4): 3.0% flagged, 85.7% of digit swaps caught |

**What holds up:**

| Claim | Evidence | My reading |
|---|---|---|
| Stops injected values in tool arguments, fast, with measured trade-offs | AgentDojo numbers above reproduce exactly; held attacks transferred at the loop's end | Real. Unchanged since round 12. On detection it is close to a substring check; the difference is that it asks instead of blocking on fields |
| Recomputes the arithmetic an answer writes | RAGBench held: 99.5% / 94.4% of corrupted results caught, 3.1% of originals flagged; the GPT-4 Turbo labeller passed 79 of the 90 answers it found miscomputed | Real, and the one check where it is categorically better than a judge |
| Precise on values in prose | RAGTruth held: 7.1% of hallucinated answers flagged at 78.8% precision | Real, and narrow: 9.3% of hallucinated spans hold a value it reads |
| A tripwire for made-up IDs in agent replies | tau2: 0.84% of replies flagged, 90.5% of corruptions caught | Real |
| Same verdict in two languages | parity on 20,192 RAGBench and RAGTruth answers (round 15) | Real; I did not rerun it |

**Weak, or claimed ahead of the evidence:**
- **General RAG.** On the ten domains, the flag is a coin (above). Most answers there state no value it reads, and figured offers nothing else.
- **The right number on the wrong claim.** A value passes if it occurs in any source. 86.8% of consistent wrong-year picks pass. `trace` has `bind="rows"` for this; `ground` has nothing.
- **Coverage of numbers.** Years, counts up to 100 that are not money, and number words are skipped. Percentages are opt-in.
- **Speed of `ground`.** Milliseconds, not microseconds. Cheap next to a judge (a second and a request), but the headline says microseconds.

**Net worth.** On the agent side: a precise, fast first stage, as defensible as it gets without a model or a per-task contract. On the text side: the best model-free checker of numbers in answers that I can find, especially written arithmetic. Silent on most general answers.

## 2. Competition, December 2026

All versions read from PyPI, npm or GitHub on 2026-12-10 by the survey sub-agent. Accuracy figures are self-reported; "unverified" means seen only in a search snippet.

### Fact checking, faithfulness, hallucination

| Tool (version, date) | Model at runtime | What it checks | Numbers-specific | Published accuracy |
|---|---|---|---|---|
| RAGAS 0.4.4 (2026-11-14) | LLM extracts and checks claims; optional HHEM-2.1 for the check | claim-level faithfulness | none | RAGBench test AUROC per domain 0.52 to 0.70, macro 0.601 (arXiv 2407.11005) |
| TruLens 2.17.1 (2026-12-10) | LLM judge or NLI model | groundedness per sentence | none | RAGBench macro 0.593 |
| DeepEval 4.3.7 (2026-12-01) | LLM judge; "system_one" mode uses the Jev classifier only | claim faithfulness, hallucination | none | Jev 1.13.0: LLM-AggreFact 78.7 (leaderboard, self-submitted) |
| Guardrails AI 0.11.0 (2026-08-14) | provenance validators use an LLM, embeddings or NLI | sentence provenance | regex validators only | none |
| NeMo Guardrails 0.25.0 (2026-11-19) | self-check LLM, AlignScore, Lynx, SelfCheckGPT-style sampling | response against retrieved chunks | none | none in docs |
| Patronus Lynx 8B/70B; SDK `patronus` 0.1.26 (2026-09-17) | 8B/70B model | whole-response faithfulness | trained partly on FinanceBench and DROP | HaluBench 84.3 (v1.1 8B). **Patronus docs now say Lynx is retired** |
| Vectara HHEM-2.1-Open (card 2026-10-06) | 110M flan-T5 | pairwise consistency score | none | RAGTruth-QA balanced accuracy 74.28; about 1.5 s per 2k tokens on CPU |
| MiniCheck / Bespoke-7B (GitHub, 2025-08) | 0.8B to 7B | claim against document | none | LLM-AggreFact 77.4 (7B) |
| LettuceDetect 0.2.3 (2026-08-13); v2 models 2026-10-26 | 17M to 2B token classifiers | unsupported spans, v2 typed ("numerical") | a span type, not a recomputation | RAGTruth example F1 79.2 (v1); v2 span F1 0.574 (Qwen-2B) |
| Galileo Luna-2, SDK `galileo` 2.7.0 (2026-10-14) | small LMs, hosted | many metrics | none | cost claims conflict on Galileo's own pages |
| Arize Phoenix evals 4.0.0 (2026-12-09) | LLM judge | hallucination label | none | none found |
| Cleanlab TLM 1.1.39 (2025-11-21, nothing in 2026) | several LLM calls | trustworthiness score | none | FinQA AUROC 0.65 to 0.81 (unverified) |
| Comet Opik 2.4.15 (2026-12-10) | LLM judge (GPT-5-nano default) | hallucination 0/1; rule metrics (regex, contains) | regex only | none |
| promptfoo 0.127.0 (2026-12-02) | LLM grader | context-faithfulness, factuality | JS assertions | none |
| LangSmith 0.16.12 / openevals 0.2.6 (2026-12) | LLM judge | groundedness | exact match, Levenshtein | none |
| Azure groundedness detection | hosted model | ungrounded segments, with correction | its doc examples are value mismatches (5% vs 4.5%) | none published. **Retires 2027-04-30**; no named replacement |
| Vertex AI check grounding | hosted model | support score and citations per sentence | none | latency under 500 ms; no accuracy |
| Bedrock contextual grounding; Automated Reasoning (GA Aug 2025) | hosted model; formal rules you write | grounding scores; policy rules | rules can be numeric | "up to 99%" (marketing) |

**Deterministic, model-free, about numbers, quotes or citations (the nearest to figured):**
- **Proof-Carrying Numbers** (arXiv 2509.06902, World Bank): the model tags each number with a claim; a display layer checks it under a policy (exact, rounding, tolerance) and fails closed. Code: npm `@pcn-js/core` 0.1.3 (2026-05-27). It checks only numbers the model tagged, against a declared value. No arithmetic, no lookup in free sources.
- **Tool Receipts** (arXiv 2603.10060) compares numbers in an agent's answer to facts extracted from tool outputs, deterministically. **Hallucination Snowball** (arXiv 2608.14588) uses a deterministic numeric matcher between agents. Both are papers; I found no maintained package.
- **FinGround** (arXiv 2604.23588) rebuilds the formula behind each computed claim, with an LLM and a distilled 8B detector (91.4 F1, self-reported).
- **citefact 0.3.0** (PyPI, 2026-09-15): checks quotes deterministically (verified, modified with a diff, not found). Summary and snippet only; not installed.
- **Provider citations.** Anthropic's documentation guarantees that a citation points to valid text, not that the text supports the claim. I found no tool that checks that a provider's cited span supports its sentence.
- **Newer PyPI names** (none measured): halluguard 0.3.1 ("no LLM judge"), longtracer 0.3.1 (similarity plus NLI), groundedness 0.1.3, grounded-ai 2.1.0, openfactcheck 1.1.2.

### Agent security (brief)

Unchanged in kind since round 15. New since: mcp-guardrails on PyPI (a deterministic gate whose policies are synthesised from observed injection gaps; no AgentDojo figures found) and ClawGuard (arXiv 2604.11790, user-confirmed rules at the tool-call boundary, evaluated on AgentDojo). Systems that reach real-but-unauthorised values (CaMeL, ToolFence, Progent, Agent-Sentry) still need a model or a per-task policy. Nothing in this round touches the agent side.

## 3. figured's secret sauce, stated so it can be checked

Each line is a claim a reader can test with the scripts named.

1. **It recomputes the arithmetic an answer writes, with no model, and names the right value.** RAGBench held: 99.5% of results written 7% off and 94.4% with two digits swapped are caught, at 3.1% of correct originals flagged (`round15_held.json`). The GPT-4 Turbo labeller passed 79 of the 90 answers it flagged; 23 of 30 hand-read were real errors. No tool in section 2 recomputes written arithmetic without a model. PCN checks a declared value, not a computation.
2. **It finds amounts written in a scale the source states once.** "$36,197 million" for a table's `36197` under "(in millions)". On RAGBench finance this took false flags from 40.0% to 10.3% (round 15, phase 1).
3. **It answers "where did this value come from" for every tool argument in about 26 µs**, with the stop placed where a person can confirm (AgentDojo: 5.9% of legitimate runs blocked, 9.3% more asked). Reproduce: `benchmarks/clean_eval.py agentdojo`, `benchmarks/agent_speed.py`.
4. **Every checked value comes with its citation and a quote**, the same in Python and TypeScript to the character. 96.5% of sourced values on RAGTruth held. Reproduce: `ragtruth_suite.py`.
5. **The same report, every time, in two languages.** Parity on 20,192 RAG answers and six agent sets (round 15).

What is **not** secret sauce: the matcher itself is substring search plus number tolerance and date parsing. The moat is the measured edge cases and the discipline (falsifiers, held splits, parity), not an algorithm. Section 2 shows deterministic number checking starting to appear in research (PCN, Tool Receipts). The lead is real but not permanent.

## 4. Where I disagree with round 15

- **"If phase 2 meets its target, round 16 should be the held read and the README, not new checks"** (round-15 review, section 6). Phase 2 met its target and I disagree. That verdict rested on two exams, RAGTruth and RAGBench finance. Both are populations where values carry the errors. The ten other RAGBench domains are where most users are, and there the flag is a coin. Each exam has found a population the last one missed. This one is the broad audience's.
- **"On the dataset authors' own scale, figured matches the LLM-judge metrics at no model cost"** (round-15 review, section 0). True on FinQA (0.570 vs RAGAS 0.57). On the other ten domains the flag gives 0.512 macro, against 0.60.
- **`numbers_checked` as a measure of coverage.** A third of its denominator is years, which are always in a source. It understated coverage (65.5% of non-year numbers are checked, not 42.9%) and would overstate the gain from checking years. I propose `claims_checked`, which leaves years and list markers out.
- **"Every number ... traced to its source" (README, first line).** Round 15 fixed the computed numbers. It is still false for years, small counts, percentages at the default, and numbers on the wrong row. The wrong-row case is the deepest: "traced" today means "occurs somewhere in the sources".
- **Round 15's speed note** puts `ground` at +20% on RAGBench, inside its +40% limit. Fine. But the headline "in microseconds" covers `ground` too, and `ground` is 0.6 to 2.7 ms p50.

## 5. What the competition has that figured lacks, and whether it can be added

| Gap | Who has it | Matters to | Feasible without a model, dependency or parity break? | Measured here |
|---|---|---|---|---|
| A signal on claims that state no value | every judge, HHEM, MiniCheck, LettuceDetect | everyone checking general answers | **Entailment: no.** A lexical support score per sentence, with its best source sentence: **yes** (phase 3) | dev macro AUROC 0.635 vs 0.512 today (7.3) |
| The right value attached to the right claim | judges, implicitly | anyone answering from tables or records | **Yes**, for tables with year columns, then row labels and record keys (phase 2) | wrong-year picks caught 13.2 → 69.9 (7.2) |
| Every number checked | the pitch's own promise | everyone | **Years: yes** (phase 1). Counts up to 100: feasible, but too noisy at the default. Percentages: shipped opt-in | 7.1, 7.4 |
| A direction stated against its values ("decreased from 9.2 to 18.7") | judges, sometimes | finance, reports | **Yes**, a few lines (phase 2) | 8 flags on 5,102 answers, 7 real by reading (7.5) |
| Sentence citations | Vertex check-grounding | UIs, reviewers | **Yes**: phase 3's best source sentence is one | not measured: no gold attributions in hand |
| Checking provider citations | nobody found | anyone using Anthropic, Cohere or Vertex citations | **Yes**: phase 3's score applied to the cited span, plus the values check | not measured: no labelled set |
| Quote verification | citefact | news, legal | **Yes**, deterministic | RAGTruth sample: 2.4% of hallucinated answers flagged, 0.8% of clean. Low reach; later, opt-in |
| Correction (propose the right text) | Azure (retiring 2027-04-30) | UIs | **Partly**: figured already names the computed value; binding can name the right year's cell | |
| Span highlighting of unsupported text | LettuceDetect | UIs | **Partly**: phase 3 lists the words no source holds | |
| Dashboards, hosted evals | Galileo, Arize, Opik, LangSmith | teams | Out of scope; adapters exist for Braintrust, LangSmith, DeepEval, promptfoo. Opik and Phoenix adapters are cheap | |
| Languages other than English | judges | non-English users | Number formats are multi-locale; phase 3's stemming is English-only. Partly | |
| Authority on the agent side | CaMeL, ToolFence, Progent | agent security | Needs a model or a per-task contract | unchanged |

The gaps that matter to the broad audience, ranked: (1) saying something about answers with no values, (2) binding, (3) coverage of years. The first is the only one where figured cannot be exact. The plan makes it a score, never a verdict.

## 6. What would take figured to the next level

Two changes, in order of effect:

1. **Binding: a value counts only where the answer says it sits.** Today "traced" means "occurs somewhere". On RAGBench finance, a consistent wrong-year pick passes 86.8% of the time. The prototype reads the year an answer's clause names and checks that the matched cell sits under that year's column. It catches 69.9% of such picks at 0.62 points more originals flagged, and moves balanced accuracy against the labels from 59.0 to 60.5. It turns the pitch from "this number exists in your sources" into "this number is the one your sources give for what you said". That is the step from a lookup to a fact check for numbers. It generalises to row labels and to records ("order ORD-2's total" quoted for ORD-1), which the plan leaves to a later round once tables work.
2. **Sentence support: a deterministic score and a citation for every sentence.** It costs nothing at the default: computed on request, never part of `ok`. It gives figured something to say on the general answers where today it says nothing. It ranks answers about as well as the judge baselines RAGBench publishes, at no model cost. It gives each sentence its best source sentence, which is what a UI shows and what a provider-citation check needs. It does not judge meaning: a paraphrase scores badly, and a negation scores well. The README must say so.

Years (phase 1) is a small, precise addition that the pitch needs.

## 7. Candidates measured on dev data

All are in `benchmarks/round16_candidates.py`, measured by each suite's own scorer. Results: `benchmarks/results/round16_dev.json`. Full dev sets unless marked.

### 7.1 Years (`years`)

**Rule as prototyped.** A year from 1800 to 2099 in the answer must appear in a source or the question:
- as a token;
- spaced ("2 0 1 8", as TAT-QA writes some headers);
- inside a fiscal range ("2018-19");
- or as "FY19" or "'19".

It skips a year inside a value already checked (a date), a currency amount, or a format example.

| | fc9bf68 | years |
|---|---|---|
| RAGTruth hallucinated flagged, pooled | 8.30 | **9.49** |
| RAGTruth clean flagged, pooled | 1.51 | 1.68 |
| ... QA / Summary / Data2txt clean flagged | 0.98 / 2.56 / 0.49 | 0.98 / **3.02** / 0.49 |
| ... Summary hallucinated flagged | 8.77 | **13.43** |
| RAGTruth precision | 81.6 | 81.9 |
| RAGTruth reach | 9.31 | 10.28 |
| RAGBench finance: supported / unsupported flagged | 6.33 / 24.00 | 6.39 / 24.40 |
| Ten domains: supported / unsupported flagged | 0.81 / 2.30 | 0.81 / 2.71 |
| Ten domains: precision, pooled | 46.7 | 50.8 |
| tau2 replies flagged / corruptions caught | 0.84 / 90.54 | 0.84 / 90.55 |

- **The cost.** The flags on clean summaries are mostly years the model worked out from "last year" or the article's context ("In November 2015, ...") that the article never writes. They are unsourced as the word means; the annotators accepted some.
- **Quotes.** The prototype gives year checks no quote, which drops RAGTruth's quoted share from 96.6 to 85.2. A build quotes them, as it does dates.
- **Speed.** The prototype rescans every source with a regex (300 to 400 µs). A build should use the store's number index, which already holds every integer a source states.

### 7.2 Binding to a year column (`bind`)

**Rule as prototyped.**
- Tables: JSON row lists (RAGBench's) and lists of records. A table qualifies when its first four rows give at least two columns a year header.
- The check: a number `ground` found, which matches a cell in a year column, and whose clause names exactly one year. If that year heads another column of the same table, and no matching cell sits under it, the number is `misbound`.
- Clauses end at ";", a sentence end, a newline, ", and", "while", "whereas", "compared", "versus".

**Label-free measure (2,331 cases).** Take supported answers that fc9bf68 passes. In each, a value that no written arithmetic uses is replaced, at every mention, by the same row's cell for another year, in the answer's own format. This is a consistent wrong-year pick: what a model does when it reads the wrong column and then computes correctly with it.

| | fc9bf68 | bind |
|---|---|---|
| Wrong-year picks caught | 13.21 | **69.93** |
| Originals flagged that fc9bf68 passes | 0 | 0.62 |
| RAGBench supported / unsupported flagged (with years and direction) | 6.33 / 24.00 | 7.03 / 28.00 |
| Balanced accuracy | 58.84 | 60.48 |
| Frozen number corruptions 7% / swap | 84.38 / 81.31 | 84.68 / 81.52 |
| Frozen result corruptions; originals flagged | 99.60 / 95.28; 5.25 | 99.66 / 95.36; 5.59 |
| RAGTruth, ten domains, tau2 | | unchanged (no year tables) |

**Its false flags.** I read the 25 flags on supported answers. About 6 are real wrong-year picks the labeller passed ("valuation allowance increased by $14 million in fiscal 2019", a cell under 2018). About 19 are misreadings with narrow fixes:
- "respectively" lists ("2019, 2018 and 2017 as $0.34, $0.32 and $0.28 respectively"): bind the i-th value to the i-th year;
- line lists ("2019: $2.41 2018: $2.70"): take the year that labels the value on its own line;
- a row label read as a header year (1907);
- the base value of a return ("$100").

The build must fix these before its audit. The phase-2 audit falsifier is set for that reason.

### 7.3 Sentence support (`support_score`)

**Definition** (variant A of five, chosen as the simplest; the others gave macro AUROC between 0.631 and 0.639).
- Content words are ASCII-lowercased words of three letters or more, not in a fixed list of about 150 stopwords, cut to six letters. Numbers are kept as written, without commas.
- For each answer sentence with three content words or more, the sentence's miss is the share of its content words that the best single source sentence lacks.
- The answer's score is its worst sentence's miss, plus 1 when `ground` flags the answer.

| Dev AUROC | support | the flag alone | RAGAS (test) | TruLens (test) | DeBERTa fine-tuned (test) |
|---|---|---|---|---|---|
| CovidQA | 0.592 | 0.498 | 0.58 | 0.62 | 0.77 |
| CUAD | 0.565 | 0.505 | 0.66 | 0.40 | 0.80 |
| DelucionQA | 0.569 | 0.500 | 0.70 | 0.55 | 0.64 |
| EManual | 0.768 | 0.500 | 0.57 | 0.61 | 0.76 |
| ExpertQA | 0.720 | 0.509 | 0.57 | 0.70 | 0.87 |
| HAGRID | 0.670 | 0.578 | 0.62 | 0.67 | 0.81 |
| HotpotQA | 0.623 | 0.500 | 0.62 | 0.64 | 0.85 |
| MS MARCO | 0.580 | 0.520 | 0.63 | 0.62 | 0.70 |
| PubMedQA | 0.616 | 0.501 | 0.54 | 0.62 | 0.80 |
| TechQA | 0.645 | 0.510 | 0.52 | 0.57 | 0.86 |
| **Macro, ten domains** | **0.635** | **0.512** | 0.601 | 0.600 | 0.786 |
| FinQA / TAT-QA | 0.566 / 0.593 | 0.606 / 0.564 | 0.57 / 0.63 | 0.53 / 0.59 | 0.81 / 0.83 |
| RAGTruth QA / Summary / Data2txt | 0.782 / 0.657 / 0.579 | 0.532 / 0.531 / 0.540 | | | |

- **Caveat on the comparison.** My numbers are on validation; the paper's are on test. The held read (section 9) puts the score on test.
- **What it is not.** It rewards copying and punishes paraphrase. It cannot see a negation or a swapped subject. A fine-tuned 400M model does far better (0.786). It is a free ranking signal and a citation, nothing more.
- **Speed** (prototype, no index): p50 246 µs on the ten domains, 348 µs on RAGBench finance, 536 µs on RAGTruth. Those are 40%, 24% and 20% of `ground`'s p50 on the same answers. p99 on the ten domains is 8.6 ms, from CUAD's long contracts. An inverted index from stem to source sentence removes the quadratic scan.

### 7.4 Counts up to 100 and number words (`counts`): rejected at the default

A non-money integer from 2 to 100, or "two" to "ninety", that is not a list marker, an operand, a unit conversion or a step number, must be in a source, as digits, as a word, or as the size of a list or record there.

| | fc9bf68 | counts |
|---|---|---|
| RAGTruth hallucinated / clean flagged | 8.30 / 1.51 | 12.51 / 2.78 |
| ... reach | 9.31 | 17.92 |
| RAGBench finance supported flagged | 6.33 | **12.65** |
| Ten domains supported flagged | 0.81 | 2.52 |
| tau2 replies flagged | 0.84 | **2.18** |

It doubles reach on RAGTruth, but it doubles false flags on finance and nearly triples them on tau2. The false flags are counts over rows the model worked out ("2 expense segments"), unit conversions ("165°F (74°C)"), and "two" in plain speech ("the two brothers"). Not proposed. An opt-in could follow if a later exam asks for it.

### 7.5 Direction words (`direction`)

A change written with a direction word next to the values it compares ("decreased from $9.166 million in 2018 to $18.668 million in 2019") must go the way the values go. Skipped: years as operands, negative amounts (accounting signs make "decreased" ambiguous), and ranges ("ranging from 3 to 10").

On RAGBench finance dev it flags 8 answers. By reading, 7 are real contradictions; the labeller called 3 of those supported. It flags nothing on RAGTruth, the ten domains or tau2. A flip corruption (156 cases) is caught 100% against 0% today, but that measure is circular: the rule reads the pattern it flips. Small reach, near-certain findings. It rides along with phase 2, with no target of its own.

### 7.6 Rejected, or left

| Candidate | Why not |
|---|---|
| Counts at the default | 7.4 |
| Proper nouns no source names | RAGTruth sample: clean answers flagged 19.6% (Data2txt 48.8%) at 61.5% precision. Too noisy without a dictionary, and a dictionary is a dependency |
| Quotes not found verbatim | RAGTruth sample: 2.4% of hallucinated answers and 0.8% of clean ones flagged. Low reach on this data; a later opt-in |
| Binding to row labels and record keys | Second step after year columns work. Needs its own corruption set (same column, other row) |

## 8. Verdict and plan

**Verdict: one more round (16), three phases, all in `ground`.**
- If phases 2 and 3 both miss their targets, stop the loop after round 16. The text side would then have nothing deterministic left to build that moves the broad audience.
- If either meets its target, the next review should run the held reads and the README first, and propose new checks only if a new exam finds a defect.

**Rules for every phase.**
- Changes are confined to `ground` (an `AgentPolicy` flag on in `ground`, off for an agent's own messages, as `text_scale` is). Every agent group must be byte-identical: AgentDojo, tau2 calls, Toucan, AgentDyn, DTap, exams 7 to 9, TraceSafe.
- Python and TypeScript must agree through the shared vectors. Each phase adds vectors from its examples, and parity must hold on all RAGTruth, RAGBench finance and ten-domain dev answers (25,382).
- **Speed, timed interleaved against fc9bf68:**
  - `before_call` p50 within +3% (25.7 µs today);
  - `ground` p50 per phase as below. Phase 1 adds one lookup per year in the answer, against the store's existing number index: +5% is generous. Phase 2 parses JSON row lists only in sources that hold one (2 to 44 µs measured): +10% on RAGBench finance, +3% elsewhere. Phase 3 adds nothing to `ground`; `support()` runs on request.

### Phase 0: the exam

- **Change.** Commit `ragbench_x_suite.py` and `round16_candidates.py`; write the exam doc; add the scorecard group `ragbench_x_dev`, `claims_checked`, the frozen wrong-year set (`benchmarks/cases/ragbench_dev_bind.json`, frozen at fc9bf68 with `bindcorrupt`, seed 16) and its two measures, `speed.ground_ragbench_x_p50_us`, the targets below and the held bars of section 9. All before any code change.
- **Check.** The baseline matches the exam doc: ten domains 0.81 / 2.30 / 46.67 / 50.74; wrong-year set 2,331 cases at 13.21.

### Phase 1: years

- **Change.** `ground` checks years as the kind `year`, by the rule of 7.1, quoted like dates. An unsourced year is an `unsourced` finding. Not in `RunMonitor`'s default kinds.
- **Target:** `ragtruth_dev.halluc_flagged` ≥ 9.3 (from 8.30; prototype 9.49).
- **Limits:**
  - RAGTruth `clean_flagged` ≤ 1.75; Summary ≤ 3.1, QA and Data2txt ≤ fc9bf68 + 0.1;
  - RAGTruth precision ≥ 80.0, `sourced_values_quoted` ≥ 94.5;
  - RAGBench finance `clean_flagged` ≤ 6.5; ten domains `clean_flagged` ≤ 0.9;
  - `ground_tau2` replies ≤ 0.92, corruptions ≥ 90.0;
  - frozen corruption sets unchanged within 0.5;
  - agent groups identical; `ground` p50 ≤ +5% on RAGTruth, RAGBench finance and the ten domains.
- **Falsifier.** Summary clean flagged above 3.1, or precision under 80: ship years opt-in, and the target does not count.
- **Note for the scorecard.** `ragbench_dev.numbers_checked` will rise from 42.9 to about 74 because years enter its numerator. That is not a gain; read `claims_checked`.

### Phase 2: binding to year columns, and direction words

- **Change.**
  - The rule of 7.2, with the fixes found there: "respectively" lists, a year that labels a value on its own line, header rows only for column years, and no binding for the base value of a return.
  - A `misbound` finding (warn) that names the year the clause gives and the cell's year: "$57.2 million is 2009's rental expense in source3, not 2010's (66.9)". The citation status is `misbound`.
  - The direction rule of 7.5, as a `direction` finding.
- **Target (label-free, credited):** `ragbench_dev.bind_caught` ≥ 60.0 (from 13.21; prototype 69.93), counted only with `bind_originals_flagged` ≤ 0.5 (prototype 0.62, before the fixes).
- **Audit (falsifier).** A seeded hand audit of 30 `misbound` findings on supported dev answers, by whoever builds the phase. If fewer than half are wrong-year picks, ship binding opt-in (`bind=True`), and the target does not count.
- **Labels (reported):** RAGBench finance balanced accuracy (59.01 after phase 1; prototype 60.48).
- **Limits:**
  - RAGBench finance `clean_flagged` ≤ phase 1 + 0.5;
  - frozen number corruptions ≥ phase 1 − 0.5; result corruptions ≥ 99.0 / 94.5, originals ≤ 6.0;
  - RAGTruth, the ten domains and tau2 unchanged within 0.1;
  - agent groups identical; speed as above.
- **Falsifier (revert).** The target missed after the fixes, or a limit failed.

### Phase 3: sentence support, on request

- **Change.**
  - `GroundReport.support()` (TypeScript: `report.support()`) returns each answer sentence with: its place in the answer; its best source sentence (source label, place, quote); the content words no source sentence holds; and its `unsupported_share`.
  - `report.support_score()` returns the worst sentence's share.
  - The README states what it is: a ranking signal with a citation, not a verdict, blind to negation and paraphrase.
  - Never part of `ok`, and no finding at the default. A threshold option that turns it into a finding is out of scope this round.
- **Target:** `ragbench_x_dev.support_auroc` ≥ 62.0, macro over the ten domains, scored as in 7.3 (from 51.2, the flag alone; prototype 63.5).
- **Limits:**
  - every `ground` report byte-identical to phase 2 on every suite, since `support()` is computed on request;
  - `support()` p50 ≤ 50% of `ground`'s p50, and p99 ≤ `ground`'s p99, on RAGTruth, RAGBench finance and the ten domains;
  - parity on all 25,382 dev answers' `support()` output;
  - RAGTruth AUROC reported per task (prototype 0.782 / 0.657 / 0.579), none lower than 0.55.
- **Falsifier (revert).** Below 62.0 on dev, or parity failing on any answer.

### Proposed scorecard entries (for the main session; `scorecard.py` not edited)

```python
# METRICS: round 16, RAGBench's ten other domains, validation (benchmarks/ragbench_x_suite.py), default policy
"ragbench_x_dev.clean_flagged": (False, 0.5),        # 0.81 at fc9bf68
"ragbench_x_dev.halluc_flagged": (True, 1.0),        # 2.30
"ragbench_x_dev.precision": (True, 5.0),             # 46.67 (28 flagged answers: wide tolerance)
"ragbench_x_dev.balanced_accuracy": (True, 1.0),     # 50.74
"ragbench_x_dev.support_auroc": (True, 1.0),         # 51.2: macro AUROC over ten domains, the flag alone today
# round 16, RAGBench FinQA + TAT-QA validation
"ragbench_dev.claims_checked": (True, 1.0),          # 65.5: numbers checked, years and list markers left out
"ragbench_dev.bind_caught": (True, 1.0),             # 13.21 on the frozen wrong-year set (2,331 cases)
"ragbench_dev.bind_originals_flagged": (False, 0.5), # 0.0 at fc9bf68 by construction
# speed group
"speed.ground_ragbench_x_p50_us": (False, 10.0),     # about 625 µs

# LATER_TARGETS: round 16, committed before any change (docs/loop/round-16-review.md, section 8). Limits: agent
# groups identical; before_call p50 within +3% of fc9bf68; ground p50 within +5% (phase 1) and +10% on RAGBench
# finance, +3% elsewhere (phase 2), unchanged (phase 3), interleaved. Phase 1: RAGTruth clean_flagged <= 1.75,
# Summary <= 3.1, QA and Data2txt <= fc9bf68 + 0.1, precision >= 80.0, quoted >= 94.5, RAGBench finance clean
# <= 6.5, ten domains clean <= 0.9, ground_tau2 replies <= 0.92 and corruptions >= 90.0. Phase 2: counts only with
# bind_originals_flagged <= 0.5 and a hand audit of 30 misbound findings at least half wrong-year picks; RAGBench
# finance clean <= phase 1 + 0.5; frozen number corruptions >= phase 1 - 0.5. Phase 3: every report identical,
# support() p50 <= half of ground's, parity on all dev answers. The review's own rule: improved only if a phase-2
# or phase-3 target is met and no limit or falsifier fails; stop the loop if both miss.
("ragtruth_dev.halluc_flagged", 16, 8.30, 9.3),          # phase 1: years
("ragbench_dev.bind_caught", 16, 13.21, 60.0),           # phase 2: binding to year columns
("ragbench_x_dev.support_auroc", 16, 51.2, 62.0),        # phase 3: sentence support
```

## 9. Held splits (commit these bars with phase 0; read once, after the last phase)

**A. The ten domains' `test` split.** Download it at revision `97808f3e`, verify the sha256 values in the exam doc, convert it, and run `ragbench_x_suite.py --held` once. Run fc9bf68 once on the same split for context.

**B. FinQA and TAT-QA `train`.** Download and verify. Freeze the wrong-year set with fc9bf68's `ground` in a worktree, before the round-16 code sees it (`benchmarks/cases/ragbench_train_bind.json`). Then score once. `ragbench_suite.records` needs a `train` option for this; add it in phase 0.

| # | Split | Measure | Bar | Prediction | Falsifies |
|---|---|---|---|---|---|
| H1 | A | support AUROC, macro over ten domains | ≥ 0.60 | 0.62 | that the score ranks as well as the published judges (RAGAS 0.601, TruLens 0.600 on this split) |
| H2 | A | supported answers flagged, pooled | ≤ 1.5 | 0.9 | that years and binding stay quiet on general answers |
| H3 | A | unsupported answers flagged, pooled | ≥ fc9bf68's held value | +0.3 | that years add signal off the dev data |
| H4 | B | wrong-year picks caught | ≥ 55.0 | 65 | binding |
| H5 | B | originals of H4 flagged | ≤ 1.0 | 0.5 | binding's false alarms |
| H6 | B | seeded audit of 30 `misbound` findings on supported answers: wrong-year picks | ≥ 50% | 60% | that binding finds errors the labeller passes |

Report per domain and per subset. Both splits are then spent.

## 10. Needs the owner

- **Whether figured should emit a signal that is not about values.** Phase 3 adds a lexical support score and a citation per sentence. It is deterministic and needs no dependency, but it changes what figured is: from "every value traced" to "every value traced, and every sentence given its best evidence". I recommend yes, on request only, never in `ok`, with its limits in the README. If no, drop phase 3, and accept that figured stays silent on most general answers.
- **Years at the default.** They add 0.46 points of flags on correct RAGTruth summaries, where the model wrote a year the article implies but never states. I recommend the default: such a year is unsourced as the word means.
- **Binding at the default or opt-in.** The phase-2 audit decides. I recommend the default if the audit passes, because wrong-year picks are the commonest numeric error on financial answers.
- **Counts up to 100.** Rejected at the default (7.4). Say whether an opt-in is wanted.
- **The README now, before the round.**
  - The first line overclaims "every number": add "except years, small counts and percentages unless asked", until phase 1 ships.
  - "In microseconds" belongs to `before_call`; `ground` is about a millisecond.
  - State that on general RAG answers `ground` flags 2.3% of unsupported answers.
- **Another exam labelled by GPT-4 Turbo, and RAGBench's FinQA/TAT-QA `train` split used as a held split.** The labels are fixed data. The binding targets are label-free, and the support target compares against published judges on the same labels.
- **The agent side.** Nothing is proposed. Confirm that is the intent.

## 11. Files

| File | What it is |
|---|---|
| `docs/loop/round-16-review.md` | This file |
| `docs/loop/round-16-exam.md` | The exam: data, splits, sha256 values, measures, baseline, targets |
| `benchmarks/ragbench_x_suite.py` | Reader and scorer for the ten domains: dev by default, `--held` not run, `--parse-only` counts without importing figured |
| `benchmarks/round16_candidates.py` | In-process prototypes: `years`, `counts`, `bind`, `direction`, `support_score`; modes `ragtruth`, `ragbench`, `ragbench_x`, `tau2`, `corrupt`, `bindcorrupt`, `support`; `--sample N` |
| `benchmarks/results/round16_dev.json` | Every dev number above, with the RAGBench paper's test AUROCs for comparison |
| `benchmarks/data/ragbench_x/` (git-ignored) | `raw/<domain>-validation.parquet` and their JSONL. No test file downloaded |
