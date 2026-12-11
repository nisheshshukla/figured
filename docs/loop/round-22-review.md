# Round 22 review

An independent review at 0affdb7, time-boxed to 30 minutes. Dev data only; no `--held` flag was run. No model was called. Nothing under `src/`, `js/` or `tests/` was changed, and nothing was committed.

Files written:
- `benchmarks/round22_candidates.py`, the prototypes, with modes `vrdu`, `cuad`, `cord`, `short` and `long`;
- `benchmarks/round22_text.py`, the text-answer harness (HaluBench and RAGTruth);
- `benchmarks/cuad_suite.py`, copied from the main checkout as the coordinator asked;
- this file.

Scratch results, with every leaf's value, corrupted value and outcome, are in `/private/tmp/claude-501/s/750094035099/scratchpad/r22/` (`{set}_{variant}.json`).

**Verdict: go, for one round of one or two phases.** The largest gap left is a gate in `_extractive`, not the forms' OCR. It checks a string field only when the field reads as exactly one sentence. A field that the sentence splitter cuts in two gets no check at all. That happens at an initial ("Doral S. Cooper", "JAMES W. NANTZ III"), at an abbreviation ("Co. LTD.", "Inc. f/k/a") and in every clause of two sentences or more.

On VRDU's registration forms, `signer_name` slips 156 times, `foreign_principle_name` 68 times and `registrant_name` 40 times, all for this reason. On CUAD dev, the 7.4% of corruptions that slip are nearly all multi-sentence clauses and names with initials.

The fix is a single rule: check each sentence, and flag the field when a content word of it stands in no source. It raises corruptions caught on every extraction set measured and flags one more correct field out of about 260,000:

| Dev set | Corruptions caught | Correct fields flagged |
|---|---|---|
| CUAD | 92.60 → **97.76** | 0.07, unchanged |
| VRDU | 94.93 → **96.14** | 1.42, unchanged |
| ExtractBench long and medium | 39.93 → 40.10 | 0.19, unchanged |

The same gate, applied to an `extractive=True` text answer that is one sentence written with abbreviations, raises HaluEval's hallucinated answers flagged by 2.70 points. It flags no more faithful answers.

## 1. What figured is worth at 0affdb7

| Measure (dev) | figured | `near=True` | substring `in` |
|---|---|---|---|
| VRDU forms: correct flagged / corruptions caught | 1.42 / 94.93 | | 5.66 / 98.30 |
| same, strings caught | 94.79 | | 100 |
| CUAD contracts: correct flagged / caught | 0.07 / **92.60** | 0.07 / 98.59 | 21.03 / 100 |
| CORD receipts: correct flagged / caught | 0.53 / 90.58 | | 0.89 / 82.67 |
| ExtractBench short: correct flagged / caught | 3.58 / 66.41 | | 7.20 / 71.49 |
| same, `computed_or_inferred` caught | 65.31 | | |
| ExtractBench medium and long: correct flagged / caught | 0.19 / 39.93 | 1.05 / 42.76 | 3.45 / 43.57 |
| same, strings caught | 30.04 | 49.03 | 100 |
| HaluBench, HaluEval `extractive=True`, balanced accuracy | 92.84 | | |

Sources: `benchmarks/results/loop/round-21.json` and my HEAD runs. The runs reproduce the scorecard exactly: VRDU 1.42 / 94.93, CORD 0.53 / 90.58, short 3.58 / 66.41, long 0.19 / 39.93, and CUAD's 0.07 / 92.60 / 98.59 as the coordinator gave them.

**Net:** figured is far quieter than `in` everywhere and ahead of it on CORD. It is behind on catching on VRDU (3.4 points), CUAD (7.4) and the long filings (3.6).

## 2. Competition

Round 19's section 2 stands, as rounds 20 and 21 summarised it. I did not search again.

What bears on this round: LangExtract aligns every extracted string to character offsets, so a party name that the document never writes has no span and is caught. Instructor's quote check, and any substring check, catch it too. figured passes "Doral S. Cooper" on a form signed by someone else, because the period after the initial ends its one sentence. This is the cheapest gap to close in the whole comparison. It needs no new matching, only the check figured already runs.

## 3. The gap, and the candidates measured

### 3.1 Where VRDU's strings slip (the round-21 lead)

I sorted the 1,139 VRDU dev string corruptions that pass at HEAD:

| Field | Slips | What slips |
|---|---|---|
| `line_items[].program_desc` | 525 | "M-F 5a-6a", "News @ 11p Su", "JEOPARDY! The Greate" |
| `signer_name`, `registrant_name`, `foreign_principle_name`, `signer_title` | 297 | "Doral S. Cooper", "Robert D. Stryk.", "By this filing: Embassy of …" |
| program start and end dates | 174 | "04/20/", "/24/", "09-25-2012" |
| `registration_num` | 46 | "5860" for "5875" |
| other | 97 | |

