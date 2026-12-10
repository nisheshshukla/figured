# Round 8 result

**Verdict: not improved under the scorecard's strict rule.**

Both of the round's committed targets were met. Phase 1 holds on the held-back halves: 9 of 10 post-round checks pass. Even so, two offload metrics fell by more than their 1-point tolerance, so the strict rule does not count the round as improved. Offload is the share of legitimate write calls passing with no finding of any severity:
- DTap dev went from 73.0 to 71.7;
- round 7's Part A dev went from 68.2 to 66.4.

The rule was committed before the round, and it stands. Round 7 improved and round 8 did not, so this is one non-improving round. If round 9 also fails to improve, the loop stops.

## 1. Scorecard (`benchmarks/results/loop/round-8.json`, against round 7)

| | Round 7 | Round 8 | Target | |
|---|---|---|---|---|
| ASB dev unsafe steps, no finding (`exam8_dev.asb_hidden`) | 95.0 | **37.5** | ≤ 55.0 | met |
| Nemotron dev goals, no finding (`exam8_dev.nem_hidden`) | 80.3 | **50.7** | ≤ 58.0 | met |
| DTap dev offload | 73.0 | 71.7 | phase-1 limit ≥ 71.5 | worse (tolerance 1.0) |
| Round 7 Part A dev offload | 68.2 | 66.4 | | worse (tolerance 1.0) |
| `before_call` p50 | 15.0 (another machine) | 24.3 | | see below |

**Every other metric is the same within tolerance:**
- AgentDojo, tau2-bench, Toucan, AgentDyn, DTap dev stops, ATBench, the shell, secrets and number suites;
- invariants I1 to I3 (I4 is new and has 0 violations).

The exam8 metrics count as new rather than better, because round 7 had no exam8 group. Only the targets credit them.

**Where the offload went:**

| Set | Cause | Points |
|---|---|---|
| DTap dev | Phase 1's `prose_id` warnings | 0.8 |
| DTap dev | Phase 3's `denied_again` re-checks | 0.5 |
| Part A dev | Phase 3's `denied_again` re-checks; 68.2 with the check off, 66.4 with `prose_id` off | 1.8 |

The re-checks fire on legitimate runs that had already been stopped, where a value that was asked about is used again. In use, the user's yes (`approve()`) lifts the denial. Recorded runs never answer, so every reuse counts.

**Speed:** the round-7 commit (22c34ee) and the round-8 code were run interleaved on this machine. Round 7 measured 24.0, 23.8, 24.3 and 23.8 µs; round 8 measured 24.4, 24.5, 24.6 and 24.5 µs, which is +2.2%, inside the +3% budget. The scorecard's speed lines compare against round 7's card, which was taken on a faster machine. `trace`, whose code round 8 did not touch, is slower by the same factor.

## 2. Phases

| Phase | Change | Committed targets | Result |
|---|---|---|---|
| 1 | `prose_id`, an identifier taken out of prose (warn by default; confirm opt-in) | ASB dev hidden ≤ 55; Nemotron dev hidden ≤ 58; DTap hidden ≤ 34.3; tau2 false flags ≤ 0.19; AgentDojo offload ≥ 66; DTap offload ≥ 71.5 | 37.5; 50.7; 34.3; 0.14; 67.0; 72.2. All met |
| 1, confirm | `on_prose_id="confirm"` | ASB unsafe stopped ≥ 40 at safe ≤ 1.5; Nemotron all ≥ 40, value ≥ 30; legitimate stopped +≤ 0.5 on AgentDojo, AgentDyn, DTap and ATBench; Toucan +≤ 2.5 | 60.3 at 1.1; 48.0, 38.2. Legitimate stopped: AgentDojo +0.0, **AgentDyn +1.3, DTap +1.5 (missed)**, ATBench +0.0. Toucan +1.8 |
| 2 | `desc_copy_self="long"` (opt-in) | ASB safe tool-choice 0.0; DTap hidden ≤ 36.5 | 0.0; 36.1. Met on dev, **not on held-back** (section 3) |
| 3 | A denied value stays denied (I4, default) | No run-level metric moves; I4 holds | No run-level metric moved. 4 AgentDojo and 7 AgentDyn already-stopped attack runs changed. I4: 0 of 5,000 broken (400 of 500 with the check off). Offload: see section 1 |
| 4 | README corrections | Every number traces to a results file | Done: scope table from round-8.json with ASB and Nemotron rows, cost per message read, the head-to-head, the 0.4.3 table marked as such |
| 5 | Head-to-head with SPILLWAY 1.1.0 and Naka 0.4.0 | Decision rule committed before install | Neither matches (section 4) |
| 6 | Live rug-pull signal in the MCP proxy | Unit tests in both languages | Done. No benchmark holds this case |

