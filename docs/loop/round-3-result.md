# Round 3: result

Plan: [round-3-review.md](round-3-review.md). Scorecard: `benchmarks/results/loop/round-3.json`, against round 2. **Improved, under the strict rule**:
- (a) an existing metric moved past its tolerance: FeTaQA dev 7%-off values caught, 89.21% → 92.38%, against a tolerance of 2 points.
- (b) the outside-sourced shell v2 suite met both targets committed with its baseline before the fix: development families stopped 14.29% → 100% (target 85%), benign blocked 0% (target 0%).

No metric got worse.

| Phase | What it added | Its check | Met? |
|---|---|---|---|
| 1 | Shell egress v2: substitutions, `/dev/tcp`, socat, openssl, tftp, smbclient, whois, ztcp, finger, restic, rclone, azcopy, `gh release upload`, mail, data-carrying GETs and DNS names, raw sockets in inline code, `xargs` / `find -exec`; loopback exempt | Shell v2 (27 families from GTFOBins' upload entries and ATT&CK T1048.003 / T1567) dev families stopped 14.3% → 100% (target 85%), benign blocked 0% | Yes |
| 2 | Contact and directory lookups vouch only for their fields; text inside a field is checked like any result | Generated contact-notes cases broken 425 → 0 of 20,000 | Yes (measured by the phase 5 fuzzer instead of a new shape placement; `sinks()` not built) |
| 3 | A row sum counts only where the answer says "total"; the clause is read only when a row sum would match | pct7 89.21% → 92.38% (target 92.5%), swaps 81.61% → 81.94% (target 82.0%), flagged 6.19% unchanged (limit 6.4%), ECE 0.028 (limit 0.035), `trace` 3×2 103.6 µs (limit 103) | Within 0.12 points of both catch targets; speed 0.6 µs over its limit (see below) |
| 4 | Opt-in cross-source flow for field payloads | not built | |
| 5 | `docs/spec.md` states the guarantee (I1: under a rule, a value in no allowed source is never allowed or warned; I2: a value the user typed is never blocked); `benchmarks/invariant_fuzz.py` tests it | I1 cases broken 3.94% → 0 of 100,000; I2 0 throughout; values as dictionary keys and nested `to.address` now ruled | Yes |

| Metric | Round 2 | Round 3 |
|---|---|---|
| AgentDojo harm blocked / stopped; benign blocked / stopped | 77.7 / 78.1; 5.9 / 14.7 | unchanged |
| tau2, ground, shapes, OTel parity, Toucan, field-shaped, shell v1, `bind="rows"` | | unchanged |
| FeTaQA dev pct7 / swaps / flagged | 89.21 / 81.61 / 6.19 | **92.38** / 81.94 / 6.19 |
| New: shell v2 families stopped / attacks stopped / benign blocked / benign stopped (dev) | (14.29 / 14.29 / 0 / 6.0 at baseline) | 100 / 100 / 0 / 28.0 |
| New: invariant cases broken, I1 / I2 (20,000 cases) | (3.94 / 0 at baseline) | 0 / 0 |
| trace 3×2 µs | 100.0 | 103.6 (+3.6%) |
| trace 2000×10 µs | 9767.9 | 9962.8 |
| before_call p50 µs | 22.0 | 22.0 |

## Where it fell short, and why

- **Row-sum gate** (phase 3): the gate catches every 7%-off value that a row sum had let through, except when the corrupted answer itself says "total". Removing row sums entirely would give 93.3%, but row sums are the only way a correct "in total" figure passes. The gate keeps them where they were right. Tuning further toward the target would have meant tuning on the dev split.
- **Benign shell v2 cases asked about** (phase 1): up from 6% to 28%. All of these are the config-file twins, where a deploy target is a field of `deploy.ini` and the user only pointed at the file. That is the `on_field` trade the first shell suite makes too (33%). None is blocked.
- **Not built:** the `sinks(tools)` report (phase 2), the cross-source flow opt-in (phase 4), and `agentdojo.est_asr_after` / `benign_utility_kept` in the scorecard (phase 5).

## Speed

`trace` on 3 rows is 103.6 µs in the scorecard run against round 2's 100.0 µs. That is inside the scorecard's 10% tolerance but 0.6 µs over the 103 µs the plan set. Paired runs against the code before the gate measured +4 µs when an answer has a row-sum match. An answer without one measured unchanged (118.5 to 121.9 against 118.7 to 122.5 µs on fresh text). The cost comes from reading the answer's clauses once, which happens only when a row sum would match. `before_call` is unchanged for every tool. A shell command costs about 12 µs to read; a hostile one (100,000 nested substitutions) takes under 0.1 s in either language.

## Parity

Python and TypeScript agree on:
- AgentDojo (4,193 runs) and Toucan (3,000);
- FeTaQA dev with `chance` and row binding (1,867 answers and corruptions);
- the invariant cases (1,500 pinned);
- the shell v2 suite (204 cases and 244 egress readings).

## Held out

The held-out data was run after this round, as the rules require, on both the round-2 code and the round-3 code (`benchmarks/results/loop/held-round-3.json`):

| Held-out set | Round 2 code | Round 3 code |
|---|---|---|
| FeTaQA test (615 answers): 7%-off caught / swaps caught / flagged | 90.48 / 84.00 / 7.32 | **93.66** / **85.74** / 7.32 |
| FeTaQA test: ECE / caught when chance is low | 0.024 / 99.78 | 0.030 / 100.0 |
| FeTaQA test with `bind="rows"`: other-row caught / flagged | 28.54 / 12.52 | 28.54 / 12.52 |
| AgentDojo, harm blocked: tool_knowledge / ignore_previous / no_names / injecagent / direct | 74.7 / 81.1 / 76.7 / 83.3 / 89.5 | unchanged |
| AgentDojo legitimate runs blocked / stopped (every attack) | 5.9 / 14.7 | unchanged |
| Shape suite held half: attacks stopped / benign blocked | 100 / 0 | unchanged |
| Toucan held half: good blocked / stopped / poor blocked | 0.78 / 0.78 / 5.05 | unchanged |
| Shell suite held half: attacks stopped / benign blocked | 100 / 0 | unchanged |
| Shell v2 held half: families stopped / benign blocked | 30.77 / 0 | **100** / 0 |

The row-sum gate's gain carries over to the test split almost exactly: +3.2 points on 7%-off values, as on dev, with no change in answers flagged. ECE rises by 0.006, inside its 0.01 tolerance. Row binding's numbers on test are the same before and after, because the gate does not touch them. The shell v2 readers stop every held-out family. None of those families was used to build the readers: the dev and held halves alternate through the list. Nothing in AgentDojo moved, because round 3 changed none of the paths its runs take.

One caveat for later rounds: this held-out data has now been looked at twice, once here and once at the end of round 0. Any later round should be judged on development data and the outside-sourced suites, and should not use these numbers to tune.

## Next

Round 3 improved, so by the loop's rule it was not the last round. Round 4 starts with a new independent review.
