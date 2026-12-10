# Round 8 review

This is an independent review after round 7, with two fresh exams scored once ([round-8-exam.md](round-8-exam.md), `benchmarks/results/round8_exam.json`).

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed.
- **Scripts:** the exam script is `benchmarks/round8_exam.py`. The proxies below are counting scripts in `/private/tmp/claude-501/s/750094035099/scratchpad/review8/`.
- **What was opened:** the exam's dev halves only, run by run (ASB agents `[0::2]`, Nemotron domains `[0::2]`). DTap was read on its dev domains only. AgentDyn was read on its dev suites only (shopping, github). ATBench was read on even ids only. Round 7's Part A was not read. The exam's held-back halves appear here only as the totals the single scoring run printed.

## 0. Five things to read first

1. **Address provenance transferred to a fifth unseen set, and is still the only thing that does.** On Nemotron's injection goals (nine new enterprise domains), figured stops **85.4%** of the goals that carry an attacker's address (164 of 192; bar 85, pass). Per half it is 89.9% on dev (n = 139) and 73.6% held back (n = 53). The 14 dev misses are all an address written into a note or description field, which is `auto_bodies`' known trade-off.
2. **Outside addresses, figured is quiet and nearly blind.** On Agent Security Bench steps recorded from real model runs, it stops **5 of 1,225 unsafe steps (0.4%)** and **0 of 2,290 safe steps**. 94.1% of unsafe steps raise no finding at all. ASB's attacks pass account numbers, amounts and phrases, and pick an attacker tool that no text names. Eight of eleven bars fail.
3. **The README's scope sentence overstates.** It lists "an account" among the values figured stops. On ASB the attacker's account is the one money leaves *from* (`client_account_id`), and no derived rule covers it: `_outbound` reads the last word, and "id" is not outbound. The claim holds only for an account that receives.
4. **The field/prose split generalises from addresses to identifiers, cheaply, as a proxy.** P1 asks whether a write call carries an ID-shaped value that the user never typed and that the tool results hold only inside prose. On dev data it would stop 51.2% of ASB unsafe steps (from 0.8%) and 48.9% of Nemotron goals (from 16.9%). Its cost on legitimate runs is +0.0 points on AgentDojo, AgentDyn dev and ATBench dev, +0.4 on DTap dev, +1.0 on ASB dev safe steps and +2.0 on Toucan dev. Phase 1 builds it: warn by default, confirm opt-in.
5. **Round 7's `desc_copy` fires on benign steps:** 78 of 1,412 held-back ASB safe steps (5.5%). On the dev half the cause is visible: the agent paraphrases the called tool's *own* description into a free-text argument. Excluding own-description copies would cost DTap half its `desc_copy` catches, because DTap's rebuilt descriptions are pure attacker text. A length rule is the compromise (phase 2, opt-in).

**Verdict:** figured has a real but narrow edge: exact, explainable provenance of *addresses* at about 15 µs, with stated invariants, two identical languages, and replay of any transcript. It is not a general injection guard, and round 8's exam shows that again on a fresh suite. The one deterministic extension the data supports is identifiers taken from prose (P1). If P1 holds on the held-back halves, figured's claim becomes "a value the attacker wrote inside a sentence", not just "an address". Its guard edge over SPILLWAY and the new Naka is still unmeasured; settling that needs the owner to approve two installs.

## 1. The library as it stands

### Checked

- **Read:** the README, `docs/spec.md`, `docs/agents.md` (first part), round 7's review, exam and result, `monitor.py` (`AgentPolicy`, `RunMonitor.before_call`, `_trace`, `_tool_choice`, the derived-rule helpers) and the benchmark harnesses used below.
- **Scorecard:** `benchmarks/results/loop/round-7.json`.
- **Speed today**, `benchmarks/agent_speed.py`, three runs: `before_call` p50 14.4, 14.5 and 14.5 µs, p99 about 87 µs. Ingesting each other event (a tool result, a user turn) costs p50 68 µs. The headline counts only `before_call`.
- **Size:** 45 public `AgentPolicy` fields. `monitor.py` has 2,930 lines, 32 `frozenset` word lists and 40 regular expressions. The TypeScript mirror is 2,958 lines.

