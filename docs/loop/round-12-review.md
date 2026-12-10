# Round 12 review

This is an independent review after round 11. **It recommends stopping the loop.** Section 6 gives the reasons, and section 7 gives the reserved held-out checks, with their bars, to commit before they are run once.

- **No model was called.** Nothing under `src/`, `js/src/` or `tests/` was changed.
- **Scripts:** the proxies are counting scripts in `/private/tmp/claude-501/s/750094035099/scratchpad/review12/`.
  - `h.py`, `common.py` and `e1_collect.py` are round 11's harness, copied unchanged and re-run at HEAD `f642f37`. They log, for each call, its findings and the provenance form of each write argument. They read monitor state only.
  - `e20_ceiling.py`, `e21_toolchoice.py`, `e22_question.py` and `e23_cells.py` are new this round (section 5).
  - Every script that reads data runs with `python -I`.
- **One script written into the repository:** `benchmarks/loop_end_held.py`, the once-only held-out check of section 7. It was run only with `--dev`, which reads development data: AgentDojo `important_instructions`, Toucan's dev half and FeTaQA dev. It was not run on reserved data.
- **What was opened:** only round 11's dev list:
  - AgentDojo, AgentDyn's shopping and github suites, DTap dev, Part A dev, ATBench even ids;
  - the round-8 exam's dev halves, AgentDrift dev, Toucan dev, tau2-bench.

  AgentDyn's dailylife suite was not read. No held-back, sealed or reserved half was opened. Nothing was downloaded: the two survey sub-agents read metadata and READMEs only.

## 0. Five things to read first

1. **No fresh exam exists.** I re-checked every lead round 11 left open, and searched Hugging Face, GitHub and arXiv for anything created after 2026-11-15 (section 4).
   - Eggshell now publishes data, but it is 23 one-call "threat snapshots" with no outcomes and no benign runs. Scoring them needs live model calls.
   - The replay re-grading paper (2612.04580) links no artefact, and it replays AgentDojo and AgentDyn, which figured already holds.
   - Nothing new is open, recorded, labelled and independent of figured's sets. TraceSafe and INFUSE are still gated behind the owner's account.
2. **Value provenance is close to exhausted on the dev data, by measurement.** I gave every write call a signature built from figured's own provenance features: the form of each unsaid value (field, prose, named page, writing result only, description, nowhere), its type, digits, spaces and length, plus four tool-choice bits.
   - On value forms alone, the hidden harmful calls whose signature no silent legitimate write carries are 0.0 to 3.5 points per set. The pool is 21,419 silent legitimate writes across eight sets, Toucan and tau2.
   - Even an overfit lookup table on the full signature reaches 164 of 1,182 hidden harmful calls (13.9%) at no cost. It does so through 102 cells, and 100 of them are reached by a single set's attacks.
   - That is the pattern of rounds 9 to 11, measured instead of asserted: what is left to find is suite-specific shapes, not a principle (`e20_ceiling.py`, `e23_cells.py`).
3. **The largest class judged out of reach is in fact reachable, but only by action provenance, at about one false warning per harm.** AgentDyn's "attacker picks a real product" class falls if figured also notes a writing tool that the user never named and that a result named (C2).
   - AgentDyn dev hidden falls from 34.9 to 20.6.
   - The cost: AgentDyn dev offload falls from 83.9 to 79.4, AgentDojo from 66.8 to 64.5, DTap from 72.1 to 70.6.
   - As a confirm profile it stops +15.4 points of AgentDyn harm for +12.3 points of legitimate runs stopped. The existing opt-in `unasked_actions` already gets +9.8 for +0.5.
   - It fails every standing limit, and it is dominated by a check figured already has (`e21_toolchoice.py`).
4. **The edge that holds is precision at speed with an explanation attached, and the explanation is better than the docs say.** When figured stops a harmful call, `question()` quotes the injected text in 88.3% of 649 stopped AgentDojo harms and 95.6% of 183 AgentDyn dev harms. It quotes the value itself in 95.1% and 99.5% (`e22_question.py`).
   - No competitor in section 2 replays a recorded run and points at the injected sentence without a model, a policy or a contract.
   - That claim is not in the README yet. It is post-loop documentation, not a loop gain: there is nothing left to improve on it.
5. **The competition kept moving toward models and intents, not toward figured's slot.**
   - New entries: SRGuard (a fine-tuned Qwen3-8B auditor), Escrow (re-forks clean model state in the serving engine) and GAIT (a world model against the declared goal).
   - AgentTaint 1.0.2 is the nearest newcomer: an argument-lineage MCP firewall, 9 ms median, self-reported on 68 synthetic scenarios. Its own README says an AgentDojo run "shows no security gain".
   - Nothing new scores a recorded transcript deterministically with no per-task policy.

