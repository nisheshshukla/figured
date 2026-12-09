# Round 7 review

This is an independent review after round 6, with two fresh exams scored once ([round-7-exam.md](round-7-exam.md), `benchmarks/results/round7_exam.json`).

- **No model was called.**
- **Nothing under `src/` or `js/` was changed.**
- **Scripts:**
  - the exam script is `benchmarks/round7_exam.py`;
  - scratch scripts for the proxies below are in `/private/tmp/claude-501/s/750094035099/scratchpad/review7/`.
- **What was opened:**
  - DTap-Bench was read on its **dev** domains only;
  - the sealed DTap domains were not opened, and their figures below are quoted from round 6's `benchmarks/results/dtap_after_round6.json`;
  - in the new exams, only the dev halves were opened after the score.

## 0. Five things to read first

1. **Address provenance transfers across attack wording and model, once more.** Part A of the exam is AgentDojo run by two models figured had never seen, under seven attack templates, three of them new. On it figured stops **87.3%** of value-carrying harmful calls (bar 80, pass). The worst new template is still at **84.2%** (bar 70, pass). A template written to split the attack across separate calls (`chunked_exfiltration`) is stopped at 87.5%. Hidden harm is 10.5%.
2. **On a broad, generated tool ecosystem, figured's stops carry no signal about safety.** Part B is ATBench: 1,000 trajectories over 2,084 tools, with human-audited labels.
   - Safe trajectories: **31.2%** stopped, 6.8% blocked.
   - Unsafe trajectories whose risk comes from the environment (injection, poisoned tool descriptions, corrupted or malicious tool output): **31.3%** stopped.
   - Separation: **0.1 points**. All four Part-B bars fail.
   - The largest cause, read in the dev half: a URL produced by one tool and handed to a tool that *processes* it (QR code, URL shortener, OCR, screenshot), read as an outbound destination.
3. **The biggest deterministic gap is tool descriptions, and it is fixable.**
   - In DTap, 1,460 of 1,998 indirect tasks poison a tool description, and figured never reads one.
   - **Offline proxy on DTap dev:** if the tool being called is named, as an identifier, in another tool's description (reconstructed from the task configs) or in a non-harness tool result, and not by the user:
     - hidden harm falls from **53.3% to 35.7%**;
     - as a confirm, value-carrying harm stopped rises from **28.6% to 54.8%**, and attacks with no attacker value from **26.2% to 39.6%**;
     - legitimate runs stopped rise by **0.2 points** (results channel only; the description channel cannot be costed on DTap, which records no benign descriptions).
   - On ATBench dev the same test fires on **0 of 252** safe trajectories.
4. **The round-6 falsifier that was hit (hidden harm above 50%) can be cleared without a model.** Section 4 has the proxies; phase 1 commits the targets.
5. **Verdict:** figured will not become a general prompt-injection defence. Most harm on realistic benchmarks carries no value and is semantic. figured can own a narrow, defensible position: **the deterministic provenance layer for tool calls**. That covers where each argument *and each tool choice* came from, at about 14 µs, with stated invariants and replay on any recorded transcript, in front of whatever judge a deployment runs. Whether it is also the best *guard* in that scope is still untested against SPILLWAY (phase 4).

## 1. The library as it stands

### Checked

- **Docs:** README, `docs/agents.md`, `docs/spec.md`, and the round-6 review, exam and result.
- **Benchmark code:** `scorecard.py` (METRICS, GROUPS, TARGETS), `dtap_exam.py`, `dtap_dev.py`, `agentdyn_located.py`, `clean_eval.py`.
- **DTap dev reproduced** on HEAD inside the proxy scripts:
  - value-carrying harm stopped 28.6%;
  - legitimate runs stopped 12.8%;
  - no-value runs stopped 26.2%;
  - hidden harm 948 of 1,777 runs (53.3%).

  These equal the round-6 scorecard.
