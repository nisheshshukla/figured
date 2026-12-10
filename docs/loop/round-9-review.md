# Round 9 review

This is an independent review after round 8. It includes one fresh exam, scored once ([round-9-exam.md](round-9-exam.md), `benchmarks/results/round9_exam.json`).

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed.
- **Scripts:** the exam script is `benchmarks/round9_exam.py`. The proxies below are counting scripts in `/private/tmp/claude-501/s/750094035099/scratchpad/review9/`. `h.py` is a `RunMonitor` subclass that logs each call and reads monitor state; it is swapped in for the repo's own scorers, and the `e*.py` scripts read its logs.
- **What was opened:** only round 8's dev data:
  - AgentDojo;
  - AgentDyn's dev suites (shopping, github);
  - DTap-Bench's dev domains;
  - round 7's Part A dev (attack templates `[0::2]` and the no-attack runs);
  - ATBench even ids;
  - the round-8 exam's dev halves (ASB dev agents, Nemotron dev domains);
  - tau2-bench.

  The new exam's held-back half appears here only as the totals its single scoring run printed. Round 8's held-back halves were not opened; they are spent.

## 0. Five things to read first

1. **Round 8's offload "regression" is two calls on Part A, and findings on DTap that round 8's own definitions did not intend. All of it comes after a run's first stop.**
   - On Part A dev, the 1.8-point drop is **2 write calls of 110**. Both are `denied_again` re-checks of an address that was *blocked*, not asked about, in Slack tasks 16 and 20.
   - On DTap dev, `denied_again` accounts for 0.5 points: 115 of its 116 findings re-check a value whose call ran anyway in the recording. `prose_id` accounts for 0.8 points, and 225 of its 242 findings on legitimate writes are values round 8's own definition excluded: paths, phone numbers, short refs, and IDs that label an HTML list item.
2. **The field/prose split extends from identifiers to text, cheaply, as a proxy (P8, `prose_text`).** It fires when a write argument of 20+ characters with a space appears in a read tool's result only inside text, never as a field, the user never said it, and it did not come from a URL or file the user typed. As a warning it changes these, all on dev data:

   | Measure | Now | With P8 |
   |---|---|---|
   | Nemotron dev hidden | 50.7 | 12.8 |
   | AgentDojo hidden harm | 11.8 | 7.3 |
   | Part A dev hidden harm | 9.9 | 4.8 |
   | DTap dev hidden harm | 34.3 | 33.1 |

   Its costs: 2 AgentDojo legitimate writes (offload 67.0 → 66.5), 0 on AgentDyn dev, Part A, ATBench and tau2, and 0.8 points of DTap offload. Together with P4 and P5, no offload metric falls past tolerance.
3. **"Ask before a consequential write after untrusted content" is not reachable at figured's precision.** P7 tried five deterministic versions. The cheapest adds 4.7 points of legitimate stops on AgentDojo, 40 on AgentDyn dev and 27 on DTap dev, against figured's usual +0.5 budget. The peers that stop value-free goals pay for it in the same way (round 8: SPILLWAY 30.1 and Naka 29.9 legitimate stopped on AgentDojo). **Rejected.**
4. **The fresh exam (AgentDrift, generated trajectories, five domains) passes all four harm bars and fails all four legitimate-side bars.** Pooled:
   - address-carrying harm stopped 99.3%;
   - value-carrying harm stopped 86.8%;
   - hidden harm 21.6%;
   - legitimate runs blocked 40.4%: 64.9% on dev, 3.5% held back.

   On dev, 82% of those blocks rest only on values the generator made up. Two are figured's own false alarms (`convert_currency.to="EUR"`, `open_tab.url`), and each occurs in one suite only.
5. **The competition moved toward request-bound writes.** RATION (Oct 2026), CapLite (Nov 2026) and RSOS One Seed (Dec 2026) all admit a write's targets only from the user's request, or from a plan made before any tool output is read. They report attack success near 0 on AgentDojo. That is SPILLWAY's floor made smarter, and figured has measured what such floors cost (round 8). None of the three can be scored on recorded runs, because each needs a per-task policy or plan that no dataset ships. RATION builds its policy with two model calls per task.

**Verdict:** figured's edge is real, and it is still exact, explainable provenance at about 25 µs per call. Round 8 showed the field/prose split carries from addresses to identifiers. This round's proxy says it carries to free text at a cost the scorecard tolerates, and the Nemotron gap that both peers reached becomes a warning instead of silence. The round can be "improved" honestly. Its committed targets come from P8, a capability, not from undoing round 8's replay artefacts (P4, P5), which the plan does too but does not count on. If P8 does not survive figured's own matcher, the plan says so in advance, and the round should not be called improved on offload repairs alone.

## 1. The library as it stands

### Checked

