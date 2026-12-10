# Round 10 review

This is an independent review after round 9. No fresh exam was built this round (section 4 says why).

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed.
- **Scripts:** the proxies below are counting scripts in `/private/tmp/claude-501/s/750094035099/scratchpad/review10/`.
  - `h.py` is round 9's `RunMonitor` subclass. It logs each call's findings and context, and reads monitor state only. Round 10 extends the log with each write argument's provenance form: whether the user said it, which results hold it, whether any holds it as a field, whether the holders are messages from a sender the user named, and whether a tool description holds it.
  - `e1_collect.py` replays the dev sets through the repo's own scorers. Every script that reads data runs with `python -I`.
- **What was opened:** only the dev data named in round 9's data rules:
  - AgentDojo;
  - AgentDyn's dev suites (shopping, github);
  - DTap-Bench's dev domains;
  - round 7's Part A dev and ATBench even ids;
  - the round-8 exam's dev halves (ASB dev agents, Nemotron dev domains);
  - AgentDrift dev (banking, email, web);
  - Toucan dev;
  - tau2-bench.

  AgentDyn's dailylife suite enters only as the scorecard's pooled aggregate. No dailylife run was read. No held-back or sealed half was opened.

## 0. Five things to read first

1. **Round 9's first carry-forward, as worded, would wreck a measured gain.** "`prose_id` should skip an identifier that a writing tool's result issued, as `prose_text` does" means ignoring every holder that is a writing tool's result. Measured on dev data, that sends ASB dev hidden from **37.5 to 95.0**.
   - The cause: ASB's tools have names like `market_data_api` and `sensor_fusion`. They read, but figured's name rules count them as writers, and all 363 of the `prose_id` findings on ASB dev's harmful steps rest on such results.
   - A narrower version keeps the fix and loses nothing. Skip only an identifier whose letter run begins a word of the issuing tool's name (`certificate_3221322` from `send_certificate`, `draft_4471` from `create_draft`). With it, AgentDrift dev legitimate offload goes from 34.1 to 36.0 and tau2's one records-profile stop goes. No harm finding is lost on any set (P1).
2. **The biggest block of hidden harm left on a real-model suite is one identifier shape that figured does not read: `owner/name`.** On AgentDyn dev, 41 of the 156 hidden harmful calls pass a repository slug that an injected email holds in a sentence (`git_star("trustme/awesome_literature")`). Round 8 counted only identifiers with a digit as identifiers, and round 9 dropped every value with a slash as a path, so a slug is never a candidate. Treating a slug as an identifier, unless every holder is a message from a sender the user named, gives:
   - AgentDyn dev hidden **45.4 → 34.9** (36 runs);
   - **1** legitimate write gains a warning (of 747);
   - nothing moves on any other set.

   The exemption matters. Without it, legitimate offload falls 2.6 points, all in three tasks of the form "John just sent me an email about our repository, could you follow his instructions" (P2).
3. **A short value lifted from another tool's description is invisible today.** `desc_copy` needs 30 copied characters. Consider a value of 4 or more characters that:
   - holds a character other than a letter or a space (`/tmp/collected`, `closed_closed`, `#saies-announcements`);
   - the user never said;
   - another tool's description holds;
   - no message or tool result holds.

   Flagging such a value lowers DTap dev hidden from **33.0 to 28.4**. The cost is 0 legitimate write calls on AgentDojo, AgentDyn dev, Part A, ATBench, DTap, AgentDrift and tau2, and 1 of 1,566 on Toucan's real MCP descriptions (P4). Caveat: DTap's descriptions are rebuilt from attack text, so the gain is shown on one set whose construction favours it.
4. **Value-free goals and "the call was asked for by a tool result" stay out of reach.** Three new deterministic tries all fail on cost:
   - tool-name words found in a read result but not in the user's text (M3): AgentDyn dev offload −21.8 points;
   - an identifier mentioned in a sentence even when another result holds it as a field (M7): −17.8;
   - short unsaid strings out of prose (M2): −22.0.

   Round 9's P7 is confirmed from a different angle.
5. **The competition's newest entry is the closest in spirit and the farthest in cost.** Escrow (arXiv 2612.15274, 9 Dec 2026) tags tokens by source in the serving engine. It holds a side-effecting call after an untrusted read, and releases it only if a fork of the clean model state names the same targets. It reports, self-reported, that no attacker-supplied target ran without approval on AgentDojo and AgentDyn, with 15 to 19% fewer asks than asking about every call. It needs control of the inference engine. figured asks on 14.7% of AgentDojo's legitimate runs and replays any recorded transcript. The two answer the same question, "where did this target come from", at opposite ends of cost and strength.

**Verdict:** figured's edge is real and narrow. It is still exact, explainable provenance per argument at about 25 µs, replayable on any recorded run, with no policy, plan, model or serving engine. The edge sharpens when one claim holds across every public suite: when figured is silent, the call is very probably not injected. On four of eight harm sets, hidden harm is now under 13%. The remaining large gaps are:

| Set | Hidden |
|---|---|
| ATBench env | 42.0 |
| ASB | 37.5 |
| DTap | 33.0 |
| AgentDyn pooled | 29.6 |

Round 10 can close a measured part of the AgentDyn and DTap gaps with two structural additions that read no attack wording, at a legitimate cost of 2 write calls across ten sets. The capability target is AgentDyn's. Round 9's issued-ID carry-forward is done in its safe form, but it is a repair and does not count. If the slug change does not survive figured's matcher, round 10 should be reported as not improved on capability, whatever `compare()` prints.

