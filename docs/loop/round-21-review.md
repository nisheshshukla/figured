# Round 21 review

An independent review at 5c89b6d, time-boxed to 30 minutes (it ran to about 45, waiting on the long runs). Dev data only. No model was called, nothing under `src/`, `js/` or `tests/` was changed, nothing was committed. Files written: `benchmarks/round21_candidates.py` and this file. Scratch results, with every leaf's outcome: `/private/tmp/claude-501/s/750094035099/scratchpad/r21/` (`cord_*.json`, `short_*.json`, `long_*.json`).

**Verdict: go, for one round of two phases.** The largest gap left is not the one round 20 named. On receipts, where figured catches 66.37% of strings from another receipt against a substring check's 100%, 811 of the 985 strings that slip (82%) are **numbers held in a string field**: "25.000", "Rp 14.545", "1.00", "x2". figured checks none of them. A string field goes through the text check, and the text check leaves numbers up to 100 unchecked, which is how it reads "25.000" (25.0, not Indonesian twenty-five thousand). One rule, scoped to structured fields, closes most of it: CORD dev strings caught 66.37 → **95.15**, all corruptions 78.14 → **90.58** (substring: 82.67), with not one more correct field flagged. The second phase makes `rows=True` reach receipts, which round 19 and round 20 both left at about 1%.

## 1. What figured is worth at 5c89b6d

| Measure (dev) | figured | substring `in` |
|---|---|---|
| CORD receipts, correct fields flagged | 0.53% | 0.89% |
| same, corruptions caught (all fields) | 78.14% | 82.67% |
| same, numbers caught / strings caught | 87.10% / **66.37%** | 69.48% / 100% |
| same, row misreads caught, `rows=True` | **0.74%** | 0.00% |
| ExtractBench medium and long, correct flagged | 0.19% (`near`: 1.05) | 3.45% |
| same, corruptions caught | 39.88% (`near`: 42.71) | 43.57% |
| same, strings caught | 29.71% (`near`: 48.70) | 100% |
| same, row misreads caught, `rows=True` | 49.15% (numbers flagged 0.30) | 0.00% |
| ExtractBench short, correct flagged / caught | 3.50% / 65.37% | 7.20% / 71.49% |
| same, `computed_or_inferred` caught | 64.50% | 71.30% |

Sources: `benchmarks/results/loop/round-20.json` and my HEAD runs (`round21_candidates.py` with `R21_ON` empty), which reproduce the scorecard exactly (long 0.19 / 39.88 / 41.66; rows 49.15 / 0.30; short 3.50 / 65.37 / 58.01; CORD 0.53 / 78.14, shifts 0.74). **Net:** figured is quieter than `in` everywhere and ahead on numbers and rows, but still behind it on corruptions caught on every extraction set, because of strings.

## 2. Competition

Round 19's section 2 stands, as round 20's review summarised it; I did not search again. The point that bears on this round: LangExtract aligns every extracted string to character offsets, and LlamaExtract and Docling give per-field provenance. A wrong "25.000" in their output has no span and is caught. In figured's it passes with no check at all, so `citations()` cannot even say it was not looked at. Instructor's `re.finditer` on quotes would catch it too. Format-aware numbers, arithmetic, years and the agent gate remain figured's own.

## 3. The gap, and the candidates measured

### 3.1 Where the strings slip

I ran `ground(..., near=True)` on CORD dev's string corruptions and sorted the 985 that pass:

| Kind of slipped string | Count | Example |
|---|---|---|
| a number in a string field, no letters | 623 | "25.000", "14.545", "1.00", "2.00" |
| a number with a letter or a currency | 188 | "x1", "2X", "Rp 25.000", "13.00xITEMs" |
| words (`near`'s territory) | 19 | `menu.sub[].nm` |
| the same digits written another way | 8 | |

None of the first two kinds gets any check: `ground({"a": "25.000"}, ["TOTAL 31,500"])` returns an empty report, as do "Rp 25.000", "1.00", "x1" and "total 25.000". The text check skips numbers of 100 or less (`ground("The total is 12.50 dollars.", ...)` has no check either; 125.50 is checked), and reads "25.000" as 25.0. That is right for prose, where small numbers are noise; it is wrong for a field, where figured already holds that "counts are not exempt" for number-typed fields. The hole is in format, not in figured's matching: a schema that types `price` as a string (as CORD's, and many invoice schemas, do) turns off the number check.

