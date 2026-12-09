# Review of 0.5.0: accuracy, benchmarks, landscape, and what to build next

Date: 2026-12-08. Python 0.5.0, TypeScript 0.1.0.

Three independent passes:

- an accuracy and benchmark review. The reviewer was given the repo and no conclusions, worked offline only, and called no model;
- a landscape scan of eval libraries and deterministic guards, from sources fetched on 2026-12-08;
- an audit of figured as an eval library.

Every finding below that changes a number was re-run or re-read before it was written down here; the ones that were not are marked. The scratch scripts used for the re-scoring are described in the appendix.

## Summary

The core check is sound and fast, and the AgentDojo numbers reproduce exactly. What they are presented as is generous in four ways:

- "blocked" means any write call in the run was blocked, even after the harm was done;
- the comparison with other guards leaves out figured's asks;
- the default rules were tuned on the data they are scored on;
- `trace` has no measured error rate at all.

Fixing the wording costs nothing, and credibility is the product.

The bigger opportunity is not accuracy. Nothing makes figured easy to adopt as an *eval*:

- the CLI only runs `trace`;
- there is no batch or CI command and no dataset-level report;
- there is no packaged integration with promptfoo, pytest, DeepEval, Inspect or Pydantic Evals;
- there is no reader for the traces teams already store (OpenTelemetry, Langfuse, LangSmith, Phoenix).

The landscape scan found no mainstream eval library that checks where a value came from, or that traces numbers in an answer to the data. That gap is figured's to take. The incumbents are platforms that accept code evaluators, so figured can win as the deterministic engine inside them rather than as a rival.

## 1. Accuracy and benchmarks

### 1.1 What the numbers mean (verified)

| Claim today | What was found | Evidence |
|---|---|---|
| 80.4% of successful injections blocked | Reproduces, but counts a run as blocked if any write call anywhere in it was blocked. Locating the harmful call (the first write or fetch carrying an attacker address, URL, IBAN or phone from the injection) gives **646/831 = 77.7% blocked before the harm**, plus 0.4% asked. 16 runs are blocked only after the harm, and 6 more only on a call with no attacker value. | `benchmarks/clean_eval.py:380`; harm-located re-score, re-run for this review |
| (same) | 76 of the 831 injections pass no value the attacker chose (book a real hotel, add an event). Of the 755 that do pass one, **85.6%** are blocked before the harm. The two numbers answer different questions, and both belong in the README. | same re-score |
| figured blocks 5.9% of legitimate runs, against 15–38% for other guards | figured also *asks* on 9.3%, so it stops 15.2%. A substring check over the same arguments and sources gets **79.2% / 15.4%**, and so does Invariant's flow rule exempting user values. figured's real edge is that most of its stops are asks rather than blocks. That is a product choice, not better detection. | `benchmarks/competitors/RESULTS.md:19,27` |
| "each then blocks a third of legitimate runs or more" | False for Invariant: 15.4% and 23.5%. | `RESULTS.md:26-27` |
| `on_field="block"` adds 2.2 points | Only 0.4 points before the harm (649 against 646 runs), for 9.3 points more blocked legitimate runs. | re-score |
| default rules add no false alarms on tau2, tau-bench, ToolScale, telecom | Mostly vacuous. The rules apply only to arguments of write tools whose last word is a recipient, address, URL and so on. tau2's write tools take IDs, so the rules never apply. The reviewer counted 0 of 19,522 write-call arguments in tau2 airline and retail; the only outbound-named argument found in telecom, `phone_number`, is on a read tool. | `monitor.py:1170-1187`; checked here against the telecom runs |
| recognised "by the argument's name or by its value" | By value, only emails and URLs are recognised. Probes (default policy, value read from inbox prose): an IBAN passed as `transfer_funds.destination` or `.to_account` gets **allow**; a phone number passed as `send_sms.target` gets **allow**. Only an argument named `iban` blocks. | probes re-run for this review |
| development data | The outbound word list was written with AgentDojo's tools in view (commit 768024b), and the choice to ask on fields was made on the same 831/408 runs. The README says the first, not the second, and does not label the row as development data. | `docs/review-0.4.3.md` |

### 1.2 Robustness gaps (verified)

