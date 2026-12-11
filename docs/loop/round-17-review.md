# Round 17 review

An independent review after round 16. It uses a fresh exam: HaluBench, which no round has used. It is the first set where figured can be compared row for row with published LLM judges' accuracy, and the loop's first short-answer QA.

**Verdict: go, for one short and final round.** Two small phases, then stop the loop and turn to product work. If phase 1 misses, stop at once.

The exam found three things:
- On short answers, figured at the default is a coin (balanced accuracy 50 to 54 on every subset).
- One cheap, opt-in reading of extractive answers takes HaluEval from 53.2 to 93.0, above the published GPT-4o figure. But a plain substring check gets 97.3, so the benchmark rewards copying more than it rewards figured.
- The numeric subsets (DROP, FinanceBench), where figured should be strongest, stay near a coin. Their answers are computed from formulas the question states. No deterministic change I could build moves them by more than about 3 points without adding false alarms.

Housekeeping:
- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed. No tracked file was modified. Nothing was committed.
- **Files written:** `benchmarks/halubench_suite.py`, `benchmarks/round17_candidates.py`, `benchmarks/results/round17_dev.json`, `docs/loop/round-17-exam.md` and this file. `ruff check` reports 7 style findings (line length) in the two scripts; they are untracked prototypes.
- **Data:** HaluBench at revision `5966a879`. The parquet sha256 matches the Hugging Face LFS id. It is in `benchmarks/data/halubench/` (git-ignored). Dev and held halves were fixed by `sha256(id)` before scoring. Held was not scored. Six held rows were printed while choosing the exam; they are excluded from held (`halubench_suite.SEEN`).
- **Existing dev sets read through their own readers:** RAGBench (ten domains, finance), RAGTruth train.
- **Scratch:** `/private/tmp/claude-501/s/750094035099/scratchpad/review17/`. Every script that read data ran with `python -I`. The parquet conversion used the separate pyarrow venv.
- **Competition sources:** one survey sub-agent read PyPI, npm, GitHub, Hugging Face cards and arXiv on 2026-12-10. I read the Lynx model card's HaluBench table myself. Figures are self-reported unless marked.

## 0. Five things to read first

1. **On short-answer QA, `ground` at the default is a coin.** On HaluBench dev (6,962 answers in five subsets), balanced accuracy is 53.2 (HaluEval), 52.8 (CovidQA), 49.8 (PubMedQA), 50.6 (DROP) and 53.7 (FinanceBench). It stays precise where it fires: pooled precision 83.6, faithful answers flagged 1.33%. Published accuracy on the same rows (Lynx card, self-reported) is 82 to 95 for GPT-4o and 60 to 75 for RAGAS Faithfulness.
2. **It flags 13.5% of FinanceBench's human-written correct answers.**
   - Its worst false-alarm rate on any exam so far. These are human gold answers, so the labels are reliable.
   - The causes are formats the question sets: "Answer in USD billions" with "$55.60" for a table's 55,596 (in millions), and "$3982.00" written for 3,982.3. Also computed metrics (free cash flow, EBITDA, days payable) whose formula the question defines.
3. **A substring check nearly solves HaluBench's extractive subsets.**
   - 95.2% of HaluEval's correct answers are verbatim spans of the passage, against 0.7% of the hallucinated ones. CovidQA: 100% against 7.3%.
   - "Flag when not a span" scores 97.3 on HaluEval and 96.4 on CovidQA, above GPT-4o's published 87.9 and 95.0.
   - Those subsets measure copying. Any number figured posts there must be read that way, mine included.
4. **The best change found is an opt-in extractive reading** (phase 1). A one-sentence answer must be a span of a source. If it is not, each of its words must stand in one source sentence (the question does not vouch). It reaches 93.0 on HaluEval with no correct answer flagged, and 76.6 on CovidQA (RAGAS 75.0). The cost is the reason it is opt-in: at the default it would flag 48% to 70% of correct one-sentence answers on HAGRID and HotpotQA, which paraphrase.
5. **Binding, round 16's open defect, did not fire once on the fresh numeric data.** Over 1,012 DROP and FinanceBench answers there are zero `contradicted` findings. Its held precision problem (11 of 30) is real but rare (0.34% of supported answers). Nothing on fresh data shows the fixes' effect, so I give them no phase (section 4).

## 1. What figured is worth now (my runs at 62015ce)

