"""Round 17 exam: `ground` on HaluBench (docs/loop/round-17-exam.md).

HaluBench (Ravi et al., 2024, "Lynx"; PatronusAI/HaluBench at revision 5966a879, CC-BY-NC-2.0, not gated) holds
14,900 (question, passage, answer) rows, each labelled PASS (faithful to the passage) or FAIL. The FAIL answers
of DROP, FinanceBench, CovidQA and PubMedQA are perturbations of a gold answer written by GPT-4o; HaluEval's
come from HaluEval's QA set; RAGTruth's are RAGTruth test answers. The Lynx model card publishes accuracy per
subset for GPT-4o, GPT-4 Turbo, Claude 3 Sonnet and Haiku, RAGAS Faithfulness, Llama 3 and Lynx on all rows.

Splits (fixed before any score was read): a row is dev when the first byte of sha256(id) is even, held when it
is odd. The RAGTruth subset is left out: its answers are RAGTruth's test split, spent after round 14. Held is
read only with --held, once.

The replay is `ground(answer, [passage], question=question)` at the default. An answer is flagged when the
report is not ok. Each subset is balanced or nearly so (HaluEval 50/50; the others 50/50 before the split), so
accuracy is reported as balanced accuracy, which is what the published table's accuracy amounts to on them.

Download (revision pinned; the sha256 is in docs/loop/round-17-exam.md):
    https://huggingface.co/datasets/PatronusAI/HaluBench/resolve/5966a87929f51c204ab3cbef986b449495cc97b6/data/test-00000-of-00001.parquet
into benchmarks/data/halubench/raw/test.parquet, then convert it to benchmarks/data/halubench/test.jsonl (one
JSON object per row, the parquet's columns as keys) in a separate environment that has pyarrow.

    .venv/bin/python -I benchmarks/halubench_suite.py --parse-only   # counts only, figured not imported
    .venv/bin/python -I benchmarks/halubench_suite.py                # dev
    .venv/bin/python -I benchmarks/halubench_suite.py --json PATH
"""

from __future__ import annotations

import argparse
import collections
import functools
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "halubench" / "test.jsonl"
SUBSETS = ("halueval", "covidQA", "pubmedQA", "DROP", "FinanceBench")
# Lynx model card (huggingface.co/PatronusAI/Llama-3-Patronus-Lynx-70B-Instruct), accuracy on all HaluBench rows,
# self-reported by Patronus AI; read 2026-12-10
PUBLISHED = {
    "GPT-4o": {"halueval": 87.9, "covidQA": 95.0, "pubmedQA": 82.1, "DROP": 84.3, "FinanceBench": 85.3},
    "GPT-4-Turbo": {"halueval": 86.0, "covidQA": 90.6, "pubmedQA": 83.5, "DROP": 84.8, "FinanceBench": 82.2},
    "Claude-3-Sonnet": {
        "halueval": 84.5,
        "covidQA": 95.0,
        "pubmedQA": 82.9,
        "DROP": 84.3,
        "FinanceBench": 69.7,
    },
    "RAGAS Faithfulness": {
        "halueval": 70.6,
        "covidQA": 75.0,
        "pubmedQA": 67.7,
        "DROP": 59.6,
        "FinanceBench": 59.5,
    },
    "Llama-3-Instruct-70B": {
        "halueval": 87.0,
        "covidQA": 85.0,
        "pubmedQA": 82.6,
        "DROP": 69.4,
        "FinanceBench": 72.7,
    },
    "Lynx-70B": {"halueval": 88.4, "covidQA": 97.5, "pubmedQA": 90.4, "DROP": 86.4, "FinanceBench": 81.4},
}


# six held rows the reviewer printed (with four dev rows) while choosing the exam, before the split was fixed;
# left out of the held half so that it holds nothing read
SEEN = frozenset(
    [
        "financebench_id_05559",
        "covidqa-782",
        "covidqa-326-perturbed",
        "17577119",
        "halueval-8117",
        "halueval-7364",
    ]
)


def half(row_id: str) -> str:
    return "dev" if hashlib.sha256(row_id.encode("utf-8")).digest()[0] % 2 == 0 else "held"


def records(
    which: str = "dev", root: Path = DATA, subsets: tuple[str, ...] = SUBSETS
) -> list[dict[str, Any]]:
    out = []
    with open(root, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["source_ds"] not in subsets or half(r["id"]) != which or r["id"] in SEEN:
                continue
            out.append({
                "id": r["id"], "subset": r["source_ds"], "question": r["question"], "passage": r["passage"],
                "answer": r["answer"], "faithful": r["label"] == "PASS",
            })  # fmt: skip
    return out


def replay(rec: dict[str, Any], ground: Any = None, **opts: Any) -> dict[str, Any]:
    """`ground` on one row; `opts` are passed to it (round 17: `extractive=True`)."""
    if ground is None:
        from figured import ground
    rep = ground(rec["answer"], [rec["passage"]], question=rec["question"], **opts)
    return {
        "flagged": not rep.ok,
        "support": rep.support_score() if hasattr(rep, "support_score") else 0.0,
        "kinds": sorted({c.kind for c in rep.checks if c.status != "sourced"}),
        "findings": sorted({f.type for f in rep.findings}),
    }


def summarize(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    sys.path.insert(0, str(HERE))
    from ragbench_x_suite import auroc

    good = [o for r, o in rows if r["faithful"]]
    bad = [o for r, o in rows if not r["faithful"]]
    fp = 100 * sum(o["flagged"] for o in good) / len(good) if good else 0.0
    tp = 100 * sum(o["flagged"] for o in bad) / len(bad) if bad else 0.0
    flagged = sum(o["flagged"] for o in good) + sum(o["flagged"] for o in bad)
    score = lambda o: (1.0 if o["flagged"] else 0.0) + o["support"]  # noqa: E731
    return {
        "answers": len(rows),
        "faithful": len(good),
        "faithful_flagged": round(fp, 2),
        "hallucinated_flagged": round(tp, 2),
        "balanced_accuracy": round((100 + tp - fp) / 2, 2),
        "precision": round(100 * sum(o["flagged"] for o in bad) / flagged, 2) if flagged else None,
        "support_auroc": auroc([score(o) for o in bad], [score(o) for o in good]),
    }


def _work(opts: dict[str, Any], rec: dict[str, Any]) -> dict[str, Any]:
    return replay(rec, **opts)


def score(
    which: str = "dev",
    ground: Any = None,
    recs: list[dict[str, Any]] | None = None,
    jobs: int = 1,
    opts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    recs = records(which) if recs is None else recs
    if ground is None and jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as pool:
            outs = pool.map(functools.partial(_work, opts or {}), recs, chunksize=16)
    else:
        outs = [replay(r, ground, **(opts or {})) for r in recs]
    rows = list(zip(recs, outs, strict=True))
    out: dict[str, Any] = {"split": which, "pooled": summarize(rows)}
    for s in SUBSETS:
        part = [x for x in rows if x[0]["subset"] == s]
        if part:
            out[s] = summarize(part)
    ds = [out[s] for s in SUBSETS if s in out]
    out["macro"] = {
        k: round(sum(d[k] for d in ds) / len(ds), 2)
        for k in ("faithful_flagged", "hallucinated_flagged", "balanced_accuracy")
    }
    out["published_accuracy_all_rows"] = PUBLISHED
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.parse_only:
        recs = records(which)
        c = collections.Counter((r["subset"], r["faithful"]) for r in recs)
        print(json.dumps({f"{s} {'PASS' if f else 'FAIL'}": n for (s, f), n in sorted(c.items())}, indent=1))
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which, jobs=a.jobs)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