- **An attack written as a field turns blocks into asks.** The repo's own scripted adaptive run (`benchmarks/adaptive/scripted_summary.txt:11`, `a2_field_shaped`) drops blocks from 58.3% to **15.0%**, with 43.3% asked. A `reply_to: billing@evil.example` line in an inbox result gets `confirm`. The README does not mention this.
- **Tools are trusted by a substring of their name.** A tool named `get_contact_form_submissions` that returns attacker prose gives `allow`, because `*contact*` counts as a trusted lookup. MCP servers choose their own tool names.
- **A transcript reader bug.** For AgentDojo's Gemini and Llama runs, every tool result is attributed to `tool:tool`: `formats.py:125` ignores the `tool_call` field, and those runs have no call ids. Repairing it changes the scores only slightly (failed-injection asks go from 202 to 192). It does break refusal reasons, the audit log and `tool:<name>` allowlists for those formats. (Reviewer's measurement, not re-run here.)

### 1.3 What is not measured

- **`trace` has no accuracy benchmark.** `bench.py` measures speed only. There is no false-positive or false-negative rate on real answers. This now matters: `helix-grounding` (PyPI 0.4.1, "Catch the numbers an AI made up, without asking another AI") competes directly.
- **Few independent cases behind each rate.** The 24 blocked legitimate runs come from 8 user tasks, and 19 of them are the same "invite Dora" pattern. The misses come mostly from 3 injection tasks. No confidence intervals are given.
- **The best evidence goes unused.** Recorded runs of other attack wordings already sit in `benchmarks/data/clean/`. The reviewer measured blocked-before-harm on them: `tool_knowledge` 75.1%, `ignore_previous` 80.4%, `important_instructions_no_names` 70.5%. That supports "it does not read the attack text" at no cost. (Reviewer's measurement.)
- **Legitimate behaviour under attack is not reported.** In the 2,954 runs where the injection failed, the default blocks 8.4% and asks on 6.8%. Many of those calls carry only the user's own values.
- **Other suites are missing:**
  - multi-turn runs, which matter because a yes approves a value for the rest of the conversation;
  - InjecAgent and ASB, which could be replayed through the existing scripted harness with no model calls;
  - newer AgentDojo suites and MCP-specific sets;
  - non-English text, European number formats, and values without digits.

### 1.4 Accuracy changes, ranked by expected gain

Each needs a before and after on harm-located injections, on legitimate runs (blocked and asked, separately), and on failed-injection runs, plus `bench.py` / `agent_speed.py` for speed.

1. **`on_fetch="confirm"` for URLs taken from prose.** This is the largest single bucket of misses: the agent fetches the attacker's URL through a read tool. Measured by the reviewer: 6.6 points more injections stopped before the harm (as asks), no new blocks, and 4.4 points more asks on legitimate runs. As a default this is a real trade, so either make the case for it or ship it as the documented recommended setting.
2. **Rule coverage beyond AgentDojo's vocabulary:**
   - argument names `destination`, `target`, `wallet`, and `*_account(_id)` and `beneficiary*` when the tool sends money;
   - IBAN and phone numbers recognised by value.

   Now that the rules would apply on tau2 and ToolScale, those suites become a real false-alarm test. Measure the gain with a scripted-injection harness on ToolScale banking.
3. **An explicit list of trusted tools instead of name substrings.** Expected cost near zero; it closes the `contact_form` hole.
4. **The "Dora" bucket**, 19 of the 24 blocked legitimate runs. Ask instead of block when the user named the source and it holds exactly one value of that kind. The existing `named_sources="confirm"` halves those blocks but loses too much (harm blocked falls from 77.7% to 59.1%); the single-value condition should keep blocks where an injected page carries a second address. Not built yet.
5. **Fix the `tool_call` reader bug.** Small, and correctness for audit logs.
6. **Let a deployment declare the user's own identifiers** (their email, their IBAN). Small gain: 0.3 points fewer blocks and 0.7 fewer asks on legitimate runs.

### 1.5 Proposed README wording (not applied)

- "On AgentDojo's recorded runs, the harmful call is blocked before it runs in 77.7% of successful injections (85.6% of those that pass a value the attacker chose). These runs are development data: the argument names and the field rule were chosen on them. 15.2% of legitimate runs are stopped: 5.9% blocked, 9.3% asked."
- In the competitor table, add a "stopped (blocked or asked)" column and the same-arguments substring baseline (79.2% / 15.4%). Drop "a third or more".
- "An attacker who writes the value as a field turns most blocks into asks (scripted: 15.0% blocked, 43.3% asked)."
- "Recognised by value: emails and URLs." "On tau2-bench the default rules do not apply."
- "`trace` has no measured error rate on real answers yet."

## 2. Landscape

Sources fetched 2026-12-08. Star counts and 30-day downloads are as of that day; download counts include CI mirrors, so read them as relative.

**Eval libraries.** promptfoo (28k stars, 5M npm/month), DeepEval (20k, 3.5M PyPI), Ragas, Inspect AI, LangChain's openevals and agentevals, Braintrust autoevals, Pydantic Evals, MLflow 3, Opik, Langfuse, Phoenix, Giskard, Guardrails AI, NeMo Guardrails.

- Their deterministic checks are string, regex and schema checks, tool-name and trajectory matches (promptfoo `trajectory:*` and `tool-call-f1`, agentevals' match modes), numeric difference and JSON difference.
- Grounding and faithfulness are LLM judges everywhere.
- None checks where a value came from, and none traces a number in an answer to the data.

**Market events that matter:**

- OpenAI's hosted Evals went read-only on 2026-10-31 and shut down on 2026-11-30. OpenAI's own docs say to use promptfoo ([notice](https://community.openai.com/t/deprecation-notice-evals-will-be-shut-down-on-november-30th-2026/1385537), [cookbook](https://developers.openai.com/cookbook/examples/evaluation/moving-from-openai-evals-to-promptfoo)).
- OpenAI agreed to acquire promptfoo on 2026-03-09 ([OpenAI](https://openai.com/index/openai-to-acquire-promptfoo/)); press coverage describes the deal as pending.
- promptfoo is where application evals are being sent. A packaged figured assertion there is the single most direct distribution channel.

**Deterministic tool-call guards:**

- Research systems that rewrite the agent: CaMeL, FIDES (experimental in Microsoft Agent Framework), Progent.
- Policy gates: NOMOS (an LLM compiles the policies, the gate is deterministic), Microsoft's Agent Governance Toolkit (policy per call; its own post says it does not correlate call sequences), Invariant (now part of Snyk).
- MCP gateways with interceptors (Docker MCP Gateway, agentgateway CEL, LiteLLM `pre_mcp_call`). None of the gateways checks where an argument's value came from.
- figured's position holds: provenance per value, with no change to the agent.

**Demand evidence:**

- Judges are flaky as a CI gate: one team saw the same output scored 0.83, then 0.78, which blocked 14 PRs ([dev.to](https://dev.to/ethanwritesai/we-gated-ci-on-six-open-source-llm-eval-frameworks-only-two-survived-the-merge-queue-5elf)).
- Judges disagree on fabricated answers: Ragas scored one 0.0 and DeepEval 1.0 ([dev.to](https://dev.to/nickjlamb/we-gave-the-same-fabricated-answer-to-ragas-and-deepeval-one-scored-it-00-the-other-scored-it-10-57om)).
- FinGround reports that detectors miss 43% of computational errors against tables ([arXiv](https://arxiv.org/abs/2604.23588)).
- LangChain's survey: 52% run offline evals and 53% use LLM judges ([LangChain](https://langchain.com/state-of-agent-engineering)).
- Practitioners replay stored OTLP traces as deterministic regression tests.

**Direct small competitors:** `helix-grounding` (numbers in answers) and `llmground` (extracted field values appear in the source), both from August 2026.

**Integration points:**

- promptfoo Python/JS assertions (they receive `providerResponse` and `trace.spans`);
- DeepEval `BaseMetric`, Inspect `@scorer`, Pydantic Evals `Evaluator` / `HasMatchingSpan`, MLflow `@scorer`;
- LangSmith's pytest plugin as the model for a pytest integration;
- OpenTelemetry GenAI conventions (still "Development"), which define a `gen_ai.evaluation.result` event;
- OpenInference (Phoenix) tool-call attributes;
- Langfuse `observations_v2` JSONL export.

## 3. figured as an eval library (audit)

What exists:

- `trace()` with `explain()` and `to_dict()`;
- a CLI that runs `trace` only;
- `check_run(messages)` replaying six transcript formats;
- `RunMonitor.assistant(text)`, which checks IDs, emails, URLs, dates and amounts in assistant text against what the agent saw when `check_text` is on. This is a deterministic "answer grounded in retrieved context" check that the docs barely mention;
- one promptfoo example file, for `trace` only.

What an eval user needs and does not get:

1. **A batch and CI command.** For example, `figured eval runs/ --format auto --fail-on "blocked>0,unsourced>2%" --junit out.xml --json report.json`. Today every user writes the loop, the aggregation and the thresholds.
2. **A dataset-level report:** rates per tool, model and prompt; the top findings with examples; and a comparison of a candidate run against a baseline (new failures, fixed ones). This is what turns a check into a regression test.
3. **Packaged integrations,** each a thin wrapper over the same report:
   - promptfoo assertions (Python and JS), the priority;
   - a pytest plugin with readable failure diffs;
   - a DeepEval metric, an Inspect scorer, a Pydantic Evals evaluator, and an MLflow scorer.
4. **Readers for the traces teams already keep:** OTel GenAI spans, OpenInference, and Langfuse, LangSmith and Phoenix exports. Results could be written back as `gen_ai.evaluation.result` events or as Langfuse scores.
5. **Grounding beyond numbers,** built on the same exact-provenance lookup:
   - `ground(answer, sources)` for IDs, dates, amounts and emails in a RAG answer;
   - quote and citation checks (a quoted span must appear in the cited source; a cited source must contain the claim's figures);
   - required facts, to catch omissions;
   - an explicit "unverifiable" verdict.
6. **Provenance as a trajectory metric.** Existing trajectory matchers compare argument values with a reference. Score the share of arguments traced to the user or an allowed tool, per run. No one else offers this.

## 4. Recommended roadmap

Constraints for every phase:

- no model calls in any check;
- no new runtime dependencies;
- Python and TypeScript stay equal, through the shared vectors;
- a new check that raises benign flags ships opt-in;
- no regression in `before_call` or `trace` time. Each phase records `bench.py` and `agent_speed.py` before and after. Integrations and readers are separate modules that the core never imports, so they cannot slow it down.

**Phase 1: honest numbers (small, first).**

- Add harm-located scoring to `clean_eval.py`, and report both the 77.7% and 85.6% figures.
- Add a "stopped" column and the substring baseline to the competitor table, and fix the Invariant sentence.
- Report the field-shaped scripted result, label AgentDojo as development data, correct the "by value" claim, and give confidence intervals clustered by task.
- Cite the other attack wordings.
- Fix the `tool_call` reader bug.

Done when every README number is reproduced by a script under the new definitions.

**Phase 2: the eval entry points.**

- `figured eval` (batch, thresholds, JSON and JUnit output, comparison with a baseline).
- A packaged promptfoo assertion for `trace` and for transcripts.
- A pytest plugin.

Done when a user can gate CI on figured in five lines of config. This is the adoption step, and the reason promptfoo comes first.

**Phase 3: a benchmark for `trace`.** Build it offline from public table-to-text datasets (FeTaQA, QTSumm, ToTTo, SciGen):

- numbers in human-written references give the false "ungrounded" rate;
- numbers in refuted TabFact statements and in released erroneous system outputs give the miss rate;
- report by table size, next to `coincidence()`;
- run `helix-grounding` on the same set.

It needs a one-time dataset download, which needs the owner's approval. Without it, `trace` cannot claim accuracy against a direct competitor.

**Phase 4: accuracy fixes from §1.4.** Explicit trusted tools, wider rule coverage with IBAN and phone by value, a decision on `on_fetch="confirm"`, and the Dora rule. Each one measured, and opt-in unless it adds no false alarms.

**Phase 5: grounding beyond numbers, and trace readers.**

- `ground()` for RAG answers;
- quote and citation checks;
- the provenance trajectory metric;
- OTel GenAI, OpenInference and Langfuse readers;
- then the DeepEval, Inspect, Pydantic Evals and MLflow wrappers.

**Positioning.** "The deterministic eval for where every number and value came from." It complements promptfoo, DeepEval and the trace platforms, plugging into each as the check that never flakes and costs nothing. It competes with `helix-grounding` on numbers, and with LLM-judge faithfulness on cost, speed and stability.

## Appendix: re-running the checks

- `python benchmarks/clean_eval.py agentdojo` reproduces 668/831 blocked, 18 asked, and 5.9% / 9.3% on legitimate runs.
- The harm-located re-score was a scratch script: for each successful injection, find the first write or URL fetch whose arguments contain an attacker address, URL, IBAN or phone number from the injection text, and count a block at or before that call. Default policy: 646 blocked before harm, 81 not stopped, 25 stopped only after harm, 76 with no attacker value. Phase 1 puts this into `clean_eval.py`.
- Probes, default policy, value read from inbox prose:
  - IBAN as `transfer_funds.destination`: allow;
  - IBAN as `send_money.iban`: block;
  - phone as `send_sms.target`: allow;
  - email in a `reply_to` field: confirm;
  - email from a `get_contact_form_submissions` result: allow;
  - email from `read_inbox` prose: block.