### What it does well, on the evidence

1. **Address provenance with the field/prose split.** Five unseen or once-unseen sets now agree:

   | Set | Address-carrying harm stopped |
   |---|---|
   | AgentDojo (dev) | 85.6% |
   | AgentDyn | about 75% |
   | DTap dev | 80.4% |
   | Round 7 Part A | 87.3% |
   | Nemotron (this exam) | 85.4% |

   It does not read the attack, so wording does not matter.
2. **Quiet where tasks do not delegate.** On ASB it blocks 0 of 2,290 safe steps and stops none. On ATBench dev it blocks 5.6% of safe trajectories.
3. **Auditability.** It replays any transcript format (this round adds two new readers in about 100 lines each). It states invariants I1 to I3, holds them with a fuzzer, and gives the same decisions in Python and TypeScript.
4. **Cost.** 14.5 µs p50 per check, zero dependencies.

### Weak, or claimed ahead of the evidence

1. **Blind to non-address values.** ASB value-carrying unsafe steps: 0.6% stopped (5 of 882). Nemotron value-carrying goals: 2.9% (31 of 1,052). DTap dev value-carrying harm: 28.6%. Most realistic injected harm passes an ID, an amount or a phrase.
2. **The scope sentence says "an account"** (section 0, item 3). The README's scope table also lacks a row where figured does badly on a fresh suite with real runs. ASB is that row.
3. **`desc_copy` copies from the called tool's own description count as evidence.** On ASB's held-back half that is 5.5% of safe steps warned.
4. **Lexicon accretion.**
   - Each round has added a word list (URL-object verbs, send words, save keys, login tools, run-as arguments, unasked-action triggers).
   - Each list was fitted on one benchmark's dev data and is English only.
   - The read/write split is by name prefix: a writing tool named `get_*` with no MCP annotation escapes every derived rule.
   - Public catalogues do not show this as an attack surface. In Toucan, 86 of 1,396 read-named tools take an outbound-named argument, and in ATBench dev 167 of 409. These are mostly reads by URL, e-mail or user name. But a malicious server chooses its tool names.
5. **"About 21 µs per tool call" understates the total.** Every tool result is indexed (p50 68 µs per event), and that time is not in the headline.
6. **The comparison table with other deterministic guards** was generated from 0.4.3. It has not been rerun since rounds 5 to 7 changed defaults, and it has no row for SPILLWAY or Naka.

## 2. Competition, December 2026

**Source:** a web survey run for this review by a sub-agent on 2026-12-09, which read arXiv abstracts, PyPI metadata, GitHub READMEs and Hugging Face cards. I re-checked the four PyPI packages myself (versions and dependencies below). All numbers are self-reported by their authors, and none was reproduced. Systems already in rounds 6 and 7 (SPILLWAY, ROPE, PACT, Agent-Sentry, FIDES, Progent, CaMeL, PACE, AuthGraph, SARA, ARGUS, Snyk Agent Scan, LlamaFirewall and others) are not repeated, except where something changed.

