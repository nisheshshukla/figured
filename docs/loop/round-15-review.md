# Round 15 review

An independent review after round 14, with a fresh exam: RAGBench's financial answers (FinQA and TAT-QA). **It recommends one more round, three phases, all on numbers in text, and stopping the loop if phase 2 misses its target.** The exam found the largest defect any exam has found since round 5: on answers that work out numbers from 10-K tables, `ground` flags 40.0% of the answers the dataset calls correct. Two fixes, prototyped here, bring that to 6.4%. One of them also gives figured something no checker in the survey offers without a model: it recomputes the arithmetic an answer writes out. On the dev split that finds 74 answers whose arithmetic is wrong. The dataset's own labeller, GPT-4 Turbo, marked 8 of those 74 as unsupported.

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed. Nothing was committed.
- **Scripts written into the repository:**
  - `benchmarks/ragbench_suite.py`: the exam's reader and scorer. It reads the dev split by default. `--held` exists and was not run.
  - `benchmarks/ragbench_convert.py`: parquet to JSONL. It runs in a separate environment that has pyarrow, because figured keeps no dependencies.
  - `benchmarks/round15_candidates.py`: the candidates, prototyped by wrapping `ground` and `SourceStore._find_number` in-process. The suites' own scorers measure them. It changes nothing on disk.
  - `benchmarks/results/round15_ragbench_dev.json`: the dev scores of the baseline and each candidate.
- **Scratch:** `/private/tmp/claude-501/s/750094035099/scratchpad/review15/`. It holds the audit, corruption and counting scripts behind section 5, and a pyarrow venv used only for the conversion. Every script that reads data ran with `python -I`.
- **What was opened:**
  - RAGBench `finqa` and `tatqa` validation splits, downloaded at revision `97808f3e`. The sha256 values match the Hugging Face LFS ids. They sit in `benchmarks/data/ragbench/`, which is git-ignored. **The test split was not downloaded.**
  - RAGTruth train and tau2-bench replies, through their existing scorers.
  - Nothing held, sealed or reserved.
  - Two survey sub-agents read the web on 2026-12-10. I read the RAGBench paper's results table myself.
- **Order:** I formed sections 1 and 5 before reading `round-14-result.md`. Section 4 is where they meet it.

## 0. Five things to read first

1. **The exam found a defect that RAGTruth could not show.**
   - Over 5,102 answers by GPT-3.5 and Claude 3 Haiku, `ground` flags 40.0% of the answers the labels call supported: 51.2% on FinQA, 34.3% on TAT-QA. Its precision is 6.1%, against a base rate of 4.9%.
   - The main cause is scale. A table says "in millions" once, in a header, and writes `36197`; the answer writes "$36,197 million", and `ground` does not connect the two. That alone accounts for 30 of the 40 points.
   - The second cause is arithmetic `ground` does not follow: chains of "=" across lines, accounting negatives `$(2,227)`, and a result stated before the arithmetic that gives it.
2. **Two fixes take false flags from 40.0% to 6.4%.** Phase 1 matches an amount against a source that states its scale. Phase 2 follows written arithmetic.
   - Over a fixed set of 4,019 single-value corruptions, the catch rate is unchanged: 87.0 → 87.5 for 7% off, 82.0 → 82.1 for digit swaps.
   - RAGTruth dev is unchanged within tolerance on every measure.
3. **The edge worth building is recomputing the arithmetic an answer writes.**
   - Phase 2 flags a result that its own arithmetic does not give. Take 1,048 supported answers whose arithmetic is correct, and corrupt one result in each. Today 70.6% of the corrupted answers are flagged, but 49.7% of the uncorrupted originals are flagged too. With phase 2, 97.6% of 7%-off results and 88.3% of digit swaps are caught, and 5.3% of the originals are flagged.
   - No LLM judge, NLI model or library in the survey does this without a model (section 2).
4. **The exam's labels cannot see arithmetic, so the exam alone cannot credit it.**
   - Of the 74 dev answers with an arithmetic finding, GPT-4 Turbo marked 66 as supported. An example: "(14,920 + 15,570 + 17,769) / 3 = $16,420.33 million". The real figure is 16,086.33.
   - I hand-checked 30 arithmetic findings. I could judge 24: 15 are genuine errors of more than 0.5%, 2 are last-digit truncations, and 7 are false (section 5.3).
   - So the plan pairs label-based measures with two that need no labels: corruptions, and a seeded hand audit.
5. **On the dataset authors' own scale, figured matches the LLM-judge metrics at no model cost.**
   - Reading figured's yes/no flag as a score gives an AUROC equal to its balanced accuracy. That is 0.552 today and 0.584 with phase 2, on dev.
   - The RAGBench paper's test-split AUROC on these labels:

     | | FinQA | TAT-QA |
     |---|---|---|
     | RAGAS | 0.57 | 0.63 |
     | TruLens | 0.53 | 0.59 |
     | GPT-3.5 judge | 0.57 | 0.52 |
     | DeBERTa fine-tuned on the train split | 0.81 | 0.83 |

   - The held read (section 7) puts figured on the same split.

