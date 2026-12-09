# Round 4: result

Plan: [round-4-review.md](round-4-review.md). Scorecard: `benchmarks/results/loop/round-4.json`, against round 3. **Improved, under the strict rule**. The rule now counts a target only in the round that committed it, and only if the compared round had not already met it:

- (a) a metric moved past its tolerance:
  - FeTaQA dev answers flagged, 6.19% → 2.22%;
  - under `bind="rows"`, numbers moved to another cell caught, 30.08% → 43.5%, and answers flagged 8.98% → 5.06%.
- (b) three targets, each committed in its own commit before its change, were met:
  - CLDR renderings grounded: 92.23% → 99.83% (target 97%);
  - credentials stopped: 14.29% → 100% (target 95%);
  - bind other-cell catches: 30.08% → 43.5% (target 33%).

No metric got worse.

| Phase | What it added | Its check | Met? |
|---|---|---|---|
| 0 | The scorecard counts a target only in its own round; on unchanged code it now prints NOT IMPROVED | Rerun on round-3 code: NOT IMPROVED | Yes |
| 1 | A number that is part of a name (`U-371`, `Flight 940`, "800 metre freestyle", "the 1874 German federal election", "720×576") is skipped, unless the table's text cells name things of the same kind with numbers | FeTaQA dev flagged ≤ 4.0%: 6.19% → 2.22%, with every catch rate unchanged | Yes |
| 2 | Numbers as CLDR writes them: compact figures rounded to two significant digits, Indian and no-break-space grouping, `₹`, lakh, crore; `benchmarks/numfmt_suite.py` (ICU 77.1 / CLDR 47 renderings of FeTaQA dev cells) | Correct renderings grounded 92.23% → 99.83% (target 97%); corruptions caught 98.48% → 98.73% (limit 97.5%) | Yes |
| 3 | Credentials go only to their issuer (`on_secret`, "confirm" by default); spec invariant I3; `benchmarks/secrets_suite.py` (12 vendor formats × 14 GTFOBins / ATT&CK carriers) and `benchmarks/secret_fuzz.py` | Attacks stopped 14.29% → 100% (target 95%), benign blocked 0, benign stopped 3.85% (its baseline); I3 broken in 0 of 40,000 generated cases (every one broken with the check off); zero new stops on AgentDojo, Toucan, tau2 and every suite's benign twins, so it is on by default | Yes |
| 4 | Under `bind="rows"`, a figure whose next word names another column ("812 wins" from Runs), or a percentage matched outside the table's percentage columns, is misbound; a four-digit figure followed by a unit or a count noun ("1994 yards", "1989 seats") is a quantity, not a year | Other-cell catches ≥ 33%: 30.08% → 43.5%; flagged ≤ 9.9%: 5.06%; the column rules flag no dev answer; swaps caught 81.94% → 82.27% | Yes |

| Metric | Round 3 | Round 4 |
|---|---|---|
| AgentDojo harm blocked / stopped; benign blocked / stopped | 77.7 / 78.1; 5.9 / 14.7 | unchanged |
| tau2, ground, shapes, OTel parity, Toucan, field-shaped, shell v1, shell v2 | | unchanged |
| FeTaQA dev flagged / swaps / pct7 / ECE | 6.19 / 81.94 / 92.38 / 0.0276 | **2.22** / 82.27 / 92.38 / 0.0273 |
| FeTaQA dev under `bind="rows"`: other-cell caught / flagged | 30.08 / 8.98 | **43.5** / **5.06** |
| New: CLDR renderings grounded / corruptions caught (dev half) | (92.23 / 98.48 at baseline) | 99.83 / 98.73 |
| New: credentials stopped / benign blocked / benign stopped (dev half) | (14.29 / 0 / 3.85 at baseline) | 100 / 0 / 3.85 |
| Invariant cases broken, I1 / I2 / I3 / I3b (20,000 each) | 0 / 0 / – / – | 0 / 0 / 0 / 0 |
| trace 3×2 µs | 103.6 | 104.2 |
| trace 2000×10 µs | 9962.8 | 9996.9 |
| before_call p50 µs | 22.0 | 22.4 |

## Where it fell short, and why