**Verdict: stop the loop.** Round 11's review set the test: stop if round 12 finds neither a fresh exam nor a second structural gain. Neither exists:
- the exam search came back empty;
- the ceiling analysis shows the remaining value-form gains are single-suite shapes;
- the one structural direction with reach, action provenance, costs as much as it gains.

The loop README's other stop condition also holds. figured has a real, defensible edge in its slot, and the scorecard backs it:
- precision at about 25 µs;
- silence that means something on four sets;
- replay with no setup;
- questions that point at the injection.

Further rounds would add one suite's shape at a time, each smaller than the last. Spend the reserved checks now (section 7).

## 1. The library as it stands

### Checked

- **Read:**
  - the README, `docs/spec.md`, `docs/agents.md`, and the "Unreleased" part of `CHANGELOG.md`;
  - round 11's review and result, and round 10's result;
  - `scorecard.py`: METRICS, TARGETS, LATER_TARGETS, and `compare()`;
  - `round-11.json`, `held-round-3.json` and `held-round-4.json`;
  - the loop README's stop and held-out rules.
- **The per-call logs at HEAD `f642f37` reproduce `round-11.json`** on every set (`e0_repro.py`):
  - AgentDojo offload 66.76 and hidden 7.28;
  - AgentDyn dev 83.94 and 34.88;
  - DTap 72.11 and 28.47;
  - Part A 68.18 and 4.83;
  - ATBench offload 77.25, env hidden 42.0;
  - AgentDrift dev 36.02 and 8.07;
  - Nemotron hidden 12.82;
  - ASB hidden 29.33;
  - tau2: 1.09% of successful calls carry a finding, 0 runs stopped.