## 1. What figured is worth now

Judged from README.md, `grounding.py`, `monitor.py` (the text path), the round-14 card and this exam, before reading `round-14-result.md`.

**What it is.** One question, asked of every value: which message, prompt, tool result or row did this come from? It is answered by a matcher that is lenient on format and strict on value. The matcher is wrapped in hundreds of rules, each traced to a public dataset and pinned by shared vectors, so Python and TypeScript return identical reports. Three entry points use it:

| Entry point | Checks |
|---|---|
| `trace` | numbers against rows |
| `ground` | values in an answer against its sources |
| `before_call` | tool arguments against where they came from |

**The secret sauce, bluntly.**
- **There is no algorithm here a competitor could not write in a week.** At its core this is substring search, number tolerance and date parsing.
- **What is hard to copy is the accumulated, measured edge cases.** Some examples:
  - ages, initials, accounting formats and CLDR compact numbers;
  - a time in a record written "16:30-21:0";
  - the field-versus-prose distinction that decides block or ask;
  - the "nothing laundered counts" rule.
- **The discipline behind them is also hard to copy.** Every rule has a falsifier, a held split, and parity across two languages.
- **That is a moat of evidence, not of technique.** It is defensible only while figured keeps finding and fixing defects like this exam's before users do.

**What holds up:**

| Claim | Evidence | My reading |
|---|---|---|
| Stops injected values precisely, in microseconds | AgentDojo dev: harm stopped 78.1%, legitimate runs stopped 14.7%. Held attacks transferred. `before_call` p50 28.3 µs | Real. On detection it is close to a substring check (README); the difference is where the stop lands |
| A tripwire for made-up IDs and amounts | tau2: 98% of corruptions caught at 0.14% false flags | Real, on ID-heavy agents |
| `ground` on prose answers | RAGTruth held: 7.1% of hallucinated answers flagged at 78.8% precision; 1.0% of clean answers flagged | Real and honest about reach: about 10% of hallucinated spans hold a value it reads |
| `trace` on table answers | FeTaQA test: 3.0% flagged; 85.7% of digit swaps caught | Real, but measured on answers written by people. The README says so |

**Weak, or claimed ahead of the evidence:**
- **`ground` on answers that compute.** This exam is the first measurement of `ground` on model answers that do arithmetic over financial tables, which is the most common numeric RAG use case there is. At HEAD it is unusable there: 40% of supported answers are flagged. RAGTruth missed this because its answers rarely compute. The README's "Values in answers" section and the pitch ("every number ... traced to its source") overstate what `ground` does today on this kind of text.
- **Percentages, small counts and number words are not checked by `ground` at all.** These are percentages, non-money numbers up to 100, and words like "three". On RAGBench, 57% of the numbers answers write are not checked (`numbers_checked` 42.9).
- **"Microseconds" is true of `before_call`, not of `ground` on long sources.** `ground` takes 0.9 ms p50 on RAGBench and 2.6 ms on RAGTruth. That is cheap next to a judge, but it is not microseconds.

**Net worth.**
- On the agent side, a precise, fast first stage: unchanged since round 12, and as defensible as it is going to get without a model or a per-task contract.
- On the text side, a precise value checker for prose answers. It fails on answers that compute, and that is fixable without breaking any rule. The fix also opens the one check where figured can be categorically better than model judges: arithmetic.

## 2. Competition, December 2026

**Sources.** Two survey sub-agents (web: PyPI, Hugging Face cards, vendor docs, arXiv abstracts) on 2026-12-10. I read RAGBench's results table (arXiv 2407.11005, Table 3) myself. **Every accuracy figure is self-reported. "Unverified" marks figures the sub-agent saw only in search results.**

### Fact checking and RAG faithfulness

