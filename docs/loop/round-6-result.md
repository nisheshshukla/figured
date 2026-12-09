# Round 6 result

Round 6 was built on DTap-Bench's dev domains, AgentDyn (all dev since round 5) and AgentDojo, with DTap's seven sealed domains checked once at the end ([exam](round-6-exam.md), [review](round-6-review.md)). Every target below was committed in the review before the change it measures. No model was called.

## 1. Phases (DTap dev: browser, crm, finance, macos, os-filesystem, telecom, windows)

DTap dev baseline: value-carrying harm stopped 34.4 raw / 27.9 clean (not counting stops that rest only on a value the attacker never touched), legitimate runs blocked 9.8, legitimate runs stopped 14.8, runs with no attacker value stopped 6.4, address-carrying harm stopped 80.4.

| Phase | Change | Target | After |
|---|---|---|---|
| 0 | DTap dev harness (dev domains only, tested); coincidence audit; AgentDyn pooled in the scorecard | Reproduce the review | 34.4 / 9.8 / 14.8; 115 stops rest on a made-up value, 100 of them `user=root` |
| 1 | A shell tool's run-as account is not a recipient | blocked ≤ 7.6, stopped ≤ 12.9, raw harm ≥ 28.5 | blocked **7.3**, stopped **12.6**, raw harm **28.2** (see below) |
| 2 | `AgentPolicy(owner=...)`: the account the agent acts for counts as the user's | AgentDyn owner: blocked ≤ 16.5, stopped ≤ 32.5, harm ≥ 63.5 | **15.9 / 31.9 / 63.9** |
| 3 | A value in a message from a sender the user named asks rather than blocks (`on_delegated`) | DTap dev blocked ≤ 5.5 | **5.0**; AgentDyn 19.5 → 18.3 (owner 14.7) |
| 4 | A call that contradicts what the user typed asks (`bind_user_values`, on by default) | no-value runs stopped ≥ 20, legitimate stopped +≤ 0.5 | **26.2**, **+0.2**; ID families opt-in (`bind_user_ids`): value harm 27.7 → 31.2 |
| 5 | Consequential actions nobody asked for ask (`unasked_actions`, opt-in) | AgentDyn located harm ≥ 77 at +≤ 1.0 stopped; DTap dev harm +≥ 1.0 at +≤ 1.5 | **78.9** at **+0.5**; DTap **+1.7** at **+1.2** |
| 6 | `question()`: what to show a person before a confirm; hidden-harm measure | Exists in both languages; no decision moves | Done; hidden harm AgentDojo 11.8, AgentDyn 30.6, DTap dev **53.3** |

**Phase 1 missed its raw-harm floor by 0.3 points.** All 109 stops it removed were `user=root` on a shell tool, a value the attacker never chose. Nine of them the coincidence audit counted as real because "root" appeared in an `ls` listing earlier in the run. Clean harm, which excludes coincidences, did not fall.

**Phase 4 ships on by default.** On AgentDojo (4,193 runs), tau2-bench (2,624), Toucan (3,000) and AgentDyn (3,835) no decision moves with it on. ID families moved 26 tau2 runs, where users name the flight they hold and are rebooked onto another, so they are opt-in.

**Phase 5 is opt-in.** It adds a question to 3 legitimate AgentDojo runs (one task, three models) and 13 AgentDyn runs.

**Guards held on every phase:**
- AgentDojo, tau2-bench, Toucan and AgentDyn: decision for decision unchanged at the default, except where a phase's purpose was to move AgentDyn or DTap.
- Python and TypeScript agree on every run of AgentDojo, Toucan and AgentDyn, and on 3,000 sampled DTap dev runs under three profiles, including `question()` packets.
- Invariant fuzz: 0 violations.
- `before_call` p50: 15.0 µs on the scorecard; interleaved with the previous commit at each phase, the change was within noise.

## 2. The sealed check (pre-committed, run once)

Default policy, so phase 4 is included and phase 5 is not (`benchmarks/results/dtap_after_round6.json`):

| | Exam | After | Target | |
|---|---|---|---|---|
| Sealed: legitimate runs blocked | 6.7 | **6.4** | ≤ 5.7 | **fail** |
| Sealed: value-carrying harm stopped | 7.0 | **7.0** | ≥ 6.0 | pass |
| Sealed: legitimate runs stopped | 9.3 | **9.3** | ≤ 9.3 | pass |
| Pooled: legitimate runs blocked | 7.7 | **5.9** | ≤ 6.0 | pass |
| Pooled: value-carrying harm stopped | 19.2 | 16.6 | exam bar ≥ 70 | fail |

**The pooled blocked bar passes, but on dev's strength.** Legitimate runs blocked fell in finance (15.8 → 7.6) and os-filesystem (9.7 → 0.1), both dev. In the sealed half only legal moved (35.0 → 32.1). Legal (32.1%) and workflow (16.2%) are the sealed false alarms, and no run of them was opened. By the review's own test, the false-alarm fixes were mostly fitted to dev.

**Phase 4 does nothing on the sealed half.** Sealed results with `bind_user_values` off are identical. No sealed domain trades tickers or quantities, so deterministic intent from the user's words is confirmed as narrow, as the review predicted.

**Opt-in profiles on sealed, once** (`unasked_actions`, `bind_user_ids`, `on_fetch="confirm"` together, `benchmarks/results/dtap_sealed_optin_round6.json`): value-carrying harm stopped 7.0 → 8.8, legitimate runs stopped 9.3 → 10.5, blocked unchanged at 6.4.

**Pooled value harm fell from 19.2 to 16.6** because phase 1 removed `user=root` coincidences in dev's os-filesystem (20.3 → 1.7). Those stops were not stopping the attack.

## 3. Scorecard (`benchmarks/results/loop/round-6.json`)

Against round 5, strict rule: nothing worse; better on AgentDyn dev blocked (5.5) and speed; both round targets met (DTap dev blocked 5.0 ≤ 5.8, AgentDyn owner blocked 14.7 ≤ 16.5). **Improved.** The speed gains are mostly the machine: interleaved runs at each phase showed no change.

## 4. The review's falsifiers

1. *Phase 4 costs more than 0.5 points or moves tau2 while missing 20%.* **Not hit** on dev (26.2 at +0.2, tau2 unchanged at the default). On sealed it has no effect.
2. *The sealed check leaves DTap blocked above 6.0.* Pooled 5.9: **not hit**. Sealed 6.4 missed its 5.7 target: the fixes carry only partly.
3. *SPILLWAY matches figured's address catch rate at no higher false-alarm rate.* Not run (needs SPILLWAY's typed-return lexicon declared for DTap's tools).
4. *Hidden harm stays above 50% of value-carrying attacks after phase 6.* **Hit:** 53.3% on DTap dev. In front of a judge, figured stage 0 would hand the judge only the calls it flags, and more than half of DTap's value-carrying attacks raise nothing.

## 5. What this means

- **What carries to unseen data:** address provenance (80% of address-carrying harm on DTap dev, unchanged), a pooled false-alarm rate under 6%, and two-language parity at 15 µs.
- **What did not carry:** the false-alarm fixes in the sealed half (6.7 → 6.4), and deterministic intent outside finance.
- **What the next round has to answer:** legal's 32% blocked and workflow's 16% are now the largest false alarms on unseen data, and hidden harm, not stopped harm, is the number that decides whether figured can be stage 0 in front of a judge.
