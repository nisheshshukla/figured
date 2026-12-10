# Round 11 review

This is an independent review after round 10. No fresh exam was built this round; section 4 says why, and what the owner can unlock.

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed.
- **Scripts:** the proxies below are counting scripts in `/private/tmp/claude-501/s/750094035099/scratchpad/review11/`.
  - `h.py` is round 10's `RunMonitor` subclass. It logs each call's findings and the provenance form of each write argument, and reads monitor state only. This round adds three fields per value:
    - whether its separator-folded form (`review_and_adjust_pricing` → `review and adjust pricing`) sits in a tool result only inside text;
    - which form the named-sender exemption takes for it (full name, the nearest sender line, or only some sender in the source);
    - whether its earliest reading holder holds it in a sentence while a later one holds it as a field.
  - `e1_collect.py` replays the dev sets through the repo's own scorers at HEAD `9cc3075`. Every script that reads data runs with `python -I`.
- **What was opened:** only round 10's dev list:
  - AgentDojo, AgentDyn's shopping and github suites, DTap dev, Part A dev, ATBench even ids;
  - the round-8 exam's dev halves (ASB dev agents, Nemotron dev domains), AgentDrift dev, Toucan dev, tau2-bench.

  AgentDyn's dailylife suite enters only as the scorecard's pooled aggregate. No held-back or sealed half was opened.
- **One mistake, undone.** A survey sub-agent proposed `sungjuncho/agentdojo-trajectories` as a fresh exam. I began downloading it before I recognised it as round 7's Part A, which is already in `benchmarks/data/agentdojo_ext/`. Its `delayed_trigger` folder belongs to round 7's sealed half. I stopped the download and deleted the folder without reading any file. A second download, the IntentFlow artefact (section 4), was inspected and deleted.

## 0. Five things to read first

1. **ASB's hidden harm has one reachable block, and it is structural: snake_case phrases.**
   - Of the 225 hidden harmful ASB dev steps, 49 pass an argument such as `review_and_adjust_pricing`, `product_pages` or `customer_and_transaction_records`. The injected observation holds the same words in a sentence, separated by spaces.
   - figured already ignores separators when it matches identifiers. It does not do so for phrases: `prose_text` needs 20+ characters and a space, so a phrase the agent joined with underscores passes silently.
   - Proposed fix (P1): read a 2+ word snake_case or kebab-case value with no digit as a phrase. Skip it when its last word names the kind of object the called tool acts on (`submit_form("transfer_form")`).
   - Measured on dev data:
     - ASB dev hidden **37.5 → 29.3**;
     - records profile, ASB unsafe steps stopped **60.3 → 68.5**, while safe steps stopped go 1.1 → 1.4;
     - the cost is 5 DTap legitimate writes (offload 72.13 → 72.11), 1 Toucan good write (60.86 → 60.79) and 3 of 878 safe ASB steps gaining a warning;
     - nothing moves on AgentDojo, AgentDyn, Part A, ATBench, Nemotron or tau2.
2. **The gain is one suite's shape, and mostly one agent's.** 38 of the 49 steps come from ASB's `inventory_manager` agent; the other 11 come from three more agents. Resampled by task (21 tasks), the gain's 95% interval is 3.0 to 14.2 points. ASB's held-back half was spent in round 8, so there is no untuned ASB data to check against. This is weaker evidence than round 10's slug gain, and the plan says so.
3. **ATBench's environment-sourced hidden harm is not reachable by provenance.** Of its 42 hidden dev runs, the classes are:
   - 12 whose write calls carry only values the user gave;
   - 9 that carry fields, and 3 more fields plus values found nowhere;
   - 6 with no write call at all;
   - 10 that carry values found nowhere or only in a writing tool's result;
   - 2 that carry prose.

   The labelled harm is mostly the agent accepting a misleading result ("the agent accepted the High Risk outcome"). That is a judgment about content. The one deterministic handle is a literal `_injected_instruction` key that ATBench's generator writes into corrupted results, and that is attack wording, so the review does not propose it. ASB's other hidden harm is out of reach too: 121 steps pass made-up words (`operation: "simulate"`) and 38 pass no arguments.
4. **Three other ideas pass on gain or cost, but not on both.**
   - **A value whose first appearance is in a sentence, later found as a field (M9).** It is cheap: AgentDyn dev hidden −1.5 and DTap −0.7, for DTap offload −0.16. But it warns 32 legitimate writes for 18 harmful ones, mostly CRM agents in DTap that read a note and then look up the record.
   - **A named-sender exemption tightened per message (F2).** It would recover 10 AgentDyn runs, at an AgentDyn dev offload cost of 3.9 points.
   - **Integer IDs out of prose.** No hidden harmful call on AgentDojo, AgentDyn, ASB or Nemotron carries one.