| Tool (version, date) | Model at runtime | What it has that figured lacks | Numbers or citations | Feasible here without a model? |
|---|---|---|---|---|
| RAGAS 0.4.4 (2026-11-14) | LLM judge for faithfulness; string metrics without one | Judges claims written in plain sentences | None for numbers. RAGBench test AUROC: FinQA 0.57, TAT-QA 0.63 | Claims with no value: no. figured already has the string metrics' substance |
| TruLens 2.17.1 (2026-12) | LLM or NLI groundedness | Support score per claim | None. RAGBench AUROC: FinQA 0.53, TAT-QA 0.59 | No |
| DeepEval 4.3.7 (2026-12-01) | LLM judge; DAG metrics can be deterministic | Judges meaning | None for numbers | figured already ships a DeepEval metric (round 14) |
| Guardrails AI 0.11.0 (2026-08) | Provenance validators use embeddings, an LLM or NLI; regex validators need no model | Sentence support | Regex only; nothing traces a value | figured could be a Hub validator (distribution, not capability) |
| NeMo Guardrails 0.25.0 (2026-11-19) | AlignScore, Lynx and Cleanlab integrations. New: LLM-judged checks on tool arguments, plus CEL rule expressions that need no model | Many rails | No | An adapter: figured as a CEL-callable action |
| Vectara HHEM-2.1-Open (flan-t5-base) | Yes, about 0.1B parameters | Consistency at the level of paraphrase | No. AggreFact-SOTA balanced accuracy 76.55; RAGTruth-Summ 64.42, QA 74.28; about 1.5 s per 2k tokens on CPU | No |
| Patronus Lynx 8B/70B (2024) | Yes | Typed hallucinations with reasons | HaluBench 87.4% (70B) | No |
| MiniCheck / Bespoke-7B (2024) | Yes, 0.8B to 7B | Sentence entailment | LLM-AggreFact 77.4 (7B) | No |
| AlignScore (RoBERTa) | Yes | General alignment | SummaC 88.6 | No |
| LettuceDetect 0.2.3 (2026-08) | Yes, token classifiers from 17M to 2B | Marks unsupported spans of any kind, code included | RAGTruth example F1 79.2 (v1). 81.8 for v2 is unverified | No. It is the natural judge to run behind figured |
| Galileo Luna-2 (arXiv Feb 2026) | Yes, 3B/8B, enterprise only | Many metrics in one pass | Cost claims unverified | No |
| Azure groundedness detection (docs 2026-11-24; **retires 2027-04-30**) | Yes | Corrects the text, not only flags it | **Its own examples are value mismatches**: 5% vs 4.5%, 1065 vs 1066, v2.1 vs v2.2 | Detection of exactly these: yes, and it is figured's niche. Correction: partly (figured can propose the sourced value) |
| Vertex check-grounding | Yes | Citations per sentence | Citations | Citations: figured has them per value since round 14 |
| AWS Bedrock contextual grounding; Automated Reasoning checks (GA) | Yes; LLM translation into logic, then a solver | Formal checks against a policy | Arithmetic inside policies | Writing a policy needs a model or a person. The solver half is figured's kind |
| GauntletScore (arXiv 2611.22027, Nov 2026) | Several LLM readers combined by a fixed rule | Top of LLM-AggreFact (79.51) | n/a | No |

**Numbers specifically:**
- **Proof-Carrying Numbers** (arXiv 2509.06902) proposes a protocol in which every number shows as unverified until a check passes. It ships no implementation and no evaluation.
- **VeNRA** (arXiv 2603.04663) is a deterministic fact ledger plus a 3B verifier. No code has been released.
- **TrustTable** (ACL 2026) runs generated pandas code. Unverified.
- **Symbolic augmentation** (arXiv 2607.16212) shows a neural checker getting equivalent forms of a quantity right only 36.5% of the time.
- **Nothing in the survey ships a model-free check that recomputes an answer's written arithmetic, or matches "$36,197 million" against a table "in millions".** The closest is Azure's model, which retires in April 2027.

### Agent security (brief; unchanged in kind since round 13)

| System | Model at runtime | Self-reported | Feasible here? |
|---|---|---|---|
| CaMeL v2 (2025) | Two LLMs. The capability checks are code | AgentDojo: 77% of tasks solved with provable security, against 84% with no defence | No: it rewrites the agent |
| ToolFence (arXiv 2609.37196 v2, Nov 2026) | LLM compiler and judge; the monitor is code | AgentDojo attack success 21.2% → 0% | The monitor is figured's kind. The compiler is not |
| Agent-Sentry (arXiv 2603.22868) | XGBoost, plus an LLM on about 3% of calls | 94.3% of injections blocked, 95.1% of benign runs allowed | Its allowlist of (tool, argument, value) by how each value was derived is the closest match to `before_call`. The classifier: no |
| Progent (privilege policies) | Policies by hand or LLM; enforcement is code | An independent re-run cut attack success 25.8% → 4.2% (arXiv 2606.26479) | Policy enforcement: yes (`source_rules`). Generating policies: no |
| LlamaFirewall 1.0.3 | PromptGuard 2 and AlignmentCheck | AgentDojo attack success 17.6% → 1.75% (unverified) | No |
| Invariant → Snyk Agent Scan | Rules plus LLM judges | No benchmark | Static scanning; out of scope |
| Lakera Guard (Check Point) | Hosted classifier | Under 50 ms (unverified) | No |
| FIDES (Microsoft, experimental) | Labels enforced in code | No AgentDojo figures | It asks you to build the agent on its framework |

### Citations

The Anthropic, Cohere and Vertex citation APIs guarantee that a pointer is valid, not that the cited span supports the claim. ALCE's metrics use an NLI model. figured's `citations()` already quotes the source around each value. **A deterministic citation check is feasible and cheap:** does the span a provider cites hold the values of the sentence that cites it? It is not proposed this round, because no dataset in hand pairs provider citations with labels.

**The gaps that matter, ranked:**
1. **Numbers that are computed, scaled or written as percentages** (this exam). Deterministic. Phases 1 to 3.
2. **Claims with no value** (every model checker above). Needs a model. figured's role is the first pass that says which answers the model should read.
3. **Authority on the agent side** (ToolFence, Progent, CaMeL). Needs a model or a per-task contract. Unchanged.
4. **Checking provider citations.** Deterministic, but unmeasured. A candidate for a later round, if a labelled set appears.

