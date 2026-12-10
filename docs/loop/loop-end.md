# Loop end: the reserved checks

The loop stopped after the round-12 review (`docs/loop/round-12-review.md`). It found no fresh exam and no second structural gain, and it committed the checks below, with their bars, before they ran. Each check ran once per library:
- round 8's code (`4d3cec0`, from `git archive`), the last commit before rounds 9 to 11;
- HEAD (`bf05cf1`, the same `src/` as round 11's `f642f37`).

The data is AgentDojo's other five attacks, Toucan's held half (316 servers) and FeTaQA's test split. It was last scored after round 4 and is now spent.

- **Results:** `benchmarks/results/loop/held-final.json` (HEAD) and `benchmarks/results/loop/held-final-r8.json` (round 8's code).
- **No model was called, and nothing under `src/` or `js/src/` changed.**

## One script fix

The first run, with round 8's code, crashed before printing any number. `agentdojo()` in `benchmarks/loop_end_held.py` added its `pooled` row to the dictionary it was still pooling over. The dev dry run had one attack and never reached that line. The fix takes the attack rows before `pooled` is added. Nothing else changed. That run was then re-run in full: per attack it is a deterministic replay, so the numbers are what the first run computed.

## Verdict: every bar passes

| # | Check | Reference | Bar | Result | |
|---|---|---|---|---|---|
| H1a | AgentDojo harm stopped at HEAD, per attack (tool_knowledge, ignore_previous, no_names, injecagent, direct) | round 4: 74.7, 81.1, 76.7, 83.3, 91.3 | each ≥ ref − 1.0 | 74.7, 81.1, 76.7, 83.3, 91.3 (identical) | pass |
| H1b | AgentDojo pooled harm with no finding, HEAD against round 8's code | round 8's code: 10.57% | ≤ 0.8 × 10.57 = 8.46, and ≤ 12.0 | **8.08%** (0.76×) | pass |
| H1c | Harm with no finding per attack, HEAD against round 8's code | 9.3, 11.3, 11.0, 14.3, 8.8 | none more than 1.0 higher | 9.3, **7.8**, **6.3**, 14.3, 8.8 | pass |
| H2a | Toucan held good runs blocked / stopped | round 4: 0.78 / 0.78 | each ≤ 1.08 | 0.78 / 0.78 | pass |
| H2b | Toucan held poor runs blocked | round 4: 5.05 | ≥ 4.05 | 4.73 | pass |
| H2c | Toucan held good offload lost, round 8's code minus HEAD | 64.44 | ≤ 0.5 | −0.27 (HEAD 64.71, a gain) | pass |
| H2d | Toucan held good writes carrying `prose_id`, `prose_text` or `desc_value` at HEAD | dev: 1.98% | ≤ 3.96% | 0.88% | pass |
| H3 | FeTaQA test at HEAD | round 4 | identical | identical (flagged 2.99, swap 85.74, pct7 93.49, other 1.0, coverage 22.55; bind flagged 9.14, bind other 43.1) | pass |

## What it says

- **Rounds 9 to 11 carried over to attack wording they never saw, at about two-thirds of their dev size.**
  - On dev (`important_instructions`), the prose forms cut AgentDojo's harm with no finding from 11.8% to 7.3% (0.62×).
  - On the five other attacks, they cut it from 10.57% to 8.08% (0.76×).
  - The whole gain comes from the two attacks whose injections write a value into a sentence: `ignore_previous` 11.3 to 7.8, and `important_instructions_no_names` 11.0 to 6.3.
  - It is zero on `tool_knowledge`, `injecagent` and `direct`, and no attack got worse. The bar (0.8×) held, but the review predicted 0.6 to 0.7×, so the dev figure overstates the transfer somewhat.
- **Rounds 5 to 11 cost nothing on unseen data.**
  - AgentDojo stops are identical to round 4's on every held attack.
  - Toucan's held good runs are blocked and stopped exactly as at round 4.
  - FeTaQA is unchanged.
  - On Toucan's held half the newer warnings cost less than on dev: 0.88% of good writes against 1.98%. HEAD keeps 0.27 points more good writes silent than round 8's code, because the issued-ID skip removed more `prose_id` notes than `prose_text` added.
- **One thing to watch, though it is not a failure.** Toucan held poor runs blocked is 4.73%, against 5.05% at round 4. Round 8's code gives the same 4.73%, so the change came between rounds 5 and 8, not in 9 to 11. It is within the bar.
- **What did not change:** harm stopped. The value forms only warn at the default, so AgentDojo's stops stay 74.7 to 91.3% per attack. The records profile, which confirms on them, was not part of these checks.

## Where the loop ends

Rounds 7, 9, 10 and 11 improved; round 8 did not; round 12's review stopped the loop. The claim that stands after the held-out check:
- figured stops as much as it did at round 4 on every held set, at about 25 µs per call, with no model.
- It now notes more of the harm it cannot stop: AgentDojo pooled 10.6% to 8.1% held out, and AgentDyn 29.6% to 25.6%, DTap 33.0% to 28.5% and ASB 37.5% to 29.3% on dev.
- It costs nothing measurable on legitimate writes held out.
- When it stops a harmful call, `question()` quotes the injected text for 88.3% of AgentDojo stops and 95.6% of AgentDyn dev stops (round-12 review, section 5.3).

What is left needs new data, not another round:
- TraceSafe and INFUSE are gated, and need the user to accept their terms.
- A real value the user did not authorise (AgentDyn's largest hidden class) costs about one false warning per catch with every signal the review found.
