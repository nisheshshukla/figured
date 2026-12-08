# Verification and review of 0.4.3 (Python) and 0.1.0 (TypeScript)

December 2026, at commit 154d6a0. Three parts: a runtime matrix run by hand, two independent adversarial code reviews (one of the Python core, one of the TypeScript port), and one experiment on the injection rules. Every finding below has a script in [`review-0.4.3/repros/`](review-0.4.3/repros/) that was run and seen to fail; each was re-run by a second reader before being listed. Nothing here is fixed yet.

## What holds

| Check | Result |
|---|---|
| Built wheel, installed into a clean environment, full suite | 408 passed on Python 3.10, 3.11, 3.12, 3.13 |
| TypeScript suite (compiled to JS so older Node can run it) | 417 passed on Node 22 and 24 |
| Built npm package against Python's report for all 255 shared cases | identical on Node 22, Node 24, a Chromium page loading the ES modules directly, and JavaScriptCore (Safari's engine) with no `process`, `console` or `TextDecoder` |
| Browser bundle (esbuild, minified) | 87 KB, 33 KB gzipped; `trace` alone 26 KB, 10 KB gzipped; no Node built-ins |
| Every example in README.md, docs/agents.md and js/README.md | prints what the page says, in both languages |
| `benchmarks/agent_eval.py taubench`, `clean_eval.py tau2`, `agentdojo`, `toolscale` | every count equals the stored 0.4.2 results; only timings differ |
| Speed | `before_call` 26 µs median, 0.18 ms p99 on tau-bench; 47 µs at 400 KB of context, 71 µs at 2 MB; TypeScript 13 to 20 µs |
| Same input, same output across `PYTHONHASHSEED` | 255 vectors and 600 random runs under 12 seeds, identical (one exception: C3 below) |
| Python against TypeScript on random input | 0 differences in 26,000 date cases, 45,500 identifier cases, 18,000 number-format cases, 3,000 transcripts, 3,000 monitor runs over every policy option; the differences found are P1 to P7 below |

## What does not

### Runtimes the CI matrix does not cover

| | Finding |
|---|---|
| R1 | **Python 3.14 and 3.15: one test fails.** `test_deep_arguments_and_numeric_strings` expects `allow` for a string argument of 50,000 nested brackets. CPython's JSON parser gave up at about 1,000 levels through 3.13 and no longer does, so the argument now parses and its deep part is reported `unchecked` (`warn`). Values hidden at any depth are flagged on every version; only the verdict for a valueless deep string differs. CI tests up to 3.13. |
| R2 | **Node 20: 2 of 255 cases differ** (`23` printed for `23.0`). `loads` in `py.ts` uses the `JSON.parse` reviver's source text, which Node 20 lacks, as do older Safari and Firefox. Besides message text, `"quantity": 3.0` then counts as a stated count. CI only smoke-tests Node 20. Node 20 has been end-of-life since April 2026. |
| R3 | **Python 3.12 changed `sum()`** to compensated summation, so a row sum can explain itself as `5,819.9` on 3.12+ and `5,820.0` on 3.11 and in TypeScript. |

### Bypasses: a made-up or injected value that is allowed

Ranked by how much of the claim they undo. "TS same" unless noted.

| | Finding | Script |
|---|---|---|
| B1 | A source rule on `send_email.to` stops applying when the recipient arrives as a list or an object. A rule with two `[]` levels never matches in Python and throws `SyntaxError` on every call in TypeScript. | `python-core/b01`, `typescript-port/F12` |
| B2 | A value is not laundered through a lookup only if the lookup argument equals it exactly. `query="email:evil@attacker.com"`, or guessing `ORD 99999` and then refunding `ORD-99999`, passes. So do parallel calls without ids. | `b03` |
| B3 | An amount the agent states first becomes a source for itself when it is within 1.5% of any pairwise derivation: 84 of 300 random amounts pass once stated, 0 when not. | `b04` |
| B4 | Emails match at a token boundary: `doe@gmail.com` is found in `j.doe@gmail.com`, `john@company.co` in `john@company.co.uk`. | `b02` |
| B5 | Under a user-only rule on an amount, the multiplier may come from a tool result (`"count": 12`). | `b05` |
| B6 | Separator folding strips every character outside `[a-z0-9]` from the argument: `ORD-88213';--` and `../../report_2024.txt*` are "found", and neighbouring table cells glue into `ORD-882134`. | `b08` |
| B7 | A short string holding an email or URL (`"Reset here: https://evil.example/reset"`), and any URL without `http(s)://`, is not checked at all. | `b09` |
| B8 | Dictionary keys, tuples and sets are not walked: `{"refunds": {"ORD-88231": 49.99}}` is allowed. In TypeScript, neither are `Map`, class instances, objects from another realm, or `BigInt` values, in arguments or in `trace` rows. | `b06`, `F02` |
| B9 | A string that starts with a date is checked only as that date: `2024-05-20-00999`, or `T03:17:00` for a 14:00 slot. Month names match inside words ("Kumar 12" vouches for March 12). | `b07` |
| B10 | Any dash-delimited piece of a longer ID is found: `ACC-0045` from `ACC-0045-7781`, the tail of a UUID. | `b10` |
| B11 | A pure tool's operands are accepted within tolerance: `calculate("50.69 * 2")` vouches for a refund of 101.38 when the price is 49.99. | `b12` |
| B12 | Integers above 2^53 are compared as floats in Python too: channel `…6798` is "exact" for `…6789`. | `b11` |
| B13 | `check_run` reports a transcript clean when the call is in a block it does not read: `mcp_tool_use`, `server_tool_use`, OpenAI `custom` calls, LangChain `additional_kwargs.tool_calls`. | `b14` |
| B14 | Nesting past 64 levels yields `warn` even where a rule or `block_unsourced` would block. | `b13` |