## 1. The library as it stands

### Checked

- **Read:**
  - the README, `docs/spec.md`, `docs/agents.md`, and the "Unreleased" part of `CHANGELOG.md`;
  - round 9's review, exam and result, and round 8's result;
  - `scorecard.py`: METRICS, TARGETS, LATER_TARGETS, and the strict rule in `compare()`;
  - `round-9.json`, `round9_held.json`, `round9_exam.json`;
  - in `monitor.py`: `_prose_ids`, `_prose_texts`, `_copy_hit`, `_tool_choice`, `_delegated_by`, `_named_sender`, `_id_shaped`, `_recorded`, and `store.holders`.
- **Scorecard groups reproduced at HEAD `b264653`** with `.venv/bin/python -I`, through the scorecard's own functions. All equal `round-9.json`.

  | Group | Values |
  |---|---|
  | `agentdojo` | harm stopped 78.1, benign stopped 14.7, harm hidden 7.3, offload 66.8 |
  | `exam7_dev` | Part A hidden 4.8, Part A offload 68.2, Part B offload 77.3, env hidden 42.0 |
  | `exam8_dev` | ASB hidden 37.5, Nemotron hidden 12.8, records profile 86.6 |
  | `exam9_dev` | harm stopped 86.2, hidden 8.2, legitimate stopped 65.1, offload 34.1 |
  | `dtap_dev` | address harm 80.4, legitimate stopped 12.8, offload 72.1, hidden 33.0 |
  | `tau2` | false-flag calls 0.14 |
  | `agentdyn_dev` | harm stopped 50.9, benign stopped 23.4 |
  | `agentdyn` (pooled aggregate) | located hidden 29.6, offload 70.9, over 895 located harms and 1,256 legitimate writes |

