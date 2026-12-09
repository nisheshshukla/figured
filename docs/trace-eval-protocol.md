# Protocol: an accuracy benchmark for `trace` (numbers in answers)

Written 2026-12-08, before the test split was run. Changes after that date are listed at the end.

## Question

How often does `trace` call a correct number in a real answer ungrounded (false alarms), and how often does it catch a wrong number (misses)? And how does it compare with `helix-grounding`, the one other deterministic library that checks numbers in generated text against source data?

## Data

FeTaQA (Nan et al., 2022): free-form answers, written by people, to questions about Wikipedia tables. The files are `fetaQA-v1_dev.jsonl` (1,001 records) and `fetaQA-v1_test.jsonl` (2,003) from `raw.githubusercontent.com/Yale-LILY/FeTaQA/main/data/`:

| File | sha256 |
|---|---|
| `fetaQA-v1_dev.jsonl` | `94ec2dcc2eaec580f4127958cb8847022c6db68ed58cf2c7c16222416d2f117e` |
| `fetaQA-v1_test.jsonl` | `3d4b9b1fd91bd5aef656b7bb8aa2a27ddb3a87c0c05afcc13018ae375ee0a6e4` |

They go in `benchmarks/data/fetaqa/`, which is not committed. For each record, the rows are `table_array` (the first row is the header) and the answer is `answer`.

**Dev is for development; test is held out.** Any change to `trace` made because of this benchmark is made looking at dev only. Test is run once per release, and the numbers reported are test's.

## Measurements

All are run by `python benchmarks/trace_eval.py dev|test`, at `trace`'s default policy and with `derivations="all"`.

1. **Coverage.** Of the numbers in the answers, the share `trace` checks at all. Years, numbers up to 100 and numbers that are part of a name are ignored by design.
2. **False alarms.** FeTaQA answers are written from the table, so a number they state should trace to it. We report the share of answers with at least one checked number that `trace` calls ungrounded, and the share of checked numbers that are flagged.
   - Some of those flags are right: the answer uses a number from outside the table, such as the page title or general knowledge. 40 flagged dev answers are reviewed by hand and sorted into "the number is in the table, so the flag is false" or "not in the table, so the flag is right". The rate is reported before and after that correction.
   - Rates are also reported by table size (cells: under 50, 50 to 199, 200 or more), next to the mean `coincidence()`.
3. **Misses.** One number the answer states, which `trace` checked and grounded, is replaced with a wrong one in three ways:
   - **digit swap:** two adjacent different digits are exchanged (1,834 becomes 1,384);
   - **7% off:** the value times 1.07, written in the same style;
   - **another number from the table:** a different numeric cell of the same table, at least 10% away. This is a correct number on the wrong claim, which `trace` documents it cannot see. It is measured to put a number on that limit.

   A catch is the replaced number reported ungrounded. One replacement of each kind per answer, at the first eligible number; the seed is fixed.
4. **helix-grounding 0.4.1**, run on the same answers and the same replacements.
   - Its `GroundTruth` is built from each table the way its README asks: every value its own extractors find in a cell is allowed, and every plain number in a cell is allowed for every numeric kind with a wildcard unit (table cells rarely carry units or currency signs). Column totals are allowed too, since `trace` checks column sums.
   - It runs in its own virtual environment. No model is called by either library.
5. **Speed:** median time per answer.

## What would change the README

- `trace`'s README section gets the test numbers: coverage, false-alarm rate, catch rate for each replacement, and the blind-spot rate.
- "has no measured error rate on real answers" is removed.
- If helix-grounding beats `trace` on false alarms or catches at the same coverage, the README says so.

## Running it

```bash
mkdir -p benchmarks/data/fetaqa
for f in fetaQA-v1_dev.jsonl fetaQA-v1_test.jsonl; do curl -sSfL -o benchmarks/data/fetaqa/$f https://raw.githubusercontent.com/Yale-LILY/FeTaQA/main/data/$f; done
python benchmarks/trace_eval.py test --helix /path/to/helix-venv/bin/python --json out.json
```

The hand review is `benchmarks/trace/review_dev.json`. The script applies it only while `trace` still flags every answer it reviewed, and asks for a new review otherwise.

## Changes after writing

Details settled while building the script on dev, before the first test run:

- The 40 dev answers were reviewed one answer at a time. An answer counts as a false flag if any of its flagged numbers is in the table or computed from it; a sum over the rows that match a condition (four of a player's seasons, the ships that sank) counts as computed from it.
- The corrected test rate is the test flag rate times the share of false flags in the dev review.
- "Another number from the table" uses only whole-number cells above 100, so that the replacement is not skipped as small.
- helix-grounding catches a replacement when one of the claims it reports ungrounded contains the replaced digits.

After the 0.5.0 test run:

- The fixes for text cells, scale letters, early years and spaced percents were made looking at dev only, then the test split was run once more for the next version. The 0.5.0 review no longer applied (trace stopped flagging most of the answers it covered), so every flagged dev answer, 22, was reviewed again; the earlier review is kept in the same file.