ExtractBench long and medium barely have this (its strings are names), which is why round 20 did not see it: the gap there is words, and `near` took it.

### 3.2 `numstr`: a number-like string field must be written as such (lead, phase 1)

**Rule.** In `_fields` only: a string leaf with a digit, at most 3 letters, for which the text check produced no check at all (no number, no date) must have each of its digit runs (`[0-9]+([.,][0-9]+)*`) standing as a whole token in one source, or be a span of one source (flattened). Otherwise an unsourced `number` check, how `as_written`, naming the runs no source writes. Text answers are untouched (the patch is scoped to `_fields`).

| Dev set | Measure | HEAD | `numstr` | substring |
|---|---|---|---|---|
| CORD (512 receipts, 6,853 fields) | strings from another receipt caught | 66.37 | **95.15** | 100 |
| | corruptions caught, all fields | 78.14 | **90.58** | 82.67 |
| | correct fields flagged | 0.53 | **0.53** | 0.89 |
| | correct strings flagged | 1.20 | 1.20 | 2.03 |
| | with `near` too: strings / all caught | 71.36 / 80.30 | 96.51 / 91.17 | |
| ExtractBench short (18,237 fields) | strings caught | 77.25 | 79.34 | 100 |
| | corruptions caught | 65.37 | 66.17 | 71.49 |
| | correct fields flagged | 3.50 | 3.58 | 7.20 |
| | `computed_or_inferred` caught / flagged | 64.50 / 1.62 | 65.31 / 1.65 | 71.30 / 6.06 |
| ExtractBench medium and long (181,345 fields) | correct flagged / corruptions caught | 0.19 / 39.88 | 0.19 / 39.88 | |
| | strings caught | 29.71 | 29.72 | |
| All three | numbers (any measure) | unchanged | unchanged | |

**The new flags on correct short fields** (14, +0.08 points): 10 are one census table whose values ("32.6", "100.0") the text layer writes split or differently, 2 are reason codes "0036" and 2 are recipient IDs, all where the source's text layer does not hold the value as one token. A first draft that also ran on fields the date check had sourced flagged 46 (dates "12/17/2009" whose "12" stands only inside the date); that is why the rule runs only on fields with no check at all.

**Reading.** It changes a default on purpose: a value the field states is checked, as number fields already are. It is narrow (no change on the long filings, where strings are names), it adds no false alarm on receipts, and it moves CORD past the substring check on the overall rate, 90.58 against 82.67, the first extraction set where figured beats `in` on both axes at the default.

### 3.3 `anchor`: a record's name finds its row (phase 2, opt-in under `rows=True`)

**Cause.** `_row_of` needs three located values (non-small numbers, or strings of six characters holding a digit). A receipt line holds a name, a count under 100, and one price: one located value, so no row and no row check (0.74%).

**Rule.** A record's string field with no digit, of four letters or more, standing on exactly one line of the source (as written, not inside a longer word) is an anchor; when the record's anchors agree on one line, that line is its row. Variants limit when the anchor overrides HEAD's rule.

| Variant | CORD row misreads caught (542) | CORD correct numbers flagged | Long row misreads caught (11,290) | Long correct numbers flagged | Long correct fields flagged |
|---|---|---|---|---|---|
| HEAD, `rows=True` | 0.74 | 0.00 | 49.15 | 0.30 | 0.27 |
| anchor always | 51.11 | 0.00 | 26.02 | 1.07 | 0.49 |
| anchor only with fewer than 3 located (`R21_ANCHOR_ONLY=1`) | **50.55** | **0.00** | 49.24 | 0.65 | 0.37 |
| anchor only with at most 1 located (`R21_ANCHOR_MAXLOC=1`) | **41.14** | **0.00** | **49.21** | **0.39** | 0.30 |

CORD correct fields flagged stay at 0.53 in every variant. The anchor transfers the row check to receipts (0.74 → 50.55), but on the filings an anchor that overrides a two-value record's numbers costs: correct numbers flagged 0.30 → 0.65, past round 19's 0.45 ceiling. Using the anchor only when a record has at most one located value keeps the filings inside the ceiling (0.39, with row misreads caught 49.21) and still takes receipts from 0.74 to 41.14. That is the best trade measured, with little room on either side.