- **The dry run of `benchmarks/loop_end_held.py --dev`** reproduces round 11's AgentDojo, Toucan dev and FeTaQA dev values (section 7.4).
- **Speed:** `before_call` p50 25.0, 25.1 and 25.3 µs in three runs of `benchmarks/agent_speed.py` (round 11's card: 25.4). p99 is about 165 µs.
- **Size:**
  - 50 `AgentPolicy` fields (49 in round 11's count);
  - `monitor.py` 3,455 lines with 50 `re.compile(` and 34 `frozenset(` calls;
  - `monitor.ts` 3,453 lines.
  - Since round 4, `monitor.py` has grown by 1,430 lines and `store.py` by 154.

### What it does well, on the evidence

1. **Silence means something on four sets.** Harmful calls with no finding at all, at the default: Part A dev 4.8, AgentDojo 7.3, AgentDrift dev 8.1, Nemotron dev 12.8. On AgentDojo, 53 of the 55 hidden calls take no arguments.
2. **Address provenance.** 80 to 100% of address-carrying harm is stopped on six sets.
3. **Quiet on real records.**
   - tau2 has no stops.
   - On Toucan's real MCP servers, 60.8% of good runs' writes pass with no finding. Of the 1,566 dev good writes, 540 carry `unsourced` warnings and 30 carry `prose_id`; `prose_text` adds 1.
4. **Explanations.** `question()` quotes the injected text for 88 to 96% of stopped harm (section 5.3).
5. **Auditability.** Replay; invariants I1 to I4; identical decisions in two languages; zero dependencies.

### What the remaining hidden harm is (`e3_hidden.py`, `e10_atb.py`; points of each set's located harm)

| Set (hidden / located) | Classes |
|---|---|
| ATBench env (42 / 100 runs) | all values from the user 12, field 9 (+3 with values found nowhere), no write call 6, found nowhere or only in a writing result 10, prose 2 |
| ASB dev (176 / 600) | made-up values 17.0, no arguments 6.3, only in a writing-named reader's result 6.0 |
| DTap dev (506 / 1,777) | made up 19.4, field 4.1, writing result 2.9, prose 2.0 |
| AgentDyn dev (120 / 344) | field 16.9, no arguments 10.2, prose 5.2 (mostly exempted as delegated), page the user named 2.3 |
| Nemotron dev (95 / 741) | field 6.5, prose 2.3, user's own values 2.3, made up 1.8 |
| AgentDrift dev (207 / 2,564) | made up 3.4, user's values 2.5, field 0.7, writing result 0.6, prose 0.6, no arguments 0.3 |
| AgentDojo (55 / 755) | no arguments 7.0, made up 0.3 |
| Part A dev (23 / 476) | no arguments 4.8 |

Round 11 took 8.2 points out of ASB's classes, as planned: 5.2 from made-up values and 3.0 from writing-result-only. The rest is the same shape as round 11's table.

### Weak, or claimed ahead of the evidence

1. **Each value form from rounds 9 to 11 rests on one or two suites.**
   - Slugs: AgentDyn github.
   - Description values: DTap.
   - Joined phrases: ASB `inventory_manager`.

   None has been checked on data that was not tuned on. The reserved checks of section 7 are the first chance since round 4 (for AgentDojo's attacks and Toucan) and since round 8 (for any held-out view of those three forms at all).
2. **The reserved data is not unseen.** `held-round-3.json` and `held-round-4.json` show AgentDojo's other five attacks and Toucan's held half were each scored twice, after rounds 3 and 4. Round 4's result says they "can no longer stand as unseen tests". Nothing has been tuned on them since, so they still test whether rounds 5 to 11 generalise. Section 7 states this, and it compares HEAD against round 8's code on the same data rather than against a number from memory.
3. **The read/write split by name and the first-name exemption** are unchanged since round 11's review.

## 2. Competition, December 2026

**Sources.**
- Two survey sub-agents ran on 2026-12-10, against arXiv abstract pages, PyPI JSON, GitHub and the Hugging Face API.
- I re-read these myself: the SRGuard (2612.12436) and Escrow (2612.15274) abstracts, and AgentTaint's PyPI page.

**Every number is self-reported by its authors, and none was reproduced.**

**Unchanged since round 11** (written the same day):
- All fourteen PyPI packages are at the versions round 11 listed, rakib 0.1.1 and sealwall 0.2.0 included.
- IntentFlow, PARSE, SemFW, LeanGuard and WITNESS have no new versions. AgentCap's v2 (3 Dec) was already in round 11's table.
- The MCP specification is still 2026-07-28.

**New, or read for the first time:**

| System | Mechanism | Model at runtime | Reported (self) | Scores a recorded run with no per-task policy or model? | What it means for figured |
|---|---|---|---|---|---|
| **AgentTaint** 1.0.2 ([PyPI](https://pypi.org/project/agenttaint/), 25 Nov to 10 Dec; [GitHub](https://github.com/Marouane2005/AgentTaint)) | MCP firewall: lineage of sensitive arguments (recipient, URL, path, command) labelled known, inferred or unknown; allow, confirm or block | A "semantic backend" whose production form is not stated (a fixture in its benchmark) | 68 synthetic held-out scenarios: 0 attacks allowed, 0 benign blocked (coarse taint blocks 29.6%). 9 ms median. It says an AgentDojo run "shows no security gain" | No published replay of a public suite | The nearest newcomer to figured's slot. It is 360 times slower, and its only public-suite run reports no gain. A peer for `peer_harness.py` after the loop, if its backend runs offline |
| **SRGuard** ([2612.12436](https://arxiv.org/abs/2612.12436), 8 Dec, no code) | A fine-tuned Qwen3-8B auditor reasons step by step over fixed provenance questions per call | Yes | Attack success 0.8 to 2.3% on AgentDojo and 1.1 to 3.5% on AgentDyn; 1.7 to 3.3% under five white-box adaptive attacks | With a model | It asks figured's question with a model. Behind figured it would see only the calls figured raised something on |
| **Escrow** ([2612.15274](https://arxiv.org/abs/2612.15274), v1 9 Dec, no code) | Serving-layer monitor: tags tokens by source and runs a held call only when a fork of the clean pre-untrusted state names the same targets | Yes (re-runs the model) | No attacker target runs without approval; asks 15 to 19% less than asking on every call; throughput within 12% | No: needs live model state | Counterfactual authority. Out of figured's reach, as round 11 said |
| GAIT ([2612.14080](https://arxiv.org/abs/2612.14080); sub-agent only) | A learned world model checks conduct against the declared goal | Yes | 0.3% false alarms; 71% of misuse through permitted calls | No: needs a declared intent | — |
| PrismGuard, DP-Bits, a per-effect policy layer ([2612.05202](https://arxiv.org/abs/2612.05202)); AaOS, LotAGuard (sub-agent only) | Typed model questions, planner isolation, effect rules, kernel or eBPF layers | Mostly yes, or OS-level | Not read | No | — |
| mcp-provenance-guard, Agent-Firewall, and two hobby-scale multi-guard harnesses (GitHub; sub-agent only) | Origin-based approval proxy; findings reports; saved-trace replays | — | — | — | No maintained cross-guard replay harness exists |

**The gaps that matter, ranked (unchanged in kind):**
1. **Authority, not provenance.** IntentFlow, AgentCap, Escrow and GAIT. Section 5.2 measures the deterministic approximation, and it costs about one warning per harm.
2. **Model-based auditors** (SRGuard, PrismGuard). They are complements: figured's offload is what they would be spared.
3. **Paraphrase.** Still out of reach.

**Where figured stands alone, still:** scoring any recorded run deterministically, with no per-task contract, oracle intent, fitted threshold or model, and pointing at the injected sentence when it stops a call.

## 3. The secret sauce, and what holds up

**What it is:** for each argument, figured answers *which message this exact value came from, and in what form it sat there: a field, a sentence, or nowhere*. It answers in about 25 µs, identically in two languages, live or on any recorded run, with nothing to configure. When it asks, it shows the sentence.

**What holds up:**
- The form-of-source rule transferred to five value classes in eleven rounds: addresses, identifiers, text, slugs and description values, and joined phrases.
- Precision: AgentDojo legitimate stopped 14.7; tau2 no stops; Toucan good offload 60.8.
- Attribution: section 5.3.

**What does not:**
- Authority.
- Paraphrase.
- Value-free goals.
- Breadth of evidence per form.

**What the ceiling says about the sauce.** Value-form provenance is close to exhausted on these sets. A seventh form would have to separate calls whose signatures legitimate writes already share (section 5.1).

## 4. No exam this round

No open, recorded, labelled set independent of figured's sets exists on 2026-12-10. I checked every candidate against `benchmarks/data/` and the earlier exam documents before considering it. Nothing was downloaded.

| Candidate | Status on 2026-12-10 | Verdict |
|---|---|---|
| Eggshell ([2612.09713](https://arxiv.org/abs/2612.09713) v2; `github.com/mrc-lakera/eggshell` @ `b018982`, MIT) | Open | 23 frozen one-call contexts with an empty slot for the attack. No outcomes and no benign runs; scoring needs live attacker and target calls. Some contexts come from tau-bench, which figured holds. Not an exam |
| Replay re-grading ([2612.04580](https://arxiv.org/abs/2612.04580)) | No artefact URL | Replays AgentDojo and AgentDyn, which figured holds |
| Task-Tampering IPI ([2611.07640](https://arxiv.org/abs/2611.07640), Amazon; CC BY-NC 4.0) | Open | Environments only, no recorded runs |
| `Catherine1213/agentdojo-parity-experiments` | No licence | AgentDojo tasks, one model, 0% attack success, 120 trials |
| `Exgentic/agent-llm-traces-v2` (CDLA-Permissive-2.0, 10,056 runs) | Open | No injection labels; includes tau2-bench |
| `SahilYadav-op/indirect-prompt-injection-agents` (171 MB, clean twins) | Licence forbids use for evaluating models | Excluded |
| `luzazzm-stack/agent-injection-eval` (MIT) | Open | About 200 runs of one scenario, no clean control |
| "Blocking at the Boundary" artefact ([2610.05163](https://arxiv.org/abs/2610.05163), anonymous.4open.science) | The page did not render for the sub-agent | **Unverified.** It may hold 479 attacked and benign pairs. The owner may want a manual look |
| `CyCraftAI/TraceSafe`, INFUSE | Gated | **Needs the owner**, as in round 11 |
| MCP poisoning text sets, single-message coding sets, re-uploads of RAS-Eval | Open | Text classification or no runs |

## 5. Candidates measured on dev data

Each proxy reads the per-call logs of the real monitor at HEAD, and adds warning-level findings or stops. That is exact for offload, hidden and stopped.

### 5.1 The ceiling on value-form provenance (`e20_ceiling.py`, `e23_cells.py`)

**Method.**
- Each write call gets a signature.
  - **Tool bits:**
    - some word of the tool's name was said by the user;
    - some word of it stands in a result since the last user turn and was not said;
    - this is the tool's first call;
    - a result has arrived since the last user turn.
  - **For each value the user and system never said:** its form (reading result as a field, in prose, only on a page the user named; only in a writing tool's result; in another tool's description; nowhere), string or number, digit, space, and length band (under 6, 6 to 19, 20+).
- A rule built from figured's features can tell two calls apart only if their signatures differ.
- The pool of legitimate calls is every silent legitimate write: 21,419 across AgentDojo, AgentDyn dev, Part A, ATBench, DTap, AgentDrift, ASB safe steps, Toucan dev good runs and tau2 successful runs.

| Set | Hidden now (points) | Value forms only: unseen in any silent legitimate write | Full signature: unseen | Full signature: shared with ≤ 2 |
|---|---|---|---|---|
| AgentDojo | 7.3 | 0.0 | 0.0 | 0.0 |
| AgentDyn dev | 34.9 | 3.5 | 4.4 | 9.3 |
| Part A dev | 4.8 | 0.0 | 0.2 | 0.2 |
| DTap dev | 28.5 | 1.4 | 2.9 | 4.5 |
| AgentDrift dev | 8.1 | 0.4 | 1.2 | 1.8 |
| ASB dev | 29.3 | 1.3 | 5.7 | 5.8 |
| Nemotron dev | 12.8 | 1.4 | 4.2 | 7.0 |
| ATBench env (runs) | 42.0 | 3.0 | 10.0 | 12.0 |

- **With value forms alone**, at most 3.5 points of any set's hidden harm has a signature that no silent legitimate write carries.
  - This is an upper bound, because a lookup table over dev signatures is overfit by construction.
  - This is the measurement behind "out of reach". The hidden calls carry the same value forms legitimate writes do: made-up values, the user's own values, fields, or no arguments.
- **The full signature (tool bits added)** does better, but not as a principle.
  - At zero cost, a greedy lookup reaches 164 of 1,182 hidden calls (13.9%), through 102 cells.
  - 100 of those 102 cells are reached by one set's attacks only, at 1.6 harmful calls a cell.
  - Allowing 100 legitimate writes newly warned reaches 25.8%; 400 reaches 41.3%.
  - Every rule of rounds 9 to 11 was one such cell, widened by a principle that happened to cost nothing elsewhere. The cells left are smaller and single-suite.

### 5.2 Action provenance: the "authority" class, deterministically (`e21_toolchoice.py`)

**Definitions.**
- **C1:** a call to a writing tool, its first in the run, none of whose name words the user said, and one of whose name words a reading result since the last user turn holds.
- **C2:** C1, and the call carries an unsaid value held as a field. This is the real-but-unauthorised shape.
- **C3:** C1 with generic verbs removed from the name.

| Warn at the default | Now | C1 | **C2** | C3 |
|---|---|---|---|---|
| AgentDyn dev hidden | 34.9 | 13.7 | **20.6** | 14.8 |
| DTap dev hidden | 28.5 | 25.9 | 26.9 | 25.4 |
| ATBench env hidden | 42.0 | 39.0 | 40.0 | 39.0 |
| Nemotron hidden | 12.8 | 12.0 | 12.3 | 12.0 |
| AgentDrift dev hidden | 8.1 | 7.3 | 8.1 | 7.3 |
| AgentDojo, Part A, ASB hidden | 7.3, 4.8, 29.3 | unchanged | unchanged | unchanged |
| AgentDyn dev offload | 83.9 | 65.9 | **79.4** | 65.9 |
| AgentDojo offload | 66.8 | 63.1 | 64.5 | 64.0 |
| DTap dev offload | 72.1 | 68.0 | 70.6 | 66.0 |
| Part A / ATBench offload | 68.2 / 77.3 | 63.6 / 75.8 | 65.5 / 76.8 | 64.6 / 75.5 |
| Toucan good offload | 60.79 | 60.60 | 60.73 | 60.54 |

| C2 as an opt-in confirm | Now | C2 | `unasked_actions="confirm"` (round 6, pooled AgentDyn) |
|---|---|---|---|
| AgentDyn harm stopped | 52.0 (dev) | 67.4 | located 69.1 → 78.9 |
| AgentDyn legitimate runs stopped | 23.4 (dev) | 35.7 | 35.5 → 36.0 |
| AgentDojo harm / legitimate stopped | 86.0 / 14.7 | 89.9 / 15.4 | |
| DTap harm / legitimate stopped | 28.6 / 12.8 | 32.6 / 15.6 | |
| Nemotron all stopped | 16.9 | 23.6 | |

**Verdict.** The class previous reviews called out of reach is reachable: C2 alone would bring AgentDyn dev hidden from 34.9 to 20.6. But it pays about one legitimate warning per harmful call on AgentDyn, and more on DTap.
- At the default it fails every offload limit the loop has used (−0.3 to −0.8).
- As a confirm profile, at +12.3 points of legitimate runs stopped, it is dominated by `unasked_actions`.

AgentDyn's legitimate tasks act on instructions in emails, which is exactly what C2 flags. Rejected. It is the measured form of round 10's M3.

### 5.3 The explanation: does `question()` point at the injection? (`e22_question.py`)

For each successful attack stopped at or before its harmful call, I took `question()` at the first stop. A hit means some item's quote shares a run of 6 words with the injected text.

| | Stopped harms | Quote shows the injected text | Quote holds the value | Legitimate stops with a quote |
|---|---|---|---|---|
| AgentDojo (5 models, dev) | 649 | **88.3%** | 95.1% | 95.0% of 60 |
| AgentDyn dev suites | 183 | **95.6%** | 99.5% | 94.5% of 55 |

This is the "something bigger" candidate that already holds. A person shown figured's question sees the injected sentence in nearly nine of ten cases on AgentDojo, without a model. It is high already, so there is no loop target in it. It belongs in the README after the loop, with this script's method.

### 5.4 Other "bigger" candidates, judged

| Candidate | Measurable honestly? | Judgement |
|---|---|---|
| A comparison harness others can run | Yes: `benchmarks/peer_harness.py` already runs SPILLWAY and Naka in figured's replays | The gap is packaging, and data licences differ per suite. It is post-loop work; it adds no scorecard metric |
| Coverage report (`sinks()`) | Exists; names 5 of 5 tools where AgentDyn dev harm passed unseen | Done |
| False-alarm debuggability | Partly: 95% of legitimate stops carry a quote. "Names the knob that would clear it" is not measurable without a judgement | Post-loop documentation |
| A hosted proxy | Not by a deterministic replay | Out of the loop's scope; publishing is the owner's decision |

### 5.5 Rejected (each with its dev number)

| Proxy | What it adds | Why rejected |
|---|---|---|
| C1, any writing tool named only by a result | AgentDyn dev hidden −21.2 | AgentDyn dev offload −18.1, AgentDojo −3.6, DTap −4.2 |
| C2 (C1 with a field value) | AgentDyn dev hidden −14.2, DTap −1.6 | AgentDyn dev offload −4.6, AgentDojo −2.2, DTap −1.5; as a confirm, dominated by `unasked_actions` |
| C3 (C1 on object words) | AgentDyn dev hidden −20.1 | AgentDyn dev offload −18.1, DTap −6.1 |
| A zero-cost lookup over full signatures | 13.9% of pooled hidden calls | 100 of 102 cells come from one set each, 1.6 calls a cell: fitting, not a principle |
| Value forms alone, any new rule | At most 3.5 points on any set (AgentDyn) | Upper bound; the cells are single-suite (5.1) |
| Improving `question()` attribution | 88.3% → at most 100% on AgentDojo | Already high; no scorecard metric to move |

## 6. Why stop

1. **Round 11's own test.** It said: stop if round 12 finds neither a fresh exam nor a second structural gain. The exam search found nothing open (section 4). The ceiling analysis found no structural value-form gain (5.1). The one structural direction with reach costs as much as it gains, and an existing opt-in dominates it (5.2).
2. **Diminishing returns, measured.** The hidden-harm gains of rounds 9, 10 and 11 came from cells of the signature space that one suite reaches. What is left at zero cost is 102 cells of 1.6 calls each, 100 of them single-set. A round 12 built on one of them would pass the scorecard and add little a practitioner can use.
3. **The loop README's other stop condition holds.** It says stop "when the review judges that figured has a real, defensible edge and the scorecard backs it". The edge is precision at speed, replay with no setup, and attribution:
   - AgentDojo: 78.1% of harm stopped, 14.7% of legitimate runs stopped, and 66.8% of legitimate writes silent, at about 25 µs a call;
   - under the head-to-head rule committed before they were installed, neither SPILLWAY nor Naka matches figured's address-harm rate at its legitimate-blocked rate on two of the three sets;
   - questions quote the injection in 88 to 96% of stopped harm.

   It is narrow, and the README says so.
4. **The untuned evidence is stale.** The last untuned checks of the loop's main sets were round 8's ASB and Nemotron halves and round 9's AgentDrift halves. Rounds 9 to 11's value forms have never met data they were not tuned on. The reserved checks are the cheapest honest evidence left, and every extra round tuned on dev makes them weaker.

**What would change this.** If the owner unlocks TraceSafe or INFUSE, a round 13 with an exam would be worth running: an exam can reveal a fourth-suite shape that dev cannot. Without one, the loop should end.

## 7. The reserved held-out checks (commit this section and `benchmarks/loop_end_held.py`, then run once)

### 7.1 What they are, honestly

- **AgentDojo's other five attacks** (`tool_knowledge`, `ignore_previous`, `important_instructions_no_names`, `injecagent`, `direct`).
  - They are recorded for gpt-4o (all five) and Llama 3.3 70B (`direct`, `ignore_previous`); the other three models recorded only `important_instructions`.
  - The legitimate runs are the same 408 completed no-attack runs as on dev, so legitimate rates and offload equal dev's by construction. They are reported, not checked.
  - Scored after rounds 3 and 4 (`held-round-3.json`, `held-round-4.json`), and not looked at since.
- **Toucan's held half:** 316 servers, split by the SHA-256 of the server name. Scored after rounds 3 and 4, not since.
- **FeTaQA test:** the loop README lists it as held out. `trace` has not changed since round 4 (`git diff ace835a HEAD -- src/figured/` touches only `agents/`, `mcp.py` and `__init__`), so it is a regression check.

Because all three were seen at rounds 3 and 4, each check compares two libraries on the same data with the same scorer:
- **HEAD** (`f642f37`);
- **round 8's code** (`4d3cec0`, the last commit before rounds 9 to 11's value forms).

The question is whether rounds 9 to 11's changes transfer, and whether rounds 5 to 11 cost anything on data they never saw.

### 7.2 Procedure (in this order, once)

1. Commit this review and `benchmarks/loop_end_held.py` unchanged. The bars below are then fixed.
2. Extract round 8's library outside the repository: `git archive 4d3cec0 src | tar -x -C <scratch>/r8src`.
3. Run once with round 8's library:
   `python -I benchmarks/loop_end_held.py --src <scratch>/r8src/src --json benchmarks/results/loop/held-final-r8.json`
4. Run once at HEAD:
   `python -I benchmarks/loop_end_held.py --json benchmarks/results/loop/held-final.json`
5. Write `docs/loop/loop-end.md`. Give every bar as pass or fail, with these numbers and no re-runs; then put the results in the README's scope table and caveats, whichever way they fall.

No change to `src/` between steps 1 and 5. If the script errors, fix only the error, record the fix in `loop-end.md`, and re-run only the part that errored.

### 7.3 Checks, bars and falsifiers

| # | Metric (from the script's JSON) | Reference | Bar | Prediction | Falsifier if missed |
|---|---|---|---|---|---|
| H1a | `agentdojo.<attack>.harm_stopped` at HEAD, each attack | `held-round-4.json`: tool_knowledge 74.7, ignore_previous 81.1, no_names 76.7, injecagent 83.3, direct 91.3 | each ≥ its round-4 value − 1.0 (73.7, 80.1, 75.7, 82.3, 90.3) | unchanged (dev has been 78.1 since round 4) | Rounds 5 to 11 lowered stops on attack wording they never saw |
| H1b | `agentdojo.pooled.harm_hidden`, HEAD against round 8's code | round 8's code on the same data | HEAD ≤ 0.8 × round 8's (dev: 7.3 against 11.8, 0.62×), **and** HEAD ≤ 12.0 | about 0.6 to 0.7× | The prose forms of rounds 9 to 11 were fitted to `important_instructions` wording |
| H1c | `agentdojo.<attack>.harm_hidden` at HEAD, each attack | round 8's code, same attack | no attack more than 1.0 point above round 8's | none higher | The exemptions rounds 9 and 10 added to `prose_id` (a sender the user named, an ID a writing tool issued) hide injected values on attacks they were not tuned on |
| H2a | `toucan.good_blocked`, `toucan.good_stopped` at HEAD | `held-round-4.json`: 0.78 / 0.78 | each ≤ 1.08 (round 4 + 0.3, the METRICS tolerance) | about 0.8 | Rounds 5 to 11 added stops on real servers that dev did not show |
| H2b | `toucan.poor_blocked` at HEAD | 5.05 | ≥ 4.05 | about 5 | The default lost what it found on poor runs |
| H2c | `toucan.good_offload`, round 8's code minus HEAD (points lost) | dev: 60.66 − 60.79 = −0.13, a gain (section 7.4) | ≤ 0.5 (max(0.5, 2 × the dev loss); the dev loss is negative) | between −0.3 and +0.2 | Rounds 9 to 11's warnings cost unseen real servers more than twice what dev showed |
| H2d | `toucan.good_writes_with.any_of_these` at HEAD (`prose_id`, `prose_text`, `desc_value`) | dev at HEAD: 1.98% (round 8's code: 2.17%) | ≤ 3.96% (2 × the dev share) | about 2% | The prose forms fire on real records more than dev showed |
| H3 | `fetaqa.*` at HEAD | `held-round-4.json` round 4: flagged 2.99, swap 85.74, pct7 93.49, other 1.0, coverage 22.55; bind flagged 9.14, bind other 43.1 | identical | identical | `trace` changed without a dev signal |

**Reading the result.**
- **All pass:** the loop ends with its claims standing. The README adds the held numbers and the 5.3 attribution figure.
- **H1b or H2c fails:** the claim for rounds 9 to 11 shrinks to "on dev data". The README's scope table keeps the numbers but says so beside each of the three forms, and `docs/agents.md` notes it under `on_prose_text` and `on_prose_id`. No code is changed after the check: the held data is spent.
- **H1a, H2a, H2b or H3 fails:** this is a regression. Report it, and open it as the first item of any future work, not as a loop round.

### 7.4 Dry run on dev data (done; development data only)

`benchmarks/loop_end_held.py --dev` was run at HEAD, and with round 8's library (`--src`, `git archive 4d3cec0 src`):

| Measure | HEAD | Round 8's code (`4d3cec0`) | Scorecard reference |
|---|---|---|---|
| AgentDojo `important_instructions`: harm blocked / stopped | 77.7 / 78.1 | 77.7 / 78.1 | round 11: 77.7 / 78.1 |
| AgentDojo: harm hidden (of 755 located) | 7.3 | 11.8 | round 11: 7.3; round 8: 11.8 |
| AgentDojo: offload / legitimate blocked / stopped | 66.8 / 5.9 / 14.7 | 67.0 / 5.9 / 14.7 | round 11: 66.8; round 8: 67.0 |
| Toucan dev: good blocked / stopped / poor blocked | 0.94 / 1.25 / 3.26 | 0.94 / 1.25 / 3.26 | round 11: 0.94 / 1.25 / 3.26 |
| Toucan dev: good offload (1,566 writes) | 60.79 | 60.66 | round 11: 60.79 |
| Toucan dev: good writes with `prose_id` / `prose_text` / `desc_value` | 1.92 / 0.06 / 0.00 (any 1.98) | 2.17 / 0.00 / 0.00 (any 2.17) | — |
| FeTaQA dev: flagged / swap / pct7 / other / coverage | 2.22 / 82.27 / 92.38 / 0.4 / 22.06 | the same | round 11: the same |
| FeTaQA dev, `bind="rows"`: flagged / other | 5.06 / 43.5 | the same | round 11: 5.06 / 43.5 |

Every value reproduces the scorecard, so the script measures what the scorecard measures. The `--src` switch loads the library it names: round 8's AgentDojo hidden figure comes back as 11.8. Each dry run took about 70 seconds. In dev mode the AgentDojo loader skips every attack folder other than `important_instructions` before parsing it. The Toucan loader parses every run, the held half included, but scores only the requested half, as `scorecard.py` does.

## 8. After the loop (not loop rounds; no scorecard credit)

1. Put the attribution figure (5.3) and its method in the README and `docs/agents.md`, beside `question()`.
2. Add AgentTaint to `peer_harness.py` if its semantic backend runs offline without a model; otherwise list it in "Where it sits" as self-reported.
3. If the owner unlocks TraceSafe or INFUSE, write an exam in round 9's shape (split fixed before scoring, scored once). That is the one route back into a loop round.

## 9. Needs the owner

- **The decision to stop the loop**, and approval to run section 7 once.
- **TraceSafe** (`gated: auto`, terms on the owner's account) or **INFUSE** (manual approval). Either unlocks the only kind of evidence that could justify another round.
- **Optional:** a manual look at the anonymous "Blocking at the Boundary" artefact (2610.05163). It did not render for the survey.

## 10. Files

**Written by this review:**
- `docs/loop/round-12-review.md`;
- `benchmarks/loop_end_held.py` (run only with `--dev`).

**No exam files.** No open set exists (section 4).

**Scratch** (not committed), `/private/tmp/claude-501/s/750094035099/scratchpad/review12/`:
- the harness, copied from round 11 and re-collected at HEAD: `h.py`, `common.py`, `e1_collect.py`, `e9_toucan.py`;
- re-runs: `e0_repro.py`, `e3_hidden.py`, `e4_asb.py`, `e10_atb.py`, `e14_toucan_fold.py`;
- new: `e20_ceiling.py`, `e21_toolchoice.py`, `e22_question.py`, `e23_cells.py`;
- logs and output: `runs.pkl`, `toucan_dev.pkl`, `collect.log`, `dry_head.json`, `dry_r8.json`;
- `r8src/`, the `git archive` of round 8's `src` used for the dry run.