| Entry point | Measured | My reading |
|---|---|---|
| `before_call` | Not rerun. Round 16 kept every agent decision identical; p50 about 26 µs | Unchanged since round 12. Still the strongest, most defensible piece |
| `ground`, values in prose | RAGTruth dev: hallucinated 9.49%, clean 1.68% (round 16, reproduced in my feature pass: QA 0.98 / 7.54, Summary 3.02 / 13.43, Data2txt 0.49 / 8.73) | Precise and narrow, as before |
| `ground`, written arithmetic and wrong years | RAGBench finance: wrong-year picks 66.6% caught, results recomputed (rounds 15 and 16) | Real, and unique among the tools I found |
| `ground`, short answers (new) | HaluBench dev: 50 to 54 balanced accuracy at the default; FinanceBench correct answers flagged 13.5% | A coin on short QA. FinanceBench exposes a precision gap on human-written financial answers |
| `support_score()` | HaluBench dev AUROC (flag plus score): HaluEval 0.897, CovidQA 0.783, PubMedQA 0.533, DROP 0.521, FinanceBench 0.549 | Strong where answers copy and blind where they compute or flip yes/no. Round 16's three-word minimum leaves most short answers unscored |
| `ground` speed | p50 357 µs on HaluBench dev (2,000 answers, interleaved) | Sub-millisecond on short passages |

