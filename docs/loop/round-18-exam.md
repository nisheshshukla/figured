# Round 18 exam: report prose against year tables (MultiHiertt), and structured extraction (ExtractBench)

Two sets no round has scored. The first measures binding, the wrong-year check, on prose no round has read, without a label. The second is the loop's first structured-extraction pipeline.

## A. MultiHiertt: binding on report prose

### Source

| | |
|---|---|
| Dataset | `yilunzhao/MultiHiertt`, Hugging Face (Zhao et al., ACL 2022) |
| Revision | `f18473da528dede3d9ce2274366d9ee8102ea0fd` |
| Licence | MIT (card). Not gated (API: `"gated": false`) |
| `multihiertt_data/train.json` | 262,497,396 bytes, sha256 `dc17d75b5b3d155a44522bf8f9c2660afea60c7f5cf55048ccf0f927332f99c7` |
| `multihiertt_data/dev.json` | 36,118,558 bytes, sha256 `0100d9d6832901d0c8ffa3141e548e51c98ecf3ac144407f90d8182ab3bcb0a7` |
| `multihiertt_data/test.json` | 52,242,696 bytes, sha256 `15bfe9cc1241e29050a5bcaf7b9639d6907e7895cd07a1f1b874c2fda905ad01` |
| `README.md` | sha256 `d8d7a46d41a1a37fe4f0a5f637bf55c649310185329127d8a2204632e480be17` |
| Check | All three JSON sha256 values match the Hugging Face LFS ids |
| Location | `benchmarks/data/multihiertt/raw/` (git-ignored) |
| Reader and scorer | `benchmarks/multihiertt_suite.py` |

Each record is one question on one annual-report page: the page's paragraphs and its HTML tables. The questions and answers are not used. Pages repeat across questions, so the suite keeps one record per page, keyed by the hash of its tables.

### What is measured, and why without a label

The prose is the company's own text about its own tables, for example "Total revenues declined in 2007 compared to 2006". It is correct, or very nearly so. So a `contradicted` finding on it is a false alarm unless the report itself is wrong; I read 40 and found none that was.

- **Prose units.** A sentence of 20 to 600 characters with a year and an amount, the amount being neither a year nor a day of a date, a note number or a percentage.
- **Wrong-year cases.** Each is taken from a sentence naming exactly one year Y:
  - it contains an amount, written once, that the suite's own HTML reader finds in exactly one row of the page's tables, under Y;
  - that amount is replaced by the same row's cell under the nearest other year, written in the sentence's own format.

  So the cases are chosen by the suite's parser and by no version of figured.
- **Replay.** `ground(sentence, tables)`, with one source per table, in each of three formats:
  - `json`: rows as a JSON list, the only form binding reads at 9d162d0;
  - `markdown`: a pipe table;
  - `html`: the page's own markup.

| Measure | Meaning |
|---|---|
| `prose_contradicted` | % of prose units with any `contradicted` value |
| `wrongyear_caught` | % of cases whose moved amount is `contradicted` |
| `wrongyear_originals` | % of the same sentences, uncorrupted, whose amount is `contradicted` |
| substring baseline | 0 by construction: the moved amount is a cell of the sources |

### Splits, and overlap with spent data

| Split | Files | Pages | Prose units | Wrong-year cases |
|---|---|---|---|---|
| Dev | `train.json` and `dev.json` | 2,093 | 21,268 | 311 |
| Held | `test.json`, less the 2 pages also in train or dev | 419 | not counted | not counted |

- MultiHiertt's pages come from the same FinTabNet reports as FinQA.
  - On the dev file, 25% of sentences longer than 60 characters also appear in a RAGBench FinQA or TAT-QA document.
  - Each such sentence is left out of both splits, matched on its first 80 alphanumeric characters.
  - The tables may still overlap with pages that rounds 15 and 16 read.
  - No round has scored any of this prose as an answer.
- Held is read only by `multihiertt_suite.py --held`, once, after the round's last phase. For this review it was neither scored nor counted. The only use of `test.json` was to hash its tables, to find the two pages it shares with dev.

### Baseline at HEAD (9d162d0), dev

| Format | Prose units | `prose_contradicted` | Cases | `wrongyear_caught` | `wrongyear_originals` |
|---|---|---|---|---|---|
| json | 21,268 | 0.55 | 311 | 53.05 | 0.00 |
| markdown | 21,268 | 0.01 | 311 | **0.00** | 0.00 |
| html | 21,268 | 0.01 | 311 | **0.00** | 0.00 |

