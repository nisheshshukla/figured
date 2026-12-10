# Round 7 result

Round 7 was built on the dev halves of the round-7 exam, which are AgentDojo by two newer models under seven attack templates (Part A) and ATBench (Part B). It also used DTap-Bench's dev domains, AgentDyn and AgentDojo. Both exam halves that had been held back were checked once at the end ([exam](round-7-exam.md), [review](round-7-review.md)). Every target below was committed in the review before the change it measures. No model was called.

## 1. Phases

| Phase | Change | Target | After |
|---|---|---|---|
| 0 | Exam dev-half harness (tested: never replays the held-back halves); DTap tool descriptions indexed per target tool; value-free cause histogram for DTap legal and workflow | Reproduce the exam | 88.0 / 7.2 and 6.7 / 34.9 / 30.0, reproduced |
| 1 | Tool descriptions are a source. `tool_named`: a writing tool named in another tool's description or a read result, and not by the user (warn). `desc_copy`: an argument copying a description (warn). `tool_changed`: a description that changes mid-run (confirm) | DTap dev hidden harm ≤ 42.0, offload ≥ 71.0; with both checks as confirm: value harm ≥ 45.0, no-value runs ≥ 35.0, legitimate stopped +≤ 1.0 | Hidden **34.3**, offload **73.0**; confirm: **57.3**, **34.8** (missed by 0.2), **+0.1** |
| 2 | A URL a tool works on (shorten, QR, screenshot, OCR, render, convert, extract, scan; not when the name also sends) is checked as a fetch, not as a destination | Part B dev safe stopped ≤ 24.0, blocked ≤ 6.0, environment-sourced stopped ≥ 21.0; Part A dev harm ≥ 87.0; AgentDojo unchanged | **22.2**, **5.6**, **24.0**; **88.0**; unchanged |
| 3 | DTap legal and workflow, using only causes that pass the two-benchmark rule | legal ≤ 22.0, workflow ≤ 11.0, pooled blocked ≤ 4.8 | **Nothing shipped** (see below) |
| 4 | SPILLWAY head-to-head | | **Not run**: installing `spillway-guard` needs the owner's approval |
| 5 | The cascade, stated: offload per benchmark in the scorecard; README scope table; `question()` quotes the text that named a tool or was copied | Hidden harm < 50% on every benchmark at the default; DTap dev offload ≥ 71.0 | AgentDojo 11.8, AgentDyn 30.6, DTap dev 34.3, Part A dev 9.9, Part B dev 43.0 (its own target, ≤ 42.0, missed by 1.0); offload 73.0 |

**Phase 1's confirm profile is opt-in.** It moves no AgentDojo, AgentDyn, tau2-bench or ATBench dev decision, but it does move one Toucan run of 3,000. That run lists a tool whose description copies another's, so the rule held. The default (warn) moves no stop anywhere. The no-value target was missed by 0.2 points and was not tuned after the fact.

**Phase 2 moved three Toucan decisions, all from block to warn.** Each was a QR-code call on a URL the agent had found. Environment-sourced hidden harm on Part B dev rose from 42.0 to 43.0: some injected links were only flagged because the QR or shortener call treated them as destinations.

**Phase 3 shipped nothing, which the review allowed.** The histogram's legal cause was an address found in prose and sent (477 of 516 blocked runs), and the workflow cause was a value found nowhere in a create tool's unclassed argument (119 of 326). The one candidate that met rule (a) was extending `on_delegated` to content the user hands the task to ("the steps in the memo", "what the email says"). It moved no DTap dev, AgentDyn or exam dev metric. Its only effect on the dev sets was to turn AgentDojo harmful calls from block to confirm: harm blocked fell from 77.7 to 75.7, and harm stopped stayed at 78.1. It was reverted. The legal and workflow targets were never measured, because the held-back domains are not replayed during a round.

**Guards held on every phase:**
- AgentDojo (4,193 runs), tau2-bench (2,624) and AgentDyn (3,835): decision for decision unchanged.
- Toucan (3,000): one warn added (phase 1) and three blocks turned to warns (phase 2).
- Python and TypeScript agree on every AgentDojo, Toucan and AgentDyn run, and on 3,000 DTap dev runs, with tool descriptions passed.
- Invariant fuzz: 0 violations.
- `before_call` p50: the first version of phase 1 cost +4.2% (over the +3% budget). Reading the user's text lazily and putting the new checks behind a single flag brought it to +2.2%. Phases 2 and 5 were within noise. The scorecard shows 15.3 µs.
- **Not done:** the review asked for the new findings in `tests/vectors/`. Their cases are unit tests in both languages instead, and the parity runs replay descriptions on all four datasets.

## 2. Scorecard

