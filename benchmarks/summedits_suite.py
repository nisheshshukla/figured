"""Round 23 candidate: `ground` on SummEdits (summary answers labelled consistent or inconsistent).

SummEdits (Laban et al., 2023, "LLMs as Factual Reasoners: Insights from Existing Benchmarks and Beyond";
huggingface.co/datasets/Salesforce/summedits at revision ce0c479a, CC-BY-4.0, not gated) holds 6,348
(document, summary) pairs over 216 documents in ten domains: news, podcast transcripts, BillSum bills, SciTLDR
papers, QMSum meetings, ECTSum earnings calls, SAMSum chats, sales calls and sales emails (both synthetic) and
Shakespeare. Each document has one seed summary (an LLM summary that annotators checked as consistent, id
suffix "_og") and up to ~40 GPT-3.5 edits of it, each labelled by annotators 1 (still consistent) or 0
(inconsistent). For the inconsistent ones `edit_types` gives GPT-4's guess at the edit kind (entity
modification, antonym swap, hallucinated fact insertion, negation insertion or removal). The paper reports
balanced accuracy per domain for many LLMs and NLI/QA checkers.

Splits (fixed before any score was read): the unit is the document, so every edit of one document falls in the
same half. A row is dev when the first byte of sha256(document text) is even, held when it is odd. The document
text is the key, not the id prefix, because two id groups (q_test_40, q_test_41) share one QMSum document. Held
is read only with --held, once.

The replay is `ground(summary, [doc])` at the default; a summary has no question. A summary is flagged when the
report is not ok. Domains are unbalanced (about 38% consistent overall), so balanced accuracy is the headline.

Download (revision pinned):
    https://huggingface.co/datasets/Salesforce/summedits/resolve/ce0c479aaf59259abb6b67e42248b2f49004b7d5/summedits.json
into benchmarks/data/summedits/summedits.json (sha256 21e34593330020d02b7d92f4651fdcc550f7d79a2f899392f106fd816c215a89).

    PYTHONPATH=src .venv/bin/python benchmarks/summedits_suite.py --parse-only   # counts only, figured not imported
    PYTHONPATH=src .venv/bin/python benchmarks/summedits_suite.py --jobs 6       # dev
    PYTHONPATH=src .venv/bin/python benchmarks/summedits_suite.py --jobs 6 --extractive
    PYTHONPATH=src .venv/bin/python benchmarks/summedits_suite.py --json PATH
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
DATA = HERE / "data" / "summedits" / "summedits.json"
DOMAINS = (
    "news",
    "podcast",
    "billsum",
    "scitldr",
    "qmsumm",
    "ectsum",
    "samsum",
    "sales_call",
    "sales_email",
    "shakespeare",
)


def half(key: str) -> str:
    return "dev" if hashlib.sha256(key.encode("utf-8")).digest()[0] % 2 == 0 else "held"


def records(
    which: str = "dev", root: Path = DATA, domains: tuple[str, ...] = DOMAINS
) -> list[dict[str, Any]]:
    out = []
    for r in json.loads(Path(root).read_text(encoding="utf-8")):
        if r["domain"] not in domains or half(r["doc"]) != which:
            continue
        out.append({
            "id": r["id"], "subset": r["domain"], "doc": r["doc"], "answer": r["summary"],
            "faithful": int(r["label"]) == 1, "seed": r["id"].endswith("_og"), "edit_types": list(r["edit_types"]),
        })  # fmt: skip
    return out


def replay(rec: dict[str, Any], ground: Any = None, **opts: Any) -> dict[str, Any]:
    """`ground` on one summary; `opts` are passed to it (e.g. `extractive=True`)."""
    if ground is None:
        from figured import ground
    rep = ground(rec["answer"], [rec["doc"]], **opts)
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

        with Pool(min(jobs, 6)) as pool:
            outs = pool.map(functools.partial(_work, opts or {}), recs, chunksize=16)
    else:
        outs = [replay(r, ground, **(opts or {})) for r in recs]
    rows = list(zip(recs, outs, strict=True))
    out: dict[str, Any] = {"split": which, "opts": opts or {}, "pooled": summarize(rows)}
    for s in DOMAINS:
        part = [x for x in rows if x[0]["subset"] == s]
        if part:
            out[s] = summarize(part)
    ds = [out[s] for s in DOMAINS if s in out]
    out["macro"] = {
        k: round(sum(d[k] for d in ds) / len(ds), 2)
        for k in ("faithful_flagged", "hallucinated_flagged", "balanced_accuracy")
    }
    # recall on inconsistent summaries by GPT-4's edit-type tag (a summary may carry several)
    by_edit: dict[str, list[bool]] = collections.defaultdict(list)
    for r, o in rows:
        for t in r["edit_types"]:
            by_edit[t].append(o["flagged"])
    out["hallucinated_flagged_by_edit_type"] = {
        t: {"n": len(v), "flagged": round(100 * sum(v) / len(v), 2)} for t, v in sorted(by_edit.items())
    }
    seeds = [o["flagged"] for r, o in rows if r["seed"]]
    out["seed_summaries_flagged"] = {"n": len(seeds), "flagged": round(100 * sum(seeds) / len(seeds), 2)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--extractive", action="store_true", help="ground(..., extractive=True)")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.parse_only:
        recs = records(which)
        c = collections.Counter((r["subset"], r["faithful"]) for r in recs)
        counts = {f"{s} {'consistent' if f else 'inconsistent'}": n for (s, f), n in sorted(c.items())}
        counts["documents"] = len({r["doc"] for r in recs})
        counts["total"] = len(recs)
        print(json.dumps(counts, indent=1))
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which, jobs=a.jobs, opts={"extractive": True} if a.extractive else None)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
