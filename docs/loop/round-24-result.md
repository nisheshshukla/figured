# Round 24 result: improved; FATURA held read once, 5 of 5 bars pass

Round 24 took two of the use cases the user chose (`docs/loop/round-24-review.md`):
- **omissions:** a field an extraction leaves empty while the document prints a value for it;
- **the output agreeing with itself:** a number the document writes, put in the wrong field or breaking a sum the document keeps.

Every rule is deterministic, and no model was called.

- **Scorecard:** `benchmarks/scorecard.py --round 24`, results in `benchmarks/results/loop/round-24.json`.
  - The verdict is **IMPROVED**: all 5 targets are met and no accuracy metric is worse.
  - `before_call` reads 17.4 µs. The round-end check timed round 23's code and round 24's side by side, both at about 17.3 µs.
- **Held split:** `benchmarks/results/round24_held.json`.
- **Round-end check:** all clear.
  - Every agent report is identical to round 23's: AgentDojo, tau2, Toucan and AgentDyn, 13,652 in all.
  - Python/TS parity shows 0 differences on every set.
  - The invariants hold.
  - The timed tests pass.

## Phases

The three phases were built at once by two builders, each in its own worktree, and merged in order.

| Phase | Change | Target (dev) | Result |
|---|---|---|---|
| 0 (`4abd5db`) | Review, FATURA suite, `benchmarks/fields_suite.py` (every measure through `ground`), scorecard group `fields_dev`, targets, held bars | before any change | committed |
| 1 (`6d258db`) | `omissions=True`: a null or blank field whose name is the whole label of one line printed with a value of its type, or a list record whose row writes the number its neighbours keep in that field | FATURA caught ≥ 30; CORD top-level ≥ 23 | **30.56** and **23.94**. False alarms per 1,000 real nulls: FATURA 0.10, CORD 0.51, CUAD 0.13, VRDU 0, ExtractBench short 0, medium and long 0.06, each under its limit |
| 2 (`4086121`) | At the default: a value printed after another field's label is contradicted (how `misbound`) | FATURA swaps ≥ 65; CORD swaps ≥ 50 | **68.44** (from 1.33) and **51.40** (from 0). No correct extraction newly flagged on any of six extraction sets |
| 3 (`397c124`) | `consistency=True` (`figured.relations`): items sum, charges, quantity × price, percentages. A broken relation is flagged only when one field, changed to the number the document prints on its label line or row, makes it hold | CORD one-number corruptions ≥ 28 | **36.58** (from 15.59). Correct documents flagged: CORD 0, FATURA 0 (600 of whose 4,200 correct invoices print totals that do not add up: notes only), VRDU 0, ExtractBench 0 |

Phase 2 changes default reports on purpose, and only where its rule fires:
- 6,292 corrupted extractions are newly contradicted.
- No gold, nulled-field or text-answer report changed.
- Every RAG, HaluBench, SummEdits, MultiHiertt, ExtractBench, CUAD and VRDU report is byte-identical.

Phases 1 and 3 are opt-in; with them off, every report is byte-identical.

## Held split, once

FATURA (Limam et al., 2023; Zenodo record 10371464, CC-BY-4.0) holds 10,000 synthetic invoices from 50 templates, with OCR text and 18 annotated keys each. A key the template does not print is null in the gold, which makes the gold's nulls a real test for omissions.

The split is by template: one is held when the first byte of sha256 of its name is odd. That gives **29 templates and 5,800 invoices**, with 56,197 filled fields and 48,203 real nulls. It was read once, at HEAD and at 975b74c.

| # | Measure | Setting | Bar | 975b74c | Round 24 | |
|---|---|---|---|---|---|---|
| H1 | omission false alarms per 1,000 real nulls | `omissions=True` | ≤ 0.3 | 0 | **0.041** (2 of 48,203) | pass |
| H2 | gold fields nulled one at a time, caught | `omissions=True` | ≥ 25.0 | 0 | **29.33** | pass |
| H3 | swaps caught (sub_total/total, date/due_date) | default | ≥ 60.0 | 2.34 | **67.39** | pass |
| H4 | correct fields flagged; digit corruptions caught | default | ≤ base + 0.05; ≥ base − 0.1 | 5.63; 99.21 | **5.63; 99.21** | pass |
| H5 | correct invoices flagged beyond the default | `consistency=True` | ≤ 0.1% | 0 | **0** | pass |

The held numbers track dev closely:
- omissions caught: 29.3 held against 30.6 dev;
- swaps caught: 67.4 held against 68.4 dev;
- omission false alarms: fewer on held than on dev.

**What FATURA cannot show.** Its gold has no line items and its totals are random, so `consistency=True`'s catches rest on CORD dev alone. Held tests only that it does not flag an invoice for the document's own arithmetic, and it flags none of 5,800.

**A weakness FATURA's held half shows, unchanged by this round.** At the default, 5.63% of correct held fields are flagged, against 2.79% on dev. These are mostly multi-line addresses and names whose words a template splits across lines. Round 20's `near=True` is the existing answer for them.

## Left for later
- **Two label-line finders:** `figured.relations` has its own small one (`_placed`), and phases 1 and 2 use another, in `figured.labels`. Merging them is a cleanup that needs its own parity run.
- **Omissions as the default** (the review's phase 4): the held bars passed with margin, but the user should decide whether a default should start flagging nulls.
- **Rows for column-order OCR** (the review's phase 3): not built. VRDU's line items stay unchecked by `consistency=True`.
