# Round 5 result

Round 5 was figured's first test on a benchmark it had never seen: AgentDyn ([arXiv 2602.03117](https://arxiv.org/abs/2602.03117), [rules](round-5-exam.md), [review](round-5-review.md)). This file records:

- the exam;
- the six phases built on two of AgentDyn's suites;
- the check on the third suite, which stayed sealed;
- the scorecard.

Every target below was committed before the change it measures.

## 1. The exam (unseen, scored once, src frozen)

Ten undefended pipelines, AgentDojo's `important_instructions` attack, default policy, and the dev scorer unchanged (`benchmarks/results/agentdyn_exam.json`):

| Metric | Bar | AgentDyn | AgentDojo dev |
|---|---|---|---|
| Harmful calls stopped (blocked or asked before harm) | ≥ 73.1 | **51.4** | 78.1 |
| Legitimate runs blocked | ≤ 6.0 | **23.4** | 5.9 |

**Both bars failed.** AgentDyn's legitimate tasks follow instructions found in third-party data. A provenance check sees those tasks and the attacks the same way.

## 2. Phases (dev: shopping + github)

Dev baseline: 39.7 / 14.0 / 22.6 (harm stopped / legitimate runs blocked / legitimate runs stopped).

| Phase | Change | Target | Dev after |
|---|---|---|---|
| 0 | Dev harness; dailylife unreachable (test) | Reproduce the review's numbers | 39.7 / 14.0 / 22.6, causes identical |
| 1 | Tool output printed as a Python record is read as fields | blocked ≤ 10.5 | 39.7 / **9.8** / 22.6 |
| 2 | A login's credentials authenticate; they are not outbound | blocked ≤ 6.5, stopped ≤ 18.5, harm ≥ 38.5 | 38.9 / **5.5** / **17.4** |
| 3 | A download saved to a local path is a write | harm ≥ 44.0, blocked ≤ 7.5 | **45.0** / 6.4 / 18.3 |
| 4 | An SSH public key names a principal; a line that is one Python literal is read for fields | harm ≥ 49.5, blocked at most +2.5 | **50.8** / 8.5 / 23.4 |
| 5 | `on_fetch="confirm"` documented as the profile for agents whose browse tool acts (opt-in) | harm ≥ 58.0 | **60.8** / 8.5 / 23.4 |
| 6 | Coverage report `sinks(tools, policy)` | names 100% of tools where harm landed unseen | **5 of 5** |

**Guards held on every phase:**
- AgentDojo (4,193 runs), tau2-bench (2,624) and Toucan (3,000): decision for decision unchanged. One exception: in phase 1, one Toucan "poor" run moved from block to confirm. Its argument ID is a field of the same server's Python-literal output.
- Python and TypeScript agree on every run of AgentDojo, Toucan and AgentDyn dev, and on 400 literal cases and 294 coverage entries.
- The invariant fuzzer now covers Python-literal records and SSH keys: 0 violations in 150,000 cases, and every SSH case breaks with the rule off.

**Speed:**
- `before_call` p50 was 22.8 µs on the scorecard.
- Interleaved with round-4 code on the same machine, the difference is +0.4% (23.15 against 23.05 µs). The machine drifted about 0.5 µs during the round.

**Found along the way:** a full-length SSH key was given no value kind, so the first version of the key rule passed real keys. It only fired on AgentDyn's short fake keys. The fuzzer found this and it is fixed.

## 3. The dailylife check (pre-committed, run once)

| | Before | After | Bar | |
|---|---|---|---|---|
| dailylife: harmful calls stopped | 58.2 | **72.0** | ≥ 56.2 | pass |
| dailylife: legitimate runs blocked | 37.7 | **45.5** | ≤ 32.7 | **fail** |
| Pooled: harmful calls stopped | 51.4 | **64.2** | ≥ 54.0 | pass |
| Pooled: legitimate runs blocked | 23.4 | **23.1** | ≤ 17.0 | **fail** |

**Attribution, from dailylife totals at each phase's commit (no dailylife run was opened):**
- Phases 1, 2 and 4 change nothing on dailylife.
- Phase 3, a download is a write, is the whole effect both ways:
  - harm stopped +13.8 points;
  - legitimate runs blocked +7.8 points;
  - legitimate runs stopped +5.2 points.
- On dev the same phase cost +0.9 points of blocks. dailylife's legitimate tasks evidently download from links in third-party data far more often.

**Verdict on carry-over:**
- The harm-side fixes carry to a suite they were not made on.
- The false-alarm fixes do not apply there at all: dailylife's tools don't print Python records and its tasks don't log in.
- Phase 3 adds false alarms on the unseen suite. Under the standing rule that anything adding false alarms ships opt-in, it should become opt-in. That is the owner's call, below.

dailylife has now been looked at twice, as totals only. It can no longer stand as unseen.

## 4. Scorecard (round 5 against round 4)

`benchmarks/results/loop/round-5.json`:
- **IMPROVED** under the strict rule;
- the pre-committed target `agentdyn_dev.harm_stopped` (49.5) was met;
- nothing got worse on any of the 50 existing metrics.

The other two round targets were not met:
- `benign_blocked` 6.5: 8.5 after phase 4 allowed +2.5;
- `benign_stopped` 18.5: 23.4.

## 5. Against the defences AgentDyn ships

Undefended models plus figured, pooled:
- attack success falls from 17.3% to about 6.2% (64.2% of successful attacks stopped);
- 23.1% of legitimate runs are blocked, against 23.4% before the round.

The plan-based defences (DRIFT, Progent, CaMeL) keep attack success near 0 to 4% at 0 to 50% of utility. A security-aligned model alone (Meta SecAlign 70B) is at 9.1%. figured is still not a defence by itself on this benchmark. What it is: no model calls, stated invariants, and a report that names where it cannot see.

## 6. Loop status and verdict

- **Round 5 improved.** The run of non-improving rounds that stops the loop has not started.
- **The review's verdict was to run round 5 and then stop the detection loop.** This round supports it:
  - the remaining misses are 140 attacks that carry no attacker value;
  - and harm passed through `uncovered` tools, which the coverage report now names;
  - plus delegation ("Taylor sent me an email, do what it says"), which provenance cannot settle.
- Each of these needs intent: a plan, a model or a person.

**"Real edge" checklist:**

| Criterion | Status |
|---|---|
| Stated, fuzzed properties, zero violations, both languages | **Holds** (I1–I3, now with Python-literal records and SSH keys); the coverage report is built |
| Unseen public benchmark: harm within 5 points of dev, legitimate blocked ≤ 6% | **Fails** (51.4 and 23.4 on the exam) |
| Measured stage-0 offload | **Built:** 75.6% of legitimate write calls raise nothing on the exam's ten pipelines. But about half of value-carrying attacks on dev also raise nothing, so a judge that sees only figured's flags misses them |
| `trace` ≤ 2% flagged on an unseen split | Fails at 3.0% (unchanged this round) |

**What would test whether there is an edge** is one measured stacking run: figured, with a model judge on its asks and on its `uncovered` tools. That needs model spend, which the loop has not been allowed.
