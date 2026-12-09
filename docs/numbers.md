# figured.trace: reference


## What counts as grounded

Every substantive number in the text must match something the rows could legitimately produce, to the precision the number is written with: "4.82M" must be within 10,000 of it, "13,936" within 1, "48.7%" within 0.1 points, and never more than 1.5 percent away. A cell written more coarsely than the figure ("13,940" for "13,936") lends its own precision. After "about", "around", "nearly", "roughly", "over", "under", "more than", "up to" and the like, the figure's own precision applies even when it is looser than 1.5 percent ("about $5M" for 4.82M). A figure with a scale word ("1.2M", "16 thousand", "₹48L") is read the way CLDR's compact formats round, to two significant digits: it may be off by half that digit's place value, so "$1.2M" grounds 1,234,567 and "12K" grounds 12,450, while "$1.3M" for 1,234,567 is still caught. `precision="relative"` turns this off and allows 1.5 percent for every figure, as before 0.6.

Default derivations are cells, numbers written inside text cells, column sums and means, a cell's share of its column total (for percentages), and adjacent-cell row sums. A row sum counts only for a figure whose clause says it is a total ("in total", "combined", "altogether", "overall", "sum", "together", "in all"): on FeTaQA's dev split, every other row-sum match was a wrong number passing (a dollar amount plus an order count), and with the gate 7%-off values caught rose from 89.2% to 92.4% with no change in answers flagged. The pairwise kinds below need `derivations="all"`.

| Derivation | Example | Explanation you get back |
|---|---|---|
| cell | "$4,820,000 in revenue" | `revenue[North America] = 4,820,000` |
| text | "fourth in the 110m hurdles" | `event[2008] reads "110 m hurdles (99 cm)"` |
| column sum | "combined, $9.9M" | `sum of revenue over 3 rows = 9,900,000` |
| adjacent-cell sum | "the first three quarters total 1,200" | `q1..q3[Widgets] summed = 1,200` |
| sum | "North America and Europe together, $7.97M" | `revenue[North America] + revenue[Europe] = 4,820,000 + 3,150,000 = 7,970,000` |
| difference | "$1.67M more than Europe" | `revenue[North America] − revenue[Europe] = 4,820,000 − 3,150,000 = 1,670,000` |
| ratio | "1.28 times Europe's orders" | `orders[North America] ÷ orders[Europe] = 1.28` |
| percent | "Europe is 65% of North America" | `revenue[Europe] ÷ revenue[North America] = 65.35%` |
| percent change | "grew 53%" | `(revenue[North America] − revenue[Europe]) ÷ revenue[Europe] = 53.02%` |

With `derivations="all"`, sums, differences, ratios, and percentages are searched within a row and across rows. A stated range such as "between $9 and $10 million" or "$466-$538" is grounded when a candidate lies inside it; a hyphen from a larger number to a smaller one ("the 777-8", "won 15-10") is a name or a score, not a range. Plain numbers at or below 100 and bare four-digit years are ignored by default, because "top 5 regions in 2024" is not a claim about the data; a figure with a currency symbol or a percent sign is always checked. Years from 1900 to 2100 are skipped anywhere; earlier ones only after a month ("July 4, 1861") or "in", "born", "since", "from" or "until", since "the 1500 m" is not a year.

A number written inside a text cell ("110 m hurdles", "966 days", "3 / 111") or a column header ("777-8", "222 BC") can ground the same number in the answer, but never feeds a sum, mean or ratio: text cells hold names and units as often as quantities. Leave `"text"` out of `derivations` to turn it off. A lowercase "m", "mm", "b" or "t" after a number is a unit ("100 m", "155 mm") unless a currency sign comes first ("$4m"); capitals ("50M units") are always a scale.

Two rules keep the search honest. A figure written as a percentage is searched as `a ÷ b × 100`, and a plain figure as `a ÷ b`, never both, so "150" cannot pass by coincidentally matching a 150% share. And the pairwise and adjacent-cell derivations cover the first `max_rows` rows (12 by default), which is the part of a result a model has usually read; cells and column sums cover every row. Raise `max_rows` if your prompt includes more.

Each grounded figure carries the derivation that matched, so a reviewer can check it by hand. Each ungrounded figure is named. Nothing blocks: you decide whether to append the caveat, change a badge, or fail a test.

## What it reads

`trace(text, rows)` accepts the rows in whatever shape you already have:

- a list of dicts, as most drivers and ORMs return
- a list of lists or tuples, with or without column names
- a `{"columns": [...], "rows": [...]}` mapping
- a pandas DataFrame
- a DB-API cursor after `execute`
- several result sets at once: `trace(text, results=[rows_a, rows_b])`
- an API or tool response, since a list of JSON objects is a list of dicts