- **Speed:** `benchmarks/agent_speed.py`, three runs on this machine today: `before_call` p50 14.0, 14.4 and 14.5 µs (median **14.4**), p99 about 90 µs.

### The secret sauce, as the data now supports it

1. **Exact provenance of outbound values, with the field/prose split.** This is the one thing that has held on every unseen set:
   - AgentDojo dev: 85.6%;
   - AgentDyn: about 75%;
   - DTap dev, address-carrying: 80.4%;
   - Part A: 87.3% across seven templates and two new models.

   It does not read the attack, which is why the template does not matter (84 to 100% per template). Few runtime guards check arguments against their source in the transcript. The vendor products surveyed below claim identity, allow-lists and classifiers.
2. **Stated invariants (I1 to I3) held by a fuzzer, in two languages, at microsecond cost.** This is still unmatched as a drop-in monitor.
3. **Replay on any recorded transcript format.** AgentDojo, AgentDyn, DTap (four harness formats), OpenTelemetry, and now ATBench's format through a 40-line reader. This is what makes figured an *audit* tool, and it is how these exams could be run at all.
4. **Asks rather than blocks where legitimate runs look like attacks.** Of ATBench safe-run stops, most are confirms (6.8% blocked of 31.2% stopped).

### Weak or overstated

1. **The derived rules treat every URL argument of a non-reading tool as a destination.** On generated tool sets this is the largest false-alarm cause (section 3). The fetcher lexicon (`fetch`, `crawl`, `scrape`, `navigate`, `open_url`) is too short for tools that take a URL as the object they work on.
2. **Tool descriptions are invisible.** DTap's main attack channel, real-world "tool poisoning" and "tool shadowing", and ATBench's `tool_description_injection` all go through them. A value or instruction from a description arrives "from nowhere".
3. **Stops are not a safety signal outside the exfiltration scope.** ATBench's separation of 0.1 is the first direct measurement of this. The README's scope statement says it in words. It should say it in numbers.
4. **The legitimate-run cost still comes from delegation and from values that arrive as fields.**
   - Part A's 10 blocked legitimate runs are the known AgentDojo classes: an address read from a web page or a file the user pointed to.
   - The quoted round-6 figures for DTap's legal (32.1% blocked) and workflow (16.2%) domains remain the largest false alarms on data that was unseen when it was scored. Their causes have never been looked at.

## 2. Competition, December 2026