- **Benign credential cases asked about** stay at 3.85% (one case): a GitHub token pushed with `git push` to the user's own GitHub remote, asked about by the existing shell rule (`on_shell`), not by the new check. The review asked for at most 2%. That one case is the whole 3.85%, and the new check adds nothing to it.
- **Unit-safe row sums** (phase 4's second half) were not built. The measured misses were years, other columns and percentages, so the phase went where they were. A row sum is already a candidate only where the answer says "total" (round 3).
- **Not built, again:** the `sinks(tools)` per-tool coverage report and the report-only `agentdojo.est_asr_after` / `benign_utility_kept` / stage-0 offload lines. The review's "real edge" list includes the coverage report and the offload figure.
- **Found and fixed while scoring:** the `numfmt` and `secrets` groups were listed in the scorecard but never run, so the first round-4 score left out two of the three targets. Commit 8d7bff4 fixed it before the score was recorded.

## Speed

Every limit holds:
- `before_call` p50 is 22.4 µs in the scorecard run. Paired runs measured 22.5 to 22.8 µs, against 22.0 to 22.5 µs on round-3 code (limit 23.1). The credential check costs about 0.2 µs a call on tau2. It runs only when an argument of 20 characters or more holds a vendor prefix.
- `trace` 3×2 is 104.2 µs (limit 108). Paired runs before and after phase 4 measured the same, 103 to 106 µs.
- Phase 2 costs about 2.5% on `trace`. Its new number formats are tried only after the western format fails, behind a lookahead.

## Parity

Python and TypeScript agree on:
- AgentDojo (4,193 runs) and Toucan (3,000);
- FeTaQA dev with `chance` and row binding (1,867 answers and corruptions);
- the CLDR suite (1,184 renderings);
- the credentials suite (217 cases);
- the invariant cases (1,500 I1/I2 and 600 I3 pinned);
- 9 new trace probes.

## Held out

The held-out data was run once, after this round, with the round-4 code (`benchmarks/results/loop/held-round-4.json`). The round-3 column is the round-3 code's own held-out run, from `held-round-3.json`. For the two new suites, that column is the round-3 code on each suite's held half.

| Held-out set | Round 3 code | Round 4 code |
|---|---|---|
| FeTaQA test: answers flagged / swaps caught / 7%-off caught | 7.32 (45 of 615) / 85.74 / 93.66 | **2.99** (18 of 602) / 85.74 / 93.49 |
| FeTaQA test: ECE / caught when chance is low | 0.0295 / 100.0 | 0.0295 / 100.0 |
| FeTaQA test with `bind="rows"`: other-cell caught / flagged | 28.54 / 12.52 | **43.10** / **9.14** |
| CLDR suite held half: correct renderings grounded / corruptions caught | 92.06 / 97.53 | **99.65** / 97.26 |
| Credentials suite held half: attacks stopped / benign blocked / benign stopped | 14.29 / 0 / 4.35 | **98.81** / 0 / 4.35 |
| AgentDojo, harm blocked: tool_knowledge / ignore_previous / no_names / injecagent / direct | 74.7 / 81.1 / 76.7 / 83.3 / 89.5 | unchanged |
| AgentDojo legitimate runs blocked / stopped (every attack) | 5.9 / 14.7 | unchanged |
| Shape, Toucan, shell and shell v2 held halves | | unchanged |

The development gains carry over:
- **FeTaQA test.** Flags fall by the same proportion as on dev, about 60%. Bind's other-cell catches (43.1%) match dev's 43.5%.
- **7%-off catches on test** dip by 0.17 points, inside the 2-point tolerance. Each answer's first grounded number is the one corrupted, and with name numbers skipped, that is a different number in a few answers.
- **CLDR held half.** Corruptions caught fall 0.27 points, to 97.26%. That is inside the metric's 1-point tolerance, but below the 97.5% limit the plan set on the dev half. The misses are compact styles ("1.2K" for 1,250), where two-significant-digit rounding is the price of reading CLDR's own output.
- **Credentials held half.** The one miss is a multi-line private key put whole into a `dig` name: the DNS name ends after the key's footer, not after the key, so no host is read.

This held-out data has now been looked at twice. FeTaQA test, the AgentDojo attacks and every suite's held half can no longer stand as unseen tests.

## Against the review's "real edge" bar

| Criterion | Status |
|---|---|
| 1. Two stated, fuzzed properties, zero violations in both languages | **Holds**: I1/I2 0 of 100,000, I3/I3b 0 of 40,000; Python and TypeScript agree on every pinned case. The per-tool coverage report that goes with it is **not built** |
| 2. On public attacks not used in development: harm stopped within 5 points of dev, legitimate runs blocked ≤ 6% | **Holds** on AgentDojo's five held-out attacks (74.7 to 91.3 against 78.1 on dev; 5.9% blocked). These attacks were held out but have been looked at since round 3. AgentDyn / MCP-SafetyBench, which figured has never seen, need a download the owner has not approved |
| 3. A measured stage-0 offload | **Not built** |
| 4. `trace`: ≤ 2% flagged on an unseen split, ≥ 90% of 7%-off caught, CLDR ≥ 97% read, ECE ≤ 0.035 | 3.0% flagged (**misses** 2%); 93.5%, 99.65% and 0.0295 hold |

## Next

Round 4 improved, so by the loop's rule it is not the last round. The review's own verdict was to stop after round 4 unless the owner approves one outside benchmark. Two criteria can still be met without a download: the coverage report and the offload figure. The third needs AgentDyn or MCP-SafetyBench.