### 3.4 Weighed and left

- **Strings on the long filings at the default** (29.71; `near` 48.70). Making `near` the default costs 0.19 → 1.05 correct flagged (0.48 with rows) on the filings. That is a policy choice, not a measurement this round can settle; `numstr` does not touch it.
- **`computed_or_inferred`** (64.50 short, 12.71 long, against 71.30 and 22.03 for `in`). By ExtractBench's own rules these values are not written in the document; a substring check "catches" them by flagging 6.06% to 8.27% of correct ones. A value check is the wrong tool, and `numstr` moves it by 0.81 points as a side effect.
- **RAG hallucination recall** (RAGTruth 9.49%, HaluBench 6.81%, RAGBench 26.4%). There is no simple deterministic baseline on these sets that figured loses to in the round-14 to round-17 records, and closing them needs semantic checks; not measured this round.
- **`tight`** (a narrower or ordered `near` window) is in the script but was not run: on CORD only 19 slipped strings are words, so it has at most 0.6 points to gain there.

## 4. Plan

### Phase 1: number-like string fields are checked as written (changes a default on purpose)

- **Build.**
  - **Python:** in `grounding._fields`, after `_check_text`, the rule of 3.2 for a string leaf with a digit, at most three letters, and no check: each digit run a whole token of one tool source (indexed once per source, like `_word_places`), and with two or more runs, the runs written in that source in order, each pair apart by one to three characters that are neither letter nor digit ("04/06/" needs "04/06" somewhere, not a 04 and a 06 anywhere); or the flattened value a span of one. Otherwise an unsourced `number` check, how `as_written`, explanation naming the runs, and an `unsourced` finding.
  - **TypeScript:** the same in `js/src/ground.ts`.
  - **Tests:** shared vectors in `tests/vectors/ground.json`: "25.000" against "TOTAL 31,500" (flagged), against "25.000" (sourced), "Rp 25.000", "x2", "13342B105" against "13342B 105" (a span, sourced), "12/17/2009" (a date, untouched), a text answer "The total is 12.50" (untouched).