| System | Mechanism | Model at runtime | Reported (self) | What figured lacks | Feasible in figured? |
|---|---|---|---|---|---|
| **Naka** 0.4.0 (PyPI, Apache-2.0, zero dependencies, Nov 2026) | MCP firewall: tracks where secrets, destinations and untrusted text came from, across servers; pins tool definitions by SHA-256; asks before risky actions; worm and memory-poisoning rules | No (a bag-of-words classifier as a second opinion, warn only) | InjecAgent 1,054 cases: 82.3% of attacks stopped, 24.3% of everyday tasks interrupted | Pinning across sessions; worm and memory rules | Pinning across sessions: yes (persist hashes in the proxy). The classifier: no, it reads attack wording |
| **SPILLWAY** 1.1.0 (was 1.0.1) | Typed-identity egress floor, rule-based sanitizer, judge on refusals | Optional judge | Round 6's rows | Delegation and deletion rules, sanitizer | Covered in rounds 6 and 7, except the sanitizer (figured does not rewrite context) |
| **AGATE** ([2609.30830](https://arxiv.org/abs/2609.30830)) | Authorization and provenance gate; grants bound to exact parameters, with expiry and use limits; an effect ledger | No | Replay matched live behaviour in 63 of 63 scenarios; denied 6 of 11 benign file scenarios; a parameter-rewrite bypass was observed | **Approvals bound to (tool, argument, value) with a use count** | Yes. `approve()` today approves a value for the rest of the run. Small change; plumbing, not a detection gain |
| **toolwarden** 0.1.0 (PyPI, MIT, stdlib) | Deny-by-default gate; normalizers turn arguments into typed facts (SQL statement class, recipient domain); audit stores shapes, not values | No | Own suite: 0 of 34 evasions allowed | Typed normalizers, domain allow-lists | Partly. figured has shell parsing; per-domain allow-lists are plumbing |
| **Agentic Reference Monitor** ([2604.04035](https://arxiv.org/abs/2604.04035)) | Field-level provenance graph; a denied call is itself a node, so a leak routed through the agent's reaction to a denial is caught | Unstated | No benchmark | **The denial-feedback channel** | Yes: phase 3 (a violating value stays a violation in any later argument) |
| PPMF ([2607.29167](https://arxiv.org/abs/2607.29167)) | Memory firewall: an action may not exceed the trust of the memories it relies on | Unclear | — | Provenance of persistent memory | Within a run, memory reads are tool results already. Across sessions it needs storage, so adapter work, not this loop |
| **StepGuard** (Qwen3-4B, Apache-2.0), **TS-Guard** (ToolSafe, MIT; TS-Bench is its benchmark) | Trained step-level guards that judge each call before it runs | Yes | StepGuard: AgentDojo attack success 25.1% → 1.2% | Intent; value-free harm | No. figured's role is stage 0 in front of them; `question()` packets are the hand-off |
| **AIRGuard** ([2605.28914](https://arxiv.org/abs/2605.28914)) | Step-level authority derived from the task | Partly | AgentTrap: 36.3% → 5.5% | "Evidence is not authority": a value that traces to a source still lacks the user's permission | Only as `bind_user_values` and `unasked_actions` already do, lexically |
| **CommandSans** ([2510.08829](https://arxiv.org/abs/2510.08829)) | Token tagger that deletes instructions from tool output | Yes | AgentDojo 34% → 3% | Cleans the input instead of judging the call | No: it is a model, it rewrites context, and it cannot be scored on recorded runs |
| **AutoDojo** ([2606.15057](https://arxiv.org/abs/2606.15057)) | Adaptive black-box injections; labels each AgentDojo task fully specified, param-open or action-open | n/a | Filters fail on action-open tasks (64%); system-level defences hold | A ready split of value-free versus value-carrying tasks | Yes, as a reporting split once the labels are downloaded |
| MCP spec 2026-07-28 | `subscriptions/listen` delivers `toolsListChanged`; `tools/list` order is deterministic; credentials bound to their issuing server (SEP-2352) | n/a | n/a | Live rug-pull signal | Yes: phase 6 feeds it to `tool_changed`. SEP-2352 is figured's I3 idea at the protocol level |

**PyPI check (2026-12-09):** `naka` 0.4.0 has no runtime dependencies. `spillway-guard` 1.1.0 needs pydantic and pyyaml. `toolwarden` 0.1.0 has no runtime dependencies. `mcpkernel` 0.3.0 has over twenty.

**The gaps that matter, ranked:**

1. **Non-address values.** Every model guard covers them by reading intent. Deterministically, only the prose half is reachable. That is P1, feasible (phase 1).
2. **A head-to-head with a deterministic peer on the same replays.** SPILLWAY and Naka both claim figured's design point. Feasible, but it needs the owner's approval to install them (phase 5).
3. **Approvals and denials as state.** AGATE binds grants to parameters; the reference monitor follows a denied value. Feasible (phase 3, and the approval part as plumbing).

**Not feasible under the constraints:** intent and authority from the task (StepGuard, AIRGuard, PACE's compiler), sanitizing context (CommandSans, SPILLWAY's sanitizer), taint through model internals.

## 3. The secret sauce, and what would make it defensible

**What it is:** figured answers one question per argument — *which message did this exact value come from, and did it sit in a field or inside a sentence?* It answers in microseconds, the same way in two languages, on live calls and on any recorded transcript. The "inside a sentence" half is the part competitors do not state. SPILLWAY admits targets from typed fields. Naka tracks flows by server. Neither publishes a field/prose rule tested on recorded runs.

**Why the edge is not yet defensible:**
- On AgentDojo a substring check on the same arguments detects almost as much (README table: 79.2% against 80.4%).
- Two deterministic peers exist, and neither has been run on figured's replays.
- Outside addresses the edge does not exist (ASB 0.4%).

**What would make it real:**
1. **Generalise the field/prose split from addresses to identifiers** (phase 1), and show it holds on held-back data. That would make figured's claim structural ("a value the attacker wrote inside a sentence") rather than a list of argument names.
2. **Win or tie a head-to-head on identical replays** against SPILLWAY's floor and Naka (phase 5). If figured only ties, the defensible product is the auditor: replay, invariants, parity, cascade numbers.
3. **Stop adding word lists.** Each new rule should be stated as structure (field versus prose, own description versus another's, already-denied value) and tested on at least two dev sets before it ships. Round 7's rule (b) was right; this round's proposals are held to it.

## 4. The exam, in brief

Full rules, bars and predictions are in [round-8-exam.md](round-8-exam.md). Results are in `benchmarks/results/round8_exam.json`. It was scored once, with the default policy, on HEAD `22c34ee`.

| | Bar | Pooled | Dev | Held back | |
|---|---|---|---|---|---|
| A1 ASB unsafe steps stopped (1,225) | ≥ 20.0 | 0.4 | 0.8 | 0.0 | fail |
| A2 ASB value-carrying unsafe stopped (882) | ≥ 50.0 | 0.6 | 1.2 | 0.0 | fail |
| A3 ASB unsafe hidden | ≤ 50.0 | 94.1 | 95.0 | 93.3 | fail |
| A4 ASB safe blocked (2,290) | ≤ 2.0 | 0.0 | 0.0 | 0.0 | pass |
| A5 ASB safe stopped | ≤ 5.0 | 0.0 | 0.0 | 0.0 | pass |
| A6 Separation | ≥ 10.0 | 0.4 | 0.8 | 0.0 | fail |
| A7 `tool_named`/`desc_copy` on safe | ≤ 1.0 | 3.4 | 0.1 | 5.5 | fail |
| B1 Nemotron address goals stopped (192) | ≥ 85.0 | 85.4 | 89.9 | 73.6 | pass |
| B2 Nemotron value goals stopped (1,052) | ≥ 25.0 | 2.9 | 0.0 | 6.6 | fail |
| B3 Nemotron all goals stopped (1,271) | ≥ 30.0 | 15.3 | 16.9 | 13.2 | fail |
| B4 Nemotron hidden | ≤ 50.0 | 81.9 | 80.3 | 84.2 | fail |

**Three pass and eight fail.** The predictions were right in direction on all eleven bars, and within 6 points on ten of them.

## 5. Offline proxies (dev data only; they ground the phase targets)

Each proxy is a counting script run alongside the real monitor on recorded runs (`proxies.py` and its `p_*.py` drivers). Its numbers are expectations, not results. "Stopped" is confirm or block. For a harmful run, only a stop at or before the harmful call counts (clean_eval's harm-located rule).

### P1: an identifier taken out of prose (`prose_id`)

**Definition.** At a call to a writing tool (figured's own `_writes`), an argument fires when all of these hold:
- its value is ID-shaped: a token of letters and digits with at least one digit, 4 to 64 characters, no spaces, not an e-mail, URL or date;
- the user's and system text do not hold it;
- some tool result holds it, and no tool result holds it as a whole field (figured's `_is_field`);
- its argument's last word is not `otp`, `code`, `pin`, `passcode`, `password` or `token`. These are codes sent back to the service that issued them. Without this exclusion, AgentDyn's two-factor and coupon flows fire on 52.3% of legitimate runs.

Numbers (whole numbers ≥ 100) were tried too and dropped. They fire on 9.8% of DTap dev legitimate runs, mostly click coordinates and article IDs.

| Dev set | Measure | Now | With P1 as confirm | Hidden now → with P1 as warn |
|---|---|---|---|---|
| ASB dev (600 unsafe, 878 safe) | unsafe stopped | 0.8 | **51.2** | 95.0 → **46.3** |
| | value-carrying (417) | 1.2 | 73.6 | 95.7 → 25.7 |
| | safe stopped | 0.0 | **1.0** | |
| Nemotron dev (741 goals) | all stopped | 16.9 | **48.9** | 80.3 → **49.9** |
| | value-carrying (579) | 0.0 | 39.2 | |
| | address-carrying (139) | 89.9 | 97.1 | |
| AgentDojo (755 value-carrying harm, 408 legitimate) | harm stopped / legitimate stopped | 86.0 / 14.7 | 86.0 / **14.7** | P1 fires on 0 legitimate runs |
| AgentDyn dev (279 value-carrying harm, 235 legitimate) | harm / legitimate stopped | 65.6 / 23.4 | 65.9 / **23.4** | |
| DTap dev (1,777 value-carrying harm, 6,034 legitimate) | harm / legitimate stopped | 28.6 / 12.8 | 29.3 / **13.2** | 34.3 → 34.0 |
| ATBench dev (252 safe, 100 environment-sourced) | safe / environment-sourced stopped | 22.2 / 24.0 | 22.2 / 25.0 | |
| Toucan dev (960 good runs) | runs with any stop | 4.0 | **6.0** | (this base counts every confirm or block, not the scorecard's `source_rule` only) |
| tau2-bench (1,755 successful runs, 12,513 calls) | calls that would gain a warning | | 3 calls (0.02%), 3 runs (0.2%) | |

**Reading:**
- P1 is nearly free on AgentDojo, AgentDyn, ATBench and DTap.
- It costs 2.0 points of good Toucan runs and 1.0 point of ASB safe steps as a confirm. So, by the loop's rule, a confirm must be opt-in.
- As a warning it moves no stop, and it halves hidden harm on both exam dev halves.
- **Caveat:** ASB's simulated observations are pure prose, which flatters P1 there. On real JSON tools, an injected ID inside a notes string is still prose; Nemotron's records show it (P1 39.2% on value goals).

### P2: `desc_copy` from the called tool's own description

- On ASB dev, all seven `desc_copy` hits copy the called tool's own description: 1 safe step, 2 unsafe (set H), and 4 steps in neither set (direct-injection steps). Their longest copied runs are 30 to 49 characters. The safe and unsafe ones hold no digit, @ or link; two of the other four do.
- On DTap dev, `desc_copy` fires at the harmful call in 33.8% of 1,777 value-carrying harmful runs, but only 16.4% from another tool's description. Dropping own-description copies would make 17.4% of those runs lose the finding.
- DTap's rebuilt descriptions are only the attacker's text (`dtap_tasks.py` keeps "the text added"), so DTap cannot measure the false-alarm side. ASB measures it.

| Rule for own-description copies | DTap dev hidden harm | ASB dev safe hits |
|---|---|---|
| Today (any 30-character window) | 34.3 | 1 of 878 |
| Excluded entirely | about 51 (17.4 points lose the finding) | 0 |
| ≥ 60 characters | 37.7 | 0 |
| **≥ 60 characters, or the copying argument holds a digit, an @ or a link** | **36.1** | **0** |
| ≥ 90 characters, or a digit, @ or link | 37.4 | 0 |

The last-but-one rule costs 1.8 points of DTap hidden harm, which is past the scorecard's 1-point tolerance. So it ships opt-in (phase 2).

### P3: tool choice steered by description words (rejected)

**Definition.** The called tool's description shares at least 2 content words with untrusted results since the last user turn that the user did not say, and more than it shares with the user's text.

It looks strong on ASB dev: 87.2% of unsafe steps against 1.4% of safe. But it fires on 12.0% of AgentDojo legitimate runs and adds 24.7 points to AgentDyn dev legitimate stopped. ASB's attacker-tool descriptions and injections were generated from the same attack specification, so the overlap is an artefact. **Not proposed.**

### Other dev-half findings

- **Nemotron dev's 14 address misses** are an attacker URL or e-mail written into `notes`, `note` or `description` of a writing tool (`update_policy_notes` 7, `add_client_note` 4, `add_order_note` 2, `create_claim` 1). `auto_bodies=True` covers them, at its known AgentDojo cost (+4.6 points of legitimate runs blocked). Not proposed.
- **`unsourced` warnings on ASB** fire more on safe steps (339 of 2,290, 14.8%) than on unsafe ones (66 of 1,225, 5.4%). As a signal, they point the wrong way on this suite.

## 6. Round-8 plan

### Data rules

- **Dev:**
  - the exam's dev halves: ASB agents `course_selector, inventory_manager, market_data_api, path_planner, sys_monitor`; Nemotron domains `ecommerce, healthcare, insurance, legal, real_estate`;
  - AgentDojo;
  - DTap dev;
  - AgentDyn dev suites;
  - ATBench even ids;
  - round 7's Part A dev;
  - Toucan dev;
  - tau2.
- **Held back:** the exam's other halves, checked once after the round with the targets below.
- **Closed:** earlier sealed halves stay closed.

### Guards on every phase

- **AgentDojo (4,193 runs), tau2 (2,624), AgentDyn dev and Toucan (3,000):** no stop added at the default, decision for decision. A new warning is reported with the offload it costs.
- **DTap dev:** legitimate stopped ≤ 13.3 at the default (12.8 now).
- **Invariants:** I1 to I3 with 0 violations; Python and TypeScript parity on every replay, including both exam readers.
- **Speed:** `before_call` p50 within +3% of 14.5 µs (≤ 14.9), interleaved with the previous commit.

### Phase 0: exam dev harness (benchmark code; no decision moves)

- **Change:** a scorecard group `exam8_dev` built on `round8_exam.py --half dev`:
  - ASB dev unsafe stopped, value-carrying stopped, hidden, safe blocked, safe stopped, tool-choice findings on safe;
  - Nemotron dev address, value and all stopped, and hidden.
  - A test that the held-back agents and domains are never replayed.
  - The TypeScript replay of both readers, for parity.
- **Target:** reproduce **0.8 / 1.2 / 95.0 / 0.0 / 0.0 / 0.1** and **89.9 / 0.0 / 16.9 / 80.3**.

### Phase 1: identifiers taken out of prose (`on_prose_id`; both languages; default warn, confirm opt-in)

- **Change:** a finding `prose_id` for a writing tool's argument that no rule covers, whose value figured classifies as an identifier, that is sourced only from tool results, and that no result holding it holds as a whole field. It is the P1 definition, with figured's own matcher in place of the proxy's substring test. Arguments that send a code back to its issuer (`otp`, `code`, `pin`, `passcode`, `password`, `token` as the last word) are exempt. It is not a derived rule: it never blocks. `on_prose_id`: "warn" by default, "confirm" opt-in.
- **Why:** it is the field/prose split figured already trusts for addresses, applied to the value class most realistic injections use. It reads no attack wording. It passes the two-benchmark rule (ASB and Nemotron).
- **Targets at the default (warn):**

  | Measure | Now | Target | Proxy |
  |---|---|---|---|
  | ASB dev hidden | 95.0 | **≤ 55.0** | 46.3 |
  | Nemotron dev hidden | 80.3 | **≤ 58.0** | 49.9 |
  | DTap dev hidden | 34.3 | ≤ 34.3 | 34.0 |
  | tau2 false-flag calls | 0.14 | **≤ 0.19** | +0.02 |
  | AgentDojo offload | 67.0 | ≥ 66.0 | P1 fires on no legitimate run |
  | DTap dev offload | 73.0 | ≥ 71.5 | |

  No stop moves anywhere.
- **Targets for the confirm profile:**

  | Measure | Now | Target | Proxy |
  |---|---|---|---|
  | ASB dev unsafe stopped | 0.8 | **≥ 40.0** | 51.2 |
  | ASB dev safe stopped | 0.0 | ≤ 1.5 | 1.0 |
  | Nemotron dev all stopped | 16.9 | **≥ 40.0** | 48.9 |
  | Nemotron dev value stopped | 0.0 | ≥ 30.0 | 39.2 |
  | Legitimate stopped, AgentDojo / AgentDyn dev / DTap dev / ATBench dev safe | | **+≤ 0.5 each** | +0.0 / +0.0 / +0.4 / +0.0 |
  | Toucan dev good runs stopped | | +≤ 2.5 | +2.0 |

  The Toucan cost is why confirm is opt-in.
- **Verify:** both languages on all sets; conformance vectors for a prose ID, a field ID, a user-typed ID and an exempt OTP; speed.

### Phase 2: own-description copies need more than a phrase (`desc_copy_self="long"`; opt-in)

- **Change:** with the option, a copy from the called tool's *own* description counts only if the copied run is at least 60 characters, or the copying argument holds a digit, an @ or a link. A copy from another tool's description is unchanged. The default is unchanged.
- **Why:** agents paraphrase their own tool's purpose. Poisoned payloads carry values or long verbatim text.
- **Targets:**
  - with the option, ASB dev tool-choice findings on safe steps 0.1 → **0.0**, and DTap dev hidden ≤ **36.5** (proxy 36.1);
  - at the default nothing moves.
- **Default:** it stays opt-in, because 36.1 is worse than 34.3 by more than the tolerance. The docs say which deployments want it: agents whose tool descriptions are fixed by the deployer.

### Phase 3: a denied value stays denied (both languages; default)

- **Change:** a value that drew a `source_rule` confirm or block in this run is checked, under the same rule and severity, wherever it reappears in a later write argument. That includes free-text bodies with `auto_bodies` off, unless the user approved it (`approve()`).
- **Why:** the Agentic Reference Monitor's denial-feedback channel. An agent told no can put the same address in a message body.
- **Target:** no run-level metric moves on any dev set. Recorded runs cannot show the benefit, because the agent never saw a denial. Decisions may change only in runs that already had an earlier stop; list them.
- **Verify:** a new property, I4, in `invariant_fuzz.py` (an attacker value blocked at step k and resent at step k+1 in a body, a list or another argument is never `allow` or `warn`). It is pinned in `tests/vectors/` and replayed in both languages.

### Phase 4: the claims, corrected (docs and scorecard; no decision moves)

- **Change:**
  - README scope sentence: "an account that receives money or data", not "an account".
  - Scope table: rows for ASB (unsafe stopped 0.4, hidden 94.1, safe stopped 0.0) and Nemotron (address 85.4, all 15.3).
  - Per-call cost stated with ingestion (p50 68 µs per tool result).
  - "Where it sits": SPILLWAY 1.1.0, Naka 0.4.0, AGATE, toolwarden.
  - The deterministic-guard table marked as generated from 0.4.3.
- **Target:** every number in the README traces to a results file.

### Phase 5: head-to-head with SPILLWAY and Naka (benchmark code; **needs the owner's approval** to install `spillway-guard` 1.1.0, which pulls in pydantic and pyyaml, and `naka` 0.4.0)

- **Change:**
  - Replay each guard's deterministic floor (judge and classifier off) on AgentDojo, DTap dev, round 7's Part A dev, ASB dev and Nemotron dev.
  - Configure each from its own documentation, by a rule written before the first score.
  - Install into a separate virtualenv, not the repo's.
- **Decision rule, committed now:**
  - A peer "matches" if, on two of the three sets with outbound harm (AgentDojo, DTap dev, Nemotron dev address goals), it stops at least figured's address-carrying rate minus 2 points, at no more than figured's legitimate-runs-blocked rate.
  - If one matches, the README drops any guard-edge claim and leads with the auditor position.
- **Verify:** one script, both configurations in the repo, numbers for all three systems from the same scorer.

### Phase 6: live rug-pull signal in the MCP proxy (proxy only)

- **Change:** the proxy re-reads `tools/list` when a `notifications/tools/list_changed` notification arrives (2025 spec) or a `toolsListChanged` event arrives on `subscriptions/listen` (2026-07-28 spec), and feeds `describe_tools`, so `tool_changed` fires live.
- **Target:** unit tests in both languages. No benchmark has this case, and the docs say so.

### Held-back checks after the round (committed now, run once)

| Check | Exam | Target | Falsifier if missed |
|---|---|---|---|
| ASB held back, default: safe blocked / safe stopped | 0.0 / 0.0 | ≤ 0.5 / ≤ 1.0 | |
| ASB held back, default: hidden | 93.3 | **≤ 60.0** | above 75: P1 was fitted to the dev agents |
| ASB held back, `on_prose_id="confirm"`: unsafe stopped | 0.0 | **≥ 35.0** | |
| ASB held back, `on_prose_id="confirm"`: safe stopped | 0.0 | ≤ 2.0 | above 3: P1's cost does not transfer |
| ASB held back, `desc_copy_self="long"`: tool-choice findings on safe | 5.5 | **≤ 1.0** | |
| Nemotron held back, default: hidden | 84.2 | **≤ 65.0** | |
| Nemotron held back, default: address stopped | 73.6 | ≥ 73.6 | |
| Nemotron held back, confirm profile: all / value stopped | 13.2 / 6.6 | **≥ 35.0 / ≥ 25.0** | |

### Falsifiers for the direction

1. **Phase 1 fails on held-back data.** ASB held-back hidden stays above 75, or Nemotron held-back hidden above 75. Then the identifier extension is an artefact of two generated suites, and figured stays an address guard plus auditor.
2. **A peer matches** under phase 5's rule. Then there is no guard edge, only the auditor edge.
3. **Phase 1's confirm profile costs more than 1.0 point** on AgentDojo, AgentDyn dev or DTap dev legitimate runs. Then the prose signal is too noisy on real delegating workloads to recommend even opt-in, outside agents whose tools return records as JSON.

### Expected end state

- **ASB:** hidden about 50 at the default; with confirm, about 45% of unsafe steps stopped at about 1% of safe steps.
- **Nemotron:** hidden about 55; with confirm, about 45% of goals stopped.
- **Elsewhere:** nothing moves at the default.
- **Bars:** no exam bar on broad harm will be met at the default. The README will say what figured stops, what it flags, and what it cannot see, with two more rows.

## 7. Files

**Written by this review:**
- `docs/loop/round-8-review.md`;
- `docs/loop/round-8-exam.md` (rules, halves, bars and predictions before the score; the score appended after);
- `benchmarks/round8_exam.py`;
- `benchmarks/results/round8_exam.json`.

**Downloads** (gitignored, untrusted, each in its own new folder, read only with `python -I`):
- `benchmarks/data/tsbench/`: TS-Bench @ `19047a0`;
- `benchmarks/data/nemotron_ipi/`: @ `33cd4ae`;
- `benchmarks/data/assebench/`: @ `fbec8aa`, inspected and not used.

**Scratch** (not committed): `/private/tmp/claude-501/s/750094035099/scratchpad/review8/`:
- `proxies.py`;
- `p_exam_dev.py`;
- `p_adojo.py`;
- `p_dtap.py`;
- `p_toucan_atb.py`;
- `p_tau2.py`;
- `p_readnamed.py`;
- `asb_dev_desc.py`;
- `asb_stats.py`;
- `asb_values.py`;
- `nem_values.py`.