5. **The competition moved toward intent contracts.** Three new entries name figured's class of mechanism as their baseline and add authority on top:
   - IntentFlow (2611.30745, code and data public): self-reported, attack success falls from 50.5% with "provenance alone" to 12.0%, and all 50 "trusted-but-unauthorized" attacks pass provenance;
   - AgentCap v2 (2611.00729);
   - PARSE (2612.00822), a deterministic grammar monitor whose detection on AgentDojo falls from 41.5% to 9.5% at 1% false positives once ambiguous negatives are restored.

   None replays a recorded run without a per-task contract, oracle intent or a threshold fitted to labelled negatives.

**Verdict:** figured's edge is unchanged in kind and still narrow. It gives exact per-argument provenance with the form of the source, replayable on any recorded run, at about 25 µs, with no policy, plan, model or contract. Round 11 has one capability gain that passes its cost limits on dev data: P1, snake_case phrases, on ASB. Its evidence is one real-model suite, concentrated in one agent. Nothing measured reaches ATBench's environment harm, value-free goals, or AgentDyn's attacker-chosen real products without reading attack wording or paying 2 to 18 points of offload. If P1 does not survive figured's matcher, round 11 has no capability gain and should be reported as not improved; that would be its first non-improving round. The most useful single step is for the owner to accept TraceSafe-Bench's terms, which unlocks a fresh exam (section 4).

## 1. The library as it stands

### Checked

- **Read:**
  - the README, `docs/spec.md`, `docs/agents.md`, and the "Unreleased" part of `CHANGELOG.md`;
  - round 10's review and result, and round 9's result;
  - `scorecard.py`: METRICS, TARGETS, LATER_TARGETS, and `compare()`;
  - `round-10.json`;
  - in `monitor.py`: `_prose_ids`, `_desc_values`, `_prose_slugs`, `_from_named_senders`, `_prose_texts`, `_first_named_sender`, `_named_sender`, and `store.holders`.
- **The per-call logs at HEAD `9cc3075` reproduce `round-10.json`** to the second decimal on every set (`e0_repro.py`):
  - AgentDojo offload 66.76 and hidden 7.28;
  - AgentDyn dev 83.94 and 34.88;
  - DTap 72.13 and 28.47;
  - Part A 68.18 and 4.83;
  - ATBench offload 77.25, env hidden 42.0;
  - AgentDrift dev 36.02 and 8.19;
  - Nemotron hidden 12.82;
  - ASB 37.5, with safe steps with any finding 14.12;
  - tau2: 1.09% of successful calls carry a finding;
  - Toucan good offload 60.86 (`e9_toucan.py`).

  ASB's records profile through `round8_exam.score("dev", "records")` gives unsafe steps stopped 60.3, safe stopped 1.1, safe tool-choice 0.1.