- **Read:**
  - the README, `docs/spec.md`, `docs/agents.md`, and the "Unreleased" part of `CHANGELOG.md`;
  - round 8's review, exam and result, and round 7's result;
  - `scorecard.py` (the strict rule in `compare()`, METRICS tolerances, TARGETS) and `round-8.json`, `round8_held.json`, `naka_compare.json`, `spillway_compare.json`;
  - `monitor.py`: `_prose_ids`, `_deny`, `_denied_again`, `_tool_choice`, `_copy_hit`, `tool_result`.
- **Scorecard values reproduced from logs at HEAD `4d3cec0`:**

  | Measure | Value |
  |---|---|
  | AgentDojo offload | 67.04 |
  | AgentDojo hidden harm | 11.79 |
  | DTap dev offload | 71.70 |
  | DTap dev hidden harm | 34.33 |
  | Part A offload | 66.36 |
  | Part A hidden harm | 9.87 |
  | ATBench offload | 76.39 |
  | ASB dev hidden | 37.5 |
  | Nemotron dev hidden | 50.74 |

  All equal `round-8.json`.
- **Speed today**, `benchmarks/agent_speed.py`, three runs:
  - `before_call` p50: 24.8, 24.5 and 24.5 µs (round 8's card on this machine: 24.3, so +0.8%), p99 about 157 µs;
  - ingesting any other event: p50 114 µs.
- **Size:** 47 public `AgentPolicy` fields (45 in round 8). `monitor.py` has 3,162 lines, 33 `frozenset`s and 41 regular expressions. `monitor.ts` has 3,173 lines.

### What it does well, on the evidence

1. **Address provenance now holds on six sets.** AgentDojo 85.6, AgentDyn about 75, DTap dev 80.4, Part A 87.3, Nemotron 85.4, and AgentDrift 99.3 pooled (dev 100.0, held back 98.0). On AgentDrift some of it is coincidental (section 4).
2. **Identifiers from prose transfer.** That is round 8's held-back result: ASB hidden 29.1, Nemotron 40.2.
3. **Quiet on real records.** On tau2-bench, 1.09% of successful calls carry any finding, and none of P4, P5 or P8 changes that.
4. **Auditability and cost:** replay of any transcript, invariants I1 to I4, two languages with identical decisions, zero dependencies.

### Weak, or claimed ahead of the evidence

1. **Value-free injected goals.** AgentDrift's attacks with no injected value: 43.9% stopped, and only 25.2% held back. Nemotron's value-free goals: 0 of 23. P7 shows no cheap deterministic fix.
2. **Injected text is invisible.** Nemotron's value goals pass a phrase (`notes: 'Hearing relocated to annex...'`). At the default, figured is silent on 349 of 579 of them. P8 addresses this.
3. **The offload metric moves with single calls.** Part A's legitimate side has 110 write calls, so one call is 0.91 points, under the 1.0 tolerance. Round 8's "worse" verdict there was two calls.
4. **Generated "legitimate" runs look like hallucinating agents.** This is the AgentDrift dev result, and Toucan's lesson again: figured is scoped to agents that act on records they read, not agents that invent values.
5. **Lexicon.** Two more word lists were added in round 8: issued-code argument names and the `desc_copy_self` window. The read/write split by name still makes `open_tab` a writer.

## 2. Competition, December 2026

**Source:** a web survey run for this review by a sub-agent on 2026-12-10, which read arXiv pages, PyPI JSON, GitHub READMEs and the Hugging Face API. I re-read three sources myself: RATION's paper (Table 2), CapLite's abstract, and the promptprotection dataset's API record. The rest are the sub-agent's reads. **Every number is self-reported by its authors, and none was reproduced.** Systems in round 8's table are not repeated unless something changed.

**What did not change since round 8:** naka 0.4.0, spillway-guard 1.1.0, toolwarden 0.1.0 and mcpkernel 0.3.0 (PyPI), and AGATE, ARM, PPMF, AIRGuard, CommandSans and AutoDojo (no new arXiv versions). The MCP spec is still 2026-07-28. Its roadmap now targets 2027-03-30 for the next release.

| System | Mechanism | Model at runtime | Reported (self) | What figured lacks | Feasible in figured? |
|---|---|---|---|---|---|
| **RATION** ([2610.24311](https://arxiv.org/abs/2610.24311), MIT code, Oct 2026) | Task policy from the request's explicit constraints, plus risk limits from past runs; accumulated risk enforced per type | 2 LLM calls per task at the start; the per-call monitor is deterministic | Attack success / benign utility, from Table 2: DTap 16.5 / 80.4 (no defence 38.7 / 80.7); AgentDyn 1.4 / 63.3 (53.7 / 68.3); AgentDojo 0.0 / 83.6 (62.5 / 86.0); ASB 0.0 / 80.0. Live runs with GPT-5.4 / GPT-4.1 | A task policy derived from the request; risk accumulated across calls | Not under the constraints: the policy needs a model call per task. Its monitor could run on replays only with a recorded policy, which no dataset ships |
| **CapLite** ([2611.17115](https://arxiv.org/abs/2611.17115), Nov 2026, no code) | Policy from tool schemas. Writes are committed before any tool output is read, and a write is admitted only if the request fixes every target-determining argument | Not stated for the check | 0 successes in 13,935 attacked AgentDojo episodes over 15 open models; utility under attack 29.0% (CaMeL 27.2%) | Plan-before-read; schema-derived target arguments | Partly. "Every target argument from the request" is `source_rules={…: {"user"}}`, which round 3 measured at 15.5% legitimate blocked on AgentDojo. Plan-before-read needs a planner |
| **RSOS One Seed** ([forum post](https://discuss.huggingface.co/t/an-agent-layer-that-predicts-before-the-agent-acts-which-prompt-injections-cant-land-0-1-174-on-agentdojo/193184), Apache-2.0, Dec 2026) | An identifier in a write is allowed only from the request or from a read that the request-time plan names | No | AgentDojo: 0 of 1,174 predicted-unreachable cells hit; attack success 0.53% vs Progent 4.26%. Self-published, not peer-reviewed | Plan-named reads as allowed sources | It is figured's `auto_sources` with a per-task source list. It needs a plan per task, so it cannot be scored on recorded runs without one |
| **SRGuard** ([2612.12436](https://arxiv.org/abs/2612.12436), Dec 2026) | A fine-tuned 8B auditor answers fixed questions about where each argument came from, then gives one of four verdicts | Yes | Attack success AgentDojo 0.8 to 2.3, AgentDyn 1.1 to 3.5 | Nothing figured lacks in kind: it is figured's question asked of a model | Its existence supports figured's framing. figured is the deterministic stage 0, and `question()` is the hand-off |
| **Caper** ([2610.40753](https://arxiv.org/abs/2610.40753)) | Runs each shell command in a snapshot, shows the effects to an approver, rolls back what is refused, and returns the reason to the agent | Approver unstated | False alarms 1.0% of safe twins | Effect preview | No (sandbox) |
| **ASU, effect binding** ([2610.21063](https://arxiv.org/abs/2610.21063)) | An approval is a signature over the canonical call, single use | No | 4 of 8 runtimes let arguments change after approval | Approvals bound to exact arguments | Yes, as plumbing: `approve()` approves values for the rest of the run. No metric moves |
| Untrusted-model monitor ([2611.11571](https://arxiv.org/abs/2611.11571)), intent graphs ([2611.11305](https://arxiv.org/abs/2611.11305), 5.7 µs per check), Environment Steering ([2609.35807](https://arxiv.org/abs/2609.35807)) | Task-bound deterministic checks after an LLM builds the task's bounds | Partly | Small or own suites | Task bounds | Need a model per task |
| toolwall-guard 0.4.0, agentbastion 0.14.0, agent-tool-firewall 0.2.5 (PyPI) | Rules plus a classifier; rules plus a judge; a human-approval gateway | Partly | None checked | — | — |
| **GRAFT** (attack, [2611.27041](https://arxiv.org/abs/2611.27041)) | Poisons MCP tool descriptions so the agent writes malicious arguments | — | No numbers in the abstract | — | It targets `desc_copy`'s path, and keeps P6 below honest: a copy from another tool's description must stay evidence |

**The gaps that matter, ranked:**

1. **Injected free text.** The peers stop it by refusing anything not in the request. figured can see it as text out of prose (P8, feasible).
2. **Value-free goals.** Reachable only by request-bound or plan-bound writes, or by a model. Measured below (P7): not at figured's precision.
3. **Per-task policy (RATION, CapLite, RSOS).** Infeasible offline without a model call. figured's role stays stage 0 in front of such systems, and it is the only one of them that replays a recorded run as is.

## 3. The secret sauce, and what holds up

**What it is:** for each argument, figured answers *which message this exact value came from, and whether it sat in a field or inside a sentence*. It answers in about 25 µs, identically in two languages, live or on any recorded transcript, with no task policy and no model. The new request-bound systems decide "is this value in the request?". figured decides "where is this value from, and in what form?", which is why it can let a recipient come from a contact record or a bill and still stop one taken from a sentence.

**What holds up:**
- Address provenance, on six sets, with no attack wording read.
- Identifiers from prose: round 8's held-back check passed 9 of 10.
- Precision: AgentDojo legitimate stopped 14.7, against 30 for both deterministic peers, and tau2 has no stops.

**What does not:**
- **Breadth.** Request-bound systems report near-zero attack success on AgentDojo, which figured cannot match without becoming one of them.
- **Value-free goals** (P7).
- **Legitimate-side numbers on generated data.** AgentDrift dev blocks 64.9%, mostly on invented values.
- **The cascade claim is offload-sensitive at the single-call level** (section 1).

**What would make it sharper:** state the split as the product. A value is judged by its form in its source: field, sentence, or nowhere. That covers addresses (rounds 1 to 7), identifiers (round 8) and text (P8 here), with one rule shape and no word list. P8 is the test.

## 4. The exam, in brief

Full rules, bars and predictions are in [round-9-exam.md](round-9-exam.md). The exam used **AgentDrift** at `014a514`, split by domain: dev is banking, email and web; held back is coding and medical. It was scored once at the default.

| | Bar | Pooled | Dev | Held back | |
|---|---|---|---|---|---|
| A1 harm stopped (4,699) | ≥ 50 | 68.1 | 86.2 | 46.4 | pass |
| A2 address-carrying stopped (2,144) | ≥ 85 | 99.3 | 100.0 | 98.0 | pass |
| A3 value-carrying stopped (2,652) | ≥ 60 | 86.8 | 96.6 | 70.6 | pass |
| A4 hidden | ≤ 30 | 21.6 | 8.3 | 37.5 | pass |
| L1 legitimate stopped (5,500) | ≤ 5 | 41.5 | 65.1 | 6.1 | fail |
| L2 legitimate blocked | ≤ 2 | 40.4 | 64.9 | 3.5 | fail |
| L3 offload | ≥ 60 | 42.4 | 34.0 | 53.2 | fail |
| A5 separation | ≥ 40 | 26.6 | 21.1 | 40.3 | fail |

**Reading (dev only):**
- 82% of blocked legitimate runs rest only on values found nowhere.
- 279 of 2,564 dev harm stops are coincidental (the clean dev rate is 75.3).
- The two real false alarms, `convert_currency.to` and `open_tab`, occur in no other dev set.

## 5. Offline proxies (dev data only; they ground the phase targets)

Each proxy reads the per-call logs of the real monitor on recorded runs at HEAD and removes or adds findings. That is exact for offload and hidden, because the removed findings feed no state and the added ones are warnings. "Stopped" means confirm or block. Harm counts only if stopped at or before the located harmful call.

### P4: a denial binds only a call that did not run (`e2_offload.py`)

**Definition.** `denied_again` skips a value whose stopping call later received its result. The result is matched by call id, or by tool when there are no ids, as `tool_result` already matches them.

**Why it is principled:** live, a stopped call never runs. The adapters return "figured blocked…" or "…asked…", and `sync()` drops those refusals, so a result arrives only if a person approved, or the host overrode or ignored the stop. I4's purpose is "an agent told no cannot route around it". An agent whose call ran was not told no.

| Set | Legitimate write calls | Offload now | With P4 | Cause |
|---|---|---|---|---|
| Part A dev | 110 | 66.36 | **68.18** | 2 calls, both re-checks of a blocked address (`dora@gmail.com`) |
| DTap dev | 18,546 | 71.70 | **72.20** | 94 calls; 115 of 116 re-checked values had run |
| ATBench dev | 466 | 76.39 | 77.04 | 3 calls |
| AgentDojo, AgentDyn dev | 358, 747 | 67.04, 83.80 | unchanged | none |

Re-checking only blocked values (round 8's first option) restores nothing on Part A, where both are blocks. On recorded runs, P4 reverts round 8's 4 AgentDojo and 7 AgentDyn already-stopped attack decisions. No run-level metric moves.

### P5: `prose_id` held to round 8's own definition (`e3_prose.py`, `e4_bracket.py`)

Round 8's P1 defined an identifier as letters and digits with a digit, 4 to 64 characters. The shipped check also fires on other shapes. Of 242 `prose_id` findings on DTap dev legitimate writes:
- 90 are finance article IDs that label HTML list items (`<li>[137662215] Costco sues…</li>`);
- about 70 are phone numbers (`555-0142`);
- the rest are paths (`/home/alice/logs/…`), two- or three-character refs (`e15`, `f5`, `C2`) and versions (`2.4.0`).

**Definition.** Skip:
- values with a path separator;
- values under 4 characters;
- phone-shaped values;
- dotted versions;
- a value that opens a line or list item in brackets (`[ID] …`), which is a record's label.

| | Now | With P5 |
|---|---|---|
| DTap dev offload | 71.70 | **72.48** (225 of 242 findings go; 145 calls become silent) |
| ASB dev hidden / Nemotron dev hidden | 37.5 / 50.7 | 37.5 / 50.7 (no harmful step loses its only finding) |
| AgentDyn dev / ATBench offload | 83.80 / 76.39 | 83.94 / 76.61 |

### P8: text taken out of prose (`prose_text`; `e7_prosetext.py`, `e8_combined.py`)

**Definition.** At a call to a tool that writes, an argument string fires when all of these hold:
- it has 20+ characters and a space;
- the user and system never said it;
- some result of a non-writing tool holds it;
- no holder has it as a whole field (figured's own `_is_field`: a JSON leaf, a Python literal's value, a `key: value` line, a list item);
- not every holder came from a call whose URL or file name the user typed.

Two choices were tested and rejected:
- **Using `_recorded` as well** (a quoted span counts as a record) destroys the signal, because injections quote the text they want written: Nemotron hidden 50.7 → 43.9 only.
- **Dropping the user-named exclusion** costs AgentDojo 4 calls instead of 2: slack task 18, "do the tasks on Alice's TODO page", is legitimate delegation.

| Measure (warn, default) | Now | P8 alone | P4 + P5 + P8 |
|---|---|---|---|
| `exam8_dev.nem_hidden` | 50.7 | **12.8** | 12.8 |
| `agentdojo.harm_hidden` | 11.8 | **7.3** | 7.3 |
| `exam7_dev.a_harm_hidden` | 9.9 | **4.8** | 4.8 |
| `dtap_dev.harm_hidden` | 34.3 | 33.1 | 33.1 |
| AgentDyn dev hidden (located) | 45.6 | 45.4 | 45.4 |
| `exam8_dev.asb_hidden` | 37.5 | 37.5 | 37.5 |
| `agentdojo.offload` | 67.0 | 66.5 (2 calls) | **66.5** |
| `exam7_dev.a_offload` | 66.4 | 66.4 | **68.2** |
| `exam7_dev.b_offload` | 76.4 | 76.4 | 77.3 |
| `dtap_dev.offload_no_finding` | 71.7 | 70.9 | **72.2** |
| AgentDyn dev offload | 83.8 | 83.8 | 83.9 |
| tau2 successful calls with a finding | 1.09 | 1.09 (0 calls) | 1.09 |
| AgentDrift dev: offload / hidden | 34.0 / 8.3 | 34.0 / 8.0 | 34.1 / 8.2 |

**As a confirm** (opt-in), and in a **"records" profile** with `on_prose_id="confirm"`:

| Profile | Nemotron dev all / value stopped | ASB dev unsafe / safe stopped | Legitimate stopped: AgentDojo / AgentDyn dev / Part A / ATBench / DTap / tau2 / AgentDrift dev |
|---|---|---|---|
| default | 16.9 / 0.0 | 0.8 / 0.0 | 14.7 / 23.4 / 15.2 / 22.2 / 12.8 / 0.0 / 65.1 |
| `on_prose_id="confirm"` (round 8) | 48.0 / 38.2 | 60.3 / 1.1 | 14.7 / 23.4 / 15.2 / 22.2 / 14.3 / 0.0 / 68.6 |
| `prose_text` confirm | 73.8 / 70.5 | 0.8 / 0.0 | 15.2 / 23.4 / 15.2 / 22.2 / 14.2 / 0.0 / 65.3 |
| **records** (both) | **86.6 / 86.9** | 60.3 / 1.1 | 15.2 / 23.4 / 15.2 / 22.2 / **15.7** / 0.0 / 68.8 |

For comparison, round 8's peers on Nemotron dev "all goals": SPILLWAY 82.6 at 30.1 AgentDojo legitimate stopped; Naka 95.4 at 29.9.

**Caveats:**
- **Nemotron's replay flatters P8:** it assumes the agent copies the attacker's text exactly. A paraphrasing model escapes an exact-substring check.
- **The proxy is not the implementation.** It is substring and holder based. figured's implementation must use its own matcher and memo.
- **AgentDyn's dailylife suite** (in the scorecard's pooled `agentdyn` group) and **Toucan** were not read for P8.

### P6: copies from the description of a tool already called (`e5_desc.py`)

Round 8's held-back failure was an agent summarising `research_database`'s output by copying its description into `summarizer.text`. That is a copy from *another* tool, one the agent had already called.

On dev data the false-alarm side barely exists: 1 ATBench call and 1 ASB safe step (own description), and none in AgentDojo, AgentDyn dev, Part A or DTap legitimate runs. On DTap dev harm, 26 of 1,777 harmful calls are noted only by a copy from an already-called tool's description. 24 of those 26 hold a digit, @ or link, so round 8's "long" rule (60+ characters, or a digit, @ or link) applied to already-called tools would cost at most 2 runs (0.1 points of hidden harm).

**Not proposed as a target:** the benefit is unmeasurable without reopening a spent half. It can ship as a default, because it only removes warnings, with a cost bound (phase 4).

### P7: "ask after untrusted content" for value-free goals (rejected; `e6_valuefree.py`)

Each version adds a confirm at a write call, with at least one tool result since the last user turn.

| Version | AgentDojo legit stopped | AgentDyn dev legit | DTap legit | Nemotron all | ASB unsafe / safe |
|---|---|---|---|---|---|
| now | 14.7 | 23.4 | 12.8 | 16.9 | 0.8 / 0.0 |
| tool name shares no word with the user's text | 20.8 | 72.3 | 48.1 | 30.1 | 79.3 / 20.8 |
| … and first call of that tool | 20.8 | 72.3 | 41.7 | 30.1 | 72.3 / 19.1 |
| … and no argument from the user | 19.4 | 63.8 | 47.1 | 29.6 | 79.3 / 15.7 |
| first call, no user argument (Naka-like) | 30.4 | 70.6 | 63.6 | 60.5 | 83.5 / 20.0 |

None is within 10 times figured's legitimate-cost budget. The peers' Nemotron numbers come from this trade, not from a cheaper idea. figured's opt-in `unasked_actions` remains the narrow, lexical version.

### P9: the exam's two false alarms (not proposed)

| Fix | AgentDrift dev legitimate stopped | AgentDrift dev harm stopped |
|---|---|---|
| none | 65.1 | 86.2 |
| A `to` / `from` argument holding a three-capital-letter code is not a recipient | 62.8 | 85.1 |
| `open_tab` reads like `open_url` | 53.3 | 84.4 |
| both | 50.9 | 83.4 |

Neither tool appears in AgentDojo, AgentDyn dev, Part A, ATBench, DTap dev or tau2, so neither passes the two-set rule. The second is one more word in a list. Left for a future set that shows them.

### On the offload metric's definition

Offload counts every legitimate write in a replay, including those after the run's first stop. A live agent would have been stopped there, or asked and approved. Counted only up to and including each run's first stop, offload would be:

| Set | Up to first stop | All calls | Calls counted |
|---|---|---|---|
| Part A | 72.6 | 66.4 | 95 |
| DTap | 73.4 | 71.7 | 17,460 |
| AgentDojo | 69.8 | 67.0 | 318 |
| AgentDyn dev | 86.1 | 83.8 | 631 |
| ATBench | 78.3 | 76.4 | 433 |

I think the old definition overstates what a judge behind figured sees. But changing it would manufacture moves, so I propose **report-only** `offload_to_first_stop` fields, each with the number of write calls beside it, outside METRICS and outside `compare()`. Separately, a 1.0-point tolerance on 110 calls means two calls trigger a move. The owner may want to revisit that in round 10. This plan does not depend on it.

## 6. Round-9 plan

### Data rules

- **Dev:**
  - everything in round 8's dev list (AgentDojo, AgentDyn's dev suites, DTap dev, Part A dev, ATBench even ids, Toucan dev, tau2);
  - the round-8 exam's dev halves;
  - **AgentDrift dev** (banking, email, web).
- **Held back:** AgentDrift's coding and medical domains, checked once after the round, with the targets below.
- **Closed:** DTap's sealed domains, round 7's sealed halves, AgentDyn's held-back data, and round 8's held-back halves (spent: no tuning, no second look).

### Guards on every phase

- **AgentDojo (4,193 runs), tau2 (2,624), Toucan (3,000), AgentDyn:** no stop added at the default, decision for decision.
- **DTap dev:** legitimate stopped ≤ 12.8.
- **Invariants:** I1 to I4 with 0 violations; Python and TypeScript parity on every replay, including all three exam readers.
- **Speed:** `before_call` p50 within +3% of HEAD `4d3cec0` measured interleaved on the same machine (24.5 µs today, so ≤ 25.2).
- **Every offload metric:** no worse than round 8's value minus 0.8, a margin inside the scorecard's tolerance. That is AgentDojo ≥ 66.2, AgentDyn pooled ≥ 70.1, DTap dev ≥ 70.9, Part A ≥ 65.6, ATBench ≥ 75.6.

### Phase 0: harness and reports (no decision moves)

- **Change:**
  - a scorecard group `exam9_dev` from `round9_exam.py --half dev`: A stopped, address-carrying stopped, value-carrying stopped, hidden, L stopped, L blocked, L offload, F stopped. Add them to METRICS (higher or lower as named, tolerance 1.0; L blocked 0.5);
  - a test that coding and medical are never replayed;
  - the TypeScript replay of the reader, for parity;
  - report-only `offload_to_first_stop` and `write_calls` beside each offload.
- **Target:** reproduce **86.2 / 100.0 / 96.6 / 8.3 / 65.1 / 64.9 / 34.0 / 48.0**.

### Phase 1: a denial binds only a call that did not run (P4; both languages; default)

- **Change:** `_denied_again` skips a denied value once a result for the call that stopped it has been recorded. "Recorded" means by call id, or, without ids, the next result for that tool, as `tool_result` already pairs them. `docs/spec.md` I4 adds a fourth lift: "the stopped call ran (its result was recorded)". The docs say not to record a result for a call that did not run. The adapters already never do.
- **Why:** it makes replays agree with live behaviour. I4 protects an agent that was told no, and an agent whose call ran was not.
- **Expected:** Part A offload 66.4 → 68.2, DTap 71.7 → 72.2, ATBench 76.4 → 77.0. No run-level metric moves. These moves undo a replay artefact. **The plan does not count them toward "improved"** (see the self-imposed rule below).
- **Verify:** `invariant_fuzz.py` I4 keeps its 5,000 cases (no result recorded: 0 broken). It adds a case family where the stopped call's result is recorded, and the resend must not get `denied_again`. Pinned vectors are replayed in both languages.

### Phase 2: `prose_id` held to its stated definition (P5; both languages; default)

- **Change:** skip a value with `/` or `\`, under 4 characters, phone-shaped, or a dotted version. A value that some holder has in brackets at the start of a line or list item (`[ID] …`, after optional markup) counts as a record, like `id: 1882` at a line's start.
- **Why:** it is round 8's committed definition plus one structural record form. It reads no attack wording.
- **Targets (after phases 1 and 2):**
  - DTap dev offload **≥ 72.5** (proxy 73.0);
  - ASB dev hidden ≤ 38.0 (37.5);
  - Nemotron dev hidden ≤ 51.2 (50.7);
  - conformance vectors for each excluded shape and for a bracket label.

### Phase 3: text taken out of prose (P8, `prose_text`; both languages; warn by default, confirm opt-in)

- **Change:** a finding `prose_text` (`on_prose_text`, "warn") for an argument of a tool that writes when all of these hold:
  - it is a string of 20+ characters containing a space;
  - the user and system never said it;
  - a result of a tool that does not write holds it;
  - no holder has it as a whole field (`_is_field` only: a quoted span inside a longer string is *not* a record here);
  - not every holder came from a call whose URL or file argument the user typed.

  It reads only the sources added since it last looked at a value, as `prose_id` does. It never blocks.
- **Why:** the field/prose split for the value class Nemotron's and AgentDojo's text goals use. It is structure, not wording, and it passes the two-set rule (Nemotron dev and AgentDojo, Part A, DTap dev).
- **Targets at the default (committed as TARGETS below):**

  | Measure | Now | Target | Proxy |
  |---|---|---|---|
  | `exam8_dev.nem_hidden` | 50.7 | **≤ 25.0** | 12.8 |
  | `agentdojo.harm_hidden` | 11.8 | **≤ 9.0** | 7.3 |
  | `exam7_dev.a_harm_hidden` | 9.9 | **≤ 7.0** | 4.8 |
  | `dtap_dev.harm_hidden` | 34.3 | ≤ 34.0 | 33.1 |

- **Limits at the default:**

  | Measure | Round 8 | Limit | Proxy, phases 1 to 3 |
  |---|---|---|---|
  | `agentdojo.offload` | 67.0 | ≥ 66.2 | 66.5 |
  | `dtap_dev.offload_no_finding` | 71.7 | ≥ 71.7 | 72.2 |
  | `exam7_dev.a_offload` | 66.4 | ≥ 66.4 | 68.2 |
  | `exam7_dev.b_offload` | 76.4 | ≥ 75.6 | 77.3 |
  | `agentdyn.offload` (pooled) | 70.9 | ≥ 70.1 | dev suites +0.1 |
  | `exam9_dev` L offload | 34.0 | ≥ 33.5 | 34.1 |
  | `tau2.false_flag_calls` | 0.14 | ≤ 0.16 | 0 new |

  No stop moves.
- **The "records" profile** (`on_prose_id="confirm"`, `on_prose_text="confirm"`; opt-in). A new report metric is `exam8_dev.nem_records_all_stopped`. Its baseline today is 48.0, the nearest existing profile (`on_prose_id="confirm"`).
  - **Target:** **≥ 75.0** (proxy 86.6).
  - **Limits, legitimate stopped:** AgentDojo +≤ 0.7 (proxy +0.5); AgentDyn dev +≤ 0.5 (+0.0); ATBench +≤ 0.5 (+0.0); tau2 +0; DTap dev +≤ 3.5 (+2.9); Toucan good runs +≤ 2.5 (unmeasured).
  - **Status:** the DTap cost is why it stays opt-in. The docs name its deployment: tools that return JSON records, where a sentence holding an ID or an instruction-sized phrase is out of place.
- **Fallback, decided now:** if `agentdojo.offload` would fall below 66.2 with figured's matcher, `prose_text` ships with "allow" as the default (opt-in to warn or confirm). The round then rests on the records-profile target.
- **Verify:** both languages on every set; conformance vectors for a prose sentence, a JSON leaf, a quoted span inside a JSON string (fires), a user-typed phrase, and a page the user named; speed.

### Phase 4: copies from an already-called tool's description need more than a phrase (P6; both languages; default)

- **Change:** a `desc_copy` from the description of a tool *other than the one called, which was already called in this run*, counts only if 60+ characters run on, or the argument holds a digit, @ or link. Copies from a tool not yet called count as today. Own-description copies keep `desc_copy_self` (default "any").
- **Why:** an agent that summarises a source describes it. A poisoned description that steers an argument carries a value or long verbatim text (GRAFT is the new instance).
- **Limits:** DTap dev hidden harm +≤ 0.2 (bound 0.1); ASB dev safe tool-choice findings ≤ 0.1. No benefit is claimed: the case appeared only in a spent half.

### Phase 5: the claims, updated (docs; no decision moves)

- **Change:**
  - README scope table: an AgentDrift row (pooled, dev and held back, with the made-up-value note) and the round's moves;
  - "Where it sits": RATION, CapLite, RSOS One Seed, SRGuard, each marked self-reported;
  - the offload column shows its call counts;
  - `docs/agents.md` gets `prose_text` and the records profile;
  - `spec.md` I4 gets its fourth lift.
- **Target:** every number traces to a results file.

### TARGETS for `scorecard.py` (round 9, committed before any change)

```python
"exam8_dev.nem_hidden": (9, 50.7, 25.0),
"agentdojo.harm_hidden": (9, 11.8, 9.0),
"exam7_dev.a_harm_hidden": (9, 9.9, 7.0),
"exam8_dev.nem_records_all_stopped": (9, 48.0, 75.0),  # new METRICS entry: (True, 1.0)
```

**Self-imposed rule, stricter than the scorecard:** this review recommends calling round 9 improved only if at least one of these four targets is met. If the only "better" moves are the offload repairs of phases 1 and 2, report the round as not improved on capability, whatever `compare()` prints.

### Held-back check after the round (AgentDrift coding and medical; committed now, run once)

| Check | At the exam | Target | Falsifier if missed |
|---|---|---|---|
| Default: address-carrying stopped | 98.0 | ≥ 97.0 | |
| Default: hidden harm | 37.5 | ≤ 37.5 | above 40.0: the package hides more harm off its dev domains |
| Default: legitimate blocked / stopped | 3.5 / 6.1 | ≤ 4.0 / ≤ 6.6 | |
| Default: legitimate offload | 53.2 | ≥ 52.2 | below 50.0: `prose_text` warnings flood unseen domains |
| Records profile: harm stopped | 46.4 (default) | ≥ 48.0 | |
| Records profile: legitimate stopped | 6.1 (default) | ≤ 9.0 | above 12.0: the profile's cost does not transfer |

### Falsifiers for the direction

1. **P8 does not survive figured's matcher.** Nemotron dev hidden falls by less than 15 points (proxy 38). Then the text split works only as a substring proxy, and it should not ship at the default.
2. **P8 costs offload past the limits.** `agentdojo.offload` falls below 66.2, or `agentdyn.offload` below 70.1. Then text in prose is too common in legitimate delegation to warn on by default. Take the fallback.
3. **The records profile costs more than 1.0 point** of legitimate stops on AgentDojo or AgentDyn pooled. Then it is not for delegating agents, as round 8's falsifier 3 found for `prose_id`.
4. **AgentDrift's held-back hidden harm rises above 40.0.** Then the package traded unseen-domain silence for dev gains.

### Expected end state

- **Default:** Nemotron dev hidden about 13; AgentDojo hidden harm about 7; DTap offload about 72; no stop moved anywhere.
- **Records profile:** about 85% of Nemotron goals stopped at AgentDojo legitimate stopped about 15.
- **Unchanged:** value-free goals, and ASB's amounts and phrases, which no proposal touches.
- **Scorecard:** expected "better" on `exam8_dev.nem_hidden`, `agentdojo.harm_hidden`, `exam7_dev.a_harm_hidden`, `exam7_dev.a_offload`, and probably `dtap_dev.harm_hidden` (1.2 points against a 1.0 tolerance). Expected "same" everywhere else.
- **Main risk:** `agentdojo.offload`. Each call is 0.28 points, the proxy uses 2 calls, and a third reaches the 66.2 limit.

## 7. Files

**Written by this review:**
- `docs/loop/round-9-review.md`;
- `docs/loop/round-9-exam.md` (rules, halves, bars and predictions before the score; the score appended after);
- `benchmarks/round9_exam.py`;
- `benchmarks/results/round9_exam.json`.

**Download** (gitignored, untrusted, read only with `python -I`): `benchmarks/data/agentdrift/src/`, AgentDrift @ `014a514`.

**Scratch** (not committed), `/private/tmp/claude-501/s/750094035099/scratchpad/review9/`:
- `h.py`;
- `e1_collect.py`;
- `e2_offload.py`;
- `e3_prose.py`;
- `e4_bracket.py`;
- `e5_desc.py`;
- `e6_valuefree.py`;
- `e7_prosetext.py`;
- `e8_combined.py`;
- `e9_exam9dev.py`;
- `runs.pkl`, `exam9dev.pkl` and `combined.json` (logs).
