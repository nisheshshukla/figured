# Round 20 review

An independent review at 7eab320, time-boxed to 30 minutes (started 08:58, written by 09:05). Dev data only. No model was called, nothing under `src/`, `js/` or `tests/` was changed, nothing was committed. Files written: `benchmarks/round20_candidates.py` and this file. Scratch results: `/private/tmp/claude-501/s/750094035099/scratchpad/r20/` (`long_near*.json`, `short_near2.json`, with every leaf's outcome).

**Verdict: go, for one round of two phases plus an exam, opt-in only.** The largest gap left in the numbers is strings: on ExtractBench medium and long dev, figured catches 29.71% of string fields taken from another document, which a substring check catches 100% of by construction. One cheap rule closes about two thirds of the distance to `in` on the overall corruption rate, but adds false alarms on composed fields, so it ships opt-in.

## 1. What figured is worth at 7eab320

| Measure (dev) | figured | substring `in` |
|---|---|---|
| ExtractBench medium and long, correct fields flagged | 0.19% | 3.45% |
| same, corruptions caught (all fields) | 39.88% | 43.57% |
| same, number digit changes caught | 41.66% | 33.70% |
| same, strings from another document caught | **29.71%** | 100% |
| same, row misreads caught, `rows=True` | 49.15% (numbers flagged 0.30%) | 0.00% |
| ExtractBench short, correct flagged / caught | 3.50% / 65.37% | 7.20% / 71.49% |
| ExtractBench short, strings from another document caught | 77.25% | 100% |

Sources: `benchmarks/results/round19_dev.json` (the `zeros` row, which is HEAD's default after phases 1 and 2; phase 1 was byte-identical and phase 3 is opt-in), the phase 3 commit message, and my own runs below (their number columns reproduce HEAD exactly: 0.03 / 41.66 long, 4.00 / 58.01 short). The agent gate, arithmetic recomputation and wrong-year binding are unchanged and still unique (round 19, section 2). **Net:** figured is quieter than `in` everywhere and beats it on numbers and rows, but still loses to `in` on overall corruptions caught, entirely because of strings.

## 2. Competition

Round 19's section 2 (2026-12-11) stands. I did not search the web this round: the time box did not allow it, and that survey is from today. What competitors have that figured lacks, judged from that table:
- **LangExtract aligns every extracted string to character offsets** (exact, then fuzzy). A string not in the document has no `char_interval`, so a wrong name is caught. figured's extraction check is weaker on strings than this alignment, and weaker than Instructor's plain `re.finditer` on quotes.
- **LlamaExtract and Docling give per-field provenance** (page, span). figured's `citations()` gives a quote per checked value but no span for a string that passed only by "every word in one sentence".
- Nobody else does format-aware numbers, arithmetic, years, argument provenance or rows deterministically. That edge holds.

## 3. Candidates measured on dev data

All are monkeypatches in `benchmarks/round20_candidates.py` (`R20_ON=near`), scored with `extractbench_long_suite.replay` and `summarize`, whole extractions.

### 3.1 `near`: a string field's words must stand near each other (lead, phase 1)

**Cause.** In `grounding._fields`, a string that is not a span of a source passes `_extractive` when every word stands in one source "sentence" (`support_rows`). A PDF text layer's tables have no full stops, so one "sentence" of a long filing holds thousands of words. A security name or vendor name from another document passes when its words are scattered through this one.

**Rule.** After `_extractive` passes a string that is not a span, its words (its checked numbers and dates removed, since they are sourced on their own) must all fall within W = max(200, 3 × length) characters of one occurrence of the rarest word, in the flattened source. Text answers are untouched (patched only inside `_fields`).

| Dev set | Measure | HEAD | `near`, all words | `near`, words only (proposed) |
|---|---|---|---|---|
| Medium and long (181,345 fields) | strings from another document caught | 29.71 | 54.66 | **48.70** |
| | corruptions caught, all fields | 39.88 | 43.60 | 42.71 |
| | correct fields flagged | 0.19 | 1.34 | 1.05 |
| | correct strings flagged | 0.26 | 1.88 | 1.47 |
| | correct verbatim fields flagged | 0.08 | 0.33 | 0.27 |
| | numbers (any measure) | unchanged | unchanged | unchanged |
| Short (18,237 fields) | strings caught | 77.25 | | **79.56** |
| | correct fields flagged | 3.50 | | 3.51 |
| | corruptions caught | 65.37 | | 66.26 |

**Where the false alarms are.** 1,831 of the about 1,900 correct fields `near` flags on medium and long are in one document (`long/real_ishares_iboxx_bond_etfs`, `holdings[].security_name`). The names are composed by the model, "Clear Channel Outdoor Holdings, Inc., 7.50%, 03/15/33": issuer from a group heading, coupon and maturity from a row far below it. 1,967 of the first variant's flags there are `inferred` by ExtractBench's own field rules. Next: 8 in `dd1155` descriptions (`computed`), 5 vendor numbers, 5 addresses.

**Reading.** It is the one rule measured this round that moves the overall extraction rate past `in` (43.60 against 43.57 with all words). Its false alarms concentrate on composed fields, which a caller cannot tell apart from copied ones without the schema's rules. So it is opt-in. Not measured: the text-answer suites (they are untouched by construction, since the patch is scoped to `_fields`, but phase 1 must prove it with the diff mode), speed, and the TS mirror.

### 3.2 Composed fields: words near the record's own row (phase 2, not prototyped)

Most of `near`'s false alarms are list records whose string combines a group heading with values from the record's row. With `rows=True` figured already knows each record's row. The proposal: a record's string whose words are not near each other passes when every word stands either near its record's row or in the nearest heading above that row (the last line before the row that holds no number). Not measured in the time box. Phase 2 must prototype it before building. Its target is in section 4, and it is reverted if missed.

### 3.3 Left

- **Off-row numbers under `rows=True`** (flag a record's number that is in the document but nowhere in its record's block). It cannot be measured with the current suite: `digit` corrupts every leaf at once, so a corrupted record has no row. It needs a one-field-per-record corruption, which belongs in a later exam.
- **`computed_or_inferred` fields** (caught 12.70 against `in`'s 22.03). These fields are not written in the document by definition; a value check is the wrong tool for them.

## 4. Plan

Phase 0, before any change: commit the held split and bars (section 5) and the scorecard lines (section 6).

### Phase 1: `near` for structured extractions, opt-in

- **Build.**
  - **Python:** `ground(..., near=True)` (name to taste), applied only in `_fields` for string leaves that are not a span. Words are the value with its checked values removed, and the window is W = max(200, 3 × length) over `_flat(source)`, with a word index cached per long source like `_flat_long`. The unsourced check is a `sentence` check with how `"extractive"` and an explanation naming the farthest word.
  - **TypeScript:** the same in `js/src/ground.ts` (`{ near: true }`).
  - **Tests:** shared vectors in `tests/vectors/ground.json` with near on.
- **Dev target:** ExtractBench medium and long dev, strings from another document caught, with near on: **29.71 → at least 45**. Correct fields flagged at most 1.2 (1.05 measured).
- **Limits:**
  - Agent decisions unchanged.
  - `before_call` p50 within +3%.
  - Default reports byte-identical on every dev set (the round-19 diff mode).
  - Short dev with near on: correct flagged at most 3.6.
  - Python and TS parity 0 differences.

### Phase 2: composed record strings pass on their record's row and heading (needs `rows=True` and `near=True`)

- **Build:** section 3.2, in both languages, after a prototype in `round20_candidates.py`.
- **Dev target:** ExtractBench medium and long dev, correct fields flagged with near and rows on: **1.05 → at most 0.5**, with strings caught at least 45. The "before" is my `near` run plus `rows=True`; re-measure both together in the prototype first.
- **Limits:** as phase 1, plus `rows=True` alone byte-identical to 7eab320.
- **If the prototype misses the target, skip the phase.** Phase 1 stands alone.

## 5. Held split for round 20 (commit before any change)

Every local split is spent, or spent this round: ExtractBench medium and long held is read by the main session for round 19. A fresh source is needed. **CORD v2** (`naver-clova-ix/cord-v2` on Hugging Face, CC-BY-4.0, not gated) has 1,000 receipts with OCR words grouped by `row_id` and a gold `gt_parse` extraction. Menu items are list records whose strings are copied, not composed: a fair test of `near` and `rows`.

- **Fetch** in phase 0 into `benchmarks/data/cord/` and read with `python -I`. If only the parquet with images is offered, read just the `ground_truth` column; never accept terms. If it is gated or unreachable, the round has no held split and claims dev only.
- **Text:** the receipt's `valid_line` words joined in order, one line per `row_id`. Gold: `gt_parse` with numeric strings parsed to numbers by the same rule as ExtractBench's loader.
- **Split rule:** id = `"{split}/{index}"` over train, validation and test. **Held when the first byte of sha256(id) is odd.** Dev is the even half, usable for phase prototypes.
- **Corruptions:** `extractbench_long_suite`'s `digit` and `shift` rules unchanged. The string pool is the same field from other receipts.

**Reworked by the main session before any change (2026-12-11), from CORD dev.** The draft's H2 (`near` + 15 points) and H4 (rows at least 30%) were set before CORD was measured. On CORD dev (512 receipts, 6,853 fields), at aa2195e with the `near` prototype:
- strings from another receipt caught rise from 66.37% to 71.36% (+4.99);
- correct fields flagged stay at 0.53% (strings 1.20%);
- `rows=True` catches 0.74% of row misreads, because a receipt's records hold too few located values for a row.

Receipts are short, so `near`'s window covers most of a receipt: CORD tests whether `near` transfers and stays quiet, not its full gain, which is measured on ExtractBench long dev. Row misreads on receipts become a reported measure, not a bar: this round does not change the row check, and dev already shows it does not reach receipts.

| # | Measure (CORD held) | Bar | Falsifies |
|---|---|---|---|
| H1 | correct fields flagged, default | ≤ substring's, and ≤ aa2195e's + 0.1 | that defaults are unchanged and quiet on a new format |
| H2 | strings from another receipt caught, `near` on | ≥ aa2195e's default + 3.0 points | that `near` transfers to receipts (dev: +4.99) |
| H3 | correct fields flagged, `near` on | ≤ aa2195e's default + 0.3 | that `near`'s false alarms stay low on copied fields (dev: +0.00) |
| H4 | correct numbers flagged, `rows=True` | ≤ default + 0.5 | that the row check adds no false alarms on a new format (row misreads caught: reported only, dev 0.74%) |
| H5 (only if phase 2 ships) | correct fields flagged, near and rows on | ≤ H3's value | that phase 2 does not cost on copied fields |

Report each beside the substring check, and print the five worst receipts. Read once, after the last phase; the split is then spent.

## 6. Scorecard lines (committed by the main session in phase 0)

The `extractbench_long_dev` group adds `near_string_corrupt_caught`, `near_corrupt_caught` and `near_gold_flagged` (near on) and `near_rows_gold_flagged` (near and rows on), once `ground` takes `near`. Targets:
- `near_string_corrupt_caught`: 29.71 → at least 45 (phase 1);
- `near_rows_gold_flagged`: 1.05 → at most 0.5 (phase 2, a ceiling; if phase 2 is skipped this target is missed and recorded).

Limits:
- agent groups identical;
- `before_call` p50 within +3% of aa2195e;
- default reports byte-identical on every dev set;
- `near_gold_flagged` at most 1.2;
- ExtractBench short dev with near on, correct flagged at most 3.6.

## 7. Commands

```
R20_ON=near .venv/bin/python -I benchmarks/round20_candidates.py long --jobs 3 --json OUT
R20_ON=near .venv/bin/python -I benchmarks/round20_candidates.py short --jobs 1 --json OUT
.venv/bin/python -I benchmarks/round20_candidates.py long --jobs 3     # HEAD
```

Each long run took about 2 minutes with 3 or 4 workers.
