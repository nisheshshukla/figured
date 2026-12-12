# Round 23 result: improved on dev by a small fix; SummEdits held read once, 3 of 3 bars pass with no report changed

Round 23 is the first round in which the independent review found **no gap worth a full round**. Its candidates (`docs/loop/round-23-review.md`), measured on dev:

| Candidate | Gain | Cost | Decision |
|---|---|---|---|
| "mln" and "bln" as scale words | SummEdits faithful flagged 4.17 → 2.86 | none: every other dev report byte-identical | **built** |
| A number used in another role ("35" written elsewhere in the article) | SummEdits number edits caught 32.11 → 42.14 | faithful flagged 4.17 → 8.03; balanced accuracy down | rejected |
| The extractive check on short answers at the default | HaluBench pooled balanced accuracy 52.82 → 60.89 (bare phrases) or 77.44 (≤ 15 words) | faithful flagged up 0.2 to 6.6 points elsewhere | not run |

The short-answer gate was not run. Its gain comes from the shape of HaluEval's answers: faithful ones are three words or fewer, hallucinated ones longer. No unscored short-answer set exists to show otherwise, since HaluBench's held half was spent in round 17.

- **Scorecard:** `benchmarks/scorecard.py --round 23 --compare 22`, results in `benchmarks/results/loop/round-23.json`.
  - The verdict is **IMPROVED** under the loop's rule: both round 23 targets are met (`summedits_dev.faithful_flagged` 2.86 against at most 3.0; `summedits_dev.balanced_accuracy` 51.51 against at least 51.4), and no accuracy metric is worse.
  - Every speed metric reads worse (`before_call` 26.1 µs against 16.5), but that is the machine. The round-end check timed round 22's code and round 23's side by side at the same 25.7 µs, and round 22's 16.5 was taken in a faster machine state.
- **Held split:** `benchmarks/results/round23_held.json`. The SummEdits held half was read once after the phase (a7ed2a5), and at fe969cf for the base.
- **No model was called.**

## Phase

| Phase | Change | Target | Result |
|---|---|---|---|
| 0 (`de8fcab`) | Review, SummEdits suite (`benchmarks/summedits_suite.py`), scorecard group `summedits_dev`, targets, held bars | before any change | committed |
| 1 (`a7ed2a5`) | "mln" and "bln" are scale words, as "mn" and "bn" are, in Python and TypeScript | SummEdits dev faithful flagged ≤ 3.0; balanced accuracy ≥ 51.4 | **2.86 and 51.51.** samsum chats 19.88 → 9.94 faithful flagged |

**Checks:**
- Every other dev report is byte-identical: RAGTruth, RAGBench, HaluBench, MultiHiertt, and ExtractBench, CORD, VRDU and CUAD extractions.
- Agent decisions are unchanged.
- Parity has 0 differences, including all 3,387 SummEdits dev summaries.

## Held split, once

SummEdits (Laban et al., 2023; CC BY 4.0): summaries of documents in 10 domains, labelled consistent or not. A document is held when the first byte of sha256(text) is odd, and its summaries go with it: **103 documents, 2,961 summaries** (1,092 consistent).

| # | Measure | Bar | fe969cf | Round 23 | |
|---|---|---|---|---|---|
| H1 | faithful summaries flagged | ≤ base | 0.00 | **0.00** | pass |
| H2 | balanced accuracy | ≥ base − 0.3 | 53.32 | **53.32** | pass |
| H3 | reports changed, outside summaries writing "mln" or "bln" | 0 | | **0** | pass |

**No held summary or document writes "mln" or "bln".** So no report changed, and the held split confirms only that the fix does no harm. It cannot show the gain.

**What the held split says about figured itself:**
- figured flags **none** of the 1,092 consistent summaries: precision 100%.
- It catches 6.63% of the inconsistent ones. The best domain is ectsum, earnings calls, at 61.21 balanced accuracy.
- About 85% of SummEdits' inconsistent edits change no number or name: an antonym, a negation, a swapped entity role. Those are beyond a check of values against sources.

## Where the loop stands

Rounds 20 to 22 each closed a gap that had been letting wrong values through structured extraction unchecked:
- strings whose words were scattered through a source;
- numbers held in string fields;
- fields cut by the sentence splitter, or with no content word.

Each round passed its held bars by a wide margin. Round 23's review searched every dev set the repo has, and the only safe gain was a normalization fix the held split cannot see. What remains is mostly:
- word-level edits in summaries and RAG answers, which a deterministic value check cannot judge;
- composed strings in long filings, whose correct values are composed the same way.

See `round-23-review.md`, section 3.
