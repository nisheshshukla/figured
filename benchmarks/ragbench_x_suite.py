"""Round 16 exam: `ground` across RAGBench's ten other domains (docs/loop/round-16-exam.md).

RAGBench (Friel et al., 2024; CC-BY-4.0; galileo-ai/ragbench at revision 97808f3e, not gated) holds twelve
subsets. Round 15 used FinQA and TAT-QA. These are the other ten: CovidQA, CUAD (contracts), DelucionQA
(car manuals), EManual (TV manual), ExpertQA, HAGRID, HotpotQA, MS MARCO, PubMedQA and TechQA (IBM tech
notes). Answers by gpt-3.5-turbo-0125 and claude-3-haiku; every sentence labelled supported or not by
GPT-4 Turbo, not by people. `validation` is dev; `test` is held and is read only with --held, once.

The replay and the measures are round 15's (`ragbench_suite.replay` and `summarize`): `ground(response,
documents, question=question)` at the default.

Download (revision pinned; the sha256 of each file is in docs/loop/round-16-exam.md):
    https://huggingface.co/datasets/galileo-ai/ragbench/resolve/97808f3e5fd16ede40bbff6c2949af8139b2eb7b/<subset>/<split>-00000-of-00001.parquet
into benchmarks/data/ragbench_x/raw/<subset>-<split>.parquet, then convert each with ragbench_convert.py (in a
separate environment that has pyarrow) to benchmarks/data/ragbench_x/<subset>-<split>.jsonl.

    .venv/bin/python -I benchmarks/ragbench_x_suite.py --parse-only   # counts only, figured not imported
    .venv/bin/python -I benchmarks/ragbench_x_suite.py                # dev
    .venv/bin/python -I benchmarks/ragbench_x_suite.py --json PATH
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "ragbench_x"
SUBSETS = (
    "covidqa", "cuad", "delucionqa", "emanual", "expertqa", "hagrid", "hotpotqa", "msmarco", "pubmedqa", "techqa",
)  # fmt: skip


def records(
    which: str = "dev", root: Path = DATA, subsets: tuple[str, ...] = SUBSETS
) -> list[dict[str, Any]]:
    want = {"dev": "validation", "held": "test"}[which]
    out = []
    for subset in subsets:
        with open(root / f"{subset}-{want}.jsonl", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if r["adherence_score"] is None or r["response_sentences"] is None:
                    continue  # one PubMedQA answer has no labels
                bad = {k.strip().rstrip(".").strip() for k in r["unsupported_response_sentence_keys"] or []}
                out.append({
                    "id": r["id"], "subset": subset, "model": r["generation_model_name"],
                    "question": r["question"], "sources": list(r["documents"]), "response": r["response"],
                    "supported": bool(r["adherence_score"]),
                    "sentences": [(k, t, k in bad) for k, t in r["response_sentences"]],
                })  # fmt: skip
    return out


def score(which: str = "dev", ground: Any = None, recs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    sys.path.insert(0, str(HERE))
    import ragbench_suite as rb

    recs = records(which) if recs is None else recs
    rows = [(r, rb.replay(r, ground)) for r in recs]
    out: dict[str, Any] = {"split": which, "pooled": rb.summarize(rows)}
    for subset in SUBSETS:
        part = [x for x in rows if x[0]["subset"] == subset]
        if part:
            out[subset] = rb.summarize(part)
    # macro average over domains: each domain counts once, whatever its size
    ds = [out[s] for s in SUBSETS if s in out]
    out["macro"] = {
        k: round(sum(d[k] for d in ds) / len(ds), 2)
        for k in ("clean_flagged", "halluc_flagged", "balanced_accuracy", "precision")
    }
    flags = collections.Counter()
    for r, o in rows:
        if r["supported"]:
            flags[r["subset"]] += len(o["unsourced"])
    out["clean_flag_values"] = dict(flags)
    return out


def support_auroc(
    which: str = "dev", ground: Any = None, recs: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """AUROC, per domain and macro over the ten, of how strongly `ground` doubts an answer: 1 when it flags
    the answer, plus the report's `support_score()` when the library has one (round 16, phase 3)."""
    if ground is None:
        from figured import ground
    recs = records(which) if recs is None else recs
    by: dict[str, tuple[list[float], list[float]]] = {}
    for r in recs:
        rep = ground(r["response"], r["sources"], question=r["question"])
        v = (0.0 if rep.ok else 1.0) + (rep.support_score() if hasattr(rep, "support_score") else 0.0)
        by.setdefault(r["subset"], ([], []))[0 if not r["supported"] else 1].append(v)
    out: dict[str, Any] = {s: auroc(*by[s]) for s in SUBSETS if s in by}
    vals = [v for v in out.values() if v is not None]
    out["macro"] = round(sum(vals) / len(vals), 4) if len(vals) == len(SUBSETS) else None
    return out


def auroc(pos: list[float], neg: list[float]) -> float | None:
    """The chance that a positive (unsupported) answer scores above a negative one, ties counting half."""
    if not pos or not neg:
        return None
    allv = sorted([(x, 1) for x in pos] + [(x, 0) for x in neg])
    rank_pos, i = 0.0, 0
    while i < len(allv):
        j = i
        while j < len(allv) and allv[j][0] == allv[i][0]:
            j += 1
        rank_pos += sum(lab for _, lab in allv[i:j]) * (i + j + 1) / 2
        i = j
    n1, n0 = len(pos), len(neg)
    return round((rank_pos - n1 * (n1 + 1) / 2) / (n1 * n0), 4)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--held", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.parse_only:
        c = collections.Counter((r["subset"], r["supported"]) for r in records(which))
        print(
            json.dumps({f"{s}/{'sup' if ok else 'unsup'}": n for (s, ok), n in sorted(c.items())}, indent=1)
        )
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