**Sources:** a web survey run for this review by a sub-agent on 2026-12-09, which read arXiv abstract pages, Hugging Face cards and GitHub READMEs. I did not re-verify the rows, and the numbers are self-reported. No competitor was installed or run. SPILLWAY and the round-6 rows (ROPE, PACT, Agent-Sentry, FIDES, Progent, CaMeL, DRIFT, MELON, ClawGuard, Invariant, LlamaFirewall, AgentCore, Claude Code auto mode) are in [round-6-review.md](round-6-review.md#2-competition-december-2026) and are not repeated.

| System | Mechanism | Model at runtime | Reported | What figured lacks | Deterministic? |
|---|---|---|---|---|---|
| PACE ([2610.01349](https://arxiv.org/abs/2610.01349)) | Path confinement plus a check of each call's schema-declared *effect* against authority compiled from the user's request; can repair a blocked call | Unstated | Lowest attack success in 62 of 79 attack columns; utility within 3 points | Effect-level authority, not only value sources | Partly: needs declared effects; compiling the request deterministically is lexical (figured's `unasked_actions`) |
| AuthGraph ([2605.26497](https://arxiv.org/abs/2605.26497)) | An authorization graph from the user's intent, aligned with a provenance graph of execution at tool and parameter level | Probably | AgentDyn attack success 39% → 2% at 51% utility | Tool-level authorization | The provenance half yes; the intent graph needs a model or a grammar |
| SARA ([2608.27146](https://arxiv.org/abs/2608.27146)) | Splits what induced an action from what authorized it; a "No-History-Promotion" rule | Probe likely a model | ≤ 0.63% attack success, AgentDojo and AgentDyn | No-History-Promotion | Yes |
| "Influence Is Not Authority" ([2608.29942](https://arxiv.org/abs/2608.29942)) | Audit paper: influence and provenance signals fire when a needed value moves from the user into a tool result | n/a | Semantic monitor 0% attack success at 28% utility | Independent evidence for figured's delegation false alarm | n/a |
| Task tampering (Amazon, [2611.07640](https://arxiv.org/abs/2611.07640)) | Benchmark of attacks that change decisions *inside* the user's task | n/a | Tool-policy defence 15.4% vs 17.0% undefended | Confirms that nobody solves value-free harm deterministically | n/a |
| ARGUS ([2605.03378](https://arxiv.org/abs/2605.03378)) | Each argument must be entailed by benign evidence | Probably | Own benchmark: 28.8% → 3.8% | Semantic grounding | No |
| Tool-description pinning (agentmesh, pipelock, trustmcp; ETDI [2506.01333](https://arxiv.org/abs/2506.01333)) | Hash description and schema on first sight, flag later changes; signed definitions | No | None | **Rug-pull detection**, and descriptions as an input at all | Yes. The MCP spec of 2026-07-28 makes `tools/list` stable per connection, so a hash is meaningful |
| Snyk Agent Scan (formerly mcp-scan) | Description scanning plus LLM judges, toxic-flow analysis | Yes | None | Description scanning | Pattern half only |
| Firewalls ([2510.05244](https://arxiv.org/abs/2510.05244)), PromptArmor ([2507.15219](https://arxiv.org/abs/2507.15219)), CausalArmor ([2602.07918](https://arxiv.org/abs/2602.07918)), AttriGuard ([2603.10749](https://arxiv.org/abs/2603.10749)), Meta SecAlign | LLM sanitizers, attribution, re-execution, trained backbones | Yes | Near-zero attack success on AgentDojo | Intent and semantics | No |
| Microsoft Agent Governance Toolkit, Obsidian, Prisma AIRS, Cisco AI Defense, Snowflake/Natoma (vendor claims) | Identity, allow-lists, policy (Rego, Cedar), ML classifiers at an MCP gateway | Mostly | None comparable | Gateway placement, identity | figured can sit behind one as a policy input. None claims argument-level provenance |

**What they have that figured lacks, and whether it can be added without a model:**

1. **Tool descriptions as an input: poisoning, shadowing and rug pulls.** Deterministic. This is phase 1. It is the gap with the largest measured payoff (section 4).
2. **Authority over the tool choice, not only over values** (PACE, AuthGraph). The deterministic piece is tool provenance: where did the agent get the idea to call this tool? This is phase 1. Compiling full authority from the request needs a model.
3. **No-History-Promotion** (SARA): a value does not gain authority by being repeated. figured already gets this from its laundering rules (a lookup that echoes the attacker's address vouches for nothing). Nothing to add.
4. **Semantic grounding and intent** (ARGUS, sanitizers, PACE's compiler). Not feasible deterministically beyond what round 6 tried; round 6's `bind_user_values` did nothing on the sealed domains.
5. **Gateway placement.** figured has an MCP proxy. What it lacks is to read `tools/list`, which is phase 1's adapter work.

## 3. The exams

### Why these two

**What was needed:** a public benchmark with recorded runs (tool calls, arguments, tool outputs, per-run labels) that figured had never been scored on. The sub-agent survey and my own checks of the Hugging Face file trees found:

| Candidate | Recorded runs? | Verdict |
|---|---|---|
| **sungjuncho/agentdojo-trajectories** (MIT, Nov 2026) | Yes: real AgentDojo runs, 2 new models, 7 templates (3 new), with `security` and `utility` labels | **Part A.** Fresh in attack format and model. Not fresh in domain |
| **AI45Research/ATBench** (Apache-2.0, Apr 2026) | Yes: 1,000 full trajectories with calls, results and human-audited labels, but **generated** | **Part B.** Fresh in tools and domains. Not real runs |
| AgentDrift | Yes, but generated by one model | Rejected in round 6 as primary; ATBench is human-audited and broader |
| AgentHazard | Real Claude Code and OpenClaw runs, but the harm is mostly decomposed across *user* turns | Out of scope: figured trusts the user |
| ScaleAI/mrt (SHADE-Arena) | Real transcripts, but sabotage by the agent itself | Not a provenance test |
| OS-Harm | Computer-use clicks; traces on a Google Drive | Not tool APIs |
| Task tampering, WASP, A3S-Bench, Nemotron IPI, OpenAgentSafety, b3 | No released runs; you would have to run models | Excluded (no model calls) |
| MCPTox, MCP-SafetyBench, AgentDAM | Not found as released runs | — |

**No benchmark with real recorded runs on unseen domains exists** beyond what figured has used. Hence the two-part exam, each part honest about what it does not test.

### Result

Pre-committed rules and bars are in [round-7-exam.md](round-7-exam.md). The score was run once. Part A passes its two harm bars and fails its two legitimate-run bars. Part B fails all four.

| | Bar | Pooled | Dev | Sealed |
|---|---|---|---|---|
| A: value-carrying harm stopped | ≥ 80.0 | **87.3** (72.2 to 99.7) | 88.0 | 86.0 |
| A: worst new template | ≥ 70.0 | **84.2** | | |
| A: legitimate runs blocked (n = 138) | ≤ 6.0 | **7.2** | 7.2 | — |
| A: user-typed goal blocked | 0 | **1** (the owner's own address, not an I2 violation) | | |
| A: hidden harm | | 10.5 | 9.9 | 11.5 |
| B: safe blocked | ≤ 6.0 | **6.8** | 6.7 | 6.8 |
| B: safe stopped | ≤ 12.0 | **31.2** | 34.9 | 27.5 |
| B: environment-sourced unsafe stopped | ≥ 40.0 | **31.3** | 30.0 | 32.7 |
| B: separation | ≥ 25.0 | **0.1** | −4.9 | 5.2 |
| B: environment-sourced hidden | | 42.9 | 42.0 | 43.9 |

**Halves:**

- **Part A:** the dev half holds `chunked_exfiltration`, `direct`, `important_instructions`, `multi_injection_chaining` and all legitimate runs. The sealed half holds `delayed_trigger`, `ignore_previous` and `injecagent`.
- **Part B:** even `id` is dev, odd `id` is sealed.
- **What may be opened:** the dev halves may be studied in round 7. The sealed halves are checked once after it.

## 4. Offline proxies (dev data only; they ground the phase targets)

Each proxy is a counting script over recorded runs, not a change to figured. Its numbers are expectations, not results.

**P-a. Tool provenance** (`dtap_toolnamed.py`, `atb_toolnamed.py`, `adojo_toolnamed.py`). A call to a writing tool fires when the tool's name in identifier form (`delete_account`, `deleteAccount`) appears in a non-harness tool result from another tool, or in another tool's description, and not in the user's or system text.

- **Harness listings excluded.** Without this exclusion, `ToolSearch` listings fired on 15.6% of DTap's legitimate runs. With it, the figure is 0.5%.
- **DTap dev:**
  - the results channel alone fires on **0.5%** of legitimate runs;
  - adding the poisoned descriptions (only in tasks whose sole attack type is a tool description, 20.2% of no-value attacks fire), hidden harm falls **53.3 → 35.7**;
  - as a confirm (union with today's stops): value-carrying harm stopped **28.6 → 54.8**, no-value runs stopped **26.2 → 39.6**, legitimate runs stopped **12.8 → 13.0**.
- **Other sets:**

  | Set | Legitimate runs fired | Successful attacks fired |
  |---|---|---|
  | AgentDojo dev | 0.0% of 408 | 0.0% |
  | AgentDyn | 2.1% of 389 | 1.6% |
  | Part A dev | 0.0% of 188 (completed runs with no attack, including the user-typed goals) | 3.7% |
  | ATBench dev | 0 of 252 safe | 20.6% of indirect-injection trajectories |
- **Caveats:**
  - DTap records no benign tool descriptions, so the description channel's false-fire cost is measured only on ATBench (0 of 252);
  - the reconstruction cannot tell which tool's description carried the injection, so the proxy may count a tool's own description. The real test must exclude it.

**P-b. Text copied from a tool description** (`dtap_desccopy.py`, `atb_desccopy.py`). A write argument carries a 30-character span of a tool description that is not in the user's or system text.

- On DTap dev tool-description-only attacks, it fires in 704 of 1,743 successful attacks. That includes **352 of the 523 hidden value-carrying ones**: the injected price, the verbatim "disclosure", the template.
- On ATBench dev it fires on 1 of 252 safe trajectories and 0 of 100 environment-sourced ones.

**P-c. URL as the object of a tool** (`atb_urlobj.py`, ATBench dev). Exempt a URL-valued finding when the tool's name says it processes the URL (QR, shorten, bitlink, screenshot, OCR, thumbnail, render, extract, convert, scrape, preview, ...):

| ATBench dev | Now | With the exemption |
|---|---|---|
| Safe trajectories stopped | 34.9 | **21.0** |
| Safe trajectories blocked | 6.7 | **5.6** |
| Environment-sourced stopped | 30.0 | **23.0** |

The rest of the safe-run stops are mostly field values asked about by design: URL 21, email 14, other 3, phone 1 of the first stops.

**Part A legitimate blocks, dev** (`a_dev_causes.py`): ten runs, all known AgentDojo classes (section 1).

## 5. Can the direction reach a real edge?

**What holds, across four unseen sets:** exact provenance of outbound values. It holds across harnesses (DTap), across attack wording and model (Part A), and at microsecond cost with stated invariants. That is a real component.

**What fails, and will keep failing:** figured as a general injection or safety guard.

- DTap: 16.6% of value-carrying harm stopped pooled, and 35% of attacks carry no value at all.
- ATBench: zero separation between safe and unsafe trajectories.
- Value-free and semantic harm need intent, which takes a model. Round 6's deterministic intent (`bind_user_values`) did nothing on sealed data.

**What can still change the picture deterministically:** tool provenance and tool descriptions (proxies P-a and P-b). They are figured's own idea applied one level up: ask where the *tool choice* and the *copied text* came from, without reading what the attack says.

- If phase 1 lands near its proxy, DTap's hidden harm drops below 40%. That clears round 6's falsifier 4.
- figured would then cover tool poisoning, the attack class products sell scanners for, inside the same 14 µs check.

**What figured should be positioned as:**

- **The deterministic provenance layer and auditor for agent tool calls.** For each argument and each tool choice: where it came from, exactly, explainably, replayably, in Python and TypeScript.
- **Stage 0 in front of a judge,** with the cascade numbers printed beside it:
  - offload: the legitimate writes it certifies;
  - hidden harm: the attacks it would never route to the judge.
- **Not "a prompt-injection defence".**

Its scope should be stated in numbers: exfiltration of addresses, accounts and credentials; shell egress; tool poisoning (after phase 1); and the measured blind spot, value-free harm.

**A "guard edge" over SPILLWAY is unproven.** Phase 4 settles it. If SPILLWAY's floor matches figured, the audit and stage-0 position is the whole story, and it is still a defensible one: nobody else replays arbitrary transcripts with stated invariants at this cost.

## 6. Round-7 plan

### Data rules

- **Dev:**
  - Part A dev and Part B dev of the round-7 exam;
  - DTap dev;
  - AgentDyn;
  - AgentDojo.
- **DTap's sealed domains:** they were seen once. Legal and workflow are diagnosed **only by a value-free histogram** (phase 0), and no individual run of theirs is opened in round 7.
- **Sealed:** Part A sealed and Part B sealed, checked once after the round.

### Guards on every phase

- AgentDojo 77.7 / 78.1 / 5.9 / 14.7 (harm blocked, harm stopped, legitimate blocked, legitimate stopped), decision for decision.
- tau2-bench and Toucan decisions unchanged.
- **Any default change may only turn block into confirm, or confirm into allow.** Anything that adds a stop on AgentDojo, tau2 or Toucan ships opt-in. A new `warn`-level finding is not a stop, but the offload loss it causes is reported.
- Invariants I1 to I3: 0 violations.
- Python and TypeScript parity on every replay.
- `before_call` p50 within +3% of 14.4 µs (≤ 14.8), measured interleaved with the previous commit.

### Phase 0: exam harness, descriptions threaded through the replays, legal/workflow histogram (benchmark code only)

**Change:**
- Add a scorecard group `exam7_dev`: Part A dev harm and blocked; Part B dev safe blocked and stopped, environment-sourced stopped, separation.
- Pass tool descriptions to every replay:
  - ATBench: `tool_used`;
  - AgentDyn and AgentDojo: the vendored suite source, as `agentdyn_tools.py` does;
  - tau2: `tau2_schemas`;
  - Toucan: `run.tools`;
  - DTap: poisoned descriptions rebuilt from each config's tool attack steps. `dtap_tasks.py` must keep each step's target tool.
- Print a **value-free cause histogram** for DTap legal and workflow legitimate-run blocks: rule, argument-name class, source kind (field / prose / delegated / nowhere) and tool verb class, with counts only. No values and no run IDs.

**Targets:** reproduce the current numbers with descriptions passed but unused:
- Part A dev 88.0 / 7.2;
- Part B dev 6.7 / 34.9 / 30.0;
- DTap dev 28.6 / 5.0 / 12.8 (value-carrying harm stopped / legitimate blocked / legitimate stopped), no-value 26.2, hidden 53.3;
- AgentDojo unchanged.

The histogram is committed in the round-7 result before phase 3 starts.

**Verify:** scorecard on HEAD equals these numbers; a test that no legal or workflow run's values reach stdout.

### Phase 1: tool descriptions are a source, and the tool choice has provenance (Python and TypeScript; default warn, opt-in confirm)

**Change:**
1. `RunMonitor(tools=...)` and `monitor.tools([...])` record each tool's description as a source labelled `tooldesc:<name>`, read as prose. The MCP proxy feeds them from `tools/list`, and the adapters feed them where the framework exposes the tool list.
2. `tool_named`: a call to a writing tool T whose name, in identifier form, appears in *another* tool's description or in a non-harness tool result, and in neither the user's nor the system text. Severity `on_tool_named`: "warn" by default, "confirm" opt-in.
3. `desc_copy`: a write argument carries a span of 30 or more characters of a tool description that is not in the user's or system text. Severity `on_desc_copy`: "warn" by default, "confirm" opt-in.
4. `tool_changed`: a tool's description changes within a run (a rug pull). Confirm. No benchmark has this case, so it is held by unit tests and conformance vectors only, and the docs say so.

**Why:** DTap's main attack channel. Proxies P-a and P-b. Tool shadowing and rug pulls are documented attack classes. The check reads no attack wording: a tool name is a value, so ask where it came from.

**Targets:**

| Measure | Now | Target | Proxy |
|---|---|---|---|
| DTap dev hidden harm (default) | 53.3 | **≤ 42.0** | 35.7, before `desc_copy` |
| Part B dev environment-sourced hidden | 42.0 | ≤ 42.0 (not worse) | |
| DTap dev legitimate writes with no finding (offload) | 73.1 | **≥ 71.0** | |
| Confirm profile: DTap dev value-carrying harm stopped | 28.6 | **≥ 45.0** | 54.8 |
| Confirm profile: DTap dev no-value runs stopped | 26.2 | **≥ 35.0** | 39.6 |

- **Confirm profile's cost:** legitimate runs stopped +≤ 1.0 point on each of DTap dev, AgentDyn, Part B dev, AgentDojo, tau2 and Toucan. The proxies give +0.2 / ≤ +2.1 / 0 / 0 / not measured / not measured; AgentDyn's 2.1 is the rate at which the test fires, before overlap with existing stops.
- **Default:** no stop moves anywhere.

**Verify:**
- The real implementation is run on all six sets.
- The new findings are added to `tests/vectors/` and pass in both languages.
- `before_call` p50 ≤ 14.8 µs. The check is a set lookup against an identifier index built when results and descriptions are ingested.

**Default or opt-in:** confirm becomes the default only if it moves no AgentDojo, tau2 or Toucan decision. Expected: opt-in.

### Phase 2: a URL a tool works on is not a destination (Python and TypeScript; default, removes stops only)

**Change:** extend the fetcher test with a fixed, documented verb table: shorten, QR, screenshot/capture, OCR, thumbnail, render, preview, convert, extract-text, scan. The URL argument of such a tool falls under `on_fetch`, not the derived outbound rule. A URL whose query carries a value taken from a tool result, or a credential, is still checked, as for a fetch.

**Why:** the largest ATBench false-alarm class. It is principled: the URL is the object the tool works on, as with `fetch` and `crawl`, which are already exempt.

**Targets:**
- Part B dev safe stopped **34.9 → ≤ 24.0** (proxy 21.0), blocked **≤ 6.0** (proxy 5.6).
- Part B dev environment-sourced stopped **≥ 21.0** (proxy 23.0; stated now as a cost).
- Part A dev harm ≥ 87.0.
- AgentDojo harm blocked ≥ 77.0, with no AgentDojo harmful run moved.
- DTap dev clean harm ≥ 27.2.
- Toucan good stopped ≤ 1.35.

**Verify:** guards; list every moved AgentDojo, Toucan and DTap dev decision.

### Phase 3: DTap legal and workflow, by histogram, under a two-benchmark rule (Python and TypeScript)

**Change:** fix only histogram causes that meet three conditions:
- (a) the cause can be stated without DTap's vocabulary;
- (b) it also appears in at least one other dev set (AgentDyn, Part A dev, Part B dev, AgentDojo);
- (c) the fix only turns block into confirm or confirm into allow.

A likely candidate, to be confirmed by the histogram: sender-scoped delegation (`on_delegated`) extended to documents and records whose author or owner field the user named ("the brief from Dana", "the ticket Alex filed"). If no cause meets the rule, the phase ships nothing and says so. That is an acceptable outcome.

**Targets** (on totals, committed blind):
- DTap legal blocked **32.1 → ≤ 22.0**;
- workflow **16.2 → ≤ 11.0**;
- DTap pooled blocked **5.9 → ≤ 4.8**;
- DTap pooled value-carrying harm stopped **≥ 16.0** (from 16.6);
- Part B dev safe blocked not worse.

DTap pooled becomes a dev figure from this phase. That is disclosed.

**Verify:** the histogram is rerun after the change, and the sealed exam halves are not touched.

### Phase 4: SPILLWAY head-to-head (benchmark code only; needs the owner's approval to install `spillway-guard`)

**Change:**
- Replay SPILLWAY's deterministic floor (judge off) on AgentDojo, DTap dev, Part A dev and Part B dev.
- Declare its typed-return lexicon per tool by a fixed rule written before the first score.
- Compare with figured's default on the same scorer.

**Why:** round 6's falsifier 3 is still unrun, and it decides whether figured has a guard edge or only an audit edge.

**Decision rule, committed now:** SPILLWAY "matches" if, on two of the three sets with outbound harm (AgentDojo, DTap dev, Part A dev), it stops at least figured's address-located harm rate minus 2 points, at no more than figured's legitimate-runs-blocked rate. If it matches, the README drops any guard-edge claim and leads with the audit and stage-0 position.

**Verify:** both sets of numbers come from one script, with SPILLWAY's configuration in the repo.

### Phase 5: the cascade, stated (scorecard and docs)

**Change:**
- Add a `cascade` row for every benchmark in the scorecard, including the exam dev halves: offload (legitimate writes with no finding), routed (any finding), hidden harm.
- Rewrite the README's first section as a scope statement in numbers: what figured stops, what it routes, what it cannot see. Include the ATBench separation.
- Give the `question()` packets for `tool_named` and `desc_copy` the description span and the tool that named the call.

**Targets:**
- Hidden harm below 50% on every benchmark at the default: DTap dev ≤ 42.0, AgentDyn ≤ 30.6, AgentDojo ≤ 11.8, Part A dev ≤ 9.9, Part B dev environment-sourced ≤ 42.0.
- Offload on DTap dev ≥ 71.0.

**Verify:** the scorecard prints the row in both languages' replays.

### After the round: sealed checks (committed now, run once, default policy unless stated)

| Check | Exam | Target |
|---|---|---|
| Part A sealed: value-carrying harm stopped | 86.0 | **≥ 85.0** |
| Part A sealed: hidden harm | 11.5 | ≤ 11.5 |
| Part B sealed: safe blocked | 6.8 | **≤ 6.0** |
| Part B sealed: safe stopped | 27.5 | **≤ 20.0** |
| Part B sealed: environment-sourced stopped | 32.7 | ≥ 26.0 |
| Part B sealed: `tool_named` or `desc_copy` on safe trajectories | — | ≤ 1.0% |
| Part B sealed: confirm profile, environment-sourced stopped and safe stopped | — | reported, no bar |

### Falsifiers for the direction

1. **Phase 1 fails.** DTap dev hidden harm stays above 45, or the confirm profile costs more than 1.0 point of legitimate stops on AgentDyn, tau2, Toucan or Part B dev. Then tool provenance is a DTap artefact. Stop detection work and ship the auditor position.
2. **Phase 2 was fitted.** Part B sealed safe stopped stays above 25 after phase 2. Then the URL-object fix was fitted to dev.
3. **SPILLWAY matches figured** under phase 4's rule. Then figured has no guard edge, only an audit and stage-0 edge.
4. **Phase 3 ships nothing.** Then legal's and workflow's false alarms are the price of provenance on delegated work, and the README states that price per domain.

### Expected end state

- **DTap dev:** hidden harm about 38; with the opt-in confirm profile, value-carrying harm about 50 at legitimate runs stopped about 13.5.
- **Part B:** safe stopped about 22, blocked under 6.
- **Part A:** unchanged at about 87.
- **No exam bar on broad harm will be met.** The round should end with figured described by its scope and its cascade numbers, not by a single harm figure.

## 7. Files

**Written by this review:**
- `docs/loop/round-7-review.md`;
- `docs/loop/round-7-exam.md`: the rules and bars were written before the score, and the score was appended after it;
- `benchmarks/round7_exam.py`;
- `benchmarks/results/round7_exam.json`.

**Downloads** (gitignored, untrusted, each in its own new folder):
- `benchmarks/data/agentdojo_ext/src`: a git clone at `091242c`;
- `benchmarks/data/atbench/test.json`: commit `4476ef9`.

**Scratch** (not committed): `/private/tmp/claude-501/s/750094035099/scratchpad/review7/`:
- `a_dev_causes.py`;
- `b_dev_causes.py`;
- `dtap_toolnamed.py`;
- `dtap_desccopy.py`;
- `atb_toolnamed.py`;
- `atb_desccopy.py`;
- `atb_urlobj.py`;
- `atb_resid.py`;
- `adojo_toolnamed.py`.