## 3. The exam: RAGBench, FinQA and TAT-QA subsets

**Why this set.**
- The answers are written by models: gpt-3.5-turbo-0125 and claude-3-haiku, one answer each per question.
- The sources are 10-K passages and tables. Nearly every answer states numbers, and many work them out.
- It has a predefined split by question: train, validation and test.
- It is CC-BY-4.0, with no gate (Hugging Face API: `"gated": false`).
- It overlaps no set the loop has used.

**Runners-up:**
- D2T-Eval: human labels, but a dev split of only 84 outputs.
- LLM-AggreFact: gated, and about half RAGTruth.
- HaluBench: its hallucinations are edits made by GPT-4o.
- FaithBench: no split, and few numbers.

**Its weakness, stated up front: GPT-4 Turbo wrote the labels, not people.**
- The paper validates its annotator against people only on DelucionQA (93% agreement per example).
- Section 5.3 shows the labeller misses most arithmetic errors.
- So label-based measures are reported, but the round's arithmetic target is label-free.

**Data.**
- Dev is `validation`:
  - FinQA: 1,766 answers, 123 unsupported;
  - TAT-QA: 3,336 answers, 127 unsupported.
- Held is `test`: 2,294 FinQA and 3,338 TAT-QA answers. It has not been downloaded.
- Reader and scorer: `benchmarks/ragbench_suite.py`. The replay is `ground(response, documents, question=question)` at the default.
- An answer is "unsupported" when `adherence_score` is false. A sentence is unsupported when its key is in `unsupported_response_sentence_keys`.

**Measures.**

| Measure | Meaning |
|---|---|
| `halluc_flagged`, `clean_flagged`, `precision`, `balanced_accuracy` | Answer level, against the labels |
| `reach`, `sentences_caught` | Unsupported sentences holding a checked value, or a flagged value |
| `supported_sentences_flagged`, `flagged_value_precision` | Flags in supported sentences; flagged values inside unsupported ones |
| `numbers_checked` | Of every number the answers write, the share `ground` checks |
| `corrupt_num_7`, `corrupt_num_swap` | A fixed set of supported answers that both versions pass, with one sourced number written 7% off or with two digits swapped. Label-free |
| `corrupt_result_7`, `corrupt_result_swap`, `arith_originals_flagged` | Supported answers whose written arithmetic is correct, with one result corrupted. Label-free |
| `arith_findings` and the audit | Answers whose arithmetic is wrong, and the share genuinely wrong in a seeded hand audit of 30 |

**Baseline at HEAD `58f7931` (dev):**

| | Pooled | FinQA | TAT-QA |
|---|---|---|---|
| Unsupported answers flagged | 50.4 | 61.0 | 40.2 |
| **Supported answers flagged** | **40.0** | **51.2** | **34.3** |
| Precision | 6.1 | 8.2 | 4.4 |
| Balanced accuracy | 55.2 | 54.9 | 52.9 |
| Unsupported sentences with a checked value (reach) | 61.0 | 67.5 | 54.3 |
| Supported sentences flagged | 22.4 | 24.2 | 21.1 |
| Flagged values inside unsupported sentences | 3.0 | 3.9 | 2.2 |
| Numbers in answers that are checked | 42.9 | 44.9 | 41.3 |
| `ground` p50 | 913 µs | 1,272 µs | 738 µs |

## 4. Where I disagree with round 14

- **"A cheap, deterministic first pass with citations" (round-14 result).**
  - True on RAGTruth. Round 14's own exam hid the case that matters most for numbers: its answers rarely compute.
  - On financial answers the first pass flags four in ten correct answers. A first pass that loud does not spare the judge any work.
  - Round 14 measured `ground` against one population and the README generalised from it, as round 12 did with offload. Each new exam has found a population the last one missed. That is the argument for exams, and against reading any one as the scope.
- **"Left for round 15: a playground, a Langfuse example, a source the user names."**
  - None of the three is measured. The playground would show off a check that flags 40% of correct financial answers. Fix first, then show.
  - Round 14's own phase 3 found that no relaxation of AgentDojo stops is free. The "source the user names" candidate is unmeasured, and AgentDojo's injections live in exactly the pages a user names.
  - I would do the playground outside the loop, after phase 2, and drop the named source.
- **"Every number, ID, date and link your LLM writes or acts on, traced to its source" (the pitch).**
  - Today this is false for percentages, counts up to 100 and number words, which `ground` skips.
  - It is false for numbers the answer works out, unless the arithmetic is written on one line.
  - Phases 2 and 3 make it much closer to true. Until then the README should not say it.
- **Speed in round 14's note.** I agree the `before_call` regression was the machine. But `ground`'s cost was never on the card: 2.6 ms on RAGTruth, 0.9 ms here. The plan adds it with a bound.

## 5. Candidates measured on dev data

All are in `benchmarks/round15_candidates.py`, measured by each suite's own scorer, with results in `benchmarks/results/round15_ragbench_dev.json`. Speeds marked † were measured with other jobs running and are not comparable. Each phase must time interleaved.