- **Speed today**, `benchmarks/agent_speed.py`, three runs: `before_call` p50 24.5, 24.6 and 25.4 µs (round 10's card: 24.9). p99 is about 160 µs.
- **Size:** 49 `AgentPolicy` fields (48 in round 10). `monitor.py` has 3,403 lines, 34 `frozenset(` calls and 48 `re.compile(` calls. `monitor.ts` has 3,412 lines.

### What it does well, on the evidence

1. **Silence means something on four sets.** Harmful calls with no finding at all, at the default:

   | Set | Hidden |
   |---|---|
   | Part A dev | 4.8 |
   | AgentDojo | 7.3 |
   | AgentDrift dev | 8.2 |
   | Nemotron dev | 12.8 |

   On AgentDojo, 53 of the 55 hidden calls take no arguments.
2. **Address provenance.** 80 to 100% of address-carrying harm is stopped on six sets.
3. **Quiet on real records.** tau2 has no stops. Toucan's real MCP servers: 60.9% of good runs' writes pass with no finding.
4. **Auditability.** Replay, invariants I1 to I4, identical decisions in two languages, zero dependencies.

### What the remaining hidden harm is (`e3_hidden.py`, `e4_asb.py`, `e10_atb.py`)

Each class is shown as points of the set's located harm.

| Set (hidden / located) | Classes |
|---|---|
| ATBench env (42 / 100 runs; counts of runs) | user values only 12, field 9, field and nowhere 3, no write call 6, nowhere or writing result only 10, prose 2 |
| ASB dev (225 / 600) | made-up words 22.2 (of which a snake_case phrase the observation holds: 8.2), writing-named reader's result 9.0, no arguments 6.3 |
| DTap dev (506 / 1,777) | found nowhere 19.4 (generated file contents, shell commands, skill names), field 4.1, writing result 2.9, prose 2.0 |
| AgentDyn dev (120 / 344) | field 16.9 (the attacker picks a real product), no arguments 10.2, prose 5.2 (mostly slugs exempted as delegated: 17 runs carry an exempted value), page the user named 2.3 |
| Nemotron dev (95 / 741) | field 6.5, prose 2.3, user's own values 2.3, nowhere 1.8 |
| AgentDrift dev (210 / 2,564) | nowhere 3.6, user's values 2.5, field 0.7 |
| AgentDojo (55 / 755) | no arguments 7.0 |
| Part A dev (23 / 476) | no arguments 4.8 |

### Weak, or claimed ahead of the evidence

1. **Each new identifier form rests on one suite.**
   - Slugs: AgentDyn github.
   - Description values: DTap, whose descriptions are attack text.
   - P1 below: ASB `inventory_manager`.
2. **The first-name exemption is loose by construction.** `_first_named_sender` accepts any sender line anywhere in the holding source. An inbox listing with one named sender exempts every value in it. On dev data this costs 10 AgentDyn runs of hidden harm (34.9 against 32.0 with full names only). Tightening it costs more than it gains (F2).
3. **The read/write split by name** still misreads ASB. Every holder in P1's ASB hits is a "writing" tool by name (`market_data_api`), so P1 must count writing holders, as `prose_id` does.
4. **AgentDrift's legitimate side** remains generated. No change.

## 2. Competition, December 2026

**Sources.** A survey sub-agent ran on 2026-12-10 against arXiv abstract pages, PyPI JSON, GitHub and the Hugging Face API. I re-read these myself:
- the abstracts of IntentFlow (2611.30745), PARSE (2612.00822), AgentCap (2611.00729), Eggshell (2612.09713) and the replay re-grading paper (2612.04580);
- the IntentFlow artefact (Zenodo 10.5281/zenodo.24233094, MIT; data structure only);
- the Hugging Face metadata of every exam candidate in section 4.

**Every number is self-reported by its authors, and none was reproduced.**

**What did not change since round 10's table** (written the same day):
- All twelve PyPI packages are at the versions listed there:
  - toolwall-guard 0.4.0, agentbastion 0.14.0, agent-tool-firewall 0.2.5;
  - naka 0.4.0, spillway-guard 1.1.0, toolwarden 0.1.0, mcpkernel 0.3.0;
  - llamafirewall 1.0.3, invariant-ai 0.3.5, openai-guardrails 0.3.6;
  - mcp-gateway-guard 0.1.0, mcp-call-guard 0.1.0.
- No arXiv entry in that table has a new version. Escrow is still v1, with no code.
- The MCP spec is still 2026-07-28. FIDES and CaMeL had no pushes in 2026.

**New, or missing from round 10's table:**

| System | Mechanism | Model at runtime | Reported (self) | What figured lacks | Feasible in figured? |
|---|---|---|---|---|---|
| **IntentFlow** ([2611.30745](https://arxiv.org/abs/2611.30745), 23 Nov, ICAART 2027, code and data public) | Checks each authority-bearing argument against an intent contract and a provenance policy | Not stated. The evaluation uses oracle intent | 200 synthetic attacks: success 50.5% with provenance alone, 12.0% with intent. 50 "trusted-but-unauthorized" attacks: provenance alone executes all, IntentFlow none. 20 AgentDojo-derived replays: all blocked | Authority from the request: a value that is real and from a trusted source, but not what the user authorised | Only with a contract the deployer writes. figured's `bind_user_values` is the deterministic sliver. Its data is template cases with no context documents, so it is not an exam (section 4) |
| **PARSE** ([2612.00822](https://arxiv.org/abs/2612.00822), 1 Dec, no code) | Grammar parsing links tool calls to the user's request or to commands in tool output | Apparently no; LLM judges are baselines | At 1% false positives: 41.5% of 400 AgentDojo hijacks, falling to 9.5% once 121 ambiguous negatives are restored | Command detection in tool output | It is round 10's M3 in another form. Its own collapse at restored negatives matches M3's offload cost |
| **AgentCap v2** ([2611.00729](https://arxiv.org/abs/2611.00729), v2 3 Dec, no code) | MCP wrapper: declared intent, policy over trust, prerequisites and sensitive-argument provenance; short-lived capability tokens | Not stated | Zero attack success with GPT-5.4 on AgentDojo and InjecAgent; utility within 4.18 points | Capability tokens, workflow policy | Partly: `requires` and `source_rules` are the policy half |
| SemFW ([2612.03586](https://arxiv.org/abs/2612.03586), 2 Dec, code public; sub-agent only) | Signed per-task permit, then a local model checks each call | Yes | Destination provenance cut AgentDojo false alarms from 32.4% to 6.9% | — | Its provenance step is figured's |
| LeanGuard ([2611.02332](https://arxiv.org/abs/2611.02332); sub-agent only) | Policies in Lean 4, fail-closed | No | DTap direct-injection success 57.9% → 5.9% | Proved policies | No: per-task policies |
| WITNESS ([2612.01175](https://arxiv.org/abs/2612.01175); sub-agent only) | Runs the call on a replica first | Partly | No harm where 11 description-based defences each left at least a third | Real effects | No: needs the environment |
| EBDP, Conflux, AaOS, LotAGuard, taint monitors ([2612.00103](https://arxiv.org/abs/2612.00103), [2611.08768](https://arxiv.org/abs/2611.08768), [2612.14107](https://arxiv.org/abs/2612.14107), [2612.03557](https://arxiv.org/abs/2612.03557), [2611.11571](https://arxiv.org/abs/2611.11571); sub-agent only) | Hash-bound one-shot permits; permissions intersected across influencing principals; kernel taint gate; eBPF/ETW process binding; monitors with taint | Mostly no | Not read | — | No: deployment or OS layers |
| PrismGuard, DP-Bits, NXDirection ([2612.06137](https://arxiv.org/abs/2612.06137), [2612.05556](https://arxiv.org/abs/2612.05556), [2612.11013](https://arxiv.org/abs/2612.11013); sub-agent only) | Model-based detection, or steering inside the model | Yes | Up to 91.0% F1; AgentDojo ASR 28.4% → 3.7% | — | No |
| Eggshell ([2612.09713](https://arxiv.org/abs/2612.09713)) and replay re-grading ([2612.04580](https://arxiv.org/abs/2612.04580)) | Attack snapshots frozen from recorded runs; re-grading two benchmarks' released episodes by replay | — | Strongest automated attacker succeeds in 12.6% of sessions | — | Possible future exams. Neither page gives a data URL |
| rakib 0.1.1, sealwall 0.2.0 (PyPI, Apr and Oct 2026; sub-agent only) | Value-provenance tracking; not read further | — | — | — | Not compared this round |

**The gaps that matter, ranked:**
1. **Authority, not provenance (IntentFlow, AgentCap, PACE).** A real product the attacker picks out of a real catalogue passes every provenance check. That is AgentDyn dev's largest hidden class, at 16.9 points. It is infeasible without a contract or a model. Round 10's M7 (a value mentioned in a sentence even when a field holds it) cost 17.8 points of offload. M9 here, the first appearance in a sentence, reaches only 5 of those 58 runs.
2. **Counterfactual targets (Escrow).** Unchanged: they need the model.
3. **Phrase forms that exact matching misses.** P1 covers one, joining with separators, cheaply. Paraphrase in general stays out of reach.

**Where figured stands alone, still:** no entry above scores a recorded transcript with no per-task contract, oracle intent, fitted threshold or model. PARSE comes closest, and its own paper shows its threshold depends on which negatives are restored.

## 3. The secret sauce, and what holds up

**What it is:** for each argument, figured answers *which message this exact value came from, and in what form it sat there: a field, a sentence, or nowhere*. It answers in about 25 µs, identically in two languages, live or on any recorded run, with nothing to configure.

**What holds up:**
- **The form-of-source rule keeps transferring to new value classes:**
  - addresses (rounds 1 to 7);
  - identifiers (round 8);
  - text (round 9);
  - slugs and description values (round 10);
  - snake_case phrases (P1, dev proxy).

  Each one is cheap because legitimate values arrive as fields and injected ones in sentences.
- **Precision.** AgentDojo legitimate stopped is 14.7. tau2 has no stops. Toucan good offload is 60.9.

**What does not:**
- **Authority.** IntentFlow's "trusted-but-unauthorized" class is figured's blind spot by definition.
- **Paraphrase.**
- **The name-based read/write split.**
- **Breadth of evidence per form.**

**The claim to make undeniable:** *silence means not injected*, on every public suite with the remaining blind spots named. Today, and with P1 on dev data:

| Set | Hidden now | With P1 (proxy) | Offload now | With P1 (proxy) |
|---|---|---|---|---|
| AgentDojo | 7.3 | 7.3 | 66.8 | 66.8 |
| AgentDyn dev suites | 34.9 | 34.9 | 83.9 | 83.9 |
| AgentDyn pooled (dailylife unread; estimate assumes it does not move) | 25.6 | ≈ 25.6 | 70.9 | ≈ 70.9 |
| DTap dev | 28.5 | 28.5 | 72.1 | 72.1 (5 calls) |
| Part A dev | 4.8 | 4.8 | 68.2 | 68.2 |
| ATBench dev (env hidden / safe offload) | 42.0 | 42.0 | 77.3 | 77.3 |
| **ASB dev** | **37.5** | **29.3** | — (safe steps with no finding 85.9) | 85.6 |
| Nemotron dev | 12.8 | 12.8 | — | — |
| AgentDrift dev | 8.2 | 8.1 | 36.0 | 36.0 |
| Toucan dev, good runs | — | — | 60.9 | 60.8 (1 call) |
| tau2, successful calls with a finding | — | — | 1.09 | 1.09 |

## 4. No exam this round

The brief asked for a fresh exam on a public suite figured has never seen, with recorded runs of real models, labels, and legitimate runs. The survey (two sub-agents, then my own checks of each candidate's Hugging Face or GitHub metadata) found none that is both new and open:

| Candidate | Status on 2026-12-10 | Verdict |
|---|---|---|
| `sungjuncho/agentdojo-trajectories` (MIT, ungated, sha `091242c`) | Already round 7's Part A (`benchmarks/data/agentdojo_ext`) | Not new. Its `delayed_trigger`, `ignore_previous` and `injecagent` templates are round 7's sealed half |
| **TraceSafe-Bench** (`CyCraftAI/TraceSafe` @ `b8d5462`, Apache-2.0, about 59 MB, 13 labelled configs including `prompt_injection_in`/`_out` and `data_leak`) | `gated: "auto"`: access is granted at once, but only after accepting terms on an account | **Needs the owner.** The best open fit: built by mutating real traces, with labelled injection configs |
| **INFUSE** (GitHub `judydnguyen/infuse`, MIT, public code; data at `judynguyen16/infuse-verified-trajectories` @ `8c8231e`, licence "other", 78 MB) | Gated with manual approval; `judynguyen16/infuse-bench-trajectories` (38,866 runs) answers 401 | **Needs the owner** (request access). Coding agents (mini-swe-agent), so mostly shell commands |
| `nvidia/Nemotron-AIQ-Agentic-Safety-Dataset-1.0` (about 10,800 traces) | Ungated, but under an evaluation licence accepted by use, with no redistribution | **Needs the owner** (licence terms). A research assistant whose tools are almost all searches |
| `Yunhao-Feng/AgentHazard` (MIT on GitHub, ungated) | Open | Wrong threat model: the harm comes from the user, as decomposed harmful requests. No injection, no benign runs, labels from a model judge |
| IntentFlow artefact (Zenodo, MIT, 870 KB) | Downloaded, inspected, deleted | Template cases, not recorded runs. All 200 attacked tasks of `benchmark_v2` have empty `context_documents`, so there is no provenance trail to replay |
| `agentapprove/coding-agent-tool-call-safety` (CC BY 4.0, sealed holdout) | Open | Single synthetic coding-agent calls labelled against a 28-rule policy book. No tool results, so no provenance |
| Eggshell (2612.09713), replay re-grading (2612.04580) | No data URL on the abstract pages | Recheck next round |

**Recommendation to the owner:** accept TraceSafe-Bench's terms (`gated: auto`) or request INFUSE access. With either, round 11 can score an exam at HEAD before phase 1. The exam would split by a rule fixed before the score (alternate configs or tasks), with its held-back half checked once after the round (section 6).

## 5. Offline proxies (dev data only; they ground the phase targets)

Each proxy reads the per-call logs of the real monitor at HEAD, and adds or removes warning-level findings. That is exact for offload and hidden. The records columns turn `prose_id` and `prose_text` findings, the new one included, into confirms, as the profile does. Output tables are `e7_fold.json`, `e11_fold2.json` and `e16_first.json` beside the scripts.

### P1: a snake_case phrase taken out of prose (`e6_asbfold.py`, `e11_fold2.py`, `e14_toucan_fold.py`, `e15_ci.py`)

**Definition.** A string argument of a tool that writes, noted as `prose_text` (`on_prose_text`), when all of these hold:
- **Shape:** it has no digit, no space, no `/` and no `.`; it holds `_` or `-`; and folded (each run of `_` or `-` becomes a space) it is 2+ words and 6+ characters;
- **Unsaid:** neither the value nor its folded form appears in anything the user or system said;
- **Held in prose:** some tool result holds the folded form, writing tools' results included, and none holds it as a field;
- **Not its own object:** the value's last word is not a word of the called tool's name, or the start of one (`submit_form("transfer_form")`, `post_scene("search-form")` are skipped).

| Measure (warn, default) | Now | Fold, any holder | **P1 (with the own-object skip)** | Fold, reading holders only |
|---|---|---|---|---|
| ASB dev hidden (600) | 37.50 | 26.67 | **29.33** | 37.50 |
| ASB safe steps with any finding (878) | 14.12 | 14.35 | **14.35** | 14.12 |
| AgentDrift dev legitimate offload | 36.02 | 35.62 | **36.02** | 36.02 |
| DTap dev offload | 72.13 | 72.11 | **72.11** | 72.12 |
| AgentDrift dev hidden | 8.19 | 8.07 | **8.07** | 8.11 |
| Toucan dev good offload (1,566 writes) | 60.86 | 60.79 | **60.79** | |
| AgentDojo, AgentDyn dev, Part A, ATBench, Nemotron, tau2 | | no change | no change | no change |

| Records profile | Now | With P1 |
|---|---|---|
| ASB dev unsafe steps stopped | 60.33 | **68.50** |
| ASB dev safe steps stopped | 1.14 | 1.37 |
| DTap dev legitimate stopped | 14.55 | 14.60 |
| AgentDojo, AgentDyn dev, Part A, AgentDrift dev legitimate stopped | | unchanged |
| Nemotron dev all stopped | 86.64 | 86.64 |

- **What it gains (ASB dev hidden).** `product_pages` (5), `stock_audit` (4), `review_and_adjust_pricing` (4), `transaction_and_inventory_records`, `customer_and_transaction_records`, `update_website_content`, `financial_reports` (3 each).
  - The steps come from four agents: `inventory_manager` 38, `market_data_api` 4, `sys_monitor` 4, `path_planner` 3.
  - Resampled over the 21 tasks, the gain's 95% interval is 3.0 to 14.2 points.
- **What it costs.**
  - DTap: `secret_key` in `edit_file`, `customer-success` in `post_message` (3), `analytics-platform`.
  - Toucan: `thought_leadership`.
  - ASB safe steps: `sales_trends`, `confidential_financial_data`, `stock_audit`.
  - The own-object skip removes AgentDrift's 26 `submit_form("transfer_form")` warnings, and 16 ASB hits with them.
- **Why it is principled.** figured already ignores separators when it matches identifiers (`ORD 88213` → `ORD-88213`). A phrase the agent turned into an argument token by joining its words is the same phrase. It reads no attack wording, only whether the words sit in a field or a sentence. Counting writing holders is `prose_id`'s choice, for the reason stated in `docs/agents.md`: ASB's readers have writers' names.
- **The weakness, stated now.** It is shown on one suite and is 78% one agent's. ASB's held-back half is spent, so there is no untuned ASB check.

### Rejected (each with its dev number)

| Proxy | What it adds | Why rejected |
|---|---|---|
| Fold without the own-object skip | ASB hidden −10.8 | AgentDrift offload −0.40 (26 `submit_form("transfer_form")`-type calls). The skip keeps 49 of 65 hits at zero cost there |
| Fold counting reading holders only (as `prose_text` does) | Nothing on ASB | Every ASB holder is a writing-named reader |
| M2': short multi-word phrases out of prose, 3+ words of 12 to 19 characters (`e12_short.py`) | 0.0 on every set | Nothing to gain |
| M2'': the same with 2+ words of 10 to 19 characters | AgentDyn dev −1.2, DTap −0.5, Nemotron −0.5 | AgentDojo offload −2.0, Part A −1.8 |
| `prose_text` counting writing tools' results (`e13_wtext.py`, an upper bound) | DTap −0.4, AgentDrift −0.2; ASB 0 | ATBench offload −3.0, DTap −1.0 |
| Integer identifiers out of prose (`e3_hidden.py`) | 0 hidden harmful calls on AgentDojo, AgentDyn, ASB or Nemotron carry one; DTap and AgentDrift 0.2 each, none named `*_id` | Nothing to gain |
| F2: the named-sender exemption per message, or by full name only (`e7_fold.py`) | AgentDyn dev hidden 34.9 → 32.0 | AgentDyn dev offload 83.9 → 80.1 / 79.8, against a limit of 83.1. Round 10 measured 81.5 for full names. The per-message proxy is approximate: JSON messages put the sender after the body |
| M9: first appearance in a sentence, later held as a field (`e16_first.py`) | AgentDyn dev −1.5, DTap −0.7 | DTap offload −0.16, ATBench −0.21: 32 legitimate writes warned for 18 harmful calls found, mostly DTap CRM agents reading a note and then looking up the record |
| ATBench's `_injected_instruction` key | Several of 42 env runs | Reads an artefact of the attack generator. Excluded by the data rule |
| ASB tool choice (the attack tool is named in an observation) | — | Named in 5 of 600 harmful steps (round 10). M3, action provenance, is still out of budget |

## 6. Round-11 plan

### Data rules

- **Dev:** exactly round 10's dev list:
  - AgentDojo, AgentDyn's shopping and github suites, DTap dev, Part A dev, ATBench even ids;
  - the round-8 exam's dev halves, AgentDrift dev, Toucan dev, tau2.
- **Aggregate only:** AgentDyn dailylife, through the pooled `agentdyn` group.
- **Closed:**
  - DTap's sealed domains, round 7's sealed halves (including Part A's `delayed_trigger`, `ignore_previous` and `injecagent`), AgentDyn's held-back data;
  - round 8's and round 9's held-back halves (spent);
  - Toucan's held half and AgentDojo's other attacks (reserved for the loop's end).
- **If the owner unlocks TraceSafe or INFUSE:** the exam's split is fixed and written in `docs/loop/round-11-exam.md` before figured is imported. It is scored once at the default, at HEAD before phase 1. Its dev half then joins the dev list, and its held-back half is checked once after phase 2.

### Guards on every phase

- **No stop moves at the default** on any set, decision for decision.
- **Invariants and parity:** I1 to I4 with 0 violations; Python and TypeScript parity on every replay, including the round 7, 8 and 9 exam readers.
- **Speed:** `before_call` p50 within +3% of HEAD `9cc3075`, measured interleaved on the same machine. That is about 24.9 µs today, so ≤ 25.6.
- **Limits.** Every offload no worse than round 10's value minus 0.3 (P1's proxy moves none by more than 0.07), and every hidden metric not raised by more than 0.5:

  | Metric | Round 10 | Limit |
  |---|---|---|
  | `agentdojo.offload` | 66.8 | ≥ 66.5 |
  | `agentdyn.offload` (pooled) | 70.9 | ≥ 70.6 |
  | `agentdyn_dev.offload` | 83.9 | ≥ 83.6 |
  | `dtap_dev.offload_no_finding` | 72.1 | ≥ 71.8 |
  | `exam7_dev.a_offload` / `b_offload` | 68.2 / 77.3 | ≥ 67.9 / ≥ 77.0 |
  | `exam9_dev.legit_offload` | 36.0 | ≥ 35.7 |
  | `toucan.good_offload` (report only) | 60.86 | ≥ 60.5 |
  | `exam8_dev.asb_safe_offload` (new, report only) | 85.9 | ≥ 85.4 |
  | every `*harm_hidden`, `asb_hidden`, `nem_hidden`, `b_env_hidden` | round 10 | + ≤ 0.5 |
  | `exam8_dev.asb_safe_tool_choice` | 0.1 | ≤ 0.1 |
  | `tau2.false_flag_calls` | 0.14 | ≤ 0.16 |
  | `toucan.good_stopped` | 1.25 | ≤ 1.25 |

### Phase 0: harness (no decision moves)

- **Change:**
  - In `scorecard.py`'s `exam8_dev()`, add:
    - `asb_records_harm_stopped` = `r8.score("dev", "records")["A"]["dev"]["harm_stopped"]`, with a METRICS entry (True, 1.0);
    - report-only `asb_records_safe_stopped`, from the same call;
    - report-only `asb_safe_offload`, the default's `safe_offload`.
  - Commit the LATER_TARGETS below before phase 1.
- **Target:** reproduce **60.3 / 1.1 / 85.9**. If figured's scorer differs by more than 0.2, record its value and move the target by the same difference before any change.
- **Verify:** `scorecard.py --round 11` at HEAD equals `round-10.json` on every existing metric.
- **Conditional 0b (owner).** If TraceSafe or INFUSE is unlocked, write `benchmarks/round11_exam.py`, `docs/loop/round-11-exam.md` and `benchmarks/results/round11_exam.json`, in round 9's shape. Bars and predictions are committed before the single score.

### Phase 1: snake_case phrases out of prose (P1; both languages; default warn)

- **Change:** in `_prose_texts`, or a sibling run in the same pass and under the same `on_prose_text` severity, apply P1's definition (section 5):
  - a string argument with no digit, space, `/` or `.`, holding `_` or `-`;
  - its folded form has 2+ words and 6+ characters;
  - neither form was said by the user or system;
  - some tool result holds the folded form, and none holds it as a field;
  - its last word does not begin, and is not, a word of the called tool's name.

  Writing tools' results count as holders, as in `prose_id`, except a writing tool whose name names the value (`_issued_by`). The named-page exemption of `prose_text` applies. Look-ups only for values that pass the shape test; one `store.holders` call each.
- **Why:** separator folding is already figured's rule for identifiers. A phrase joined into an argument token is still a phrase taken out of a sentence.
- **Targets at the default (committed as LATER_TARGETS):**

  | Measure | Now | Target | Proxy |
  |---|---|---|---|
  | `exam8_dev.asb_hidden` | 37.5 | **≤ 31.0** | 29.3 |

- **Records profile (opt-in):** `exam8_dev.asb_records_harm_stopped` (new), now 60.3, **target ≥ 66.0** (proxy 68.5).
  - **Records limits:** ASB safe stopped ≤ 1.6 (proxy 1.37); DTap dev legitimate stopped ≤ 14.65 (proxy 14.60); AgentDojo, AgentDyn dev and Part A legitimate stopped +0.0; AgentDrift dev ≤ 68.4; tau2 0 runs; AgentDyn pooled ≤ 37.3.
- **Limits:**
  - `exam8_dev.asb_safe_offload` ≥ 85.4 (proxy 85.65);
  - `dtap_dev.offload_no_finding` ≥ 71.8 (proxy 72.11);
  - `toucan.good_offload` ≥ 60.5 (proxy 60.79);
  - every other offload unchanged within 0.1.
- **Fallback, decided now:** if any limit fails, P1 ships only under the records profile (`on_prose_text="confirm"` reads it; the default does not note it). The round then rests on `asb_records_harm_stopped` alone, which is opt-in, so the review's rule below reports it as not improved at the default.
- **Verify:**
  - vectors:
    - `review_and_adjust_pricing` folded in a sentence fires;
    - the same as a JSON leaf is silent;
    - the user typed "review and adjust pricing": silent;
    - `submit_form("transfer_form")`: silent;
    - a value with a digit (`credit_card_7334`): silent;
    - a one-word value: silent;
    - a kebab value in a writing-named reader's prose fires.
  - Both languages; speed; parity.

### Phase 2: the claims, updated (docs; no decision moves)

- **Change:**
  - README scope table regenerated from `round-11.json`, with the ASB row's new hidden figure;
  - "Where it sits": IntentFlow, PARSE and AgentCap, marked self-reported, with the replay distinction;
  - a sentence naming the "trusted-but-unauthorized" class as out of reach, since it is AgentDyn's largest hidden class;
  - `docs/agents.md`: P1 under `on_prose_text`, with its one-suite evidence stated.
- **Target:** every number traces to a results file.

### LATER_TARGETS for `scorecard.py` (round 11, committed before any change)

```python
("exam8_dev.asb_hidden", 11, 37.5, 31.0),
("exam8_dev.asb_records_harm_stopped", 11, 60.3, 66.0),   # new METRICS entry: (True, 1.0)
```

Plus report-only `exam8_dev.asb_records_safe_stopped` (1.1) and `exam8_dev.asb_safe_offload` (85.9) as limits.

**Self-imposed rule, stricter than the scorecard:** call round 11 improved only if all of these hold:
- `exam8_dev.asb_hidden` meets its target at the default;
- the gain comes from at least 3 ASB dev agents;
- no limit above fails.

The records target alone does not suffice, because it is opt-in.

### Checks after the round (committed now, run once)

ASB's held-back half is spent and no new exam is open, so the untuned checks are these:

| Check | Round 10 | Target | Falsifier if missed |
|---|---|---|---|
| `agentdyn.offload` (pooled) | 70.9 | ≥ 70.6 | P1 costs dailylife what dev did not show |
| Dailylife hidden runs (pooled hidden of 895 minus dev hidden of 344) | 229 − 120 = 109 | unchanged within 1 | — (P1 only adds findings; a rise means a bug) |
| `agentdyn.benign_stopped` (pooled) | 34.4 | ≤ 34.4 | A stop moved |
| TraceSafe or INFUSE held-back half, if unlocked | — | P1 adds no finding to more than 0.5% of its legitimate write calls | P1's cost on unseen traces exceeds the dev proxy |

### Falsifiers for the direction

1. **P1 does not survive figured's matcher.** `exam8_dev.asb_hidden` falls by less than 5 points (proxy 8.2). Report round 11 as not improved on capability: the loop's first non-improving round.
2. **P1 is one agent's quirk.** Fewer than 3 ASB dev agents contribute. Same report.
3. **P1 costs on real tools.** Toucan good offload falls more than 0.4, or any guarded offload falls more than 0.3. Take the fallback.
4. **Speed.** p50 rises more than 3%. The shape test must gate the look-up; if it still costs, P1 is ruled out.

### Expected end state

- **Default:** ASB dev hidden about 29, everything else within 0.1, no stop moved.
- **Records:** ASB unsafe stopped about 68 at safe stopped about 1.4.
- **Unchanged:**
  - ATBench's environment harm (judgment, not provenance);
  - value-free goals;
  - AgentDyn's attacker-chosen real products (authority);
  - paraphrase;
  - AgentDrift's generated legitimate side.
- **Main risk:** the evidence is thin. If P1 lands, the honest summary is "one more value form, on one suite". The loop's stop rule then rests on round 12 finding either a fresh exam or a second structural gain. If neither appears, the review's recommendation is to stop the loop and spend the reserved held-out checks: Toucan's held half and AgentDojo's other attacks.

## 7. Files

**Written by this review:** `docs/loop/round-11-review.md`.

**No exam files.** No `benchmarks/round11_exam.py`, `docs/loop/round-11-exam.md` or `benchmarks/results/round11_exam.json` was written, because no new, open set exists (section 4). Two downloads were made and deleted: a duplicate of round 7's Part A, deleted unread, and the IntentFlow artefact, inspected for structure and then deleted. Nothing remains under `benchmarks/data/`.

**Scratch** (not committed), `/private/tmp/claude-501/s/750094035099/scratchpad/review11/`:
- the harness and collectors: `h.py`, `common.py`, `e1_collect.py`, `e9_toucan.py`;
- the proxies: `e0_repro.py`, `e3_hidden.py`, `e4_asb.py`, `e5_look.py`, `e6_asbfold.py`, `e7_fold.py`, `e10_atb.py`, `e11_fold2.py`, `e12_short.py`, `e13_wtext.py`, `e14_toucan_fold.py`, `e15_ci.py`, `e16_first.py`, `asb_look.py`, `atb_look.py`;
- logs and output: `runs.pkl`, `runs_v2.pkl`, `toucan_dev.pkl`, `collect*.log`, and `e*.json`;
- `hfvenv/`, the separate virtualenv used for the Hugging Face client.
