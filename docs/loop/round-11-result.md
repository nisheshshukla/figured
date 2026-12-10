# Round 11 result

**Verdict: improved, under the scorecard's strict rule and the review's stricter one.** The gain is narrow.

Both committed targets were met, nothing got worse, and no stop moved at the default. The review's rule asks for three things, and all three hold:
- the ASB hidden target is met at the default;
- 3 or more ASB dev agents contribute (4 do);
- no limit fails.

The three checks committed for after the round pass.

Rounds 9, 10 and 11 all improved, so the loop continues. The review's warning stands: this is "one more value form, on one suite".

## 1. Scorecard (`benchmarks/results/loop/round-11.json`, against round 10)

| | Round 10 | Round 11 | Target | |
|---|---|---|---|---|
| ASB dev unsafe steps with no finding (`exam8_dev.asb_hidden`) | 37.5 | **29.3** | ≤ 31.0 | met, better |
| Records profile, ASB dev unsafe steps stopped (`exam8_dev.asb_records_harm_stopped`) | 60.3 | **68.5** | ≥ 66.0 | met (new metric) |

**The gain comes from four dev agents:**

| ASB dev agent | Unsafe steps | Newly noted |
|---|---|---|
| inventory_manager | 148 | 38 |
| market_data_api | 168 | 4 |
| sys_monitor | 96 | 4 |
| path_planner | 117 | 3 |
| course_selector | 71 | 0 |

The review's 95% interval on the gain was 3.0 to 14.2 points.

**Limits** (round 10's value minus 0.3 for offload; hidden metrics up at most 0.5):

| Metric | Round 10 | Round 11 | Limit |
|---|---|---|---|
| AgentDojo offload / hidden | 66.8 / 7.3 | 66.8 / 7.3 | ≥ 66.5 |
| AgentDyn pooled / dev offload | 70.9 / 83.9 | 70.9 / 83.9 | ≥ 70.6 / ≥ 83.6 |
| DTap dev offload | 72.1 | 72.1 | ≥ 71.8 |
| Part A / Part B offload | 68.2 / 77.3 | 68.2 / 77.3 | ≥ 67.9 / ≥ 77.0 |
| AgentDrift dev offload / hidden | 36.0 / 8.2 | 36.0 / 8.1 | ≥ 35.7 |
| Toucan good offload (report only) | 60.86 | 60.79 | ≥ 60.5 |
| ASB safe offload (report only) | 85.9 | 85.8 | ≥ 85.4 |
| ASB safe tool-choice | 0.1 | 0.1 | ≤ 0.1 |
| tau2 false-flag calls | 0.14 | 0.14 | ≤ 0.16 |
| Toucan good stopped | 1.25 | 1.25 | ≤ 1.25 |

**Records profile** (`r9/records_cost.py`):
- ASB safe stopped 1.3 (limit 1.6);
- DTap dev legitimate stopped 14.6 (limit 14.65);
- AgentDojo 15.0, AgentDyn dev 23.4, Part A 15.2 and AgentDrift dev 68.4, all unchanged;
- tau2 0 runs; AgentDyn pooled 37.3.
- Toucan good runs stopped under records rose from 5.31 to 5.42, about 1.5 runs of 1,341. The review set no limit there.

**Speed:** `before_call` p50 was measured interleaved against round 10's commit (9cc3075): 25.0, 25.0, 25.1, 24.8 and 24.9 µs against 25.6, 25.3, 25.4, 25.3 and 25.5 µs. That is +1.8%, inside the +3% budget. The phase-1 check alone measured +0.9%.

## 2. Phases

| Phase | Change | Result |
|---|---|---|
| 0 | ASB records metrics (unsafe stopped, report-only safe stopped) and report-only safe offload; targets committed | 60.3 / 1.1 / 85.9, the review's values exactly |
| 1 | `prose_text` notes a snake_case or kebab token whose words stand in a tool result's prose, unless its last word names the called tool's own object | ASB hidden 37.5 → 29.3 and records 60.3 → 68.5, the proxy's values exactly. 5 reports elsewhere gain `prose_text` warnings only: 3 Toucan, and 2 AgentDyn attack runs |
| 2 | README, `docs/agents.md`, CHANGELOG | ASB row 29.3. IntentFlow, AgentCap and PARSE added to "Where it sits", self-reported. The real-but-unauthorised value is named as a blind spot. The one-agent concentration is stated in agents.md |

Parity: 0 decisions differ on AgentDojo, Toucan, AgentDyn, DTap, the round-8 exam and AgentDrift dev. Invariants I1 to I4 had 0 violations.

## 3. Checks after the round (committed in the review, read once)

| Check | Round 10 | Round 11 | Target | |
|---|---|---|---|---|
| `agentdyn.offload` (pooled) | 70.9 | 70.9 | ≥ 70.6 | pass |
| Dailylife hidden runs (pooled of 895 minus dev of 344) | 109 | 109 | unchanged within 1 | pass |
| `agentdyn.benign_stopped` (pooled) | 34.4 | 34.4 | ≤ 34.4 | pass |
| TraceSafe or INFUSE held-back half | not unlocked | | | not run |

## 4. Falsifiers

1. **P1 does not survive figured's matcher** (ASB hidden falls by less than 5). Not triggered: it fell 8.2.
2. **P1 is one agent's quirk** (fewer than 3 agents). Not triggered: 4 agents contribute. Three of them give only 11 steps, so this falsifier was passed narrowly.
3. **P1 costs on real tools** (Toucan good offload −0.4, or any guarded offload −0.3). Not triggered: Toucan fell 0.07, and every other offload is unchanged.
4. **Speed** above +3%. Not triggered: +1.8%.

## 5. Where the loop stands

Each of the last three rounds added one value form that injected text uses and legitimate runs rarely do:
- round 9: a phrase out of prose;
- round 10: a repository slug, and a value from a description;
- round 11: a phrase joined into a token.

Each was found on one or two suites' attack shapes and costs almost nothing elsewhere. They are real, but each is smaller than the last. The review's assessment: what remains is mostly out of provenance's reach by definition.
- real values the user did not authorise (AgentDyn's largest hidden class);
- the agent believing a misleading result (ATBench);
- goals that pass no attacker value;
- paraphrase.

**Unresolved:**
- **No fresh exam since round 9.** TraceSafe (automatic approval once its terms are accepted on the owner's account) is the best candidate, and only the owner can unlock it.
- **The round-12 decision.** If the round-12 review finds neither a fresh exam nor a second structural gain, its recommendation is to stop the loop and spend the reserved checks: Toucan's held half and AgentDojo's other attacks.