Numeric strings in the rows are parsed by default, so `"4,820,000"`, `"$1,200"`, and `"12%"` all count. Decimals from database drivers are handled. Booleans are not numbers.

## Text it understands

Thousands separators, including Indian grouping (`12,34,567`) and no-break or narrow no-break spaces (`4 820 000`; plain spaces are not read as grouping, except in an amount with cents after a currency sign), decimals, scientific notation (`1.2e6`), currency symbols including `₹`, scale words (`39.3 million`, `2.5bn`, `3k`, `48 lakh`, `1.4Cr`, and `L` for lakh after a currency sign, since "2L" is otherwise litres), percent markers (`12%`, `12 percent`, `3 percentage points`), negatives, and ranges with a shared unit (`40 to 50 million`). Identifiers such as `B01003e1` or request ids are not mistaken for numbers, and ordinals are skipped. `benchmarks/numfmt_suite.py` measures this against renderings by Node's ICU (CLDR 47) of FeTaQA dev cells in ten English locales and nine styles: 99.8% of correct renderings ground (92.2% before these readings) and 98.7% of the same renderings 7% off or with two digits swapped are caught.

## Tuning

```python
from figured import trace, Policy, STRICT, LENIENT

trace(answer, rows, rel_tolerance=0.005)  # tighter rounding
trace(answer, rows, unmatched_percent="flag")  # a percentage must match something
trace(answer, rows, derivations={"cell", "column_sum"})  # no pairwise arithmetic
trace(answer, rows, policy=STRICT)  # 0.5%, percentages must match, checks down to 10
trace(answer, rows, ignore_below=0, ignore_years=False)
```

| Option | Default | Meaning |
|---|---|---|
| `rel_tolerance` | 0.015 | the most relative error allowed, covers rounding to three significant figures |
| `precision` | "written" | match each figure to the precision it is written with, capped at `rel_tolerance`; "relative" allows `rel_tolerance` for every figure |
| `abs_tolerance` | 0 | absolute error allowed in addition |
| `ignore_below` | 100 | plain figures at or below this are counts of things, not claims; currency and percent figures are always checked |
| `ignore_years` | True | bare four-digit integers in `year_range` are skipped, and earlier ones after a month or "in", "born", "since", "from", "until" |
| `unmatched_percent` | "flag" | "pass" lets a percentage that matches nothing through, for answers quoting shares of totals outside the rows |
| `max_rows`, `max_cells` | 12, 40 | how much of the result feeds the pairwise and adjacent-sum search |
| `derivations` | cell, text, column_sum, column_mean, share, row_sum | which candidate kinds are generated; `"all"` adds difference, sum, ratio, percent, percent_change |
| `parse_strings` | True | coerce numeric strings in the rows |

## How much a tick means

`report.chance(result)` is the share of wrong versions of a grounded figure that the same table and policy would also ground. The wrong versions are the mistakes `trace` is meant to catch, in two families weighted alike: every swap of two adjacent different digits ("13,936" as "13,396"), and the value 1% to 10% higher and lower, written to the same precision. Each is read again in its sentence, so a range, a hedge ("about") or a year behaves as it does in `trace`. `report.chance()` is the largest over the grounded figures, the weakest tick; `report.chances()` lists every result's (None where it is not grounded). `explain()` prints it on each tick. It is computed on request and cached, about 0.5 ms per figure on FeTaQA's tables.

Calibration on FeTaQA's dev split (`benchmarks/trace_eval.py dev`, the "chance, calibrated" section): for each of 518 grounded figures in clean answers, the predicted chance against the share of the benchmark's own corruptions of that figure (the first digit swap, 7% higher), traced in the full answer, that pass.

| Predicted chance | Figures | Mean predicted | Observed |
|---|---|---|---|
| 0–0.1 | 327 | 0.020 | 0.006 |
| 0.1–0.2 | 49 | 0.128 | 0.082 |
| 0.2–0.3 | 27 | 0.250 | 0.278 |
| 0.3–0.4 | 23 | 0.336 | 0.370 |
| 0.4–0.5 | 13 | 0.406 | 0.462 |
| 0.5–0.6 | 48 | 0.542 | 0.490 |
| 0.6–1.0 | 31 | 0.747 | 0.710 |

Expected calibration error 0.028. Under 5% (232 figures), 99.8% of corruptions are caught. The families are the benchmark's own kinds of corruption, so this shows that the estimate follows the real check, not that it predicts errors of other kinds. A correct number from another cell passes 99.3% of the time, whatever `chance` says: `trace` cannot see a right number on the wrong claim. `coincidence()` asks the table-wide question with random figures and stays for compatibility.

## The right number on the wrong row (opt-in)

