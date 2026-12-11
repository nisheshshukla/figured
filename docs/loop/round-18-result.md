# Round 18 result: improved; two held sets read once, 4 of 6 bars pass

Round 18 took `ground` to two exams no round had scored. The first is MultiHiertt: a company's own annual-report prose against its year tables, given as JSON rows, markdown and HTML. The second is ExtractBench: structured extraction from real documents. The review (`docs/loop/round-18-review.md`) found two gaps. Binding, the wrong-year check, read only JSON tables, although document parsers emit markdown and HTML. And figured offered no call for a JSON extraction, the commonest LLM pipeline output. Three phases followed, with targets, limits and held bars committed first (fbb51db).

- **Scorecard:** `benchmarks/scorecard.py --round 18 --compare 17`, results in `benchmarks/results/loop/round-18.json`. The verdict is **IMPROVED**: all three round-18 targets are met and no metric is worse than round 17. The card took 265 s.
- **Held splits:** `benchmarks/results/round18_held.json`, read once after the last phase (a25d76e), and once at fbb51db for context, against the bars in the review's section 9. H3 and H6 fail.
- **No model was called.**

## Phases

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`fbb51db`) | MultiHiertt and ExtractBench exams, scorecard groups `multihiertt_dev` and `extractbench_dev`, a speed entry, targets, held bars | baselines as the exam doc states | matched: 53.05 / 0.00 / 0.55 (JSON), 0.00 (markdown, HTML); ExtractBench 3.61 / 31.80 |
| 1 (`4bc713a`) | Binding reads markdown pipe tables and HTML `<table>` markup | markdown caught ≥ 45.0, its prose flagged ≤ 0.60 | **53.05 and 0.55, met.** HTML the same; JSON unchanged |
| 2 (`adeb76f`) | In a sentence that compares, a year across the comparing word belongs to the other side, unless a cue ties it to the number | JSON prose flagged ≤ 0.46, caught ≥ 51.0, RAGBench `bind_caught` ≥ 65.0 | **0.44, 53.05 and 66.41, met** |
| 3 (`12d40e0`) | `ground` takes a dict or list: each field checked, its `path` in the citations | ExtractBench caught ≥ 60.0, correct flagged ≤ 4.5, numbers ≥ substring + 2 | **65.37, 3.94 and 58.01 (substring 53.81), met** |

At every phase:
- Every agent decision was unchanged: AgentDojo, tau2, Toucan, AgentDyn, DTap, exams 7 to 9.
- Python and TypeScript agreed on every report. That covers 25,382 RAG answers and 6,962 HaluBench answers (mode on and off). It also covers, new this round, 67,068 MultiHiertt sentences in three formats plus RAGBench's frozen swaps, and 28,790 ExtractBench extractions, whole and field by field.
- All 32,344 default text reports on RAGTruth, RAGBench, the ten domains and HaluBench were byte-identical to fbb51db.
- `before_call` stayed within noise.

**Speed.**
- `ground` on text is within 1.3% of fbb51db in Python on every set, and unchanged in TypeScript.
- MultiHiertt's markdown sources take 8% longer, because their tables are now read (budget 15%).
- A structured extraction takes 7.0 ms at the median in one call (78 fields, 2,800 characters), against 95 ms for the same fields checked one call each.

**Two changes from the review's prototypes.**
- **Phase 2 is narrower.** The prototype let every "from" and "than" split a sentence. It lost 22 of RAGBench's 1,553 caught swaps and 3 MultiHiertt catches. Two kinds of sentence caused most of those losses: "income from operations" (a noun's "from") and "less than 600,000, specifically 601,256" (a bound, closed by a comma). Now "from" counts only before a figure or a near year, and a word opening an amount is closed by a comma. The result loses 5 RAGBench catches and no MultiHiertt catch, at 0.44 against the prototype's 0.42. I stopped there rather than fit dev further.
- **Phase 3 checks words only beyond a field's values.** "March 14, 2024" is one date, checked as a date. The prototype also ran the word rule on it, and "March" is not a word of "2024-03-14". A figure with a scale word also holds its digits as written (412 for "$412 million"). This changes nothing on ExtractBench, which has few such figures, and is right for financial extractions.