## B. ExtractBench: structured extraction

### Source

| | |
|---|---|
| Dataset | `llamaindex/ExtractBench`, Hugging Face (arXiv 2607.29677) |
| Revision | `1a4a8f34cfd9f352d76682be32836e1769163300` (v1.2, 2026-12-09) |
| Licence | Apache-2.0 (card). Not gated |
| `short.jsonl` | sha256 `9e55494451916591e127de90860a4ef275ad86be12fe4b879364e29dbd385268` |
| PDFs | 232 of the 252 `docs/short/*.pdf`. The sha256 of every file, and of `README.md`, is listed in `benchmarks/data/extractbench/MANIFEST.sha256`, whose own sha256 is `428db405132a88ee2cd873cad5290048bb5145627785e67e07c7312eeda221c1` |
| Missing PDFs | 20 whose names hold spaces failed to download. 19 of them carry a perception tag and are out of scope anyway; 1 in-scope document is missing and is left out |
| Text | Extracted once with pypdf 7.3.1 in the scratch venv, run with `python -I`, first 60 pages: `benchmarks/data/extractbench/text/short_text.json`, sha256 `1684b1a5865a173e6f6b4ec68d4736dd70660caeb7a89fd724f137e07edc9912` |
| Location | `benchmarks/data/extractbench/` (git-ignored) |
| Reader and scorer | `benchmarks/extractbench_suite.py` |

### Scope and measures

- **In scope.** Real documents with no perception tag (rotated, scanned or handwritten), and with at least 500 characters of text: 112 of 252.
- **Leaves.** Each non-null, non-boolean scalar of `expected_output`. Nulls and booleans are blanks and checkboxes, not values.
- **The expected JSON.** It is correct by construction, so it measures false alarms without a label.
- **Corruptions,** one per leaf, chosen by the suite's own rule and by no version of figured:
  - a number: its middle digit, plus one, mod 10;
  - a string: the same field's value from another document of the same schema, kept only if that value does not appear in this document. For strings, the substring baseline is therefore 100% by construction.

| Measure | Meaning |
|---|---|
| `gold_flagged` | % of expected leaves flagged |
| `corrupt_caught` | % of corrupted leaves flagged |
| `substring_*` | the same two for "the value as text in the document (numbers also without thousands commas)" |

### Splits

| Split | Rule | Documents | Leaves | Corruptions |
|---|---|---|---|---|
| Dev | first byte of sha256(id) even | 58 | 18,237 | 10,495 |
| Held | first byte odd | 54 | not counted | not counted |

Held is read only by `extractbench_suite.py --held`, once. Its text sits in the same text file, but it was not scored.

### Baseline at HEAD (9d162d0), dev

At HEAD, figured offers no call for a JSON object. The baseline is what a user can do today: `ground("field: value", [document])` for each leaf.

| Leaves | HEAD gold / caught | Substring gold / caught |
|---|---|---|
| All (18,237; 10,495 corrupted) | 3.61 / 31.80 | 7.20 / 71.49 |
| Numbers (6,478) | 3.35 / **29.18** | 3.67 / **53.81** |
| Strings (11,759; 4,017 corrupted) | 3.75 / 36.02 | 9.14 / 100.00 (by construction) |

On numbers, at HEAD figured catches about half of what a substring check catches. It does not check counts up to 100. It also matches at the precision written, so a changed digit can still match a rounded figure.

## Targets (committed with this exam, before any change)

| Phase | Measure | HEAD | Prototype | Target |
|---|---|---|---|---|
| 1 | `multihiertt_dev.wrongyear_caught_markdown` | 0.00 | 53.05 | ≥ 45.0, with `prose_contradicted_markdown` ≤ 0.60 |
| 2 | `multihiertt_dev.prose_contradicted` (json) | 0.55 | 0.42 | ≤ 0.46, with `wrongyear_caught` ≥ 51.0 and RAGBench `bind_caught` ≥ 65.0 |
| 3 | `extractbench_dev.corrupt_caught` (all leaves, with the new JSON call) | 31.80 | 65.37 | ≥ 60.0, with `gold_flagged` ≤ 4.5 and numbers caught ≥ substring + 2 (53.81 + 2) |

Held bars are in `round-18-review.md`, section 9.