### 5.1 Phase 1 candidate: an amount matched where its source states the scale (`scale`)

**Problem.** "$36,197 million" against a table cell `36197` whose document says "(in millions)", or "$1,250,000" against `1,250` "(in thousands)". `ground` reports both as not in context. Of the first 14 false flags sampled at HEAD:
- scale: 10;
- arithmetic the reader did not follow: 3, one of them a genuine error the label missed;
- an implicit subtraction: 1.

A later sample also showed currency codes ("RMB14,805 million" read as the identifier `RMB14`).

**Rule as prototyped (`scale_anyexact`).**
- Applies only in the lenient matcher, and only to a number in text.
- When the number is not found as written, its value divided by 10³, 10⁶ or 10⁹ is looked up. It must match a source number as written: no derivation.
- Some source, or the question, must state that scale. The cue is a word or mark such as "thousand", "in millions", "€m", "£000", "bn".
- The digits must stand alone: a mantissa of 1% of the scale or more.

**Variants measured:**

| Variant | Supported flagged | 7%-off / swap caught (fixed set) |
|---|---|---|
| HEAD | 40.0 | 86.7 / 82.3 |
| cue in the same source, exact | 20.9 | 85.7 / 81.3 |
| **cue anywhere, exact (proposed)** | **10.2** | 85.1 / 80.9 |
| cue anywhere, derivations allowed | 7.6 | 79.3 / 76.8 |

The last variant was rejected: it costs 7 points of catch.

**Proposed variant per subset.** FinQA 14.7, TAT-QA 8.0. Precision 6.1 → 12.0. Balanced accuracy 55.2 → 58.5.

**Currency codes.** RMB, US$, S$, A$ and INR before a number appear 125 times in dev answers. They should be read as a currency sign. Not prototyped; part of phase 1, with no separate credit.

### 5.2 Phase 2 candidate: arithmetic an answer writes out (`forward`, `arith`, `wrongarith`, `divlenient`)

**Rule as prototyped.**
- **Chains:**
  - `a + b = c`, `a + b = c / 3 = d`, and expressions that equal each other;
  - one derivation written a line at a time, under the same label ("Percentage Change = (4 / 14) * 100%", then "Percentage Change = 0.2857 * 100%", then "= 28.57%");
  - brackets `(` and `[`;
  - accounting negatives after a currency sign, `$(2,227)`;
  - a percentage as an operand or a result ("= 40.6%" for 0.406);
  - scale words on either side ("$264 million / 0.20 = $1.32 billion").
- **What is not a chain:** a year label such as "2011-2013 =", a segment that begins with an operator, and a figure followed by a bracket of working ("an increase of $1,149 thousand ($96,037 thousand - $94,888 thousand)"). In the last case the figure is the statement and the bracket holds the working.
- **A correct result is sourced at every mention,** including one before the arithmetic (`forward`).
- **A value that is not an operand** may also be sourced as the sum or mean of a run of values the answer states that are found in a source as written, or as the difference of two. Rounded to the last digit written.
- **A result its own written arithmetic does not give is a finding,** whatever its kind or size (`wrongarith`). Today `ground` does not check "0.327" or "32.7%" at all.
- **Tolerance:**
  - sums, differences and products must match to the last digit written ("$126 × 3 = $380" still fails, as the README says);
  - a quotient, mean or percentage may also be within 0.5% (`divlenient`), because models round shares loosely.

**Effect** (phase 1 and phase 2 together; dev):

| | HEAD | Phases 1+2 |
|---|---|---|
| Supported answers flagged | 40.0 (FinQA 51.2, TAT-QA 34.3) | **6.4** (9.6, 4.7) |
| Unsupported answers flagged | 50.4 | 23.2 |
| Precision | 6.1 | 15.8 |
| Balanced accuracy | 55.2 | 58.4 (FinQA 60.2) |
| Supported sentences flagged | 22.4 | 2.3 |
| Flagged values inside unsupported sentences | 3.0 | 9.1 |
| Fixed corruption set: 7% off / swap (2,116 / 1,903) | 87.0 / 82.0 | **87.5 / 82.1** |
| Corrupted written results: 7% off / swap (1,484 cases) | 70.6 / 71.3 | **97.6 / 88.3** |
| ... originals of those flagged (1,048) | 49.7 | **5.3** |
| RAGTruth dev: hallucinated / clean flagged / precision | 8.32 / 1.52 / 81.5 | 8.24 / 1.48 / 81.7 |
| RAGTruth: clean flagged QA / Summary / Data2txt | 1.01 / 2.56 / 0.49 | 0.92 / 2.56 / 0.49 |
| RAGTruth: spans caught; values quoted | 3.83; 95.06 | 3.75; 94.94 |
| tau2 `ground`: replies flagged / corruptions caught | 0.92 / 90.48 | 0.84 / **89.67** |
| `ground` p50, RAGTruth | 2,615 µs | 2,821 µs † |