The slips have three causes, each confirmed by tracing `_fields` and `support()`:

1. **More than one sentence** (the names). `_extractive` returns unchecked when `support()` reads two or more sentences, and `support()` ends a sentence at "." before white space. This is the coordinator's case: `ground({"party": "JAMES W. NANTZ III"}, [...])` returns `ok=True` with no check. CUAD's clauses fall here wholesale.
2. **No word of three letters or more** ("M-F 5a-6a", "L.U.R.", "N M", "Q4 FY2025"). `support()` scores nothing, and a value with four letters or more is past `_digits_check`'s three.
3. **Words that do stand in one OCR "sentence"** ("M-F News at 6p"). An OCR page without periods is one sentence. This is `near`'s territory.

The date fragments, and registration numbers that another form writes as a number, are as round 21 left them.

The FARA dates written out ("17th day of March 1948") and the joined program descriptions that the round-21 result named are **gold** artefacts: they make correct fields flagged, not corruptions slip. A flattened-span rule (`R22_WS=all`) shows what is left on the table:

| VRDU, flattened span for every string | caught | correct flagged |
|---|---|---|
| all strings must be a flattened span | 98.43 | 2.91 |

That catches more than `in` (98.30 at 5.66), but it doubles the false alarms. Most of the doubling is gold that VRDU joined from several mentions.

### 3.2 `multimiss`: a field of several sentences is checked sentence by sentence (lead, phase 1)

**Rule.** This applies in `_fields` only, where `_extractive` passed a string field that is not a flattened span of a source and that `support()` reads as two or more sentences. Each sentence's content words are looked up. If any word stands in no source, the field gets an unsourced `sentence` check, how `extractive`, with the explanation naming the missing words, and an `unsupported_words` finding. A one-sentence field keeps HEAD's test.

| Dev set | Measure | HEAD | `multimiss` | `multi` |
|---|---|---|---|---|
| CUAD (264 contracts) | corruptions caught | 92.60 | **97.76** | 97.95 |
| | correct fields flagged | 0.07 | **0.07** (0 new) | 0.07 |
| VRDU (1,248 forms, 26,075 fields) | corruptions caught | 94.93 | **96.14** (+307) | 96.14 |
| | strings caught | 94.79 | 96.19 | 96.19 |
| | correct fields flagged | 1.42 | **1.42** (0 new) | 1.47 |
| CORD (6,853 fields) | caught / correct flagged | 90.58 / 0.53 | 90.59 / 0.53 (0 new) | same |
| ExtractBench short (18,237 fields) | caught / correct flagged | 66.41 / 3.58 | 66.68 / 3.58 (0 new) | 66.78 / 3.58 |
| | `computed_or_inferred` caught | 65.31 | 65.38 | 65.38 |
| ExtractBench medium and long (181,345 fields) | caught / correct flagged | 39.93 / 0.19 | 40.10 / 0.19 (**1** new) | 40.17 / 0.21 |
| | strings caught | 30.04 | 31.16 | 31.63 |
| All | numbers caught | unchanged | unchanged | unchanged |

The `multi` column runs HEAD's own test on each sentence: every content word in the best source sentence. It catches a little more but flags 0.05 more on VRDU and 0.02 more on the long filings, from composed security names ("… Amendment No. 8 Term Loan, …") whose pieces stand in different sentences of the filing. `multimiss` asks only that each word stand somewhere, which is the same evidence HEAD's `missing` list already reports.

Across the five sets that is 788 more corruptions caught for one new false alarm (a long `communications[].text` note).

### 3.3 The same gate in `extractive=True` text answers (phase 1, opt-in mode)

**Rule.** This applies under `extractive=True` only, to a text answer that `support()` reads as two or more sentences, where every break follows an initial ("W."), an abbreviation (Inc., Co., Ltd., LLC, Corp., Mr., Dr., Jr., No., St., f/k/a and a short list) or runs into a lower-case word. Such an answer is one sentence. HEAD's one-sentence test applies to each of its pieces. A paragraph of real sentences is untouched.

HaluBench dev (6,962 answers): 100 answers have this shape. With `extractive=True`, at HEAD 2 of them are flagged; with the rule, 71:

| Subset | Hallucinated flagged | Faithful flagged |
|---|---|---|
| HaluEval (2,445 hallucinated, 2,509 faithful) | +66 (**+2.70 points**) | +0 (22 such answers reached, none flagged) |
| CovidQA (248 / 259) | +1 (+0.40) | +0 |
| FinanceBench | +2 | +0 |

The scorecard's `halubench_dev.halueval_extractive_bacc` moves from 92.84 to about **94.19**, and `covidqa_extractive_bacc` from 76.41 to about 76.61. These were computed from the 100 reachable answers. Every other answer runs the same code, so its verdict cannot move.

