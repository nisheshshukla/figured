# Round 16 exam: `ground` across RAGBench's ten other domains, and a held split for binding

From the round-16 review (`docs/loop/round-16-review.md`, sections 6 and 9). To be committed with its baseline, targets and held bars before any change to figured.

## Data

RAGBench (Friel et al., 2024; CC-BY-4.0; `galileo-ai/ragbench` at revision `97808f3e5fd16ede40bbff6c2949af8139b2eb7b`; Hugging Face API: `"gated": false`). Round 15 used two of its twelve subsets, FinQA and TAT-QA. This exam uses the other ten, and the FinQA and TAT-QA `train` split, which no round has read.

- **What it is:** answers by gpt-3.5-turbo-0125 and claude-3-haiku to questions over retrieved documents.
- **Domains:** CovidQA (COVID papers), CUAD (contracts), DelucionQA (car manuals), EManual (a TV manual), ExpertQA (expert questions, many fields), HAGRID (Wikipedia passages), HotpotQA, MS MARCO (web), PubMedQA (abstracts), TechQA (IBM tech notes).
- **Labels:** every sentence of every answer is labelled supported or not by **GPT-4 Turbo**, not by people. An answer is unsupported when `adherence_score` is false.
- **Why these:** they are the broad audience's data. `ground` has never been measured on them. They also carry the published AUROCs of RAGAS, TruLens, a GPT-3.5 judge and a fine-tuned DeBERTa on each domain's test split (the RAGBench paper, arXiv 2407.11005, Table 3), so a deterministic score can be put beside them on the same split.

### Splits

| Part | Split | Use | Rows |
|---|---|---|---|
| Ten domains | `validation` | dev | 5,190 answers (1,219 unsupported); one PubMedQA row without labels is skipped |
| Ten domains | `test` | **held**, read once after the last phase | not downloaded |
| FinQA, TAT-QA | `train` | **held for binding** (label-free corruption sets and an audit), read once | not downloaded |
| FinQA, TAT-QA | `validation` | dev, as in round 15 | 5,102 |
| FinQA, TAT-QA | `test` | spent in round 15; not used | |

Dev counts by domain (supported / unsupported): CovidQA 231/36, CUAD 462/48, DelucionQA 168/14, EManual 115/17, ExpertQA 97/106, HAGRID 274/48, HotpotQA 395/29, MS MARCO 347/50, PubMedQA 1,714/735, TechQA 168/136.

### Getting it

URL pattern: `https://huggingface.co/datasets/galileo-ai/ragbench/resolve/97808f3e5fd16ede40bbff6c2949af8139b2eb7b/<subset>/<split>-00000-of-00001.parquet`

Into `benchmarks/data/ragbench_x/raw/<subset>-<split>.parquet` (git-ignored); convert each with `benchmarks/ragbench_convert.py` in a separate environment that has pyarrow, to `benchmarks/data/ragbench_x/<subset>-<split>.jsonl`. The sha256 values are the Hugging Face LFS ids; the dev files were downloaded and match.

| Subset | `validation` sha256 (dev, downloaded) | `test` sha256 (held, not downloaded) |
|---|---|---|
| covidqa | d338a81951e58e5302b890633b1c0ff46c69e18d7cf6a602de37fc9484c3da46 | 25bc50f064a0b1de82d97eef2b7d7a71b5e2364522f3622ba947a61763f94174 |
| cuad | 04c253f75337e3a93968f576af898997aa53a1597ce7b93a090f68220b941c89 | 37c52fd2b9282b572289c2d42f66fd2fce2b7cf187fe8b3c22f2e90c4b866545 |
| delucionqa | 539dbabaa25759a18c8f3805b988324321791508b0df82228fa11b861ddf5ef6 | 6d20b87a323a5b1435b8b37ceb18ff90a0eb5b99358bf0c80397b222ac902bda |
| emanual | b8155882e7fa0114e7610c3c7d76cf2f5f3a694eab6051ff26af392c2c0e5a30 | ba6164b48ec0792f9072f952af60062a14d1412dd472ddf08bd50b7006fc4504 |
| expertqa | a8ce4bcf90dca0e8ece548e303ca47e070c744e21ca20c83167f3d2e0304a0ab | 30bb2eee7d013356e247ec1a3130b35461c68c843b3660984defafe96ca4de42 |
| hagrid | 50ddd1396b89d77928439fe0262fface2fc0d64071346f05b680192f436c09e3 | a047dc86a2cdb16ddbf7f7f20e8b8219c7f0c3951ec947ca63cbb9388cece349 |
| hotpotqa | cb3dfe9b3e9e2c2727a5c1e7ff3d9954b3b3dc4c5bcbf7b31712ed46bfb950b0 | e8fe09d4a8a7979f9417c5c248991e8f162012f4b1e54177b96de14b35eaa502 |
| msmarco | 9f338ab7fbf7e435aeb826d3d073679986b136595014684a3f3f85fc7e6c5c14 | cb0d7d2cc4191df8d960512a127fec6675f1aadc7da832e504ac5982a94a2b7f |
| pubmedqa | 814ea2ac754bf5d2fa29b28855a052d05f690444e76fe72acf3f9d81931d76d9 | 8b59334cef14adbc36e199179512dc7803d0560c0a707ce4ae0e094cf683c38d |
| techqa | 0a0fe4de7152af123ff482035bd6e495e690cfff0a4843230e082127262599a6 | 426f360d12b5d3589b66293c3417d3686a9d69eba3e82938e93d3e1545681264 |