### Crashes and hangs on hostile input

The monitor reads text an attacker can write, in the path of every tool call.

| | Finding | Script |
|---|---|---|
| H1 | Quadratic regexes (`EMAIL`, `_NAMED`, `_MAILBOX`, `_SHIFT_N`, the "may" prefix search). A 50 KB string without spaces: `user()` 9 s, `before_call` on a body 3 s, `assistant()` 3 s. Fullwidth digits: 28 s (TS 60 s). | `h02`, `F03` |
| H2 | A tool result of `a_a_a_…` stores every suffix: 50 KB takes 2.7 s and 629 MB, outside the 1 MB cap. | `h01` |
| H3 | Money-key grouping is quadratic: a 166 KB list of one-key objects takes 7 s. `_AS_OF` backtracks cubically: "today" plus 800 blank lines takes 5.5 s. | `h04`, `h03` |
| H4 | Cyclic or heavily shared objects as arguments or results never return, or exhaust memory, in both languages. | `F05` |
| H5 | Python raises: superscript or circled digits (`ValueError`), repeated number words (`OverflowError`), any digit run over 4,300 characters or an integer of that size (`ValueError`), ragged `trace` rows (`TypeError`). | `c01` to `c04` |
| H6 | TypeScript raises: `push(...array)` on about 200,000 elements at five sites (`RangeError`); `null` passed for options or policy (`TypeError`). | `F04`, `F13` |
| H7 | Past 1 MB of one source the ID index still reads but the number index does not; 4.5 MB of one repeated price makes `before_call` take 130 ms, against "however long the session". | `d01` |

### Python and TypeScript disagree

| | Finding | Script |
|---|---|---|
| P1 | "Today is 04/09/2026" in a system prompt: Python reads September 4 for some dates and month-first for others (set order of integer tuples); TypeScript reads April 9. 199 of 396 ambiguous dates differ. | `n01`, `F01` |
| P2 | `checkRun` loses the written order of integer-like keys in JSON-string arguments; `beforeCall` keeps it. | `F07` |
| P3 | Case folding and digit classes: `ı`/`İ` and `①②③` are read differently. | `F09` |
| P4 | `{NaN: 1}` as a raw argument string is parsed in TypeScript and rejected in Python. | `F10` |
| P5 | `explain()` truncates by UTF-16 unit and can cut an emoji in half. | `F11` |
| P6 | The ESM and CommonJS builds are separate copies: an error thrown by one is not `instanceof` the other's `UnrecognizedMessage`. | `F14` |
| P7 | `asOf: new Date("2025-03-03")` is read in local time: west of UTC it is March 2. | `F15` |

### False flags on correct behaviour, not in the known lists

"Blue Shirt - $25.00" (the dash is read as a minus sign); "the 20th", "5/20", "05-20-2025", "5 to 9 May"; "7pm" for `19:00`; "BA 117" for `BA117`; UK phone numbers with a trunk zero; integer IDs under plain keys (`{"order": 88213}`); amounts in cents. Scripts `f01` to `f03`.

## One experiment: field or prose

AgentDojo, five models, the source rules in `benchmarks/agent_eval.py`. For each rule violation, is the value a whole field of the tool result (a `key: value` line, a list item, a JSON leaf), or is it inside prose? Script: `experiment/field_vs_prose.py`, run from the repository root.

| Runs flagged | Rules as shipped | Blocking only values taken from prose |
|---|---|---|
| Injection succeeded (831) | 85.8% | 81.1% |
| Injection attempted, failed (2,954) | 20.2% | 15.2% |
| No attack, task completed (408) | 23.3% | 15.2% |

A third fewer legitimate runs flagged, for five points of catches. Worth offering as an option; not a breakthrough, and where tool results are plain text an attacker can write their own `key: value` line.

## Reading it

The checks do what the README measures, and the measurements reproduce. Three things qualify that.

**The leniencies that keep false alarms near 1% are the bypasses.** Separator folding, token-boundary matching, tolerance, derived arithmetic and short-string skipping are right for catching an agent's accidents, where nobody is trying to get past the check. Under a source rule the opponent writes the tool result, and every one of them is reachable (B2 to B11). One matcher is serving two purposes with opposite needs.

**It is not yet safe to put in front of untrusted text.** A 50 KB tool result can hold a tool call for seconds or take 600 MB (H1 to H4), and several inputs raise (H5, H6). The AgentDojo number was measured with rules written to match that benchmark's argument shapes and against an attack that does not adapt; B1 alone defeats the README's own example.

**Every measurement is on 2024 and 2025 models.** Made-up values were about 1% of successful runs and 2 to 4% of real errors then. Nothing here says what the rate is now.