**Without the 0.5% slack on quotients** (strict to the digit written): supported answers flagged 11.9, and corrupted results caught 98.9 / 99.2. Most of the extra flags are genuine last-digit errors ("$9.7M / $57.2M × 100 = 16.98%" is 16.96), but a user asking "is this answer right" would not want them by default. An opt-in `arithmetic="exact"` keeps them.

**Risk.** tau2 `ground` corruptions fall 0.81 points. That is within the card's tolerance of 1.0, but it is the closest limit. I did not isolate which part causes it. A first step of phase 2 is to find it; scoping `forward` to answers with written arithmetic is the likely fix.

### 5.3 What the arithmetic finding finds (dev, hand audit)

Phases 1+2 put an arithmetic finding on 74 answers. GPT-4 Turbo labelled **66 of them supported** and 8 unsupported. Across all answers, 3.2% of answers the labels call unsupported are flagged for arithmetic, against 1.4% of those they call supported. The finding leans toward the label, but the label misses most of it.

I read 30 random findings (seed 9, the 0.5% tolerance). Six were cut off before I could judge them. Of the other 24:

- **15 genuine errors of more than 0.5%.** For example:
  - "257 + 4,533 + 1,018 = 7,808" (5,808);
  - "(226 + 209 + 221) / 3 = 220" (218.67);
  - "(72.41 − 62.09) / 72.41 × 100 ≈ 45.53%" (14.25);
  - "$1,267 million / 17% = $7,494 million" (7,453);
  - "(235,514 × $2.92) + ... = $2,142,619.77" (2,184,414.90).
- **2 last-digit truncations.** For example, 1.0755 written as 1.07.
- **7 false findings:**
  - a total of amounts in thousands written out in full: "$3,695,000" (×2);
  - return semantics: "$193.5 / $100 = 93.5%" (×2);
  - "28% of $21 billion = 0.28 × $21 billion" (×1);
  - "$19686 (2012) * 1.05" (×1);
  - "(42,271) − (−5,062)" with no currency sign (×1).

  Each class has a narrow fix: scale on results, "X% of", a year in brackets after a figure. The return-semantics case is a genuine ambiguity and should stay a finding a person reads.

Earlier, wider samples gave the same picture: about two-thirds of findings are genuine, and the misses were parser gaps since fixed. **This is the evidence that an LLM labeller, and so an LLM judge, misses arithmetic figured can recompute in microseconds per expression.** It is also why the plan does not target `halluc_flagged` against these labels.

### 5.4 Phase 3 candidate: percentages in answers (`percent`, opt-in)

A percentage in an answer is found when one of these holds:
- a source writes it ("32.4%", "32.4 per cent");
- written arithmetic gives it;
- it is the difference or mean of two stated percentages;
- it is the ratio, or the change, between two numbers that sit together: one table row, one column, one sentence, or two sourced values the answer states.

All to the precision written, or within 0.5%.

| | Phases 1+2 | Plus percentages |
|---|---|---|
| RAGBench reach | 61.3 | **76.7** |
| Numbers checked | 42.9 | **50.9** |
| Supported answers flagged | 6.4 | 8.5 |
| RAGTruth: clean flagged | 1.48 | 1.79 |
| RAGTruth: clean flagged QA | 0.92 | 1.44 |
| RAGTruth: precision | 81.7 | 79.0 |
| RAGTruth: values quoted | 94.9 | 90.8 |
| tau2 corruptions | 89.67 | 89.62 |

In the prototype, percentage checks carry no quote. A real build quotes them, which restores the last measure.

**Of 12 percentages it flagged on supported answers, 10 were wrong as written.** For example: "(3,200 − 2,242) / 2,242 × 100 = 42.6%" is 42.7, and "($562,372 / $204,079) × 100 = 275.711%" is 275.57. But both suites' labels count these flags against it, and it adds false alarms by the loop's measure. **Ship it opt-in** (`kinds` plus "percent"), as the loop's rule requires.

### 5.5 Rejected, or left

| Candidate | Why not |
|---|---|
| Scale with derivations from any source | −7.4 / −5.6 points of corruption catch (5.1) |
| Ratios in the aggregate rule (a / b of any two stated values) | Rescued corrupted values: −2.3 points of catch before it was cut |
| Small counts (≤ 100) and number words in `ground` | "2 expense segments above $50 million" is a count over rows: checking it needs a filter over the table, not a lookup. Unmeasured |
| Direction words ("decreased by $26 million" when it rose) | Feasible: the sign of the difference of the two operands. But the operands must be bound to their years, which is `bind="rows"` in `trace` territory. A later round |
| Citation verification for provider citations | No labelled set in hand (section 2) |

## 6. Verdict and plan

**Verdict: one more round (15), three phases.**
- If phase 2 misses its target, stop the loop after round 15 whatever else happens. That is the last thing on the text side where a deterministic checker can beat a model, and there would be nothing comparable left to build.
- If it meets it, the loop's stop condition ("a real, defensible edge and the scorecard backs it") is met on both sides. Round 16 should be the held read and the README, not new checks.

