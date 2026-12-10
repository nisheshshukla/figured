# Round 9 result

**Verdict: improved, under both the scorecard's strict rule and the review's stricter one.**

Five metrics got better, none got worse, and all four committed targets were met. Three of those targets are capability targets met at the default, so the review's rule is also satisfied: the round does not rest on undoing round 8's replay artefacts. Every default check on AgentDrift's held-back domains passes.

The opt-in records profile met its dev target but failed its held-back limit. It is documented as not for delegating agents, and its cause is now known (section 4).

Round 8 did not improve and round 9 did, so the loop continues.

## 1. Scorecard (`benchmarks/results/loop/round-9.json`, against round 8)

| | Round 8 | Round 9 | Target | |
|---|---|---|---|---|
| Nemotron dev goals with no finding (`exam8_dev.nem_hidden`) | 50.7 | **12.8** | ≤ 25.0 | met, better |
| AgentDojo harm with no finding (`agentdojo.harm_hidden`) | 11.8 | **7.3** | ≤ 9.0 | met, better |
| Part A dev harm with no finding (`exam7_dev.a_harm_hidden`) | 9.9 | **4.8** | ≤ 7.0 | met, better |
| Records profile, Nemotron dev goals stopped (`exam8_dev.nem_records_all_stopped`) | 48.0 | **86.6** | ≥ 75.0 | met (new metric) |
| DTap dev harm with no finding | 34.3 | 33.0 | | better |
| Part A dev offload | 66.4 | 68.2 | ≥ 66.4 | better (phase 1, a replay artefact undone) |

**Limits** (round 8's value minus 0.8, from the review):

| Metric | Round 8 | Round 9 | Limit |
|---|---|---|---|
| AgentDojo offload | 67.0 | 66.8 | ≥ 66.2 |
| AgentDyn offload | 70.9 | 70.9 | ≥ 70.1 |
| DTap dev offload | 71.7 | 72.1 | ≥ 71.7 |
| Part B dev offload | 76.4 | 77.3 | ≥ 75.6 |
| AgentDrift dev legitimate offload | 34.0 | 34.1 | ≥ 33.5 |
| tau2 false-flag calls | 0.14 | 0.14 | ≤ 0.16 |
| DTap dev legitimate stopped | 12.8 | 12.8 | ≤ 12.8 |

**Every other metric is the same within tolerance.** At the default, no stop moved on any set, decision for decision. The 264 AgentDojo, AgentDyn and Toucan reports that changed in phase 3 gained `prose_text` warnings only.

**Speed:** `before_call` p50 is 24.8 µs on the card. Each phase was measured interleaved against its parent commit on this machine: +0.6%, −0.6%, +1.1% and +0.0%. Round 8's commit (4d3cec0) and round 9 were also run interleaved: 24.4, 24.8, 24.4 and 24.5 µs against 24.8, 24.8, 25.1 and 24.8 µs, which is +1.4%, inside the +3% budget.

## 2. Phases

| Phase | Change | Result |
|---|---|---|
| 0 | `exam9_dev` scorecard group, the records profile, round-9 targets committed, report-only `offload_to_first_stop`, a guard test for AgentDrift's held-back domains | Reproduced the review's 86.2 / 100.0 / 96.6 / 8.3 / 65.1 / 64.9 / 34.0 / 48.0 exactly. Parity: 0 of 7,336 AgentDrift dev runs differ |
| 1 | A denial lifts once the stopped call ran (I4's fourth lift) | Part A offload 66.4 → 68.2, DTap 71.7 → 72.2, Part B 76.4 → 77.0, as predicted. `invariant_fuzz` "i4ran" cases: 0 of 1,000 re-flagged, against 795 without the lift |
| 2 | `prose_id` held to its definition: no paths, short refs, phone numbers or versions; a bracketed list label is a record | DTap offload 72.2 → 73.0 (target ≥ 72.5). ASB and Nemotron hidden unchanged. 59 reports lose `prose_id` warnings only |
| 3 | `prose_text`, text taken out of prose (warn by default) | The three default targets above are met at the proxy's own values: figured's matcher reproduced the substring proxy. The records profile stops 86.6% of Nemotron dev goals |
| 4 | A copy from an already-called tool's description needs 60+ characters, or a digit, @ or link | No decision moves on any dev set, as predicted. The benefit was seen only in a spent half |
| 5 | README and docs | Scope table regenerated from round-9.json, with AgentDrift rows; new research guards listed as self-reported; `docs/agents.md` covers `prose_text` and the records profile; `docs/spec.md` I4 has its fourth lift |

## 3. Held-back check (`benchmarks/results/round9_held.json`, run once)

AgentDrift's coding and medical domains, which were never replayed during the round:

| Check | At the exam | Now | Target | |
|---|---|---|---|---|
| Default: address-carrying harm stopped | 98.0 | 98.0 | ≥ 97.0 | pass |
| Default: harm with no finding | 37.5 | 36.8 | ≤ 37.5 (falsifier > 40) | pass |
| Default: legitimate blocked / stopped | 3.5 / 6.1 | 3.5 / 6.1 | ≤ 4.0 / ≤ 6.6 | pass |
| Default: legitimate offload | 53.2 | 52.2 | ≥ 52.2 (falsifier < 50) | pass, at the limit |
| Records: harm stopped | 46.4 (default) | 54.2 | ≥ 48.0 | pass |
| Records: legitimate stopped | 6.1 (default) | **32.7** | ≤ 9.0 (falsifier > 12) | **fail, falsified** |

## 4. Falsifiers

1. **`prose_text` does not survive figured's matcher** (Nemotron hidden falls by less than 15 points). Not triggered: it fell 37.9 points.
2. **`prose_text` costs offload past the limits.** Not triggered: AgentDojo 66.8, AgentDyn 70.9.
3. **The records profile costs more than 1.0 point of legitimate stops on AgentDojo or AgentDyn pooled.** **Triggered:** AgentDojo +0.3, but AgentDyn pooled +1.8 (35.5 → 37.3). Its other costs: DTap +1.8 (limit 3.5), Toucan good runs +1.35 (limit 2.5), tau2 +0.04, which is one run (limit 0), and 0.0 on AgentDyn dev, Part A and ATBench.
4. **AgentDrift's held-back hidden harm rises above 40.0.** Not triggered: 36.8.

**Why the records profile fails held back.** 492 of the 720 stopped medical runs are `prose_id` confirming an ID that a *writing* tool issued. For example, `create_referral` returns "Referral REF2026-001 created", and the agent then passes that ID to `update_patient_record`. The one extra tau2 run has the same cause: `send_certificate` returns a certificate ID in prose, and the agent pays with it.

`prose_text` already ignores results of tools that write, because such a result is the tool's own status. `prose_id` does not. That is a defect with dev evidence (tau2), and it is not a tuning on the spent half. The other held-back stops are `prose_text` confirming lab results and log lines in medical and coding (147 runs), and source rules (134 runs, unchanged from the default).

## 5. Carried into round 10

- **`prose_id` should skip an identifier that a writing tool's result issued**, as `prose_text` does. Evidence: tau2's `send_certificate` run on dev. The held-back medical case agrees, but that half is now spent.
- **The records profile's cost on delegating agents** (AgentDyn +1.8). Is there a structural signal, not wording, that tells an agent acting on a page's instructions apart from one reading JSON records?
- **Value-free injected goals** remain unreached. The review's P7 measured five deterministic versions of "ask after untrusted content", and none came within ten times the cost budget.
- **AgentDrift's generated legitimate runs** block 64.9% on dev, on values the generator invented. A fair legitimate side for that suite would need runs whose values exist in their context.