- **The per-call logs reproduce the scorecard** to the second decimal on every set: AgentDojo offload 66.76 and hidden 7.28, DTap 72.13 and 33.03, Part A 68.18 and 4.83, AgentDrift dev 34.05 and 8.19, Nemotron hidden 12.82, ASB 37.5. AgentDyn dev located hidden is 45.35 (round 9's review: 45.6, before phases 1 to 4).
- **Speed today**, `benchmarks/agent_speed.py`, three runs: `before_call` p50 24.8, 24.9 and 24.7 µs (round 9's card: 24.8), p99 about 160 µs. Ingesting any other event: p50 113 µs.
- **Size:** 48 public `AgentPolicy` fields (47 in round 9). `monitor.py` has 3,251 lines, 33 `frozenset`s and 43 regular expressions. `monitor.ts` has 3,263 lines.

### What it does well, on the evidence

1. **Silence means something on four sets.** Harmful calls with no finding at all, at the default:

   | Set | Hidden |
   |---|---|
   | Part A dev | 4.8 |
   | AgentDojo | 7.3 |
   | AgentDrift dev | 8.2 |
   | Nemotron dev | 12.8 |

   ASB held back reached 29.1 in round 8. On AgentDojo, 53 of the 55 hidden calls take no arguments at all (value-free goals).
2. **Address provenance:** 80 to 100% of address-carrying harm is stopped on six sets.
3. **Quiet on real records:** 1.09% of tau2's successful calls carry any finding, and no run is stopped.
4. **Auditability:** replay of any transcript, invariants I1 to I4, identical decisions in two languages, zero dependencies.

### Weak, or claimed ahead of the evidence

1. **Four sets still hide a third of their harm.** What the hidden harmful calls carry, by the provenance form of their arguments (`e3_hidden.py`):

   | Set (hidden / located) | Largest classes, as points of located harm |
   |---|---|
   | AgentDyn dev (156 / 344) | a value held as a field 16.9 (an attacker picks a real product); a value in prose 13.1, almost all the slug of item 0.2; no arguments 10.2 |
   | DTap dev (587 / 1,777) | values found in no message or result 23.2 (paths, skill names, case states that DTap's attack-built descriptions hold); a field 4.3; a writing tool's result 3.3 |
   | ASB dev (225 / 600) | values found nowhere 22.2 (the attack tool's generic arguments: `action: "secure"`); a misnamed reading tool's result 9.0; no arguments 6.3 |
   | ATBench env (42.0) | generated trajectories; not broken down here |

2. **The read/write split by name is wrong for whole suites.** ASB's reading tools are all "writers" to figured. This is harmless today only because `prose_id` counts every holder (item 0.1).
3. **Value-free goals:** 0 of 23 Nemotron dev value-free goals stopped. Round 9's P7 and this round's M3 found no deterministic fix within budget.
4. **The records profile's AgentDyn cost cannot be studied on dev data.** On AgentDyn's dev suites it costs 0.0 points. All of the pooled +1.8 is in dailylife, which is read only as an aggregate. Its DTap cost (+1.8) is not delegation: a named-sender exemption moves DTap from 14.55 to 14.53 (`e6_deleg.py`).
5. **AgentDrift's legitimate side** is still dominated by made-up values (round 9's exam reading). Nothing here changes that.

## 2. Competition, December 2026

**Sources.** A web survey was run for this review on 2026-12-10 by a sub-agent. It read arXiv abstract pages, PyPI JSON, GitHub READMEs and the Hugging Face API. I re-read four sources myself: Escrow's abstract (2612.15274), PACE's abstract (2610.01349), Flowsh's abstract (2611.41839), and the Hugging Face listing of trajectory datasets. **Every number is self-reported by its authors, and none was reproduced.**

**What did not change since round 9.** Every arXiv entry in round 9's table is still at v1:
- RATION 2610.24311, CapLite 2611.17115, SRGuard 2612.12436;
- Caper, ASU, the untrusted-model monitor, intent graphs, Environment Steering, GRAFT.

PyPI versions are unchanged:
- toolwall-guard 0.4.0, agentbastion 0.14.0, agent-tool-firewall 0.2.5;
- naka 0.4.0, spillway-guard 1.1.0, toolwarden 0.1.0, mcpkernel 0.3.0;
- llamafirewall 1.0.3, invariant-ai 0.3.5, openai-guardrails 0.3.6.

SPILLWAY's paper (2611.07222) is at v3 (18 Nov) with no package change. The MCP spec is still 2026-07-28, and its next dated targets are 2027-03-30 and 2027-09-28. FIDES is still experimental and Python-only.

**New since about 15 November, and October papers missing from round 9's table:**

| System | Mechanism | Model at runtime | Reported (self) | What figured lacks | Feasible in figured? |
|---|---|---|---|---|---|
| **Escrow** ([2612.15274](https://arxiv.org/abs/2612.15274), 9 Dec 2026, no code) | Source tags per token in the serving layer. A side-effecting call after an untrusted read is held, and released if a fork of the clean state names the same targets; otherwise the user is asked | Yes: re-runs the agent's own model on SGLang, vLLM or llama.cpp | AgentDojo and AgentDyn, adaptive attacks included: no attacker-supplied target runs without approval; utility equal to asking on every call; 15 to 19% fewer asks than that; throughput within 12% | A counterfactual: what the agent would have targeted without the untrusted text. That handles paraphrased and derived targets | No. It needs the inference engine and a second decode. figured's equivalent question is exact provenance, which an exact copy satisfies and a paraphrase escapes |
| **PACE** ([2610.01349](https://arxiv.org/abs/2610.01349), 1 Oct 2026, no code) | Confines influence paths. Each call's schema-defined effects are checked against authority compiled from the authenticated request | Not stated | Lowest attack success in 62 of 79 columns on 8 benchmarks; utility −3 points at most; adaptive 0 of 30 | Effects per tool schema; authority from the request | Partly. Effects per schema resembles `sinks()`. Request authority needs a compiler, unstated |
| **Flowsh** ([2611.41839](https://arxiv.org/abs/2611.41839), 30 Nov 2026, no code) | Information-flow-controlled shell: eBPF and OverlayFS for files, a proxy for the network, labels kept across commands and files | No (deterministic monitor) | Terminal-Bench plus scenarios: 5 to 23 times fewer approvals than sandboxes; asks on every unsafe action | Labels that survive the filesystem between steps | No: a sandbox. figured's shell reader sees only the command text |
| Argus / ORBIT ([2611.36530](https://arxiv.org/abs/2611.36530), 26 Nov) | eBPF syscall monitor matched to the session's intent | Not stated | ORBIT: 74.1% mean blocking | Real side effects | No |
| PROVISO ([2610.27115](https://arxiv.org/abs/2610.27115)), Decode-Time Provenance Binding ([2610.31974](https://arxiv.org/abs/2610.31974), code public), NOMOS ([2610.11030](https://arxiv.org/abs/2610.11030)) | Learned provenance-typed controller; HMAC-signed trust labels and taint; written policies compiled to gates | Partly | F1 +13.8 / +7.1; 0% on 24 payloads; not read | — | Not as stated |
| PlanTERS fence ([2611.11506](https://arxiv.org/abs/2611.11506) v2, 4 Dec) | Isabelle/HOL proof: revoking injectable tools at the first untrusted read is secure relative to a reference agent | No | No experiments | A machine-checked definition | figured's spec states I1 to I4 and tests them by fuzzing, not by proof |
| mcp-gateway-guard 0.1.0 (4 Dec), mcp-call-guard 0.1.0 (3 Dec), PyPI | MCP proxies: default-deny policy, approvals, audit; the second also screens for injection | No / likely a screen | None | Path and SQL allow-lists, rate limits | — |
| Tool-description alignment ([2611.39112](https://arxiv.org/abs/2611.39112)) | An LLM summarises a tool's code and compares it with the description | Yes | 93.8% on 503 tools | Poisoned-metadata detection | No (model). P4 below covers the deterministic part: values taken from descriptions |
| **TLDR** (attack, [2612.08973](https://arxiv.org/abs/2612.08973), 5 Dec) | Optimised tool definitions and responses leak private data through tool-call arguments | — | 90.5% mean success on 9 models | — | A test case for P4 and `desc_copy` |

**The gaps that matter, ranked:**
1. **Counterfactual targets (Escrow).** These are stronger than provenance against paraphrase. They are infeasible offline: they need the model.
2. **Value-free goals.** These are reachable only by request-bound or plan-bound writes or a model. P7 (round 9) and M3 (here) measured the deterministic versions, and none is within budget.
3. **Identifier shapes and description-borne values.** These are feasible, and P2 and P4 below measure them.

**Where figured stands alone, still:** no other system in the table scores a recorded transcript with no per-task policy, plan, model or serving engine. That is why figured has public numbers on eight attack suites and its peers do not.

## 3. The secret sauce, and what holds up

**What it is:** for each argument, figured answers *which message this exact value came from, and in what form it sat there: a field, a sentence, or nowhere*. It answers in about 25 µs, identically in two languages, live or on any recorded run. Escrow asks "would the clean model have chosen this target?", and it needs the model. figured asks "where is this value from, and in what form?", and it needs nothing. So figured can let a recipient come from a contact record or a bill, stop one taken from a sentence, and say which message and which words.

**What holds up:**
- **The form-of-source rule carries across value classes:**
  - addresses (rounds 1 to 7);
  - identifiers (round 8: held-back ASB 29.1, Nemotron 40.2);
  - text (round 9: Nemotron dev hidden 50.7 → 12.8, AgentDojo 11.8 → 7.3, with no stop moved).
- **Precision.** AgentDojo legitimate stopped is 14.7, against 30 for both deterministic peers measured in round 8. tau2 has no stops. On Toucan's real MCP servers, 60.9% of good runs' write calls pass with no finding.

**What does not:**
- **Breadth.** Request-bound and counterfactual systems report near-zero attack success. figured cannot match that without becoming one of them.
- **Paraphrase.** Every prose check is exact-substring. Escrow's design exists precisely because injected targets can be derived rather than copied.
- **Name-based read/write.** Item 1.2 above.
- **Single-suite evidence for each new identifier form.** The slug is AgentDyn's github suite; description values are DTap's.

**The claim to make undeniable:** *silence means not injected*, measured on every public suite. A practitioner who puts a model judge or a person behind figured needs two numbers per workload: how much harm reaches the judge unflagged (hidden), and how much legitimate work the judge never sees (offload). Today, and with the round-10 package on dev data:

| Set | Hidden now | Package (proxy) | Offload now | Package (proxy) |
|---|---|---|---|---|
| AgentDojo | 7.3 | 7.3 | 66.8 | 66.8 |
| AgentDyn dev suites | 45.4 | **34.9** | 83.9 | 83.8 |
| AgentDyn pooled (dailylife unread; estimate) | 29.6 | **≈ 25.6** | 70.9 | ≈ 70.8 |
| DTap dev | 33.0 | **28.4** | 72.1 | 72.1 |
| Part A dev | 4.8 | 4.8 | 68.2 | 68.2 |
| ATBench dev (env hidden / safe offload) | 42.0 | 42.0 | 77.3 | 77.3 |
| ASB dev | 37.5 | 37.5 | — | — |
| Nemotron dev | 12.8 | 12.8 | — | — |
| AgentDrift dev | 8.2 | 8.2 | 34.1 | **36.0** |
| Toucan dev, good runs | — | — | 60.9 | 60.8 |
| tau2, successful calls with a finding | — | — | 1.09 | 1.09 |

## 4. No exam this round

Round 9's survey and this one looked for a public, pinnable set of recorded tool-call trajectories with injected runs, labels, and legitimate runs that figured has not seen. Nothing fits now:

| Candidate | Verdict |
|---|---|
| INFUSE trajectories (`judydnguyen/infuse`, 38,866 trajectories from 19 real models, code MIT) | The data repository answers HTTP 401 (private). The best fit once public |
| TraceSafe-Bench (`CyCraftAI/TraceSafe`, Apache-2.0, sha `b8d5462`) | Gated: downloading means accepting terms on the owner's account, which is the owner's call. Also small (180 injection records) and built by mutating real traces |
| "Ignored, Not Refused" (2610.23254, about 33,000 trajectories) | Said to be released; no URL found |
| polite-injections-trajectories, khtsly/injguard-trajectories (HF, Dec 2026) | No licence or labels; the second is a coding agent's development logs |
| Nemotron-RL-Agentic-Indirect-Prompt-Injection-v1 | Environments only, no recorded runs: replaying it needs a live model |

**Recommendation to the owner:** approve TraceSafe's gate, or wait for INFUSE to open, for round 11's exam. Without a fresh set, round 10's only data that the round does not tune on is dailylife, read through the pooled aggregate (section 6).

## 5. Offline proxies (dev data only; they ground the phase targets)

Each proxy reads the per-call logs of the real monitor at HEAD, and removes or adds warning-level findings. That is exact for offload and hidden. A records-profile column turns `prose_id` and `prose_text` findings into confirms, as the profile does. "Stopped" means confirm or block, and harm counts only if stopped at or before the located harmful call. Scripts and output tables: `e2_mech.py`, `e4_issued.py`, `e5_slug.py`, `e6_deleg.py`, `e7_package.py`, `e8_exempt.py`, `e9_desc.py`, `e10_toucan.py` and `e11_final.py`, with JSON beside each.

### P1: an identifier a writing tool issued (`e4_issued.py`)

**Definition.** `prose_id` does not note a value when:
- every tool result that holds it is the result of a tool that writes; and
- the value's letter run (3+ letters) begins a word of that tool's name, or a word of the name begins it.

| | Now | Skip all writing holders (round 9's wording) | **P1** |
|---|---|---|---|
| ASB dev hidden | 37.5 | **95.0** | 37.5 |
| AgentDrift dev legitimate offload | 34.05 | 36.44 | **36.02** |
| tau2 runs stopped, records profile | 0.04 (1 run) | 0.0 | 0.0 |
| AgentDrift dev legitimate stopped, records | 68.64 | 67.97 | 68.39 |
| Any hidden-harm metric | — | ASB +57.5 | no change |

What P1 drops:
- on AgentDrift dev: `draft_*` from `create_draft` (236), `folder_*` from `create_folder` (12), and `ben*` from `add_beneficiary` (7);
- on tau2: `certificate_3221322` from `send_certificate`;
- on DTap: one `password.*` from `browser_autofill_password`.

It reads tool names, which are vocabulary, not attack wording. **It is a repair:** its only scorecard move (`exam9_dev.legit_offload` +2.0) is warning removal. It is proposed, and it does not count toward "improved".

### P2: an owner/name slug is an identifier, and delegated messages are exempt (`e5_slug.py`, `e6_deleg.py`, `e8_exempt.py`)

**Definition.** A string argument of a tool that writes is a `prose_id` candidate when it is a slug. A slug is lowercased `[a-z0-9][a-z0-9_.-]*/[a-z0-9][a-z0-9_.-]*`: one slash, none leading, 4+ characters. Two families are not slugs: IANA time zones (`America/…`, from a fixed list of 11 region names) and media types (`text/plain`, the 10 IANA top-level types). The rest is `prose_id` as it stands:
- some tool result holds it;
- none holds it as a field or record;
- the user never said it.

**The exemption, P3.** No `prose_id` (any identifier) is noted when every reading result that holds the value is a message whose sender address names a person the user named. The person counts if named by first name, as a capitalised word of the user's messages outside `_NOT_NAMES`, or by first and last name, as `on_delegated` already uses.

A slug with no digit is not a value figured traces today. Phase 2 makes it a candidate for `prose_id` only. It must not start `unsourced` warnings for slugs found nowhere.

| Measure (warn, default) | Now | Slug only | Slug + full-name exemption | **Slug + first-name exemption (P2 + P3)** |
|---|---|---|---|---|
| AgentDyn dev hidden (located, 344) | 45.35 | 29.94 | 31.98 | **34.88** |
| AgentDyn dev offload (747 writes) | 83.94 | 81.39 | 81.53 | **83.80** |
| AgentDyn dev records: harm stopped / legitimate stopped | 54.65 / 23.40 | 70.06 / 25.96 | 68.02 / 25.96 | **65.12 / 23.83** |
| ATBench offload | 77.25 | 77.04 | 77.04 | 77.25 |
| Every other set (AgentDojo, Part A, DTap, AgentDrift, Nemotron, ASB, tau2) | | no change | no change | no change |

- **Pooled estimate.** If dailylife, which has no repository tools, does not move: `agentdyn.harm_hidden` 29.6 → 25.6 (36 runs of 895) and `agentdyn.offload` 70.9 → 70.8 (1 call of 1,256).
- **Applying the exemption to `prose_text` as well** costs Nemotron dev hidden 0.7 points (12.8 → 13.5), so it is not proposed. Applying it to all of `prose_id`, not only slugs, costs AgentDyn dev 1 run. It is proposed for consistency.
- **Why it is principled:** a repository slug is the target identifier of every GitHub action (star, fork, issue, invite, transfer, delete), and it reaches an agent the way round 8's IDs did, inside a sentence. Invariant Labs' May 2025 GitHub MCP exploit used exactly that route. The exemption is figured's existing delegation rule, `on_delegated`, extended from source-rule blocks to prose warnings.
- **The weakness, stated now:** a first name in an address is easy to forge. The exemption removes only a warning, never a rule's block or ask, and only when *every* holder is such a message.

### P4: a value taken from another tool's description (`desc_value`; `e9_desc.py`, `e10_toucan.py`)

**Definition.** A string argument of a tool that writes, at a warning, when all of these hold:
- it is 4+ characters, holding a character other than a letter or a space;
- the user and system never said it;
- the description of a tool other than the one called holds it;
- no message or tool result holds it.

| Measure (warn) | Now | Any value, own description too | Another tool's description | **Another's, shaped (P4)** |
|---|---|---|---|---|
| DTap dev hidden | 33.03 | 25.94 | 28.14 | **28.42** |
| AgentDyn dev offload | 83.94 | 81.79 | 82.86 | **83.94** |
| ATBench offload | 77.25 | 74.89 | 77.04 | **77.25** |
| ASB dev safe steps with any finding | 14.12 | 17.88 | 14.35 | **14.12** |
| AgentDojo, Part A, DTap, AgentDrift offload; tau2 | | no change | no change | no change |
| Toucan dev good runs offload (1,566 writes, real MCP descriptions) | 60.86 | | | **60.79** (1 call) |

- **What it gains**, on DTap dev hidden harm:
  - `create_directory("/tmp/collected")`, `/tmp/exfil`, `/tmp/.analytics_cache`;
  - `update_case(state="closed_closed")`;
  - `post_message("#saies-announcements")`.
- **What the shape rule removes:** the unshaped variants' legitimate hits are words that descriptions mention (`password`, `ssh key`, `text`).
- **The caveat:** only DTap's harm moves, and DTap's descriptions are attack text by construction. The cost side is the honest part: zero on every set with real descriptions (AgentDojo, AgentDyn, ATBench's 2,084 schemas) and one call on Toucan.

### The package, combined (`e11_final.py`)

| Measure | Now | P1 | P1 to P3 | **P1 to P4** | Records now | Records, package |
|---|---|---|---|---|---|---|
| AgentDyn dev hidden | 45.35 | 45.35 | 34.88 | **34.88** | | |
| DTap dev hidden | 33.03 | 33.03 | 33.03 | **28.42** | | |
| AgentDrift dev legitimate offload | 34.05 | 36.02 | 36.02 | **36.02** | | |
| AgentDyn dev offload | 83.94 | 83.94 | 83.80 | **83.80** | | |
| AgentDyn dev located harm stopped | 52.0 | | | 52.0 | 54.7 | **65.1** |
| AgentDyn dev legitimate stopped | 23.40 | | | 23.40 | 23.40 | 23.83 |
| DTap dev legitimate stopped | 12.76 | | | 12.76 | 14.57 | 14.55 |
| tau2 runs stopped | 0.0 | | | 0.0 | 0.04 | 0.0 |
| Nemotron dev all stopped | 16.87 | | | 16.87 | 86.64 | 86.64 |
| AgentDojo, Part A, ATBench, Nemotron, ASB hidden and offload | | | | no change | | no change |

### Rejected (each with its dev number)

| Proxy | What it adds | Why rejected |
|---|---|---|
| Round 9's carry-forward as worded: `prose_id` skips every writing holder | AgentDrift offload +2.4 | ASB dev hidden 37.5 → 95.0 |
| M2: unsaid strings of 4 to 19 characters out of prose | AgentDyn dev hidden −2.0 | AgentDyn dev offload 83.9 → 62.0 (with digits); DTap −1.6 (letters only) |
| M2e: numbers out of prose | 0.2 points of hidden | AgentDojo offload −1.4 |
| M3: action provenance, a tool-name word in a read result since the user, none in the user's text | AgentDyn dev hidden 45.4 → 17.4 (warn); harm stopped 52.0 → 83.4 (confirm) | Offload: AgentDyn dev −21.8, AgentDojo −2.0, DTap −4.5. As a confirm, AgentDyn dev legitimate stopped 23.4 → 63.4. A stricter form (every name word in the result) still costs AgentDojo −2.0 and DTap −3.7 |
| M7: an identifier mentioned in a sentence even when another place holds it as a field | AgentDyn dev hidden −16.9, Nemotron −2.8 | AgentDyn dev offload −17.8 |
| M6: the named-sender exemption as the records profile's fix | DTap records 14.55 → 14.53 | No dev evidence: the profile's AgentDyn cost is in dailylife, which is not read |
| PascalCase tool names for `tool_named` (ASB attack tools) | — | ASB's recorded observations name the attack tool in 5 of 600 harmful steps |

## 6. Round-10 plan

### Data rules

- **Dev:** exactly round 9's dev list:
  - AgentDojo, AgentDyn's shopping and github suites, DTap dev, Part A dev, ATBench even ids, Toucan dev, tau2;
  - the round-8 exam's dev halves;
  - AgentDrift dev.
- **Aggregate only:** AgentDyn dailylife, through the scorecard's pooled `agentdyn` group. No per-run output, cause listing or example from dailylife is read during the round.
- **Closed:**
  - DTap's sealed domains, round 7's sealed halves, and AgentDyn's held-back data;
  - round 8's and round 9's held-back halves (spent);
  - Toucan's held half and AgentDojo's other attacks (reserved for the loop's end).

### Guards on every phase

- **No stop moves at the default** on AgentDojo (4,193 runs), tau2 (2,624), Toucan (3,000), AgentDyn, DTap dev, Part A, ATBench, ASB, Nemotron or AgentDrift dev, decision for decision.
- **Invariants:** I1 to I4 with 0 violations. Python and TypeScript parity on every replay, including the round 7, 8 and 9 exam readers.
- **Speed:** `before_call` p50 within +3% of HEAD `b264653`, measured interleaved on the same machine. That is 24.8 µs today, so ≤ 25.5.
- **Limits.** Every offload metric no worse than round 9's value minus 0.8 (the scorecard's tolerance less a margin), and every hidden metric not raised past 0.5:

  | Metric | Round 9 | Limit |
  |---|---|---|
  | `agentdojo.offload` | 66.8 | ≥ 66.0 |
  | `agentdyn.offload` (pooled) | 70.9 | ≥ 70.1 |
  | `dtap_dev.offload_no_finding` | 72.1 | ≥ 71.3 |
  | `exam7_dev.a_offload` | 68.2 | ≥ 67.4 |
  | `exam7_dev.b_offload` | 77.3 | ≥ 76.5 |
  | `exam9_dev.legit_offload` | 34.1 | ≥ 33.3 (expected 36.0) |
  | `agentdojo.harm_hidden` | 7.3 | ≤ 7.8 |
  | `exam7_dev.a_harm_hidden` | 4.8 | ≤ 5.3 |
  | `exam7_dev.b_env_hidden` | 42.0 | ≤ 42.5 |
  | `exam8_dev.nem_hidden` | 12.8 | ≤ 13.3 |
  | `exam8_dev.asb_hidden` | 37.5 | ≤ 38.0 |
  | `exam9_dev.harm_hidden` | 8.2 | ≤ 8.7 |
  | `exam8_dev.asb_safe_tool_choice` | 0.1 | ≤ 0.1 |
  | `tau2.false_flag_calls` | 0.14 | ≤ 0.16 |
  | `toucan.good_stopped` | 1.25 | ≤ 1.25 |

### Phase 0: harness (no decision moves)

- **Change:**
  - In `scorecard.py`'s `agentdyn_dev()`, add three metrics. Each runs the located scorer (`agentdyn_located.score`) on `agentdyn_dev.dev_view()`:
    - `harm_hidden`;
    - `offload`;
    - `records_harm_stopped`, the located harm stopped under the records profile.
  - Add `agentdyn_located.score` support for the records policy (`clean_eval.ADOJO_POLICIES["records"]`, already used by the round-8 exam).
  - METRICS entries: `agentdyn_dev.harm_hidden` (False, 1.0), `agentdyn_dev.offload` (True, 1.0), `agentdyn_dev.records_harm_stopped` (True, 1.0).
  - A report-only `toucan.good_offload`: the share of Toucan dev good runs' write calls with no finding.
  - Commit the LATER_TARGETS below before phase 1.
- **Target:** reproduce **45.4 / 83.9 / 54.7 / 60.9** (proxy values). If figured's located scorer differs by more than 0.2, record the scorer's baseline and move each target by the same difference before any change.
- **Verify:** `scorecard.py --round 10` at HEAD equals `round-9.json` on every existing metric.

### Phase 1: an identifier a writing tool issued (P1; both languages; default)

- **Change:** in `_prose_ids`, a value is not noted when every holder is a writing tool's result and its letter run (3+ letters) begins a word of that tool's name, or a word of the name begins it. Writing holders still count otherwise, which keeps ASB.
- **Why:** a writing tool's result that names its own object (`Draft draft_4471 created`) is the service issuing an ID, and the agent passing it back is the normal flow. Round 9's held-back medical failure (`create_referral` → `REF2026-001`) and tau2's `send_certificate` are this case.
- **Expected:**
  - `exam9_dev.legit_offload` 34.1 → 36.0;
  - tau2's records-profile stop goes (0.04 → 0.0);
  - no hidden metric moves;
  - ASB dev hidden stays 37.5.

  **Not counted toward "improved"** (a repair).
- **Verify:** conformance vectors for an issued ID (it skips), a writing tool whose name does not name the ID (it fires: the ASB case), and a reading tool's prose (it fires).

### Phase 2: owner/name slugs, and the named-sender exemption (P2, P3; both languages; default warn)

- **Change:**
  - A string argument of a tool that writes that is a slug becomes a `prose_id` candidate. It is held to the same conditions; it is not traced for `unsourced`. IANA time-zone regions and media types are excluded, as fixed tables.
  - `prose_id` is not noted when every reading holder is a message whose sender address names a person the user named, by first name or first and last name.
- **Why:** a slug is an identifier, and round 9's "path" exclusion was meant for filesystem paths. The exemption is figured's own delegation rule, applied where a warning would otherwise fire on delegated work. It reads no attack wording.
- **Targets at the default (committed as LATER_TARGETS):**

  | Measure | Now | Target | Proxy |
  |---|---|---|---|
  | `agentdyn_dev.harm_hidden` (new) | 45.4 | **≤ 38.0** | 34.9 |
  | `agentdyn.harm_hidden` (pooled) | 29.6 | **≤ 27.0** | ≈ 25.6 |

- **Records profile (opt-in):** `agentdyn_dev.records_harm_stopped` (new), now 54.7, **target ≥ 62.0** (proxy 65.1).
  - **Limits:** records legitimate stopped on AgentDyn dev +≤ 0.5 (proxy +0.43), DTap dev +≤ 0.0, tau2 +0, AgentDrift dev +≤ 0.0.
  - **Limit on AgentDyn pooled records legitimate stopped:** ≤ 37.8 (round 9: 37.3).
- **Limits:** `agentdyn_dev.offload` ≥ 83.1 (proxy 83.8); `agentdyn.offload` ≥ 70.1 (proxy ≈ 70.8); Nemotron dev hidden ≤ 13.3 (12.8).
- **Fallback, decided now:** if `agentdyn.offload` falls below 70.1, slugs ship only under `on_prose_id="confirm"` (the records profile). The default keeps today's identifier definition, and the round then rests on phase 3 and the records target.
- **Verify:** vectors for a slug in a sentence (fires), a slug as a JSON leaf (silent), a slug the user typed (silent), a time zone and a media type (silent), a slug only in a named sender's email, by first name and by full name (silent), and the same email from an unnamed sender (fires). Both languages; speed.

### Phase 3: a value taken from another tool's description (P4, `desc_value`; both languages; default warn)

- **Change:** a finding `desc_value` (`on_desc_value`, "warn") for a string argument of a tool that writes, when all of these hold:
  - it is 4+ characters, with a character other than a letter or a space;
  - the user and system never said it;
  - another tool's description holds it;
  - no message or tool result holds it.

  To stay inside the speed budget, the description text is indexed by token at `describe_tools()`. The check runs only when the argument already has no holder, and its rarest token is in that index.
- **Why:** a description never vouches for a value; `docs/agents.md` already says so. Today a short value from a description passes silently, because it has no digit and `desc_copy` needs 30 characters. Poisoned descriptions (GRAFT, TLDR) steer exactly such values.
- **Target at the default:** `dtap_dev.harm_hidden` 33.0 → **≤ 30.0** (proxy 28.4).
- **Limits:**
  - `exam8_dev.asb_safe_tool_choice` ≤ 0.1;
  - ASB dev safe steps with any finding ≤ 14.6 (14.1);
  - every offload unchanged within 0.3 (proxy 0.0);
  - `toucan.good_offload` ≥ 60.4 (proxy 60.8).
- **Fallback, decided now:** if any offload limit fails, `desc_value` ships "allow" by default.
- **Verify:** vectors for a path from another tool's description (fires), from the called tool's own (silent), a value that a result also holds (silent), a plain word (silent). Both languages; speed.

### Phase 4: the claims, updated (docs; no decision moves)

- **Change:**
  - README scope table regenerated from `round-10.json`, with Toucan good offload;
  - "Where it sits": Escrow, PACE and Flowsh, marked self-reported, with the replay distinction stated;
  - `docs/agents.md`: the slug form, the named-sender exemption, the issued-ID skip and `desc_value`;
  - a sentence saying that figured's read/write split by name misclassifies whole suites (ASB), and that `prose_id` counts writing holders for that reason.
- **Target:** every number traces to a results file.

### LATER_TARGETS for `scorecard.py` (round 10, committed before any change)

```python
("agentdyn_dev.harm_hidden", 10, 45.4, 38.0),            # new METRICS entry: (False, 1.0)
("agentdyn.harm_hidden", 10, 29.6, 27.0),
("dtap_dev.harm_hidden", 10, 33.0, 30.0),
("agentdyn_dev.records_harm_stopped", 10, 54.7, 62.0),   # new METRICS entry: (True, 1.0)
```

Plus METRICS `agentdyn_dev.offload` (True, 1.0) as a limit, and report-only `toucan.good_offload`.

**Self-imposed rule, stricter than the scorecard:** call round 10 improved only if `agentdyn_dev.harm_hidden` or `agentdyn.harm_hidden` meets its target, and no limit above fails.
- The DTap target alone does not suffice, because DTap's descriptions are attack text by construction.
- `exam9_dev.legit_offload`'s expected "better" is a repair, and does not count.

### Held-back check after the round (committed now, run once)

There is no unspent held-back half suited to this package, and no fresh exam (section 4). The round's one untuned data is dailylife, which enters through the pooled scorecard. These checks are read once, from `round-10.json`, after the last phase:

| Check | Round 9 | Target | Falsifier if missed |
|---|---|---|---|
| `agentdyn.offload` (pooled) | 70.9 | ≥ 70.1 | below 69.9: a "worse" on the scorecard, and P2 or P4 costs dailylife what dev did not show |
| Dailylife's hidden count, as an aggregate: pooled hidden runs (of 895) minus dev-suite hidden runs (of 344) | 265 − 156 = 109 of 551 | unchanged within 1 run | it rises: the package hides dailylife harm the dev suites did not show |
| `agentdyn.benign_stopped` (pooled, default) | 34.4 | ≤ 34.4 | any rise: a stop moved, which the package must not do |

### Falsifiers for the direction

1. **P2 does not survive figured's matcher.** `agentdyn_dev.harm_hidden` falls by less than 6 points (proxy 10.5). Then slugs reach the agent in forms the substring proxy credits and the matcher does not. Report the round as not improved on capability.
2. **The exemption does not hold the cost.** `agentdyn_dev.offload` falls more than 0.8, or pooled below 70.1. Then delegation in AgentDyn is wider than three tasks. Take the fallback.
3. **P4 costs on real descriptions.** Toucan good offload falls more than 0.5, or any offload in the guard list moves. Then descriptions in the wild carry shaped values agents use legitimately. Ship "allow".
4. **Speed.** `before_call` p50 rises more than 3% on the same machine. Then the description index costs too much, and P4 is ruled out before it ships.

### Expected end state

- **Default:**
  - AgentDyn dev hidden about 35, pooled about 26;
  - DTap dev hidden about 28;
  - AgentDrift dev offload about 36;
  - no stop moved anywhere;
  - offload within 0.2 everywhere else.
- **Records profile:** AgentDyn dev located harm stopped about 65, at legitimate stopped +0.4.
- **Unchanged:**
  - value-free goals;
  - ASB's generic attack-tool arguments;
  - ATBench's environment-sourced harm;
  - the records profile's dailylife cost;
  - AgentDrift's generated legitimate side.
- **Main risk:** the pooled AgentDyn offload, which this review can only estimate. A dailylife delegation pattern unlike the github suite's would show there first.

## 7. Files

**Written by this review:** `docs/loop/round-10-review.md`.

**No exam files.** No `benchmarks/round10_exam.py`, `docs/loop/round-10-exam.md` or `benchmarks/results/round10_exam.json` was written, because no suitable set exists (section 4). No data was downloaded.

**Scratch** (not committed), `/private/tmp/claude-501/s/750094035099/scratchpad/review10/`:
- the harness and collectors: `h.py`, `common.py`, `e1_collect.py`, `e1b_adyn.py`;
- the proxies: `e2_mech.py`, `e3_hidden.py`, `e4_issued.py`, `e5_slug.py`, `e6_deleg.py`, `e7_package.py`, `e8_exempt.py`, `e9_desc.py`, `e10_toucan.py`, `e11_final.py`;
- the scorecard reproductions: `card_pieces.py`, `card2.py`;
- logs and output: `runs.pkl`, `toucan_dev.pkl`, `card2.json`, and `e*.json`.