**Net worth.**
- The agent gate is unchanged and still the best thing in the library.
- The text side is the best model-free checker of numbers in prose and written arithmetic that I can find.
- Wherever answers are computed rather than copied (DROP, FinanceBench) or judged by meaning (PubMedQA's yes/no), it is at a coin. A deterministic library cannot follow a formula it is not given, or a negation.

## 2. Competition, December 2026

Versions from PyPI, npm and GitHub on 2026-12-10 (survey sub-agent). "Unverified" means seen only in a search summary.

| Tool (version, date) | Model at runtime | Numbers or tool calls | Published accuracy |
|---|---|---|---|
| RAGAS 0.4.4 (2026-11-14) | LLM for faithfulness; string metrics without | none | HaluBench 66.9 overall (Lynx card); RAGBench macro AUROC 0.601 |
| TruLens 2.17.1 (2026-12-10) | LLM or NLI | none | RAGBench macro 0.60 |
| DeepEval 4.3.7 (2026-12-01) | LLM; "system_one" mode uses a hosted Jev classifier | DAG metric can be deterministic | none verified |
| NeMo Guardrails 0.25.0 (2026-11-19) | yes | none | none |
| Guardrails AI 0.11.0 (2026-08-14) | depends on validator | regex | none |
| Opik 2.4.15 (2026-12-10), Phoenix 22.3.0 (2026-12-09), openevals 0.2.6 | LLM; plus generic heuristics (regex, contains, BLEU) | none number-specific | none |
| promptfoo 0.127.0 (2026-12-02) | deterministic assertions plus LLM rubrics; has tool-call assertions (`tool-call-f1`, `trajectory:tool-args-match`) | no number-against-source assertion | none. OpenAI's hosted Evals shut down 2026-11-30 and point users to promptfoo |
| HHEM-2.1-Open; HHEM-2.3 commercial | 110M classifier | none | RAGTruth-QA balanced accuracy 74.3 (round 16) |
| LettuceDetect 0.2.3 (2026-08-13), v2 Qwen-2B | token classifier | "numerical" span type | RAGTruth example F1 81.8 (v2, unverified) |
| MiniCheck | 0.8B to 7B | none | LLM-AggreFact 77.4 (7B) |
| Lynx 8B/70B (Patronus, now retired per their docs) | 8B/70B | trained on FinanceBench and DROP perturbations | HaluBench 87.4 (70B), per subset in section 9 |
| Azure groundedness | hosted | value mismatches in its examples | none; **retires 2027-04-30** (notice AZ577474, via a mirror, unverified on Microsoft's own page) |
| Bedrock Automated Reasoning, Vertex check grounding | hosted | rules can be numeric (Bedrock) | "up to 99%" (marketing) |
| Cleanlab TLM 1.1.39 (2025-11-21) | several LLM calls | none | none new |

**Deterministic or model-free, nearest to figured:**
- **Proof-Carrying Numbers**, `@pcn-js/core` 0.1.3 (2026-05-27). The model must tag each number; no arithmetic, tables or prose.
- **halluguard** 0.3.1 (2026-04-27). Embeddings and a cross-encoder, not lexical.
- **citefact** 0.3.0 (2026-09-15). Deterministic quote and citation checks; claim verdicts use an LLM.
- **IA-QA Eval MCP** `evaluate_llm_output`. Says "deterministic, no model call": lexical grounding of claims, numbers and negations, reportedly with a best source sentence per claim (unverified). **The closest overlap with `ground` plus `support()` I have seen.** No accuracy published.
- **Tool Receipts / NabaOS** (arXiv 2603.10060). HMAC-signed receipts; 94.2% of fabricated tool references caught on its own benchmark. No code.
- **FinGround** (arXiv 2604.23588). An LLM plus a distilled 8B detector; says existing detectors miss 43% of arithmetic errors. No code.

**Agent security since mid-2026:**
- **ToolFence** 0.1.0 (2026-03): Python rules on arguments, no provenance.
- **mcp-guardrails** 0.5.2 (2026-05): deterministic gate; TPR 1.00 / FPR 0.01 on its own 304 cases.
- **ClawGuard** (arXiv 2604.11790): rules the user confirms.
- **Progent**: AgentDojo attack success 39.9% to 1.0%, utility 76.3%.
- **arXiv 2611.11571** (2026-11-08): reference monitors plus taint, the nearest to `before_call`; simulation results only.
- **New replayable data:** `promptprotection/agent-security-datasets` (CC-BY-4.0, 100 tool-call scenarios with a `sinks` map) and `sungjuncho/agentdojo-trajectories` (MIT, new models, but AgentDojo's tasks are spent). LlamaFirewall has had no release since 2025-05.

**What has changed since round 16:**
- Lexical, model-free grounding is appearing (IA-QA Eval).
- Deterministic tool-call gates are multiplying (ToolFence, mcp-guardrails).
- Hosted groundedness is retreating (Azure).

**Nobody else ships, deterministically:**
- recomputing written arithmetic;
- wrong-year-column detection;
- argument provenance with field-versus-prose severity;
- parity across two languages.

## 3. figured's secret sauce, stated so a benchmark can check it

1. **Written arithmetic is recomputed with no model, and the right value is named.** RAGBench held: 99.5% of 7%-off results and 94.4% of digit swaps caught at 3.1% of originals flagged (`round15_held.json`). Check: `ragbench_corruptions.py`.
2. **A number counts only under the year the answer gives it.** FinQA/TAT-QA train (held, round 16): 64.65% of consistent wrong-year picks caught, 0.34% of originals flagged. Check: `ragbench_bind.py`.
3. **Every tool argument's origin in about 26 µs**, with ask-versus-block placed by field or prose. AgentDojo: 77.7% of successful injections' harmful calls blocked, 5.9% of benign runs blocked. Check: `clean_eval.py agentdojo`, `agent_speed.py`.
4. **When it flags, it is usually right, and says why.** RAGTruth held precision 78.8%; HaluBench dev pooled precision 83.6% (new, this review). Every sourced value carries its citation and quote.
5. **The same report in Python and TypeScript**, on 27,713 answers (round 16).

A claim figured must **not** make: that it judges answers in general. On short QA its default is a coin (section 0). Where it beats a judge on HaluBench, it is because the subset rewards copying.

## 4. Where I disagree with earlier rounds

- **Round 16's view that the support score "ranks answers about as well as RAGAS and TruLens".** True on RAGBench's long answers. On short answers it often does not run: 84% of HaluEval answers and 66% of CovidQA's are one sentence of at most 15 words, and `MIN_WORDS = 3` skips any with fewer than three content words. I did not split the 0.897 AUROC by length, but the score can only rank the answers it scores. Phase 1 reads from one word, opt-in.
- **"`ground` rarely flags correct answers"** (README spirit, rounds 14 to 16). True on RAGTruth (1.7%) and the ten domains (0.8%). False on FinanceBench's human-written answers (13.5%). RAGBench finance (6.3% on supported answers) had pointed the same way. Phase 2 fixes the part that is a reader gap.
- **Round 16's binding work as "the step from a lookup to a fact check".** On fresh financial QA it fired zero times in 1,012 answers. The wrong-year measure was built by corrupting tables it was tuned on. It is real but narrow: it needs a year in the answer's clause and a year-column table.
- **Round 16's result recommends binding's four reader fixes for the next round.** I do not give them a phase. With no fresh data on which they fire, any measure of them is either the 30 audited held findings (spent, and the fixes would be fitted to them) or synthetic. Keep binding on by default (0.34% rate). Do the fixes when a fresh set holds year-column tables and answers that name years.
- **Treating HaluBench-style leaderboards as evidence of judgement.** A substring check beats GPT-4o on two of its subsets. That is worth saying in the README whenever figured is put next to a judge.

## 5. What competitors have that figured lacks, and feasibility without a model

| Gap | Who has it | Feasible here? | Measured |
|---|---|---|---|
| A verdict on short extractive answers | every judge; Lynx | **Yes, opt-in**: span or words-in-one-sentence (phase 1) | HaluEval 53.2 → 93.0; CovidQA 52.8 → 76.6 |
| Reading the unit and rounding the question sets | judges, implicitly | **Yes** (phase 2) | FinanceBench correct answers flagged 13.49 → 11.11 |
| Checking a computed answer against a formula the question defines ("ROA is defined as ...") | GPT-4o-class judges; FinGround | **Partly.** Derivation search over question-named rows: DROP 50.6 → 54.6 and FinanceBench 53.7 → 57.0, but it adds false alarms (3.5 → 8.1 and 13.5 → 16.7) because two-decimal ratios collide by chance. A real formula parser is FinanceBench-shaped. Not proposed | section 7.3 |
| Yes/no and negation (PubMedQA) | NLI models, judges | **No.** A flipped "Yes." is invisible to a lexical check | coin |
| Typed spans of unsupported text | LettuceDetect v2 | Partly: `support()` lists missing words | |
| Number checks in agent replies against tool outputs | Tool Receipts (paper) | Already shipped (`ground` on tau2 replies) | |
| Tool-call rules in YAML/Python | ToolFence, mcp-guardrails | Already shipped (`source_rules`); figured adds provenance | |
| A hosted dashboard | Galileo, Arize, Opik | Out of scope; adapters exist | |

## 6. What would take figured to the next level

The library's measured edges are numbers in prose, arithmetic, years and argument provenance. They will not grow much more from benchmark rounds: every fresh exam since round 14 has found a population where figured is a coin, and the deterministic fix for each has been worth a few points.

The next level is reach, not accuracy:
1. **Say plainly where it is the right tool.** README positioning:
   - "values, arithmetic and provenance, with citations; not a judge";
   - the HaluBench table with its substring caveat;
   - the FinanceBench false-alarm rate after phase 2.
2. **An extractive mode for extraction pipelines** (phase 1). Document AI, form filling and field extraction want "every extracted value and phrase is in the document", with a citation. figured does that with format-aware numbers and dates, which `in` does not.
3. **Then stop the loop** and spend effort on the integrations people already use: promptfoo (now OpenAI's recommended path), Opik and Phoenix adapters, and the playground carried since round 15.

## 7. Candidates measured on dev data

All are in `benchmarks/round17_candidates.py`; numbers are in `benchmarks/results/round17_dev.json`.

### 7.1 `extractive`: short answers taken from the sources (phase 1)

**Rule (proposed).** With `extractive=True`, a one-sentence answer is supported when it is a span of a source, after normalising case, punctuation and white space. Otherwise every word of it must stand in one source sentence: `support()`'s content words, read from one word up, with "yes" and "no" left out and numbers left to `ground`'s value check. The question does not count as a source here, because hallucinated answers often echo it. A violation is a finding naming the missing words and the best source sentence.

| Dev, faithful / hallucinated flagged / balanced accuracy | HEAD | span only | words, question counts | words, passage only | **span, else words (proposed)** |
|---|---|---|---|---|---|
| HaluEval | 0.00 / 6.34 / 53.17 | 4.78 / 99.30 / 97.26 | 0.48 / 78.45 / 88.98 | 0.48 / 85.93 / 92.73 | **0.00 / 85.93 / 92.97** |
| CovidQA | 0.00 / 5.65 / 52.82 | 0.00 / 92.74 / 96.37 | 0.39 / 53.23 / 76.42 | 0.39 / 53.23 / 76.42 | **0.00 / 53.23 / 76.61** |
| PubMedQA | 1.63 / 1.23 / 49.80 | 100 / 100 / 50.0 | 41.87 / 43.62 / 50.88 | 41.87 / 44.44 / 51.29 | 41.87 / 44.44 / 51.29 |
| DROP | 3.46 / 4.74 / 50.64 | 83.08 / 71.12 / 44.02 | 4.62 / 12.93 / 54.16 | 5.38 / 15.09 / 54.85 | 5.38 / 15.09 / 54.85 |
| FinanceBench | 13.49 / 20.90 / 53.70 | 98.02 / 98.13 / 50.06 | 21.83 / 30.22 / 54.20 | 22.62 / 30.97 / 54.18 | 22.62 / 30.97 / 54.18 |

- **Published on all rows** (accuracy): GPT-4o 87.9 / 95.0, Lynx-70B 88.4 / 97.5, RAGAS 70.6 / 75.0 on HaluEval / CovidQA.
- **What it misses on HaluEval.** By reading samples: wrong answers built from the passage's own words ("Alan Moore and David Lloyd" for a director's name the passage gives elsewhere), and answers that restate the question.
- **Its 12 false flags** with the question counting are gold answers whose words the passage lacks ("Bob Dylan", "Ministry"): HotpotQA facts outside the given passage.
- **Why opt-in.** On RAGBench's generative answers, the words reading flags 48.5% of HAGRID's and 70.4% of HotpotQA's supported one-sentence answers, and 41.9% of PubMedQA's correct HaluBench answers ("Yes. These results reveal ..." paraphrases). The table "words" in `round17_dev.json` has every set. The mode is for extraction and extractive QA, and the README must say so.
- **Speed.** The prototype adds 107 µs to `ground`'s 357 µs p50 on 2,000 HaluBench answers, interleaved (+30%). It clears the stem cache on every call, so a build will be cheaper.

### 7.2 `terms`: the unit and rounding the question sets (phase 2)

**Rule.** When the question names a scale ("Answer in USD millions", "in billions") and a source states its own ("in millions"), an unsourced figure is compared with source figures converted from the source's scale to the question's, at the precision written. A ".00" after a whole figure in the question's scale is formatting.

| Dev | HEAD faithful / hallucinated flagged | terms |
|---|---|---|
| FinanceBench | 13.49 / 20.90 (53.70) | **11.11 / 19.03 (53.96)** |
| DROP, CovidQA, PubMedQA, HaluEval | | unchanged |

It is small: 6 correct answers of 252 stop being flagged, and 5 perturbed ones as well, because a perturbation that keeps the rounded figure is invisible at that precision. The labels are human gold answers, so the false-alarm drop is real. RAGBench finance questions rarely state a scale; the build must show RAGBench and RAGTruth unchanged.

### 7.3 Rejected, or left

| Candidate | Result | Why not |
|---|---|---|
| `derive`: a figure no source states must follow in one or two steps from question-named rows | DROP 50.64 → 54.58, FinanceBench 53.70 → 56.97 | Faithful flagged rises (DROP 3.46 → 8.08, FinanceBench 13.49 → 16.67); 114 of 268 perturbed FinanceBench ratios are "derivable" by chance at two decimals. A formula parser would be FinanceBench-shaped |
| `words` at the default | above | Paraphrase: 48% to 70% false flags on generative one-sentence answers |
| `support_score` read from fewer words (no verdict) | From two words: HaluEval AUROC 0.897 → 0.913, CovidQA 0.783 → 0.813, DROP 0.521 → 0.497. From one word, PubMedQA falls to 0.336, because "Yes." is scored | Mixed; phase 1's verdict is the clearer product |
| Binding's four reader fixes | 0 `contradicted` findings on 1,012 fresh numeric answers | No fresh measure (section 4) |
| Agent side | | No fresh, replayable, unspent set worth a phase: `promptprotection` agent-flows has 100 cases; the new AgentDojo trajectories reuse spent tasks |

## 8. Verdict and plan

**Go, for one final round of two phases. Then stop the loop.** If phase 1 misses its target, stop the loop at once, with the README changes in section 6 as its last act.

**Rules for both phases:**
- Changes confined to `ground`. Agent groups byte-identical: AgentDojo, tau2 calls, Toucan, AgentDyn, DTap, exams 7 to 9, TraceSafe.
- Python and TypeScript agree through shared vectors. Parity holds on every HaluBench dev answer (with `extractive` on and off) and on every RAGTruth, RAGBench and ten-domain dev answer.
- Frozen corruption sets (RAGBench number and result corruptions, the wrong-year set) unchanged.
- RAGTruth, RAGBench finance and ten-domain numbers at the default unchanged within 0.1, except where a phase names a change.
- **Speed**, timed alone, interleaved against 62015ce:
  - `before_call` p50 within +3%;
  - `ground` p50 at the default within +3% on RAGTruth, RAGBench finance, the ten domains and HaluBench.

### Phase 0: the exam

- **Change.** Commit `halubench_suite.py`, `round17_candidates.py`, the exam doc and the scorecard entries below, before any code change.
- **Check.** HEAD's dev numbers match the exam doc: pooled 1.33 / 6.96 / 52.81, HaluEval 53.17, FinanceBench faithful flagged 13.49.

### Phase 1: `extractive=True`

- **Change.**
  - `ground(..., extractive=True)` (TypeScript: `{ extractive: true }`) applies the rule of 7.1 to answers of one sentence.
  - A violation is a finding (`unsupported_words`, warn) naming the missing words and quoting the best source sentence.
  - Off by default. The README says what it is for (extraction, extractive QA) and that it flags paraphrase.
- **Credited target:** `halubench_dev.halueval_extractive_bacc` ≥ 90.0 (HEAD 53.17, prototype 92.97), counted only with HaluEval faithful flagged ≤ 1.0 (prototype 0.00).
- **Limits:**
  - every default report byte-identical to phase 0 on every suite;
  - CovidQA balanced accuracy with the mode ≥ 72.0 (prototype 76.61);
  - DROP and FinanceBench balanced accuracy with the mode not below HEAD's default;
  - parity on all HaluBench dev answers with the mode on.
- **Speed.** Default `ground` unchanged (+2% at most, noise). With the mode, p50 ≤ +35% of default `ground` on HaluBench dev (prototype +30%, before caching).
- **Falsifier.** Below 90.0, or faithful flagged above 1.0: revert, and stop the loop.
- **Iteration budget.** Three attempts. The levers, in order: the normalisation of a span (quotes, hyphens, "the"), whether the question may vouch for a word that also stands in a source sentence, and the stopword list. After three misses, revert.

### Phase 2: the question's unit and rounding

- **Change.** The rule of 7.2, at the default:
  - an unsourced figure whose scale the question names is compared, after conversion from a source's stated scale, at the precision written;
  - ".00" after a whole figure in that scale is formatting;
  - the value's citation names the converted cell ("55,596 in millions, source1").
- **Credited target:** `halubench_dev.financebench_faithful_flagged` ≤ 11.6 (HEAD 13.49, prototype 11.11), counted only with FinanceBench hallucinated flagged ≥ 18.5 (prototype 19.03).
- **Limits:**
  - RAGBench finance `clean_flagged` not higher and `halluc_flagged` ≥ HEAD − 0.5;
  - frozen corruption sets unchanged within 0.5;
  - RAGTruth and ten domains unchanged within 0.1;
  - `ground_tau2` unchanged.
- **Speed.** `ground` p50 ≤ +3% everywhere. The rule runs only when the question matches its pattern and a figure is unsourced.
- **Falsifier.** The target missed after the iteration budget, or a limit failed: revert. The round still counts if phase 1 met its target.
- **Iteration budget.** Three attempts: scale words ("in thousands of dollars", "(in millions)" in a header), the ".00" rule, then rounding at one more digit. Then revert.

### Proposed scorecard entries (for the main session; `scorecard.py` not edited)

```python
# METRICS: round 17, HaluBench dev half (benchmarks/halubench_suite.py), default policy unless named
"halubench_dev.faithful_flagged": (False, 0.3),            # 1.33 pooled at 62015ce
"halubench_dev.hallucinated_flagged": (True, 1.0),         # 6.96
"halubench_dev.balanced_accuracy": (True, 1.0),            # 52.81 pooled
"halubench_dev.precision": (True, 2.0),                    # 83.57
"halubench_dev.financebench_faithful_flagged": (False, 1.0),  # 13.49 (252 answers: wide tolerance)
"halubench_dev.financebench_hallucinated_flagged": (True, 2.0),  # 20.90
"halubench_dev.halueval_extractive_bacc": (True, 1.0),     # 53.17 today (the mode does not exist; default verdict)
"halubench_dev.covidqa_extractive_bacc": (True, 2.0),      # 52.82 today
# speed group
"speed.ground_halubench_p50_us": (False, 10.0),            # about 357 µs

# LATER_TARGETS: round 17, committed before any change (docs/loop/round-17-review.md, section 8). Limits: agent
# groups identical; before_call p50 within +3% of 62015ce; ground p50 at the default within +3% on RAGTruth,
# RAGBench finance, the ten domains and HaluBench, interleaved. Phase 1: default reports byte-identical; HaluEval
# faithful flagged with the mode <= 1.0; CovidQA with the mode >= 72.0; mode p50 <= +35% of default ground.
# Phase 2: FinanceBench hallucinated flagged >= 18.5; RAGBench finance clean not higher; frozen corruption sets
# within 0.5. The review's own rule: stop the loop after round 17; stop at once if phase 1 misses.
("halubench_dev.halueval_extractive_bacc", 17, 53.17, 90.0),       # phase 1: extractive answers
("halubench_dev.financebench_faithful_flagged", 17, 13.49, 11.6),  # phase 2: the question's unit and rounding (lower is better)
```

`LATER_TARGETS` has so far held targets where higher is better. Phase 2's is a ceiling; the main session should check that the scorecard's target check reads direction from `METRICS`.

## 9. Held split and bars (commit with phase 0; read once, after the last phase)

**HaluBench held half:** rows whose `sha256(id)` has an odd first byte, less the six rows in `SEEN` and the RAGTruth subset. That is 7,032 answers. Not scored for this review. Run `halubench_suite.py --held` once at 62015ce, in a worktree, for context, and once on the round's last commit.

| # | Measure (held) | Bar | Prediction | Falsifies |
|---|---|---|---|---|
| H1 | HaluEval balanced accuracy, `extractive=True` | ≥ 90.0 | 92.5 | that the extractive reading transfers beyond dev |
| H2 | HaluEval faithful flagged, `extractive=True` | ≤ 1.0 | 0.3 | that it stays quiet on correct extractive answers |
| H3 | CovidQA balanced accuracy, `extractive=True` | ≥ 72.0 | 76 | that it catches perturbed answers, not only HaluEval's |
| H4 | FinanceBench faithful flagged, default | ≤ 62015ce's held value − 1.0 | −2.4 | phase 2 |
| H5 | FinanceBench hallucinated flagged, default | ≥ 62015ce's held value − 2.5 | −1.9 | that phase 2 does not hide real errors |
| H6 | pooled faithful flagged, default | ≤ 62015ce's held value + 0.1 | −0.1 | that nothing at the default adds a false alarm |

Report per subset next to the Lynx card's published accuracy. In the same table, report the "flag when not a span" baseline (dev 97.3 / 96.4), so the comparison with judges carries its caveat. The held half is then spent.

## 10. Needs the owner (each with my recommended default)

- **Stop the loop after round 17.** Default: **yes**. Every fresh exam since round 14 found a population where figured is a coin, and the deterministic fix has been worth a few points. Effort is better spent on README positioning, promptfoo, Opik and Phoenix integrations, and the playground.
- **Phase 1 opt-in, not default.** Default: **opt-in** (`extractive=True`). It flags paraphrase.
- **Phase 2 at the default.** Default: **yes**. It only removes flags when the question names the scale, and FinanceBench's human gold answers show the current flags are false.
- **Binding stays on by default, its reader fixes deferred.** Default: **keep on**. The rate is 0.34% of supported answers; the fixes wait for a fresh set with year tables.
- **HaluBench's CC-BY-NC licence.** Default: **fine for evaluation**. Do not ship its rows in vectors or the repo; vectors from phase 1 must be written by hand.
- **README claim next to judges.** Default: always print the substring baseline beside any HaluBench comparison.
- **The agent side.** Default: **nothing this round**. The agent-flows set (100 cases with sinks) is a cheap smoke test for a later product release, not a loop phase.

## 11. Files

| File | What it is |
|---|---|
| `docs/loop/round-17-review.md` | This file |
| `docs/loop/round-17-exam.md` | The exam: source, revision, sha256, splits, measures, baseline, targets |
| `benchmarks/halubench_suite.py` | Reader and scorer: dev by default, `--held` (not run), `--parse-only`, `--jobs` |
| `benchmarks/round17_candidates.py` | Prototypes: modes `features`, `words`, `extractive`, `derive`, `terms`, `speed` |
| `benchmarks/results/round17_dev.json` | Every dev number in this review, with the Lynx card's published accuracies |
| `benchmarks/data/halubench/` (git-ignored) | `raw/test.parquet` and `test.jsonl` |
