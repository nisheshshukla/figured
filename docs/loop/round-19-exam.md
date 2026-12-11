# Round 19 exam: whole extractions of longer documents (ExtractBench medium and long)

One set no round has scored: ExtractBench's `medium` and `long` documents. Round 18 used only `short`, whose held half is now spent. The longer documents bring what the short ones lack: lists of thousands of records (fund holdings, check registers, creditor lists), the extractions where a value read from the wrong row is the typical error.

## Source

| | |
|---|---|
| Dataset | `llamaindex/ExtractBench`, Hugging Face (arXiv 2607.29677) |
| Revision | `1a4a8f34cfd9f352d76682be32836e1769163300` (v1.2, 2026-12-09), the revision round 18 used |
| Licence | Apache-2.0 (card, "Copyright Statement"). Not gated |
| `raw/medium.jsonl` | 98 documents, sha256 `b77c8673584fa624a943e98b9842799c5a6a2ecd98e4764e273e058688d5b749` |
| `raw/long.jsonl` | 20 documents, sha256 `44050ebf8dea32a6c189b524b491897c9262e7d54dfe2a54dc04e3bd6b71f2bd` |
| PDFs | All 118 of `docs/medium/*.pdf` (200 MB) and `docs/long/*.pdf` (219 MB), downloaded at the pinned revision with spaces in names URL-quoted. Every file's sha256 matched its Hugging Face LFS id. The list is in `benchmarks/data/extractbench/MANIFEST_medium_long.sha256`, whose own sha256 is `f7c1dd45e710238f68fe80d6ba2f0bf7a3542892d9ea3ca0ad3678b1980f84bf` |
| Text | Extracted once with pypdf 7.3.1 in the scratch venv, run with `python -I`, first 300 pages (the longest document has 192): `text/medium_text.json` (sha256 `1d471440830fe46afac3fda58420922874350edcc63ce74f6fb98cc27672b307`) and `text/long_text.json` (sha256 `fbe7aa13bf9b998781c7cc3210e223eeec9403232f81bce6aaa2d4fb7a5fa0cd`) |
| Location | `benchmarks/data/extractbench/` (git-ignored) |
| Reader and scorer | `benchmarks/extractbench_long_suite.py` |

## Scope

Fixed before any score was read:
- no perception tag (rotated, scanned or handwritten pages);
- a text layer that reads as text: at least 500 characters, and at least one digit per four expected number fields.

On dev the second rule removes nothing. It is there for a scan whose text layer holds only page headers, the case that cost round 18's H6 (`cbp_7501_continuation_0018`, in a split now spent). It reads the document and the shape of the expected JSON, never a figured result or a substring check.

## How an extraction is checked

Round 18's suite checks each field alone, in its own call. This one checks an extraction whole, `ground(expected, [document])`, as a user does. A field is flagged when any check at its path is not sourced. On round 18's short dev documents the two give the same numbers (3.94 / 65.37 / numbers 58.01), so they are comparable.

| Version | What changes | Correct by construction? |
|---|---|---|
| `gold` | nothing: the expected JSON | yes, so every flag is a false alarm or a gold error |
| `digit` | every number with its middle digit plus one; every string replaced by the same field's value from another document of the same schema, kept only if this document does not hold it (round 18's rule). All in one call: fields are checked independently, so this gives what one call per field gives | no |
| `shift` | in each list of records, record j's first number field whose value differs from record j+1's takes record j+1's value, both written in the document. Every third j, in three calls (j mod 3), so no shifted record is a neighbour of another | no |

`shift` is the error long tables invite: a value read from the next row. A substring check passes every one by construction, and so does any check of values alone. It is chosen by this file's rule, never by figured.

Fields with a field rule whose `source_policy` is `computed` or `inferred` are reported apart as well: the document need not write them.

| Measure | Meaning |
|---|---|
| `gold_flagged` | % of expected fields flagged |
| `corrupt_caught` | % of `digit` fields flagged |
| `shift_caught` | % of `shift` fields flagged |
| `substring_*` | the same for "the value as text in the document (numbers also without thousands commas)" |
| `macro_*` | each document counted once, since three lists of 35,000 to 51,000 fields dominate the pooled rates |

## Splits

| Split | Rule | Documents (medium + long) | Fields |
|---|---|---|---|
| Dev | first byte of sha256(id) even | 37 + 7 = 44 | 181,345 |
| Held | first byte odd | 33 + 10 with no perception tag, before the text floor | not counted, not scored |

Held documents were counted by id and tag only; their text was extracted with the rest, never inspected or scored. It is read only by `extractbench_long_suite.py --held`, once, after round 19's last phase. Its text is in the same files.

## Baseline at HEAD (1254a88), dev

Measured with round 19's per-source caches on (`round19_candidates.py`, `fastsupport`), which give byte-identical reports on every dev set (review, section 7.3). At 1254a88 itself the three largest documents take 38, 80 and 104 seconds; that is a finding of the exam, not a different result.

| Fields | `gold_flagged` | `corrupt_caught` | `shift_caught` | substring gold / corrupt / shift |
|---|---|---|---|---|
| All (181,345; 61,889 corrupted; 11,290 shifted) | 2.21 | 39.89 | 0.00 | 3.45 / 43.57 / 0.00 |
| Numbers (52,670) | 0.03 | 41.66 | 0.00 | 0.09 / 33.70 / 0.00 |
| Strings (128,675; 9,219 corrupted) | 3.10 | 29.74 | | 4.83 / 100.00 (by construction) |
| Computed or inferred (48,834) | 0.51 | 12.70 | | 8.27 / 22.03 |
| Macro over 44 documents | 5.12 | 61.82 | | |

Of the 4,008 correct fields flagged, 3,596 are in two documents and are all one bug: a check or purchase-order number written with a leading zero ("001091", "036946") does not match itself (review, section 7.1).

## Targets (committed with this exam, before any change)

| Phase | Measure | HEAD | Prototype | Target |
|---|---|---|---|---|
| 1 | `speed.extraction_long_largest_s` (the three largest dev extractions, timed alone) | 222.3 | 19.3 | ≤ 45 |
| 2 | `extractbench_long_dev.gold_flagged` | 2.21 | 0.19 | ≤ 0.50 |
| 3 | `extractbench_long_dev.shift_caught` (rows check on) | 0.00 | 49.15 | ≥ 40.0, with numbers' `gold_flagged` ≤ 0.45 |

Held bars are in `round-19-review.md`, section 9.
