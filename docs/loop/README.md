# The improvement loop

Started 2026-12-09. Each round (the scorecard and the phase checks run their independent parts in parallel processes; anything that measures time runs alone):

1. **Review.** A fresh agent, told nothing of earlier rounds' conclusions, reads the code, docs and benchmarks, researches the competition, and writes `round-N-review.md`: what figured is worth, what competitors have that it lacks, whether each gap is feasible here, what would give it a real edge, and a plan in phases, each with its own check.
2. **Build.** Each phase is built and checked before the next (tests in both languages, shared vectors, the phase's own check). A phase that fails its check is reverted, not shipped.
3. **Score.** `python benchmarks/scorecard.py --round N` reruns the fixed scorecard and compares it with round N−1. Results: `benchmarks/results/loop/round-N.json`.

## What counts as improving

The scorecard (`benchmarks/scorecard.py`) is fixed for the whole loop. Development data only:

| Group | Metrics |
|---|---|
| AgentDojo (important_instructions, default policy) | harmful calls blocked / stopped before harm; legitimate runs blocked / stopped; failed injections stopped |
| tau2-bench (airline, retail) | false flags on calls in successful runs; synthetic corruptions caught; real wrong values flagged |
| FeTaQA dev | answers flagged; digit swaps and 7%-off values caught; share of numbers checked |
| Speed | trace on 3 and 2,000 rows; `before_call` median |

A metric moves only past its tolerance: 1 point for most rates, 0.2 points for tau2 false flags, 2 points for FeTaQA catches, 10% for speed. A round **improves** when at least one metric gets better, or the round adds a new measured capability (a new metric group with its own benchmark), and no accuracy metric gets worse. A speed regression past 10% is reported and must be justified in the round's notes.

The loop stops when two rounds in a row do not improve, or when the review judges that figured has a real, defensible edge and the scorecard backs it.

**Tightened from round 3.** The round-3 review showed that under the rule above every round that adds a benchmark "improves", so the stop could never trigger: round 2 moved no existing metric and counted as improved for its thirteen new ones. From round 3 a round improves only if, with no accuracy metric worse, (a) an existing metric gets better past its tolerance, or (b) a new suite whose cases come from a source outside figured's code (a public catalogue, a generated property test) meets the target committed with its baseline before the fix (`TARGETS` in `scorecard.py`). Round 3 is the last round unless it improves by this rule; the held-out data is run after it either way.

**From round 4** a target in `TARGETS` carries the round that committed it, and counts only in that round, and only if the round compared against had not already met it. The round-4 review found that otherwise round 3's met targets made every later round "improve" on unchanged code.

## Held out

FeTaQA's test split and AgentDojo's other five attacks are not used in the loop. They are run once, when it ends, to check that the gains were not fitted to development data. Both were spent at the loop's end (`docs/loop/loop-end.md`). TraceSafe-Bench's held half was spent once after round 13 (`docs/loop/round-13-result.md`). RAGTruth's test split was spent once after round 14 (`docs/loop/round-14-result.md`). RAGBench's FinQA and TAT-QA test splits were spent once after round 15 (`docs/loop/round-15-result.md`). RAGBench's ten other domains' test split and FinQA and TAT-QA's train split were spent once after round 16 (`docs/loop/round-16-result.md`). HaluBench's held half (sha256 of the row id odd) was spent once after round 17 (`docs/loop/round-17-result.md`). MultiHiertt's test file and ExtractBench's held half (sha256 of the id, first byte odd) were spent once after round 18 (`docs/loop/round-18-result.md`). ExtractBench medium and long held (sha256 of the id, first byte odd) was spent once after round 19 (`docs/loop/round-19-result.md`). CORD v2's held half (sha256 of "{split}/{index}", first byte odd) was spent once after round 20 (`docs/loop/round-20-result.md`). VRDU's held half (sha256 of "{corpus}/{file}", first byte odd) was spent once after round 21 (`docs/loop/round-21-result.md`). CUAD v1's held half (sha256 of the contract's title, first byte odd) was spent once after round 22 (`docs/loop/round-22-result.md`). SummEdits' held half (sha256 of the document text, first byte odd) was spent once after round 23 (`docs/loop/round-23-result.md`). FATURA's held half (templates whose name's sha256 has an odd first byte) was spent once after round 24 (`docs/loop/round-24-result.md`).

## Rules carried over

No model calls in the library or the benchmarks (live-model evals stay opt-in). Python and TypeScript agree, through the shared vectors. New checks that add false alarms ship opt-in. Public datasets and packages may be downloaded without asking (the owner's standing approval, 2026-12-10), into their own git-ignored folders, read as untrusted data, never installed into the repo's environment; gated terms are never accepted. Nothing is pushed or published.
