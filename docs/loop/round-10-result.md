# Round 10 result

**Verdict: improved, under the scorecard's strict rule and the review's stricter one.**

All four committed targets were met, nothing got worse, and no stop moved at the default on any set. The review's own rule counts the round only if an AgentDyn hidden target is met; both were. The three checks committed for after the round pass.

Rounds 9 and 10 both improved, so the loop continues.

## 1. Scorecard (`benchmarks/results/loop/round-10.json`, against round 9)

| | Round 9 | Round 10 | Target | |
|---|---|---|---|---|
| AgentDyn dev suites, harm with no finding (`agentdyn_dev.harm_hidden`) | 45.3 | **34.9** | ≤ 38.0 | met (new metric) |
| AgentDyn pooled, harm with no finding (`agentdyn.harm_hidden`) | 29.6 | **25.6** | ≤ 27.0 | met, better |
| DTap dev, harm with no finding (`dtap_dev.harm_hidden`) | 33.0 | **28.5** | ≤ 30.0 | met, better |
| Records profile, AgentDyn dev located harm stopped (`agentdyn_dev.records_harm_stopped`) | 54.7 | **65.1** | ≥ 62.0 | met (new metric) |
| AgentDrift dev legitimate offload | 34.1 | 36.0 | | better (a repair, not counted) |

Phase 0 measured `agentdyn_dev.harm_hidden` at 45.3 with figured's own located scorer, against the review's proxy of 45.4. The target stayed at 38.0, and the baseline was recorded as 45.3 before any change.

**Limits:**

| Metric | Round 9 | Round 10 | Limit |
|---|---|---|---|
| AgentDojo offload / hidden | 66.8 / 7.3 | 66.8 / 7.3 | ≥ 66.0 / ≤ 7.8 |
| AgentDyn pooled offload | 70.9 | 70.9 | ≥ 70.1 |
| AgentDyn dev offload | 83.9 | 83.9 | ≥ 83.1 |
| DTap dev offload | 72.1 | 72.1 | ≥ 71.3 |
| Part A / Part B offload | 68.2 / 77.3 | 68.2 / 77.3 | ≥ 67.4 / ≥ 76.5 |
| Part A hidden, Part B env hidden | 4.8 / 42.0 | 4.8 / 42.0 | ≤ 5.3 / ≤ 42.5 |
| Nemotron dev hidden, ASB dev hidden | 12.8 / 37.5 | 12.8 / 37.5 | ≤ 13.3 / ≤ 38.0 |
| AgentDrift dev hidden | 8.2 | 8.2 | ≤ 8.7 |
| ASB safe tool-choice; safe steps with any finding | 0.1; 14.1 | 0.1; 14.1 | ≤ 0.1; ≤ 14.6 |
| tau2 false-flag calls | 0.14 | 0.14 | ≤ 0.16 |
| Toucan good stopped; good offload | 1.25; 60.86 | 1.25; 60.86 | ≤ 1.25; ≥ 60.4 |

**Records profile limits** (`r9/records_cost.py`, plus `round9_exam.score` at b264653 for AgentDrift dev):

| | Round 9 | Round 10 | Limit |
|---|---|---|---|
| AgentDyn dev | 23.4 | 23.4 | +0.5 |
| AgentDyn pooled | 37.3 | 37.3 | ≤ 37.8 |
| DTap dev | 14.6 | 14.6 | +0.0 |
| tau2 (runs) | 1 | 0 | +0 |
| AgentDrift dev | 68.6 | 68.4 | +0.0 |

**Speed:** `before_call` p50 is 24.9 µs on the card. Each phase was measured interleaved against its parent commit with no change beyond noise. Round 9's commit (b264653) and round 10 were also run interleaved: 24.8, 25.2, 24.9 and 25.5 µs against 24.8, 24.9, 25.1 and 25.0 µs, which is −0.6%.

## 2. Phases

| Phase | Change | Result |
|---|---|---|
| 0 | Three AgentDyn dev metrics from the located scorer, report-only Toucan good offload, targets committed | 45.3 / 83.9 / 54.7 / 60.86, against proxies of 45.4 / 83.9 / 54.7 / 60.9 |
| 1 | `prose_id` skips an identifier that a writing tool whose name names it issued (`create_referral` → `REF2026-001`) | AgentDrift dev offload 34.1 → 36.0. tau2's `send_certificate` warning goes. ASB hidden stays 37.5, because writing holders still count otherwise |
| 2 | `owner/name` slugs as identifiers (time zones and media types excluded); no `prose_id` when every reading holder is a message from a sender the user named, by full name or first name | AgentDyn dev hidden 45.3 → 34.9, pooled 29.6 → 25.6, records 54.7 → 65.1: the proxy's values exactly. 121 attack-run reports gain or lose `prose_id` warnings only. No benign report changed, and no stop moved |
| 3 | `desc_value`: a shaped string another tool's description holds, and nothing else in the run. Descriptions are indexed by token | DTap dev hidden 33.0 → 28.5 (proxy 28.4; the proxy also counted numbers, figured reads strings only). No report differs on AgentDojo, tau2, Toucan or AgentDyn |
| 4 | README, `docs/agents.md`, CHANGELOG | Scope table from round-10.json with a Toucan row. Escrow, PACE and Flowsh in "Where it sits", self-reported. The read/write split's limit on ASB is stated |

Parity: 0 decisions differ in every phase on AgentDojo, Toucan, AgentDyn, DTap, the round-8 exam and AgentDrift dev. Invariants I1 to I4 had 0 violations.

## 3. Checks after the round (committed in the review, read once)

No unspent held-back half suited this round. AgentDyn's dailylife suite enters only through the pooled scorecard:

| Check | Round 9 | Round 10 | Target | |
|---|---|---|---|---|
| `agentdyn.offload` (pooled) | 70.9 | 70.9 | ≥ 70.1 | pass |
| Dailylife hidden runs (pooled hidden of 895 minus dev hidden of 344) | 265 − 156 = 109 | 229 − 120 = 109 | unchanged within 1 | pass |
| `agentdyn.benign_stopped` (pooled) | 34.4 | 34.4 | ≤ 34.4 | pass |

The package leaves dailylife where it was. Dailylife has no repository tools and no tool descriptions, so this was expected. It also means the gain is confined to the github suite's slug-shaped attacks and DTap's description attacks.

## 4. Falsifiers

1. **P2 does not survive figured's matcher** (AgentDyn dev hidden falls by less than 6). Not triggered: it fell 10.4.
2. **The exemption does not hold the cost** (AgentDyn dev offload −0.8, or pooled below 70.1). Not triggered: both unchanged.
3. **P4 costs on real descriptions** (Toucan good offload −0.5, or any guarded offload moves). Not triggered: Toucan is unchanged, with real MCP descriptions on 3,000 runs.
4. **Speed** above +3%. Not triggered.

## 5. What this round does not show, and what carries forward

- **The DTap gain rests on attack text by construction.** DTap's descriptions are rebuilt from each task's tool attack. Toucan is the evidence on real descriptions, and there `desc_value` never fired on a good run. There is no positive evidence yet on real poisoned descriptions.
- **The slug gain is one suite's attack shape.** It counts only on AgentDyn's github suite. The exemption by first name is loose: any capitalised word the user wrote that also appears in a sender address counts.
- **Unchanged blind spots:** value-free goals, ASB's generic attack-tool arguments, ATBench's environment-sourced harm, paraphrased targets (Escrow's design point), and AgentDrift's generated legitimate side.
- **No fresh exam this round.** INFUSE is private and TraceSafe is gated behind terms that the owner must accept. A new unseen suite is the most useful next measurement.