A correct number from another row passes every check above: "Jones received 4,210 votes" traces when 4,210 is Smith's count. `trace(answer, rows, bind="rows")` reads the words around a figure that matches a single cell. Each row has label words, from its text cells, with accents folded and possessives and plurals stripped, and a word is distinctive when only that row has it. If the figure's clause names a distinctive word of another row and none of a row holding the matched value, the figure is ungrounded with the reason `misbound: <row>`:

```
UNGROUNDED · 1 checked · 1 untraceable · coincidence 15%
  ✗ 4,210            misbound: Bob Jones
```

It stays quiet when both rows are named ("Smith defeated Jones with 4,210 votes"), when an earlier number in the same clause already accounts for the other row ("Smith won by 4,210 to 3,980"), and when the matched row is an aggregate (Total, Majority, Turnout, Career total; "Total No. of Houses" is an attribute, not an aggregate). A clause ends at `;`, a sentence end, "while", "whereas", "but" or ", and".

It binds to columns too. A figure whose next word is a header word that only another column has is ungrounded with the reason `misbound: column <word>`: "In 2000 he rode 812 wins" where 812 is in the Runs column and the table has a Wins column. A percentage that matches a cell in no percentage column (a header with `%`, `percent`, `share` or `pct`), in a table that has one, is `misbound: a percentage column`: "8191132% of the vote" matched in the Votes column. Only the word right after the figure counts: "The six-digit model was $59.95" does not bind $59.95 to a Model column.

It adds false alarms by construction, so it is off by default. On FeTaQA's dev split it catches 43.5% of numbers moved to another cell (30.1% with rows only, before loop round 4; 0.4% without it), for 2.8 points more answers flagged (5.06% against 2.22% since names are skipped; 8.98% against 6.19% before); the column rules add no flag on dev, and makes `trace` about 23% slower per answer (median 97 against 79 µs); with it off nothing changes. The rules were tuned on dev only: elections that name several candidates, a number that coincides with an unrelated cell, and tables whose rows are attributes rather than things are where it is still wrong. The test split is run once, when the improvement loop ends. `benchmarks/results/fetaqa_bind.json`.

## Speed

Measured with `python benchmarks/bench.py` on a laptop, one answer with nine figures:

| Result set | Time per check |
|---|---|
| 2 rows × 3 columns | 93 µs |
| 12 rows × 5 columns | 170 µs |
| 200 rows × 10 columns | 1.0 ms |
| 2,000 rows × 10 columns | 9.3 ms |

Nothing is enumerated up front. Cells and column sums are indexed once; differences, ratios, percentages, and percent changes are found per figure by solving for the partner cell and bisecting for it. Explanations are formatted only for the figure that matched. For comparison, a model-based faithfulness judge takes seconds and costs a request.

## Command line

```bash
figured "Revenue reached $4.82M in North America." --rows rows.json
figured - --rows rows.json < answer.txt
figured "..." --rows rows.json --json --tolerance 0.01 --derivations all --allow-unmatched-percent
```

Exit code 1 when any figure is untraceable, so it can gate a pipeline step.

## Using it in a pipeline

**After every answer**, append the caveat and flip a badge:

```python
report = trace(answer, rows)
if not report.ok:
    answer += "\n\n" + report.caveat()
    badge = "check figures"
```

**In promptfoo**, as a Python assertion: see `../examples/promptfoo_assert.py`.

**In DeepEval or any custom metric**, wrap `trace` and return `1 - len(report.ungrounded) / report.checked`.

**As an online metric**, log `report.to_dict()` with the request id. The ungrounded rate per day, per model version, or per prompt version is the number that tells you when something regressed in production.

**With a model judge for the rest.** Arithmetic cannot see a wrong word around a right number: "Europe outperformed North America" with the two correct revenue figures reversed passes. The optional `judge` extra sends the question, the rows, and the answer to a model and returns a strict verdict on faithfulness, responsiveness, and caveats:

```bash
pip install "figured[judge]"
```

The judge calls Claude through the Anthropic SDK, so it needs an API key. Create one at console.anthropic.com under API Keys, then put it in the environment:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

```python
from figured.judge import judge

judge("Which region performed best?", answer, rows)
# {"verdict": "fail", "faithful": False, "responsive": True, "caveats_ok": True,
#  "issues": ["comparison reversed"], "model": "claude-opus-5"}
```

It reads the key from the environment by default. To use a different model, a different key, or a client you already have, pass them in:

```python
import anthropic

judge(question, answer, rows, model="claude-sonnet-5", client=anthropic.Anthropic(api_key="..."))
```

Each call is one model request over the question, up to 30 rows per result set, and the answer. Run `trace` on everything and the judge on a sample; the core library never calls a model.