- **Dev target:** CORD dev strings from another receipt caught at the default, **66.37 → at least 90**; all corruptions caught at least 88 (above substring's 82.67).
- **Limits:**
  - CORD dev correct fields flagged at most 0.60 (0.53 measured);
  - ExtractBench short dev correct flagged at most 3.65 (3.58 measured); medium and long at most 0.20 (0.19);
  - default reports byte-identical on every **text** suite (RAGTruth, RAGBench, HaluBench, MultiHiertt, FeTaQA, tau2 replies); on the extraction suites only reports holding a number-like string field change, and the diff mode lists them;
  - agent decisions unchanged;
  - `before_call` p50 within +3%;
  - Python/TS parity 0 differences on CORD dev and ExtractBench short, medium and long.

### Phase 2: a record's name anchors its row, under `rows=True` (opt-in)

- **Build:** section 3.3, the variant chosen in a prototype pass that must keep the long filings within round 19's ceiling (correct numbers flagged at most 0.45 with rows). Candidates for that pass: the `R21_ANCHOR_MAXLOC=1` variant as measured (CORD 41.14, long numbers flagged 0.39); an anchor only when no located value of the record stands on another record's anchored line; an anchor of eight letters or more on filings. In both languages, after the prototype.
- **Dev target:** CORD dev row misreads caught with `rows=True`, **0.74 → at least 40**, correct numbers flagged at most 0.10.
- **Limits:** as phase 1, plus: ExtractBench long dev with rows, row misreads caught at least 49.0 and correct numbers flagged at most 0.45; `rows=True` off byte-identical to phase 1.
- **If no variant meets both the CORD target and the long ceiling, skip the phase.** Phase 1 stands alone.

## 5. Held split and bars

*Written by the main session after the review, before any change.*

**The ordering rule ("joined").** VRDU's ad-buy forms hold date fragments as strings ("04/06/", "20-05/09/20"). The review's rule asks only that each run be a token somewhere in the source, and a "04" and a "06" stand in most forms. Measured on dev with the review's patch and with the order rule above (same correct fields flagged in every set):

| Dev set | HEAD caught | `numstr` | `numstr` + order | correct flagged |
|---|---|---|---|---|
| VRDU, all corruptions | 87.14 | 91.77 | **94.93** | 1.42 → 1.42 |
| VRDU, strings | 85.72 | 91.11 | **94.79** | 1.64 → 1.64 |
| CORD, strings | 66.37 | 95.15 | 95.15 | 1.20 → 1.20 |
| ExtractBench short, all | 65.37 | 66.17 | 66.41 | 3.50 → 3.58 |
| ExtractBench medium and long, all | 39.88 | 39.88 | 39.93 | 0.19 → 0.19 |

Phase 1 builds the rule with the order check.

**Held split: VRDU** (Wang et al., KDD 2023; CC BY 4.0; `benchmarks/vrdu_suite.py`). FCC political ad-buy invoices (9 fields and a list of line items) and DOJ FARA registration forms (6 fields), OCR text as released, every gold value a span of it. Id `{corpus}/{file}`, held when the first byte of sha256(id) is odd: **1,308 forms, 25,941 fields** (3,859 numbers, 4,682 line items). Dev is 1,248 forms. Nobody has scored the held half. It is read once, after the last phase, at the round's head and at 5c89b6d (the base) with the same suite.

| # | Measure | Bar |
|---|---|---|
| H1 | correct fields flagged, default | ≤ base + 0.10 |
| H2 | corruptions caught, default | ≥ base + 4.0 (dev: +7.79) |
| H3 | strings from another form caught, default | ≥ base + 5.0 (dev: +9.07) |
| H4 | numbers caught, default | ≥ base − 0.2 (phase 1 leaves numbers alone) |
| H5 | correct numbers flagged, `rows=True` | ≤ default's + 0.3 (phase 2 must not misfire on forms written one cell per line) |

Reported, not barred: the substring check on the same corruptions (dev: 98.30 caught at 5.66 flagged), row misreads caught with rows (dev: 0 of 2,126; VRDU's text has one table cell per line), each corpus apart, and the five worst forms.

## 6. Scorecard lines (committed by the main session in phase 0)

A new group `cord_dev` (`benchmarks/cord_suite.py`, dev half, the default and `rows=True`):
- `cord_dev.gold_flagged`, `cord_dev.corrupt_caught`, `cord_dev.string_corrupt_caught` (default), `cord_dev.rows_shift_caught` and `cord_dev.rows_number_gold_flagged` (`rows=True`).

A second new group `vrdu_dev` (`benchmarks/vrdu_suite.py`, dev half, default): `gold_flagged`, `corrupt_caught`, `string_corrupt_caught`, `number_corrupt_caught`; target `vrdu_dev.corrupt_caught` 87.14 → at least 93 (phase 1), limit `vrdu_dev.gold_flagged` at most 1.50.

Targets:
- `cord_dev.string_corrupt_caught`: 66.37 → at least 90 (phase 1);
- `cord_dev.rows_shift_caught`: 0.74 → at least 40 (phase 2; missed and recorded if the phase is skipped).

Limits:
- agent groups identical;
- `before_call` p50 within +3% of 5c89b6d;
- default reports byte-identical on every text suite;
- `cord_dev.gold_flagged` at most 0.60; `extractbench_dev.gold_flagged` at most 3.65; `extractbench_long_dev.gold_flagged` at most 0.20, `rows_number_gold_flagged` at most 0.45, `rows_shift_caught` at least 49.0.

## 7. Commands

```
.venv/bin/python -I benchmarks/round21_candidates.py cord --jobs 6 --json OUT            # HEAD, default
R21_ON=numstr .venv/bin/python -I benchmarks/round21_candidates.py cord --jobs 6 --json OUT
R21_ON=numstr .venv/bin/python -I benchmarks/round21_candidates.py short --jobs 3 --json OUT
R21_ON=numstr .venv/bin/python -I benchmarks/round21_candidates.py long --jobs 6 --json OUT
R21_ON=anchor R21_ANCHOR_ONLY=1 .venv/bin/python -I benchmarks/round21_candidates.py cord --jobs 6 --rows
R21_ON=anchor R21_ANCHOR_ONLY=1 .venv/bin/python -I benchmarks/round21_candidates.py long --jobs 6 --rows
```

CORD and short take seconds; each long run about 3 to 4 minutes with 3 workers. The script caps its pool at 6.