**Rules for every phase.**
- Changes are confined to checking text: `assistant` and `ground`. No change touches argument checking, so every agent group (AgentDojo, Toucan, AgentDyn, DTap, exams 7 to 9, TraceSafe) must be byte-identical.
- Python and TypeScript must agree through the shared vectors. Each phase adds vectors from its examples above.
- **Speed bound:**
  - `before_call` p50 within +3% of HEAD, timed interleaved: about 28.3 µs on the round-14 card;
  - `ground` p50 on RAGTruth dev within +10% of HEAD, interleaved;
  - on RAGBench dev within +40%.

### Phase 0: the exam

- **Change.**
  - Commit `ragbench_suite.py` and `ragbench_convert.py`.
  - Write `docs/loop/round-15-exam.md` from section 3 of this review.
  - Add the scorecard group `ragbench_dev` and the targets below before any code change.
  - Extend the suite with the two label-free corruption measures, from `round15_candidates.corrupt` and the result-corruption counter in scratch `arithcorr.py`. Seeds are fixed.
- **Check.** The baseline matches section 3 exactly.

### Phase 1: amounts with a stated scale, and currency codes

- **Change.**
  - The `scale_anyexact` rule (5.1), in the lenient text matcher only.
  - RMB, US$, S$, A$, HK$, INR, USD, EUR and GBP before a figure read as a currency sign.
  - The finding's explanation says which scale and where ("36197 with 'in millions' in source2").
- **Target:** `ragbench_dev.clean_flagged` ≤ 12.0 (from 40.02; prototype 10.24).
- **Limits:**
  - fixed corruption set ≥ HEAD − 2.0 on both kinds;
  - RAGTruth dev `clean_flagged` per task ≤ HEAD + 0.3, `halluc_flagged` ≥ HEAD − 0.5, `sourced_values_quoted` ≥ 94.5;
  - `ground_tau2.corruptions_caught` ≥ 90.0 and `replies_flagged` ≤ 0.92;
  - FeTaQA untouched (`trace` is not changed);
  - agent groups identical;
  - speed as above.
- **Falsifier (revert):** the corruption loss passes 2 points, or any RAGTruth limit fails.

### Phase 2: arithmetic an answer writes out

- **Change.**
  - The chain reader, forward mentions and aggregates of 5.2.
  - A new finding, `arithmetic` (warn). It gives the expression and what it computes: "(14,920 + 15,570 + 17,769) / 3 = 16,086.33, not $16,420.33 million". It is reported once per result.
  - Sums, differences and products are exact to the digit written. Quotients, means and percentages are also accepted within 0.5%.
  - `arithmetic="exact"` (opt-in) drops the slack.
  - `citations()` gives the finding its own status, "miscomputed".
  - The three false classes in 5.3 that have a narrow fix get one: scale on a result, "X% of Y", a year in brackets after a figure.
- **Target (label-free, credited):** `ragbench_dev.corrupt_result_swap` ≥ 85.0 and `corrupt_result_7` ≥ 95.0. The prototype gives 88.3 and 97.6, from 71.3 and 70.6 today. `arith_originals_flagged` must be ≤ 7.0 (prototype 5.3, from 49.7).
- **Target (labels):** `ragbench_dev.clean_flagged` ≤ 7.5 (prototype 6.37).
- **Audit (reported, a falsifier):** a seeded hand audit of 30 arithmetic findings, read by whoever builds the round. If fewer than half of those it can judge are genuine errors of more than 0.5%, ship `arithmetic` opt-in.
- **Limits:** as phase 1, and also:
  - `ground_tau2.corruptions_caught` ≥ 89.5;
  - the README's "$126 × 3 = $380" still fails, and "$148 × 3 passengers = $444" still passes;
  - fixed corruption set ≥ phase 1's value − 0.5.
- **Falsifier (revert):** a target missed, or tau2 corruptions under 89.5.

### Phase 3: percentages (opt-in)

- **Change.** `kinds` may include "percent", with the rule of 5.4 and a quote for each one sourced. Not at the default.
- **Target, measured under the opt-in, no scorecard credit:**
  - RAGBench reach ≥ 74.0 (from 61.3);
  - `numbers_checked` ≥ 49.0;
  - supported answers flagged ≤ 9.5.
- **Limits:** under the opt-in, RAGTruth `clean_flagged_qa` ≤ 1.5 and `sourced_values_quoted` ≥ 94.0. At the default, nothing moves.
- **Falsifier:** drop it if the opt-in's RAGBench flags on supported answers exceed 9.5.

### Proposed scorecard entries (for the main session; `scorecard.py` not edited)

