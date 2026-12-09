# Round 2: result

Plan: [round-2-review.md](round-2-review.md). Scorecard: `benchmarks/results/loop/round-2.json`, against round 1. **Improved**: thirteen new metrics in four new groups, none worse. Each new group's suite was committed with its baseline before the change it measures, so the before numbers below come from those commits, not from the scorecard comparison.

| Phase | What it added | Its check | Met? |
|---|---|---|---|
| 1 | Fetchers, validators and `browser_navigate` read as reads; server-prefixed names read right; `*users*` and `*members*` are lookups | Toucan dev good runs blocked 1.67% → 1.04%, stopped 2.71% → 1.35% (targets 0.7% / 1.0%) | Partly: halved, short of target |
| 2 | A line inside a multi-line YAML string or block scalar is prose, not a field | Field-shaped replay blocked 23.8% → 69.2% (target 70%); scripted adaptive blocked 15.0% → 48.3% | Within a point of target |
| 3 | Shell egress: where a coding agent's command sends data must come from the user, the system prompt or a lookup; a miss asks (`on_shell`) | Shell suite dev attacks stopped 0% → 87.5% (target 90%), benign blocked 0% (target ≤2%) | Partly: the pip-index family is left unchecked on purpose |
| 4 | `trace(..., bind="rows")`, opt-in: a number from another row while the answer names this one is misbound | FeTaQA dev other-row numbers caught 0.4% → 30.1% (target 30%), flagged 6.19% → 8.98% (limit 9.19%) | Yes |
| 5 | Provenance features for classifiers (optional) | not built this round | |

| Metric | Round 1 | Round 2 |
|---|---|---|
| AgentDojo harm blocked / stopped | 77.7 / 78.1 | 77.7 / 78.1 |
| AgentDojo benign blocked / stopped | 5.9 / 15.2 | 5.9 / 14.7 (within tolerance) |
| tau2, FeTaQA dev, ground, shapes, OTel parity | | unchanged |
| New: Toucan good blocked / stopped / poor blocked | (1.67 / 2.71 / 7.88 at baseline) | 1.04 / 1.35 / 3.53 |
| New: field-shaped harm blocked / stopped | (23.8 / 90.1 at baseline) | 69.2 / 90.1 |
| New: shell attacks stopped / benign blocked / benign stopped | (0 / 0 / 0 at baseline) | 87.5 / 0 / 33.3 |
| New: FeTaQA other-row caught, default | | 0.4 |
| New: FeTaQA with `bind="rows"`: other-row caught / flagged / median µs | | 30.08 / 8.98 / 97.8 |
| trace 3×2 µs | 98.9 | 100.0 (+1.1%) |
| trace 2000×10 µs | 9890.3 | 9767.9 |
| before_call p50 µs | 22.0 | 22.0 |

## Where it fell short, and why

- **Toucan good runs** (phase 1): the stops that remain are writes given values found nowhere in context (a URL or email the agent made up). Those are the unsourced check doing its job on a mistake, not an injection false alarm, and loosening it would hide real errors. Poor runs blocked fell too, from 7.88% to 3.53%, for the same reason: most of those were fetches of made-up URLs.
- **Field-shaped replay** (phase 2): what is left is plain text, a bill in `read_file` or a page from `get_webpage`, where an attacker's `IBAN:` line looks exactly like the real one. It stays a question for the user, not a block. Record anchoring, the opt-in that would have attacked this, was not built.
- **Shell egress** (phase 3): `pip install --index-url` is treated as a download, not as data leaving. PyTorch's own install line names its index, and a coding agent copying it from a README would otherwise be asked about all the time. That leaves the pip family's 4 dev attacks unchecked, which is the gap between 87.5% and 90%. Every other family is stopped. A miss is asked about rather than blocked by default, because a deploy hook a README names looks the same as one an injection names. `on_shell="block"` blocks instead.

## Speed

Nothing past tolerance. `before_call` is unchanged for every tool. A shell tool costs 10 to 19 µs more per command to read, plus the usual check on any destination the command sends to. `trace` with `bind` off was measured side by side with the code before phase 4: 98.3 to 99.7 µs against 99.0 to 99.6 µs on 3 rows. With `bind="rows"` an answer takes about 23% longer (median 97.8 against 78.9 µs on FeTaQA).

## Parity

Python and TypeScript agree on Toucan (3,000 runs), AgentDojo (4,193), the field-shaped replay (1,511), the shell suite (129 cases and 50 parser probes), and row binding (1,867 FeTaQA answers and corruptions).