Binding held split (not downloaded), into `benchmarks/data/ragbench/raw/`:

| Subset | `train` sha256 | bytes |
|---|---|---|
| finqa | f80ae36515a9460d7c0f746e2990db79aeabe322870c5ded3f56485b3e659c0e | 61,062,997 |
| tatqa | 34fbe24647adcace2093ce0bb7aa0194e9ae327d2b905fc819776cd63a17baaf | 68,905,870 |

## Replay

`ground(response, documents, question=question)` at the default, read by `benchmarks/ragbench_x_suite.py`, which reuses round 15's `ragbench_suite.replay` and `summarize`. `--held` reads `test`, once.

## Measures

| Measure | Uses labels | Meaning |
|---|---|---|
| `clean_flagged`, `halluc_flagged`, `precision`, `balanced_accuracy` (pooled, per domain, macro) | yes | answer level, as round 15 |
| `support_auroc` | yes | AUROC of the phase-3 support score (plus 1 when `ground` flags the answer), macro over the ten domains, in percent. Today the only score figured gives is its flag: 51.2 |
| `bind_caught` (FinQA, TAT-QA) | no | frozen set: supported answers that fc9bf68's `ground` passes, with one number that sits in a table under a year column, and that no written arithmetic uses, replaced at every mention by the same row's cell under another year (a consistent wrong-year pick). Share flagged |
| `bind_originals_flagged` | no | the uncorrupted originals of that set flagged by the version under test. fc9bf68 flags none of them by construction |

The wrong-year set is chosen once, at fc9bf68's `ground`, by the generator in `benchmarks/round16_candidates.py` (`bindcorrupt`, seed 16), and written to `benchmarks/cases/ragbench_dev_bind.json`. For the held read, the same generator, run at fc9bf68 in a worktree, freezes `benchmarks/cases/ragbench_train_bind.json` before the round-16 code is scored on it.

## Baseline at fc9bf68 (dev)

| Ten domains | Pooled | Macro |
|---|---|---|
| Supported answers flagged | **0.81** | 0.61 |
| Unsupported answers flagged | 2.30 | 3.03 |
| Precision | 46.67 | 38.15 |
| Balanced accuracy | 50.74 | 51.21 |
| Unsupported sentences with a checked value (reach) | 5.56 | |
| Values checked per answer | 0.39 | |
| Support AUROC (the flag alone), macro | | **51.2** |
| `ground` p50 | 625 µs | |

By domain: HAGRID is the only one where the flag carries signal (16.7% of unsupported answers flagged at 72.7% precision). On CovidQA, DelucionQA, EManual and HotpotQA it flags no unsupported answer.

| FinQA + TAT-QA dev | fc9bf68 |
|---|---|
| Wrong-year picks caught (prototype set, 2,331 cases) | **13.21** |
| Their originals flagged | 0.0 |
| Numbers checked, years and list markers left out | 63.05 (the review's 65.5 used an unrecorded rule; `ragbench_suite.py` now states it: a bare 1800 to 2099, with or without a trailing comma, or "2." / "2)" opening a line) |

The prototype set is the review's. Freezing it in phase 0 must give the same count and the same baseline, or the freeze is wrong.

## Targets (`LATER_TARGETS`, round 16)

| Phase | Metric | From | Target |
|---|---|---|---|
| 1 | `ragtruth_dev.halluc_flagged` | 8.30 | ≥ 9.3 |
| 2 | `ragbench_dev.bind_caught` | 13.21 | ≥ 60.0, with `bind_originals_flagged` ≤ 0.5 |
| 3 | `ragbench_x_dev.support_auroc` | 51.2 | ≥ 62.0 |

The limits are those of the review's section 8, repeated beside the targets in `scorecard.py`.

## Held read

After the last phase, follow the review's section 9: download and verify the files above, freeze the held wrong-year set at fc9bf68, and score once against bars H1 to H6.