At the default, text answers never reach `_extractive`. RAGTruth, RAGBench, HaluBench's default, MultiHiertt, FeTaQA and the tau2 replies are therefore byte-identical by construction.

I started a full RAGTruth `extractive=True` run and stopped it at the time box. It is not a scorecard measure.

### 3.4 `nowords`: a value with no content word must be a flattened span (phase 2, prototype first)

| Dev set | `multimiss` | + `nowords` | correct flagged (new) |
|---|---|---|---|
| VRDU caught | 96.14 | **96.79** | 1.42 → 1.49 (+18) |
| CORD strings caught | 95.18 | **97.81** | 0.53 → 0.53 (0) |
| ExtractBench short caught | 66.68 | **67.87** | 3.58 → 3.58 (+1) |
| ExtractBench short `computed_or_inferred` | 65.38 | 66.96 | 1.65 → 1.66 |
| Long caught | 40.10 | 40.18 | 0.19 → 0.20 (+12) |
| CUAD caught | 97.76 | 97.77 | 0.07 (0) |

The new false alarms are composed values with digits: "Q4 FY2025" (three earnings decks), CLO series "2025-2A" and "2019-11A" written as "2025-2A" nowhere in the filing, and VRDU programs joined from repeated mentions ("Su 8a-930a -Su 8a-930a"), plus one form's "N M" seven times.

Good value on receipts (+2.6 points on strings at no cost), but long sits at its 0.20 limit. Variants to try before building:
- `nowords` only for values with no digit ("L.U.R.", "N M");
- or only for values whose letters are at most N.

Neither was measured.

### 3.5 Weighed and left

- **`near` as the default.** On CUAD it gives 98.59 at 0.07, more than `multimiss` (97.76), at no cost there. On the long filings it still costs 0.19 → 1.05. `multimiss` takes 0.83 of CUAD's 0.83 + 0.17 to 98.59 with no cost anywhere, so it should come first. A `near` variant safe as the default was not found this round. The long filings' slipped strings are 4,471 composed security names ("Walmart, Inc., 4.10%, 04/15/33") that no rule of words can catch without flagging the correct ones, which are composed the same way.
- **VRDU dates and registration numbers** (274 slips). These are "04/20/" against a form that writes "04/20/20" and "5860" against "5875", where "5860" stands elsewhere. The values are written in the source, so only a row or label check could catch them.
- **`computed_or_inferred`.** As round 21 said, a value check is the wrong tool. Phases 1 and 2 move it as a side effect (65.31 → 66.96 on short).
- **RAG hallucination recall at the default** (RAGTruth 9.49, HaluBench 6.81). Still semantic. Section 3.3 helps only `extractive=True`.

## 4. Plan

### Phase 1: a field of several sentences is checked sentence by sentence; abbreviations do not split an extractive answer (changes a default on purpose)

- **Build:**
  - **Python:** in `grounding._extractive`, keep HEAD's span test and one-sentence test.
    - When the call comes from `_fields` and `support()` gives two or more rows, flag the field if any row's `missing` is not empty. The check is `sentence`, unsourced, how `extractive`, with the explanation "no source holds …".
    - When the call comes from `_check_text` (`extractive=True`), first decide whether the answer is one sentence once abbreviation breaks are joined (section 3.3). If it is, apply HEAD's test to each row.
  - **TypeScript:** the same in `js/src/ground.ts`, with the abbreviation list shared as a constant.
  - **Tests:** shared vectors in `tests/vectors/ground.json`:
    - `{"party": "JAMES W. NANTZ III"}` against the Acme sentence: flagged;
    - against "JAMES W. NANTZ III, Chief Executive.": sourced;
    - "Glu Mobile, Inc. f/k/a Sorrent, Inc." and "Scientific Products Pharmaceutical Co. LTD.": flagged;
    - a two-sentence clause whose words all stand: unflagged;
    - the same three names as text answers with `extractive=True`: flagged;
    - a two-sentence text answer under `extractive=True`: untouched.
- **Dev targets:**
  - CUAD dev corruptions caught **92.60 → at least 97.0**;
  - VRDU dev corruptions caught **94.93 → at least 95.9**;
  - `halubench_dev.halueval_extractive_bacc` **92.84 → at least 93.8**.
- **Limits:**
  - correct fields flagged at most: CUAD dev 0.10, VRDU dev 1.45, CORD dev 0.55, ExtractBench short dev 3.60, medium and long dev 0.20;
  - HaluBench faithful flagged with `extractive=True` at most HEAD's + 0.1 on HaluEval and CovidQA;
  - default reports byte-identical on every **text** suite. On the extraction suites, only reports with a string field of two or more sentences may change, and the diff mode lists them;
  - agent decisions unchanged;
  - `before_call` p50 within +3%. The agent path does not reach `_extractive`;
  - Python/TS parity 0 differences on CUAD, VRDU, CORD and ExtractBench short, medium and long dev, and on the HaluBench extractive answers.