## Held splits, once

MultiHiertt's test file: 4,265 prose units, 69 wrong-year cases. ExtractBench's held half: 54 documents, 11,956 fields, 7,537 corrupted.

| # | Measure | Bar | fbb51db (context) | Round 18 | |
|---|---|---|---|---|---|
| H1 | MultiHiertt caught, markdown | ≥ 40.0 | 0.00 | **52.17** | pass |
| H2 | MultiHiertt prose flagged, markdown | ≤ 0.64 | 0.00 | **0.52** | pass |
| H3 | MultiHiertt prose flagged, JSON | ≤ 0.49 | 0.54 | **0.52** | **fail** |
| H4 | MultiHiertt caught, JSON | ≥ 49.17 | 52.17 | **52.17** | pass |
| H5 | ExtractBench corruptions caught | ≥ 55.0 | 39.39 | **62.61** | pass |
| H6 | ExtractBench correct fields flagged; numbers caught minus substring | ≤ 5.0; > 0 | 6.95; −18.8 | **10.99; +8.5** | **fail** (first part) |

ExtractBench held, beside the substring baseline the review asked to print with it:

| Fields | fbb51db ("field: value") correct flagged / caught | Round 18 (JSON) | Substring |
|---|---|---|---|
| All | 6.95 / 39.39 | 10.99 / **62.61** | 14.06 / 78.76 |
| Numbers | 6.88 / 28.19 | 12.54 / **55.53** | 9.17 / 47.02 |
| Strings | 6.97 / 46.89 | 10.47 / 67.35 | 15.72 / 100.00 (by construction) |

## What this does and does not show

**Tables in any format.** The wrong-year check now works on the tables document parsers emit. On held report pages it catches 52% of figures moved to another year's cell, in markdown and HTML alike; before, it caught none. False alarms in the new formats equal JSON's (H1, H2).

**Sentences that compare: no held gain.** Phase 2 took dev false alarms from 0.55% to 0.44%, but held from 0.54% to only 0.52%: one sentence of 4,265. H3 fails. Two things are true at once. Phase 2 loses no held catch (H4), so it costs nothing. And its dev gain was mostly specific to the dev sentences. It stays in, as a correct reading of "compared with" that is cheap. It should not be counted as a precision gain.

**Structured extraction.** The new call catches 62.6% of held corruptions, against 39.4% for what a user could do before (H5). On numbers it beats a substring check by 8.5 points. But it flags 11.0% of held correct fields against a bar of 5.0 (dev: 3.9), so H6 fails. A read of the flagged fields, made after the held numbers were recorded, explains most of it:

- **One document, `cbp_7501_continuation_0018`, gives 537 of the 1,314 flags (4.5 points).** It is a scanned customs form whose text layer holds only a court filing's page headers (690 characters). Its values cannot be checked against text by any method: substring finds 79 of 797. The exam's 500-character floor let it in. It is out of scope by the exam's own rule (scans need OCR), but the rule did not catch it.
- **A bug in `ground`'s core: a number written with a leading zero does not match itself.** "007903107" in an answer is unsourced against a source that writes "007903107". The same goes for ZIP codes ("NJ 07070") and zero-padded account numbers, in plain text answers too, not only in extractions. It explains 78 held flags (0.65 points) and 84 on dev. It predates this round.
- **The rest:** forms whose filled-in fields are not in the text layer (K-1 addresses), and OCR'd brokerage statements with dot leaders ("......490.53-"). Substring flags more of these than `ground` does (14.06% overall).

So the held miss is mostly the exam's scope rule plus one real bug, not the per-field rule. But the bar was committed and it fails.

## Next

Held bars failed, so by the review's own plan the loop does not stop after round 18. Round 19 starts with an independent review. Its strongest leads from this round:
- The leading-zero match bug in `ground`'s core, measurable on every set (RAGTruth, RAGBench, the ten domains, HaluBench, ExtractBench dev).
- A text-layer floor that removes scans by content, not length.
- Field-label binding for extractions, the review's own next step: a right number under the wrong field passes today.
