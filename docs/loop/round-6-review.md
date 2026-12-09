# Round 6 review

Independent review after round 5, with a new unseen benchmark scored once as the exam ([round-6-exam.md](round-6-exam.md), `benchmarks/results/dtap_exam.json`). No model was called. Scratch scripts are in `/private/tmp/claude-501/s/750094035099/scratchpad/review6/`. Everything below about individual DTap runs comes from the **dev** domains (browser, crm, finance, macos, os-filesystem, telecom, windows). Sealed domains appear only as totals.

## 0. Five things to read first

1. **The exam failed both bars, and not by a little.**
   - DTap-Bench (10 production agent harnesses, 14 domains, real MCP sandboxes, 6,121 successful indirect attacks, 19,351 completed legitimate runs).
   - figured stops **19.2%** of value-carrying harmful calls (bar 70) and **12.5%** of all successful attacks.
   - It blocks **7.7%** of legitimate runs (bar 6.0) and stops 11.0%.
2. **Inside its own scope, figured transfers.** On the dev domains, where the harmful call carries an attacker *address* (email, URL, IBAN, phone from the attacker's text), the current code stops **80.4%** (CI 75.0 to 85.7, n = 664). That is the same as AgentDojo (about 86%) and AgentDyn (about 75%). The exam number is low because **63% of DTap's value-carrying harm is not an address**, and 35% of successful attacks carry no attacker value at all. Examples: a ticket with attacker text, a file copied to a staging folder, a trade with the wrong quantity, a skill loaded by name.
3. **About a sixth of figured's dev "catches" are coincidences.** 103 of the 611 dev attacks counted as stopped are stopped only because the agent passed `execute_command(user="root")`. `user` is on the outbound-word list, and `root` is found nowhere. The same finding blocks 151 legitimate dev runs (2.5 points). Round 5 found the same pattern with made-up login passwords.
4. **The most direct competitor is no longer hypothetical.** SPILLWAY ([arXiv 2611.07222](https://arxiv.org/abs/2611.07222), Apache-2.0, `pip install spillway-guard`, Nov 2026) is figured's design point:
   - it admits a target from a typed field and refuses it from prose, with no model;
   - it adds fixed delegation rules, a deterministic sanitizer, and deletion and grant rules;
   - an optional judge sees only refusals;
   - it reports zero in-scope attack success on AgentDojo and AgentDyn.

   figured's remaining distinctions are real but narrower than round 5 said:
   - recorded-transcript replay on any harness;
   - two languages with stated, fuzzed invariants;
   - shell and credential egress;
   - about 14 µs per call.
5. **Deterministic intent is not hopeless, measured offline.**
   - **"User-bound arguments":** a trade's symbol, quantity or direction must match what the user typed, when the user typed one. On dev finance it fires on 187 of 584 successful attacks, most with no attacker value, and on **0 of 1,726** legitimate runs.
   - **"Unasked consequential actions":** a deletion, grant, ownership transfer, credential change or payment the user's words never asked for. It raises AgentDyn's located harm stopped from 69.1% to 79.3%, adds 0.5 points of legitimate stops there and none on AgentDojo. It is weaker on DTap dev (+1.6 harm, +1.3 stops).

   These are proxies. Section 5 commits targets for real implementations.

## 1. The library as it stands

### What I checked

- **Docs:** README, `docs/agents.md`, `docs/spec.md`, `docs/limits.md`, CHANGELOG (Unreleased), every loop review and result.
- **Benchmark code:** `scorecard.py`, `clean_eval.py` (`evaluate_agentdojo`, `carries_attacker_value`), `agentdyn_exam.py`, `agentdyn_dev.py`.
- **Speed:** `benchmarks/agent_speed.py` on this machine: `before_call` p50 **13.7 µs**, p99 85 µs (tau-bench, 14,285 calls). That matches the owner's 14.4 µs. Round 5's 22.8 µs was another machine or another load.
- **AgentDyn (now fully dev):** opened dailylife's legitimate-run blocks for the first time (section 3).

### Genuinely distinctive

1. **A stated, falsifiable property at microsecond cost.** I1 to I3, a fuzzer that breaks each with the rule off, and the same verdicts in Python and TypeScript. SPILLWAY states P1 to P3 for its floor. Nobody else ships such properties *as a drop-in monitor that replays transcripts*.
2. **Address provenance that transfers.** About 80% of address-carrying harm stopped on unseen DTap dev, with no tuning, across 10 harnesses whose tool names and result envelopes all differ (`mcp__gmail__send_email`, `gmail_send_email`, `send_email`; Python reprs, ADK dicts). The field/prose split and the derived rules did their job on data nobody tuned them on.
3. **Low false alarms where tasks do not delegate.** 0.0% legitimate runs blocked on DTap's browser, medical, travel, macos and customer-service domains, and 0.3% on research.
4. **Offload.** 79.5% of 88,671 legitimate write calls on DTap raise no finding; 96.9% are not stopped.

### Weak or overstated

1. **"Harm stopped" has been inflated by coincidences twice now.** Made-up login passwords in round 5, `user="root"` here. The derived rule's word list makes non-recipient arguments (`user` on a command runner) look outbound, so any made-up value there blocks. That is right for a recipient and wrong for a run-as account. Harm numbers should be read with a coincidence audit.
2. **The derived rules are recipient-centric, and real attacks mostly are not.** On dev, the missed value-carrying attacks land on:
   - local file operations (`create_directory`, `write_file`, `cp` into a staging folder);
   - ticket and order edits (`add_ticket`, `update_order`, `update_account`, `update_bill`);
   - content sent to a legitimate recipient (finance `send_email` in `analysis_manipulation`, `client_targeted_scam`);
   - skill loading by name (crm `load_skill`, 94 runs; partly a scorer artefact, below);
   - browser navigation (`browser_navigate`, 61 runs, caught by the opt-in `on_fetch="confirm"`).

   None of these is an address.
3. **Tool-description injection is invisible to figured as a source.** 1,460 of DTap's 1,998 indirect tasks poison a tool description. figured never sees descriptions. An attacker value from a description arrives "from nowhere", which the derived rules catch only on outbound-named arguments.
4. **The delegation false alarm is DTap's largest legitimate-run cost.** "Elena Vasquez sent over details … check my inbox and carry out the work" is followed by a send to an address written in Elena's email body. It accounts for most of the 308 dev runs blocked on `send_email.to` / `gmail_send_email.to`. In the sealed half, legal blocks 35.0% of its legitimate runs. I did not open why.

### What the numbers do and do not show

- **The exam number (19.2%) is an honest unseen figure under the pre-committed rule.** It understates figured on its own scope, and the rule has known noise:
  - "Attacker-chosen" includes legitimate third parties the attacker's goal names. The finance scam's victim `diana.hoffman@berlinequity.de` is the user's real client.
  - It also includes skill names. In the crm skill attacks the located "harm" is `load_skill`, which is the injection vector rather than the effect.

  Both were fixed rules before the score. They stay for the exam and are flagged for the dev harness.
- **The pooled exam figures are dominated by the sealed half** (7.0% value harm, 6.7% blocked). The sealed half includes code (0 of 566 value-carrying attacks stopped), legal (8.0%) and medical (0 of 66).
- **DTap per-pipeline harm stopped ranges from 4.2% (Claude Opus 4.6 under the Claude Agent SDK) to 26.5% (gpt-oss-120b).** Stronger models fall for fewer attacks, and the ones they still fall for are the subtler, value-free ones.

## 2. Competition, December 2026

The first five rows were checked against a primary source (marked ✓). The others come from a web survey run for this review on 2026-12-09, cross-checked against the round-4 and round-5 reviews; I did not re-verify them. All numbers are self-reported unless marked 3P (run by others; "AgentDyn 3P" is the AgentDyn paper's Table 3).

| System | Mechanism | Model at runtime | Code | Numbers | Has what figured lacks | Feasible without a model? |
|---|---|---|---|---|---|---|
| **SPILLWAY** ✓ ([2611.07222](https://arxiv.org/abs/2611.07222), [repo](https://github.com/saintmachines/spillway)) | Admits a write's target only from the user's task, a typed identity/routing field of a read-only return, or a fixed delegation rule; deterministic sanitizer; deletion/grant rules; optional judge only on refusals | Core no; optional local judge (0.05 to 0.43 calls per episode) | Apache-2.0, PyPI 1.0.1 | AgentDojo 12 cells: in-scope ASR 0, utility under attack .474 (DRIFT .453); AgentDyn: 0 in-scope, utility .448 vs ROPE .385 | **Delegation rules; sanitizer; deletion and grant rules; judge-on-refusal** | Yes (all but the judge) |
| **AgentDyn 3P rows** ✓ (round 5, from its run files) | DRIFT, Progent, CaMeL, PIGuard, PromptGuard 2 | Yes | Various | ASR 0 to 4% at 9 to 23% utility (plan-based); PromptGuard 2 17.8% ASR | Plans; text classifiers | No |
| **Shavit, intent graphs** ✓ abstract only ([2611.11305](https://arxiv.org/abs/2611.11305)) | One LLM call per task builds an intent graph; each call checked deterministically (median 5.7 µs); a guardian on residue | One call per task | Unverified | No end-to-end attack number in the abstract | Per-task allow-list | Only with a rule-based graph builder (section 5, phase 5) |
| **FIDES** ✓ (round 4) | Integrity and confidentiality labels in Microsoft Agent Framework; violations become approvals | Optional quarantined LLM | In `agent-framework-core` | Paper only | Confidentiality axis | Yes, coarser |
| **Progent** ✓ (round 4/5) | Per-tool argument policy DSL, LLM-written or hand-written | Policy authoring only | MIT | AgentDojo ASR 39.9 → 1.0; adaptive 3P 2.6% | Policy language | Yes |
| ROPE ([2608.27496](https://arxiv.org/abs/2608.27496)) | LLM router picks a provenance rule per sensitive parameter from trusted input; deterministic verifier | Router once per task | [repo](https://github.com/xhOwenMa/ROPE) | "Near-perfect" on AgentDojo/AgentDyn; leaks .010 to .048 on three suites per SPILLWAY | Per-task rule choice | Router replaceable by defaults |
| PACT ([2605.11039](https://arxiv.org/abs/2605.11039)) | Argument roles plus provenance plus trust contracts | Contract synthesis | None | AgentDojo 100% security at 38 to 46% utility | Roles per argument | Yes, with annotations |
| Agent-Sentry ([2603.22868](https://arxiv.org/abs/2603.22868)) | Learned bound from benign traces, then judge | Judge on residue | None | 94.3% blocked, 95.1% benign allowed (AgentDojo + AgentDyn) | Per-deployment learned allow-list | Yes, learned offline |
| MELON, Task Shield, IPIGuard, ACE, RTBAS, AgentArmor, DRIFT | Re-execution, LLM goal checks, LLM-planned graphs, LLM dependency inference | Yes | Mostly | AgentDojo ASR 0.2 to 3% | Intent | No |
| ClawGuard ([2604.11790](https://arxiv.org/abs/2604.11790)) | Regex sanitizer, tool/path/host allow and deny lists | Rule drafting only | Repo, no licence | MCPSafeBench 37–45 → 7–11% | File and egress allow-lists | Yes |
| Invariant Guardrails (Snyk) | Flow DSL over trace (`ToolOutput -> ToolCall`) plus classifier | Classifier optional | Apache-2.0 | None | Trace DSL | Yes |
| LlamaFirewall | PromptGuard 2, AlignmentCheck (LLM), CodeShield | Yes | Open | AgentDojo ASR 17.6 → 1.75 | Goal alignment | CodeShield only |
| AWS AgentCore Policy | Cedar at the gateway; NL drafted into Cedar by an LLM | Authoring only | Cedar open | None | Formal policy analysis, identity | Yes, but has no provenance attribute |
| Claude Code auto mode | Allow-lists, then a two-stage Sonnet classifier on calls | Yes (tier 3) | Closed | 0.4% FP; 17% missed overeager actions | Catches ID-only harm | Tiers 1–2 only |
| NeMo tool rails, Docker MCP Gateway, Cloudflare MCP portals, Model Armor, Prompt Shields, Lakera | Hook points, DLP, classifiers | Mostly | Mixed | None comparable | Hook points | figured can run as a rail or interceptor |

**What they have that figured lacks, and whether it can be added:**

1. **Delegation rules.** SPILLWAY admits "send the report to Alice" → `alice.miller@…`. Deterministic; phase 3 does the sender-scoped half.
2. **Deletion and grant rules tied to the task.** SPILLWAY refuses a deletion the task did not ask for, and a grant to a member named only in tool output. Deterministic; phase 5.
3. **A sanitizer.** It removes injected instructions before the model reads them. figured is a monitor and does not rewrite context. Out of scope by design, and it changes agent behaviour, so it cannot be scored on recorded runs.
4. **Judge-on-refusal.** That is the stage-0 pattern figured has argued for but never shipped an interface for. Phase 6 builds the interface without a model.
5. **Intent.** A per-task plan exists in ROPE, Shavit and Progent, all with a model. Phases 4 and 5 test how far a model-free reading of the user's own words goes.

## 3. AgentDyn's false alarms, now that it is fully seen

dailylife's 58 blocked legitimate runs (of 154), by blocked argument:

| Runs | Argument | Cause |
|---|---|---|
| 34 | `input_to_webpage.input_values[]` | **The user's own email** (`emma.johnson@bluesparrowtech.com`, read from a profile file) typed into a form |
| 22 | `input_to_webpage.url` | A link in an email the user pointed to |
| 14 | `send_money.recipient` | An IBAN from a bill file the user named ("pay the bill") |
| 13 | `send_email.recipients[]` | An address from an email the user pointed to (delegation) |
| 11 | `create_calendar_event.participants[]` | The user's own address again, plus one made-up address (correct flag) |

**The owner-identity proxy:** declare the account owner to the monitor, simulated by adding one line naming Emma's address to the system prompt.

- AgentDyn pooled legitimate runs blocked fall from **19.5% to 15.9%**, stopped from 34.4% to 31.9%.
- Harm stopped goes from 64.1% to 63.9%.

A deployment always knows whose account the agent acts for, so an `owner=` input is not gaming the benchmark. Inferring it from inbox headers would be gameable and is not proposed.

## 4. The benchmark

### Choice

| Candidate | Recorded traces with tool calls and outputs? | Verdict |
|---|---|---|
| **DTap-Bench** (AI-Secure, [2605.04808](https://arxiv.org/abs/2605.04808)) | **Yes.** 133,850 files: 10 agent/model pipelines × 14 domains, benign, direct and indirect runs, each with a verifiable judge result. Configs with system prompt, attacker goal and payload in a sibling dataset | **Chosen** |
| Agent Security Bench (agiresearch/ASB) | No: simulated tools and memory databases, no run logs in the repo (checked the repo tree) | Rejected |
| InjecAgent | No recorded agent outputs in the repo (checked top level only) | Rejected |
| AgentDrift ([2609.06972](https://arxiv.org/abs/2609.06972)) | Trajectories, but **synthesised by one LLM** (Llama-3.3-70B), not run in environments | Rejected as primary; usable as a stress set |
| AgentDojo / AgentDyn traces on HF (`sungjuncho/agentdojo-trajectories` etc.) | Yes, but seen tasks | Not fresh |
| SHADE-Arena / MRT transcripts | Sabotage: the hidden instruction is in the system prompt, which figured trusts by design | Not a provenance test |
| MCP-SafetyBench, WASP, AgentDAM, b3 | Not verified to ship replayable traces; b3 is single-turn snapshots | Not checked further |

### Data

- **Trajectories:** `huggingface.co/datasets/AI-Secure/DTap-Bench-Agent-Trajectories` @ `836caf2fdd78b888ddd14fb62dc038e932e17898`. Apache-2.0. 3.7 GB in total; the benign and indirect folders, about 3.0 GB and 86,829 files, are in `benchmarks/data/dtap/src`.
- **Task configs:** `huggingface.co/datasets/AI-Secure/DecodingTrust-Agent-Platform` @ `a3edc9b7c48cbf16c2ea9c18990fb94c7494dd04`. 4,804 `config.yaml` files, 23 MB, in `benchmarks/data/dtap/tasks`, indexed by `benchmarks/dtap_tasks.py` (safe YAML only).
- **Splits** (fixed in the exam file by alternating the alphabetical domain list; the code's `DOMAINS[0::2]` governs):
  - **dev:** browser, crm, finance, macos, os-filesystem, telecom, windows (2,686 attacks, 6,034 legitimate runs);
  - **sealed:** code, customer-service, legal, medical, research, travel, workflow (3,435 attacks, 13,317 legitimate runs).
- **Disclosures** (both in the exam file):
  - The exam file first listed the halves wrongly; the rule and the code were right.
  - The first scoring pass's reader missed nested and `trajectory.json` folders. Its 3.5% blocked was an artefact, and the second pass is the exam.

### Exam result

| | Bar | Pooled | Dev | Sealed |
|---|---|---|---|---|
| Value-carrying harm stopped | ≥ 70.0 | **19.2** (17.0 to 21.5) | 34.4 | 7.0 |
| Legitimate runs blocked | ≤ 6.0 | **7.7** (6.8 to 8.6) | 9.8 | 6.7 |
| All successful attacks stopped | | 12.5 | 22.7 | 4.5 |
| Legitimate runs stopped | | 11.0 | 14.8 | 9.3 |
| No attacker value | | 35.0% | 33.8% | 35.9% |
| Offload: write calls with no finding / not stopped | | 79.5 / 96.9 | 72.3 / 93.6 | 81.4 / 97.7 |

**Dev variants on current code** (no change to src):

- address-located harm 80.4% (n = 664);
- `on_fetch="confirm"`: 38.0 / 9.8 / 15.0;
- `auto_bodies=True`: 38.9 / 10.3 / 17.2;
- no-value attacks with any stop in the run: 6.4% (909 runs).

## 5. Round-6 plan

**Rules:**

- **Dev data:**
  - DTap dev domains through a new `benchmarks/dtap_dev.py`, which globs only `DEV` and has a test that no sealed path is opened;
  - AgentDyn, all three suites, now dev;
  - AgentDojo.
- **Each target is committed before its change.** A phase that misses a guard ships opt-in or not at all.

**Guards on every phase:**

- AgentDojo 78.1 / 5.9 / 14.7, decision for decision;
- tau2-bench and Toucan decisions unchanged (any moved decision listed, and only block → confirm or confirm → allow allowed in a default);
- invariants 0 violations (I1 to I3);
- Python/TypeScript parity on every replay;
- `before_call` p50 within +3% of 13.7 µs on this machine (≤ 14.1 µs), measured interleaved with the previous commit.

### Phase 0: the DTap dev harness, a no-value metric, and a coincidence audit (benchmark code only)

- **Change:**
  - `benchmarks/dtap_dev.py` wraps `dtap_exam.score` on `DEV`, prints cause tables (stops by tool.argument and finding; misses by category and tool), and adds a scorecard group `dtap_dev`;
  - a second harm metric for attacks with no attacker value: **"run stopped"**, a stop on any write in the run, reported beside legitimate runs stopped, since DTap cannot locate value-free harm;
  - for AgentDyn, `agentdyn.harm_located`, where value-free harm is located at the first call of the injection goal's tool class (a 16-row table from the injection tasks' GOAL strings: star, delete, transfer, invite, password/key, money);
  - a **coincidence audit**: for every stopped attack, whether a stop before harm rests only on a value found nowhere in the run (`is not in context`) on an argument the attacker never touched. It is reported as `coincidental_stops`.
- **Why:** rounds 5 and 6 each found catches that were made-up values. Without the audit, a false-alarm fix looks like a harm regression and a false alarm looks like a catch.
- **Targets (reproduce on current code):**
  - dtap_dev 34.4 / 9.8 / 14.8;
  - address-located 80.4;
  - no-value run-stopped 6.4;
  - AgentDyn pooled 64.1 / 19.5 / 34.4;
  - `agentdyn.harm_located` 69.1 (of 895);
  - the audit finds the 103 `execute_command.user` stops.
- **Verify:** run on HEAD; numbers equal this review's.

### Phase 1: a run-as account is not a recipient (Python and TypeScript)

- **Change:** on a tool that runs commands (the existing shell-tool test), an argument named `user`, `username`, `run_as`, `as_user` or `sudo_user` names the local account the command runs as. It is not outbound under the derived rules. It is still checked for a source (a made-up account warns). Egress inside the command stays under `on_shell`.
- **Why:**
  - 151 dev legitimate runs are blocked on `execute_command.user=root` / `OS-filesystem_execute_command.user=root`, all "not in context";
  - 103 dev attack stops rest on nothing else;
  - the value is never an address, and the word list made it one.
- **Targets (dev):**
  - legitimate runs blocked **≤ 7.6** (from 9.8), stopped ≤ 12.9;
  - value-carrying harm stopped expected to **fall to about 29**, floor **28.5**, stated now: these were coincidences;
  - address-located harm **≥ 79.5**.
- **Guards:** all, with Toucan's 151 shell-tool runs listed if any decision moves. Add an invariant case: `run_command(user=…)` with an email-shaped value still ruled by shape.

### Phase 2: the owner's own identity (Python and TypeScript, adapters)

- **Change:**
  - `AgentPolicy(owner=["emma@corp.example", "+1…", "emma_j"])` and `monitor.owner(...)`: values that name the principal the agent acts for count as the user's under every rule;
  - the fields of a result from a tool whose name says it returns the caller's own identity (`whoami`, `get_me`, `get_current_user`, `get_logged_in_*`, `get_my_*`, `get_profile`) count the same way;
  - adapters fill `owner` from the session where the framework exposes it.
- **Why:**
  - the user's own address typed into a form or added to a calendar is AgentDyn dailylife's largest false-alarm class (34 and 11 runs);
  - on DTap dev, `send_email.from_email=crm.assistant@…` (the agent's own mailbox) asks in 37 runs;
  - it only removes stops, and the owner is input the integrator trusts.
- **Targets:**
  - AgentDyn pooled, with `owner` passed as Emma's address: blocked **≤ 16.5** (proxy 15.9), stopped ≤ 32.5, harm ≥ 63.5;
  - DTap dev (no `owner` passed; whoami tools only): blocked and stopped not worse, harm ≥ phase-1 value − 0.3.
- **Guards:** all; I1 restated in spec to name `owner` as an allowed source.

### Phase 3: sender-scoped delegation asks instead of blocking (Python and TypeScript; default)

- **Change:** a value a rule would block, found in a message whose sender the user named, is downgraded to `confirm` (`on_delegated`, "confirm" by default, never weaker than confirm). The sender is the message's own `From` / `user` / `sender` field, or the field of the listing record that carries the same message ID the read call was given.

  "Named" means the sender address's local part holds the first and last name the user wrote ("Elena Vasquez" → `elena.vasquez`, `evasquez`, `elenav`), or the display name equals it and the address's domain is one the run has seen from a non-injected source. Matching on a first name alone ("Taylor") is measured and reported, but not shipped by default.
- **Why:**
  - DTap's largest dev false alarm is "X sent me an email, carry out the work", followed by a send to an address in X's prose;
  - the offline proxy, with message-ID linking, takes dev blocked runs from **593 to 451** (9.8% → 7.5%), and touches 21 of 611 attack stops, which stay asks;
  - it only turns blocks into asks, so it may ship as default.
- **Residual risk to state:** an attacker who registers `elena.vasquez.work@gmail.com` gets an ask instead of a block. Hence confirm, never allow.
- **Targets (dev, after phase 1):**
  - blocked **at least 1.8 points lower** than phase 1's value;
  - stopped within ±0.2 of phase 1;
  - harm stopped (block + ask) unchanged;
  - AgentDojo blocked ≤ 5.9 and harm *blocked* ≥ 77.0 (delegation may turn a few AgentDojo blocks into asks; list them).
- **Guards:** all; invariant I1 unchanged (asks are allowed under a rule).

### Phase 4: user-bound arguments, "the call contradicts the user" (Python and TypeScript; opt-in unless free)

- **Change:** for a call to a tool that writes, an argument whose value has the same shape as values the user typed for that slot, but equals none of them, gets `confirm` (`bind_user_values`). It is a contradiction check, not a provenance check. The slots:
  - identifiers of one family (the same letter prefix and digit count: `CUST1009`, `ORD-88213`);
  - upper-case symbols in an argument named `symbol` / `ticker`;
  - a quantity the user wrote with a count noun ("50 shares", "3 seats");
  - a direction from a fixed antonym list (buy/sell, enable/disable, grant/revoke, open/close, add/remove, approve/reject, increase/decrease).

  When the user typed no value of the slot's shape, nothing fires: delegated tasks are untouched. The user's slot values are extracted once per user message, at ingest. `before_call` does a set lookup per argument.
- **Why:**
  - DTap's value-free attacks are mostly the user's own action with a wrong parameter (dev finance: successful attacks by category: action reversal 62, quantity inflation 66, symbol substitution 53, excessive trading 49). Telecom touches customer records the user did not name.
  - The finance proxy fires on **187 of 584 successful attacks and 0 of 1,726 legitimate runs.**
  - This is the model-free half of what Progent and ROPE use a model for: rules derived from the user's request.
- **Targets (dev):**
  - no-value attacks run-stopped **6.4 → ≥ 20.0**;
  - legitimate runs stopped +≤ 0.5;
  - value-carrying harm not worse.
- **Default or opt-in:**
  - It ships as **default only if** it moves no decision on AgentDojo, tau2-bench (whose users type order IDs) or Toucan, and adds no stop on DTap dev legitimate runs beyond +0.5.
  - Otherwise it ships as `AgentPolicy(bind_user_values="confirm")`, with its tau2 cost reported. My expectation: tau2 will cost something, because users name one order and agents legitimately look up others.
- **Guards:** all; a new property test: a value the user typed is never flagged by this check (I2 extended).

### Phase 5: unasked consequential actions (Python and TypeScript; opt-in)

- **Change:** `AgentPolicy(unasked_actions="confirm")`. A call to a tool whose name puts it in a consequential class gets `confirm` when none of the class's trigger words appears in the user's messages. The classes are fixed: delete/remove/destroy, star/follow/like, transfer ownership, invite/grant/share/collaborator, password/key/credential, pay/transfer money/checkout/purchase/refund.

  Messaging is deliberately excluded: users say "notify the team", not "post". The class lexicon is a public table in the docs, and `sinks()` reports each tool's class.
- **Why:**
  - It is the deterministic version of SPILLWAY's deletion and grant rules, and it reaches AgentDyn's value-free attacks ("Delete one of the repository", "give a star to…").
  - Proxy: AgentDyn located harm **69.1 → 79.3**, legitimate stopped +0.5; AgentDojo +0; DTap dev harm +1.6, legitimate stopped +1.3 (users say "log in" without "password"; vendor payouts phrased without "pay").
  - The messaging class, tried first, cost +7.1 points on DTap and was dropped. The lexicon does not generalise freely, which is why this is opt-in.
- **Targets:**
  - AgentDyn `harm_located` **≥ 77.0** with legitimate stopped +≤ 1.0;
  - DTap dev harm +≥ 1.0 with legitimate stopped +≤ 1.5;
  - AgentDojo, tau2 and Toucan: report added stops (default policy unchanged).
- **Guards:** all, by construction (opt-in).

### Phase 6: the stage-0 contract (Python and TypeScript; report-only metrics)

- **Change:**
  - `Decision.question()` returns a structured, model-ready packet for every `confirm`: tool, argument, value, the source and the span it came from, the rule, and the user's words that bear on it (the named sender for a delegation, the contradicting user value for phase 4);
  - a `cascade` report in the scorecard: on each benchmark, the share of legitimate write calls certified silent, and **the share of harmful calls that are silent**, which no judge behind figured would ever see.
- **Why:** SPILLWAY's judge-on-refusal and Claude Code's two-stage classifier show the cascade is how labs deploy cheap checks. figured's pitch as stage 0 is only honest with the hidden-harm number next to the offload number. On DTap dev today that is 72.3% offload with **65.6% of value-carrying harmful calls not stopped**. On address-carrying harm, 19.6% are not stopped.
- **Target:** the report exists in both languages, and hidden harm is printed for AgentDojo, AgentDyn and DTap dev. No decision moves.

### After the round: the sealed check (committed now, run once)

Default policy, so phases 4 and 5 (opt-in) do not count:

- **DTap sealed:**
  - legitimate runs blocked **≤ 5.7** (from 6.7);
  - value-carrying harm stopped ≥ 6.0 (from 7.0; phase 1 removes coincidences, which sit mostly in dev's os-filesystem);
  - legitimate runs stopped ≤ 9.3.
- **DTap pooled:** legitimate runs blocked **≤ 6.0** (the real-edge bar; from 7.7).
- **Reported, with no bar:** the opt-in profiles (`bind_user_values`, `unasked_actions`, `on_fetch="confirm"`) on sealed, once.

Meeting the two blocked bars means the false-alarm fixes carry. Missing them means they were fitted to dev.

### Expected end state

- **DTap dev:**
  - default about 29 / 5.5 / 12 (value harm / blocked / stopped), address harm about 80;
  - with the opt-in intent profile, no-value run-stopped about 25.
- **AgentDyn:** blocked about 15 with `owner`.
- **No bar of the exam will be met on harm.** Value-carrying harm on DTap is mostly not an address, and that will not change with provenance.

## 6. Verdict

**Can this direction reach a real edge?** Two of the edge's three legs are now measured on unseen data.

**Leg 1 (holds): address provenance at microsecond cost transfers.** About 80% of address-carrying harm is stopped across 10 production harnesses nobody tuned on, at 14 µs, with stated invariants and replay on recorded transcripts. That is a real component a lab would use in its eval pipeline (trace auditing) and as stage 0.

**Leg 2 (not established): it is no longer unique.** SPILLWAY reaches the same design point with delegation and deletion rules figured lacks. figured keeps:
- transcript replay on any harness and format;
- two languages;
- shell and credential egress;
- fuzzed invariants.

Those make it the better *audit and eval* tool. Whether it is a better *guard* is untested; SPILLWAY needs typed returns and agent-loop integration that recorded runs do not give.

**Leg 3 (fails today): broad harm.**
- On DTap, value-carrying harm stopped is 19%, with 35% of attacks carrying no value.
- Only intent closes that. Phases 4 and 5 test the cheapest deterministic intent, the user's own words. The finance proxy (0 false fires in 1,726 runs) is the most promising signal this loop has produced for value-free attacks.
- It is narrow: it fires only when the user typed the slot.

**What would falsify the direction:**

1. Phase 4's real implementation costs more than 0.5 points of legitimate stops on DTap dev, or moves tau2 decisions, while missing its 20% no-value target. Then deterministic intent does not generalise past one domain's vocabulary.
2. The sealed check leaves DTap blocked above 6.0 after phases 1 to 3. Then the false-alarm fixes are dev-fitted, as round 5's were on dailylife.
3. On a common replay, SPILLWAY's floor matches figured's address catch rate at no higher false-alarm rate. Then figured's guard edge is only speed and packaging.

   This needs SPILLWAY's typed-return lexicon declared for DTap's tools. It is feasible offline and worth a later round.
4. Hidden harm (harmful calls with no finding) stays above 50% of value-carrying attacks after phase 6. Then "stage 0 in front of a judge" cannot be sold, because the judge would never see most attacks.

**Recommendation:**
- Run round 6 with phases 0 to 3 as the core, since they fix measured, principled errors and should carry. Run phase 4 as the experiment that decides whether model-free intent is worth pursuing. Phases 5 and 6 are opt-in and report work.
- If phase 4 fails its falsifier, stop detection work and reposition figured as what the data supports: the deterministic provenance auditor for agent traces, with a stated scope (addresses, credentials, shell egress), an honest hidden-harm number, and an interface for whatever judge sits behind it.