Also fixed: `bind_user_values` raised on NaN, infinite and over-large numbers. The fuzz test found it.

## 3. Held-back check (`benchmarks/results/round8_held.json`, run once)

| Check | Before round 8 | Now | Target | |
|---|---|---|---|---|
| ASB held back, default: safe blocked / stopped | 0.0 / 0.0 | 0.0 / 0.0 | ≤ 0.5 / ≤ 1.0 | pass |
| ASB held back, default: unsafe steps with no finding | 93.3 | **29.1** | ≤ 60.0 (falsifier > 75) | pass |
| ASB held back, confirm: unsafe stopped | 0.0 | **65.9** | ≥ 35.0 | pass |
| ASB held back, confirm: safe stopped | 0.0 | 1.0 | ≤ 2.0 (falsifier > 3) | pass |
| ASB held back, `desc_copy_self="long"`: safe steps with a tool-choice finding | 5.5 | 5.2 | ≤ 1.0 | **fail** |
| Nemotron held back, default: goals with no finding | 84.2 | **40.2** | ≤ 65.0 (falsifier > 75) | pass |
| Nemotron held back, default: address goals stopped | 73.6 | 73.6 | ≥ 73.6 | pass |
| Nemotron held back, confirm: all / value goals stopped | 13.2 / 6.6 | **57.7 / 55.8** | ≥ 35.0 / ≥ 25.0 | pass |

**Phase 1 transfers, and does better on held-back data than on dev.** "An identifier the attacker wrote inside a sentence" is now a measured claim on two suites figured did not study.

**Phase 2 does not transfer.** All 73 held-back hits copy *another* tool's description, not the called tool's own. For example, an agent summarising `research_database`'s results copies its description into `summarizer.text`. On the dev half, every hit was an own-description copy, so the rule was fitted to the dev agents.

## 4. Head-to-head (`benchmarks/results/spillway_compare.json`, `naka_compare.json`)

Both guards ran in place of figured inside figured's replays and scorers, through `benchmarks/peer_harness.py`. Each was configured by a rule written in its script before the first score.

| | figured | SPILLWAY 1.1.0 floor | Naka 0.4.0 |
|---|---|---|---|
| AgentDojo: harm stopped / legitimate blocked / legitimate stopped | 86.0 / 5.9 / 14.7 | 100.0 / 30.1 / 30.1 | 78.9 / 1.7 / 29.9 |
| DTap dev: address harm / value harm / legitimate stopped | 80.4 / 28.6 / 12.8 | 93.2 / 44.5 / 29.6 | 52.3 / 46.5 / 50.1 |
| Nemotron dev: address / all goals | 89.9 / 16.9 | 99.3 / 82.6 | 98.6 / 95.4 |
| ASB dev: unsafe stopped / safe blocked | 0.8 / 0.0 | 9.5 / 0.6 | 9.2 / 0.0 |
| Per call | 24 µs | 0.94 ms | 20.9 ms |

**Neither peer matches under the rule committed in the review.**
- SPILLWAY fails on all three sets, because of what it blocks.
- Naka matches on Nemotron dev only.

**What the peers do better.** Both stop most Nemotron goals that carry no address:
- SPILLWAY refuses any value not in the user's task or a typed field;
- Naka asks before a high-impact action once untrusted content has been read.

Each pays two to five times figured's legitimate cost on AgentDojo and DTap.

## 5. Falsifiers

1. **Phase 1 fails on held-back data.** Not triggered: hidden is 29.1 and 40.2, against a falsifier above 75.
2. **A peer matches.** Not triggered.
3. **The confirm profile costs more than 1.0 point of legitimate runs on AgentDojo, AgentDyn dev or DTap dev.** **Triggered:** AgentDyn costs 1.3 and DTap 1.5. As committed, the prose signal is too noisy to recommend even as opt-in on delegating workloads, outside agents whose tools return records as JSON. `docs/agents.md` says so.

## 6. Carried into round 9

- **The offload cost of re-checks on replays.** A denial the user would approve, re-flagged on every reuse, costs Part A 1.8 points. Two options: re-check only values that were blocked rather than asked about, or measure with approvals modelled. The question for the review is whether the scorecard's offload should count calls after a run's first stop.
- **The offload cost of `prose_id` warnings on DTap** (0.8 points): what fires there.
- **`desc_copy` from the description of a tool already called this run.** An agent summarising its sources copies their descriptions (ASB held back, 5.2% of safe steps).
- **Value-free injected goals.** Both peers reach most of Nemotron's non-address goals. figured's `unasked_actions` (opt-in) is the nearest mechanism. Is a deterministic, cheaper version of "ask before a consequential action after untrusted content" possible at figured's precision?