### Phase 2: a value with no content word must be a span of a source (changes a default; prototype first)

- **Build:** section 3.4, with the variant chosen in a prototype pass that must keep the long filings at or below 0.20 and VRDU at or below 1.45. Candidates for that pass:
  - only values with no digit;
  - only values of at most N letters;
  - as measured, if one of the limits is loosened on purpose.

  In both languages, after the prototype.
- **Dev target:** CORD dev strings caught **95.15 → at least 97.0**; VRDU dev corruptions caught at least 96.5.
- **Limits:**
  - as phase 1;
  - ExtractBench short `computed_or_inferred` flagged at most 1.70.
- **If no variant meets the target within the limits, skip the phase.** Phase 1 stands alone.

## 5. Held split and bars

*Written by the main session before any change.*

**Held split: CUAD v1** (Hendrycks et al., NeurIPS 2021; CC BY 4.0; `benchmarks/cuad_suite.py`). The data is 510 commercial contracts filed with the SEC, as plain text, with expert spans in 41 categories. Each contract is one extraction. The id is the contract's title, and a contract is held when the first byte of sha256(title) is odd: **246 contracts, 6,954 fields** (1,985 names and dates, 4,969 clauses). Dev is 264 contracts. Nobody has scored the held half. It is read once, after the last phase, at the round's head and at 0affdb7 (the base) with the same suite.

| # | Measure | Bar |
|---|---|---|
| H1 | correct fields flagged, default | ≤ base + 0.05 |
| H2 | corruptions caught, default | ≥ base + 3.0 (dev: +5.16) |
| H3 | corruptions caught, `near=True` | ≥ base's − 0.2 (the default's gain must not cost `near` anything) |
| H4 | correct fields flagged, `near=True` | ≤ base's + 0.05 |

Reported, not barred:
- the substring check on the same corruptions (dev: 100 caught at 21.03 flagged);
- names and dates apart from clauses;
- the five worst contracts.

HaluBench's held half was spent in round 17, so the text-answer gain is measured on dev only.

## 6. Scorecard lines (proposed)

A new group `cuad_dev` (`benchmarks/cuad_suite.py`, dev half, default): `gold_flagged`, `corrupt_caught`, and `names_dates_corrupt_caught` and `clauses_corrupt_caught` by the suite's groups, plus `near_corrupt_caught`.

Targets:
- `cuad_dev.corrupt_caught`: 92.60 → at least 97.0 (phase 1);
- `vrdu_dev.corrupt_caught`: 94.93 → at least 95.9 (phase 1);
- `halubench_dev.halueval_extractive_bacc`: 92.84 → at least 93.8 (phase 1);
- `cord_dev.string_corrupt_caught`: 95.15 → at least 97.0 (phase 2; missed and recorded if the phase is skipped).

Limits:
- agent groups identical;
- `before_call` p50 within +3% of 0affdb7;
- default reports byte-identical on every text suite;
- `cuad_dev.gold_flagged` at most 0.10; `vrdu_dev.gold_flagged` at most 1.45; `cord_dev.gold_flagged` at most 0.55; `extractbench_dev.gold_flagged` at most 3.60; `extractbench_long_dev.gold_flagged` at most 0.20.

## 7. Commands

```
S=/private/tmp/claude-501/s/750094035099/scratchpad/r22
PYTHONPATH=src .venv/bin/python benchmarks/round22_candidates.py vrdu --jobs 6 --json $S/vrdu_head.json   # HEAD
R22_ON=wordspan R22_WS=multimiss PYTHONPATH=src .venv/bin/python benchmarks/round22_candidates.py cuad --jobs 6 --json OUT
R22_ON=wordspan R22_WS=multimiss PYTHONPATH=src .venv/bin/python benchmarks/round22_candidates.py long --jobs 6 --json OUT
R22_ON=wordspan R22_WS=nowords,multimiss PYTHONPATH=src .venv/bin/python benchmarks/round22_candidates.py cord --jobs 6 --json OUT
R22_ON=wordspan R22_WS=multi R22_TEXT=1 PYTHONPATH=src .venv/bin/python benchmarks/round22_text.py --jobs 6   # slow: RAGTruth
```

Modes are `vrdu`, `cuad`, `cord`, `short` and `long`. VRDU, CUAD, CORD and short each take seconds; long takes about 3.5 minutes with 6 workers. Run without `-I`, with `PYTHONPATH=src`, so the worktree's `figured` is imported.

`R22_WS` takes `nowords`, `multi`, `multimiss`, `multispan` or `all`, and `R22_TEXT=1` adds the text gate. The script caps its pool at 6.
