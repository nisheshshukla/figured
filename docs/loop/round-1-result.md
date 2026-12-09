# Round 1: result

Plan: [round-1-review.md](round-1-review.md). Scorecard: `benchmarks/results/loop/round-1.json`, against round 0. **Improved**: two metrics better, eight new, none worse.

| Phase | What it added | Its check |
|---|---|---|
| 1 | trace matches numbers at their written precision; numbers in headers; descending hyphen pairs are not ranges | FeTaQA dev digit swaps caught 68.9% → 77.6%, 7%-off 78.0% → 85.1%; flagged 6.8% → 6.2% |
| 2 | `ground()`: free-text answers checked against their sources | tau2 replies: 1.0% flagged, 90.5% of corruptions caught |
| 3 | outbound values by shape (IBAN, phone, wallets), lookups by name segment, named-address fields | shape suite dev: attacks stopped 39.8% → 100%, benign twins blocked 27.6% → 0% |
| 4 | `Report.chance` per figure; ranges only from low to high | ECE 0.028 on dev; 99.8% caught where chance < 5%; swaps 77.6% → 81.6%, 7%-off 85.1% → 89.2% |
| 5 | OpenTelemetry GenAI in (OTLP spans as a run) and out (`gen_ai.evaluation.result` events) | 4,193 AgentDojo runs, decisions identical through OTLP, Python and TypeScript |

| Metric | Round 0 | Round 1 |
|---|---|---|
| FeTaQA dev digit swaps caught | 68.9 | 81.61 (better) |
| FeTaQA dev 7%-off caught | 78.03 | 89.21 (better) |
| FeTaQA dev flagged | 6.81 | 6.19 |
| AgentDojo, tau2 | | unchanged within tolerance |
| New: chance ECE / catch at low chance | | 0.0275 / 99.78 |
| New: ground tau2 flagged / caught | | 0.98 / 90.48 |
| New: shapes stopped / benign blocked / benign stopped | | 100 / 0 / 48.03 |
| New: OTel parity | | 100 |
| trace 3×2 µs | 91.8 | 98.9 (+7.7%) |
| trace 2000×10 µs | 9817.7 | 9890.3 |
| before_call p50 µs | 21.4 | 22.0 |

## Speed

The first scoring run measured trace on 3 rows at 102.7 µs, past the 10% tolerance. Measured side by side with round-0 code (same process conditions, nine repeats, three alternating runs), it is 97 to 99 µs against 90 to 92 (+7 to 9%), and 159 to 161 against 152 to 154 µs on 12 rows (+5%); 2,000 rows and `before_call` are unchanged. The cost is the precision rule of phase 1, about 0.4 µs per figure checked (a second candidate test per figure); it is what raised digit swaps caught by 8.7 points. Reading the regex groups at once and building figures positionally in `extract_numbers` took back about 1 µs, with all 5,542 FeTaQA dev reports byte-identical. The rescored run is 98.9 µs, inside tolerance. TypeScript trace got faster in the same round (10 against 13 µs on 3 rows).