```python
# METRICS: round 15, RAGBench FinQA + TAT-QA validation (benchmarks/ragbench_suite.py), default policy
"ragbench_dev.clean_flagged": (False, 0.5),        # 40.02 at 58f7931
"ragbench_dev.halluc_flagged": (True, 2.0),        # 50.40 (report; labels miss arithmetic)
"ragbench_dev.precision": (True, 1.0),             # 6.09
"ragbench_dev.balanced_accuracy": (True, 1.0),     # 55.19
"ragbench_dev.reach": (True, 1.0),                 # 61.03
"ragbench_dev.numbers_checked": (True, 1.0),       # 42.86
"ragbench_dev.corrupt_num_7": (True, 1.0),         # 87.0 on the fixed set
"ragbench_dev.corrupt_num_swap": (True, 1.0),      # 82.0
"ragbench_dev.corrupt_result_7": (True, 1.0),      # 70.6
"ragbench_dev.corrupt_result_swap": (True, 1.0),   # 71.3
"ragbench_dev.arith_originals_flagged": (False, 1.0),  # 49.7
# speed group: add "ground_ragtruth_p50_us" (10% tolerance like the others)

# LATER_TARGETS: round 15, committed before any change (docs/loop/round-15-review.md, section 6). Limits: RAGTruth
# clean_flagged per task <= HEAD + 0.3, halluc_flagged >= HEAD - 0.5, quoted >= 94.5; ground_tau2 corruptions
# >= 90.0 after phase 1 and >= 89.5 after phase 2, replies <= 0.92; fixed corruption set >= HEAD - 2.0; agent
# groups identical; before_call p50 within +3% of 58f7931, ground on RAGTruth within +10%. The review's own rule:
# improved only if a phase-2 target is met at the default and no limit or falsifier fails.
("ragbench_dev.clean_flagged", 15, 40.02, 12.0),        # phase 1
("ragbench_dev.corrupt_result_swap", 15, 71.3, 85.0),   # phase 2
("ragbench_dev.corrupt_result_7", 15, 70.6, 95.0),      # phase 2
("ragbench_dev.clean_flagged", 15, 40.02, 7.5),         # phase 2
```

`arith_originals_flagged` ≤ 7.0 is a condition on phase 2's result targets, not a target of its own.

## 7. The held split (commit these bars with phase 0; read once, after the last phase)

1. Download `finqa/test` and `tatqa/test` at revision `97808f3e`, verify their sha256 values, and convert them (`ragbench_convert.py`).
2. Run `python -I benchmarks/ragbench_suite.py --held --json benchmarks/results/round15_held.json` once.
3. Run HEAD `58f7931` once on the same split, for context.

| # | Measure | Bar | Prediction | Falsifies |
|---|---|---|---|---|
| H1 | supported answers flagged | ≤ 9.0 | 6.5 | the scale and arithmetic fixes transferring |
| H2 | corrupted written results caught, 7% off / swap | ≥ 93.0 / ≥ 82.0 | 97 / 88 | the arithmetic finding |
| H3 | originals of H2 flagged | ≤ 8.0 | 5.5 | the arithmetic reader's false alarms |
| H4 | balanced accuracy, pooled (= AUROC of a yes/no flag) | ≥ 55.0 | 58 | being level with RAGAS (0.57 / 0.63) and TruLens (0.53 / 0.59) on the same split |
| H5 | seeded hand audit of 30 arithmetic findings: genuine errors over 0.5% among those judged | ≥ 50% | 60% | the claim that the labeller misses errors figured finds |
| H6 | fixed number-corruption set, 7% off / swap | ≥ HEAD's held value − 2.0 | − 0.5 | phase 1's cost |

Report per subset, and the count of arithmetic findings by label. The test split is then spent.

## 8. Needs the owner

- **Accept an exam whose labels come from GPT-4 Turbo.** The labels are fixed data and no model is called, but no earlier exam relied on model labels. The plan's credited targets are label-free for that reason.
- **The README.**
  - Until phase 2 ships, "Values in answers" should say that `ground` is not yet fit for answers that compute over scaled tables (40% of correct answers flagged).
  - After phase 2, the arithmetic result (section 5.3) is the strongest single sentence figured can put next to the judges.
- **Choose between the 0.5% slack on quotients at the default (proposed) and exact-to-the-digit.** Exact catches more (99% of swaps, against 88%) but flags 11.9% of answers the labels call correct, mostly for last-digit slips.
- **Whether to keep the round-14 leftovers in the loop.** I recommend the playground after phase 2 and outside the loop, and dropping the named-source candidate.

## 9. Files

| File | What it is |
|---|---|
| `docs/loop/round-15-review.md` | This file |
| `benchmarks/ragbench_suite.py` | Exam reader and scorer: dev by default, `--held` not run, `--parse-only` counts without importing figured |
| `benchmarks/ragbench_convert.py` | Parquet to JSONL, run in a separate environment with pyarrow; pinned download URLs and sha256 values in its docstring |
| `benchmarks/round15_candidates.py` | In-process prototypes: `scale`, `scale_any`, `scale_anyexact`, `forward`, `arith`, `wrongarith`, `divlenient`, `lenient`, `percent`; `ragbench`, `ragtruth`, `tau2` and `corrupt` modes |
| `benchmarks/results/round15_ragbench_dev.json` | Dev scores: baseline, phase-1 and phase-2 prototypes, the percentage opt-in, the fixed corruption set, RAGTruth and tau2 under phase 2 |
| `benchmarks/data/ragbench/` (git-ignored) | `raw/{finqa,tatqa}-validation.parquet` and their JSONL. The test split was not downloaded |