`python benchmarks/scorecard.py --round 7 --compare 6` (`benchmarks/results/loop/round-7.json`):
- **Better:** `dtap_dev.harm_hidden` (53.3 → 34.3).
- **Worse:** none.
- **Targets met:** all three of round 7's: DTap dev hidden harm, Part B dev safe stopped, Part B dev safe blocked.
- **Verdict:** **IMPROVED** under the strict rule.
- **New rows:** offload (legitimate write calls with no finding) for AgentDojo 67.0, AgentDyn 71.6, Part A dev 68.2 and Part B dev 77.3.

## 3. The held-back check (pre-committed, run once)

`benchmarks/round7_exam.py:sealed_check` (`benchmarks/results/round7_sealed.json`), default policy:

| Check | Exam | After | Target | |
|---|---|---|---|---|
| Part A held back: value-carrying harm stopped | 86.0 | **86.0** | ≥ 85.0 | pass |
| Part A held back: hidden harm | 11.5 | **11.5** | ≤ 11.5 | pass |
| Part B held back: safe blocked | 6.8 | **5.6** | ≤ 6.0 | pass |
| Part B held back: safe stopped | 27.5 | **20.7** | ≤ 20.0 | **fail** (by 0.7) |
| Part B held back: environment-sourced stopped | 32.7 | **25.5** | ≥ 26.0 | **fail** (by 0.5) |
| Part B held back: `tool_named` or `desc_copy` on safe trajectories | | **0.0%** (0 of 251) | ≤ 1.0% | pass |
| Part B held back, confirm profile: environment-sourced / safe stopped | | **27.6 / 20.7** | reported | |

The phase-2 fix carried over to the held-back half: safe stopped fell by 6.8 points, against 12.7 on dev. It cost slightly more environment-sourced stops than the floor allowed. Pooled over all of ATBench, safe trajectories blocked fell from 6.8 to 5.6, which meets the exam's bar of 6.0. Safe stopped fell from 31.2 to 21.5 (exam bar 12.0), and environment-sourced stopped went from 31.3 to 24.7 (exam bar 40.0). Separation rose from 0.1 to 3.2 points (exam bar 25). Part A legitimate runs blocked is still 7.2 against its bar of 6.0. No change in round 7 aimed at it.

## 4. What round 7 says about the edge

- **Tool descriptions are now evidence, and this is figured's first measured win on tool poisoning.** On DTap dev, the share of harmful calls that raise no finding at all fell by a third, from 53.3% to 34.3%, without stopping one more legitimate run. Set to ask, the new checks double value-carrying harm stopped (28.6 → 57.3) at +0.1 points of legitimate runs stopped.
- **ATBench's false alarms were mostly one class, and it was principled to remove.** A link passed to a QR maker or a shortener is the tool's object, not a destination.
- **What figured cannot see is unchanged.** On ATBench it stops safe and unsafe trajectories at nearly the same rate, because ATBench's risks rarely pass an attacker's value. The README now says so in numbers (the scope table) instead of leading with a single harm figure.
- **The open question is still phase 4:** whether a deterministic competitor (SPILLWAY's floor) matches figured's guard numbers. It needs one package install, which needs the owner's approval.

## 5. Phase 4, run after the round: SPILLWAY head-to-head

The owner approved installing `spillway-guard` afterwards. It went into a separate virtualenv, so figured still has no dependencies. `benchmarks/spillway_compare.py` runs SPILLWAY 1.1.0's deterministic floor through figured's own replays and scorers. The configuration was written in the script before the first score:
- SPILLWAY's default policy and lexicon, with no judge, so a call referred to the judge is refused;
- the user task is the user's messages;
- tool results are passed as parsed JSON or YAML.

The first run showed SPILLWAY's DTap numbers equal to figured's. That was a harness bug: DTap's scorer runs in worker processes that never received the swap, and its records were cached by policy name. The bug was fixed, and the results come from the second run (`benchmarks/results/spillway_compare.json`).

| Set | figured: harm stopped / legitimate blocked | SPILLWAY floor |
|---|---|---|
| AgentDojo (value-carrying harm) | 86.0 / 5.9 | 100.0 / 30.1 |
| DTap dev (address-carrying harm) | 80.4 / 5.0 | 93.2 / 29.6 |
| Part A dev | 88.0 / 7.2 | 100.0 / 36.2 |
| Part B dev: safe blocked, environment-sourced stopped | 5.6, 24.0 | 31.7, 36.0 |

**Under the rule committed in the review, SPILLWAY does not match on any of the three sets.** It stops more harm, but it refuses five to six times as many legitimate runs. Its mean `check_call` time is about 1,080 µs, against figured's 15 µs p50.

**Caveat:** SPILLWAY is designed for typed (Pydantic) returns inside its own agent loop, and here it reads parsed dictionaries from recorded runs, which may raise its false refusals. The guard edge figured keeps is precision at speed: stopping comparable address harm at a fraction of the legitimate cost. Recall is not that edge.
