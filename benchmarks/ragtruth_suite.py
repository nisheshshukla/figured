"""Round 14 exam: `ground` on RAGTruth's model-written answers (docs/loop/round-14-exam.md).

RAGTruth (Niu et al., ACL 2024; MIT; github.com/ParticleMedia/RAGTruth at c103204, in
benchmarks/data/ragtruth/src): 17,790 answers from six models (GPT-4, GPT-3.5, Mistral-7B, Llama-2
7B/13B/70B) to 2,965 sources in three tasks (QA over retrieved passages, a summary of a news article,
an overview written from a Yelp business record), with every hallucinated span marked by annotators.
The split is the dataset's own, by source: train is figured's development half, test is held out and
is read only with --held, once, after the round. The measures were committed in the exam doc before the
first score. No model is called.

    .venv/bin/python -I benchmarks/ragtruth_suite.py --parse-only   # counts only, figured not imported
    .venv/bin/python -I benchmarks/ragtruth_suite.py                # dev half
    .venv/bin/python -I benchmarks/ragtruth_suite.py --json PATH    # also write the result
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "ragtruth" / "src" / "dataset"
TASKS = ("QA", "Summary", "Data2txt")


def records(which: str = "dev", root: Path = DATA) -> list[dict[str, Any]]:
    """The answers of one half, each with its task, sources, question and labelled spans."""
    want = {"dev": "train", "held": "test"}[which]
    src = {}
    with open(root / "source_info.jsonl", encoding="utf-8") as fh:
        for line in fh:
            s = json.loads(line)
            src[s["source_id"]] = s
    out = []
    with open(root / "response.jsonl", encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["split"] != want:
                continue
            s = src[r["source_id"]]
            info, task = s["source_info"], s["task_type"]
            # the question is the prompt the model was given: the instruction ("within 116 words")
            # is what the user said, and an answer may repeat it
            question = s["prompt"]
            if task == "QA":
                sources: Any = [p for p in re.split(r"\n\s*\n", info["passages"]) if p.strip()]
            else:
                sources = info
            spans = [(lab["start"], lab["end"], lab["label_type"]) for lab in r["labels"]]
            out.append({
                "id": r["id"], "source_id": r["source_id"], "model": r["model"], "task": task,
                "quality": r["quality"], "response": r["response"], "sources": sources,
                "question": question, "spans": spans,
            })  # fmt: skip
    return out


def _positions(text: str, literal: str) -> list[tuple[int, int]]:
    """Where a checked value's literal stands in the answer (every occurrence)."""
    out, at = [], text.find(literal)
    while at >= 0 and literal:
        out.append((at, at + len(literal)))
        at = text.find(literal, at + 1)
    return out


def _inside(pos: tuple[int, int], spans: list[tuple[int, int, str]]) -> bool:
    return any(pos[0] < e and s < pos[1] for s, e, _ in spans)


def replay(rec: dict[str, Any]) -> dict[str, Any]:
    from figured import ground

    t0 = time.perf_counter()
    rep = ground(rec["response"], rec["sources"], question=rec["question"])
    dt = time.perf_counter() - t0
    text, spans = rec["response"], rec["spans"]
    checked, flagged = [], []  # positions of every checked value, and of the unsourced ones
    for c in rep.checks:
        pos = _positions(text, str(c.value))
        checked += pos
        if c.status != "sourced":
            flagged.append((str(c.value), c.kind, pos))
    cites = [c for c in rep.citations() if c["status"] == "sourced"] if hasattr(rep, "citations") else []
    span_checked = [any(p[0] < e and s < p[1] for p in checked) for s, e, _ in spans]
    span_caught = [any(p[0] < e and s < p[1] for _, _, ps in flagged for p in ps) for s, e, _ in spans]
    inside = sum(1 for _, _, ps in flagged if any(_inside(p, spans) for p in ps))
    return {
        "flagged": bool(flagged), "n_checked": len(rep.checks), "n_flagged": len(flagged),
        "flagged_inside": inside, "span_checked": span_checked, "span_caught": span_caught,
        "flagged_values": [(v, k) for v, k, _ in flagged],
        "sourced": len(cites),
        "quoted": sum("quote" in c for c in cites), "seconds": dt,
    }  # fmt: skip


def _pct(a: float, b: float) -> float:
    return round(100.0 * a / b, 2) if b else 0.0


def summarize(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    hal = [(r, o) for r, o in rows if r["spans"]]
    clean = [(r, o) for r, o in rows if not r["spans"]]
    tp = sum(o["flagged"] for _, o in hal)
    fp = sum(o["flagged"] for _, o in clean)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / len(hal) if hal else 0.0
    spans = [
        (s, c, k)
        for r, o in hal
        for s, c, k in zip(o["span_checked"], o["span_caught"], r["spans"], strict=True)
    ]
    n_flag = sum(o["n_flagged"] for _, o in rows)
    inside = sum(o["flagged_inside"] for _, o in rows)
    in_scope = [c for s, c, _ in spans if s]
    return {
        "answers": len(rows), "hallucinated": len(hal), "clean": len(clean),
        "halluc_flagged": _pct(tp, len(hal)), "clean_flagged": _pct(fp, len(clean)),
        "precision": round(100 * prec, 2), "f1": round(200 * prec * rec / (prec + rec), 2) if tp else 0.0,
        "spans": len(spans), "spans_with_checked_value": _pct(sum(s for s, _, _ in spans), len(spans)),
        "spans_caught": _pct(sum(c for _, c, _ in spans), len(spans)),
        "in_scope_caught": _pct(sum(in_scope), len(in_scope)),
        "values_checked_per_answer": round(statistics.mean(o["n_checked"] for _, o in rows), 2) if rows else 0,
        "values_flagged": n_flag,
        "sourced_values_quoted": _pct(sum(o["quoted"] for _, o in rows), sum(o["sourced"] for _, o in rows)), "flagged_value_precision": _pct(inside, n_flag),
        "conflict_spans_caught": _pct(
            sum(c for _, c, k in spans if "Conflict" in k[2]), sum(1 for *_, k in spans if "Conflict" in k[2])
        ),
    }  # fmt: skip


def score(which: str = "dev") -> dict[str, Any]:
    recs = records(which)
    rows = [(r, replay(r)) for r in recs]
    out: dict[str, Any] = {"split": which, "pooled": summarize(rows)}
    for t in TASKS:
        out[t] = summarize([(r, o) for r, o in rows if r["task"] == t])
    times = sorted(o["seconds"] for _, o in rows)
    out["speed_us_p50"] = round(1e6 * times[len(times) // 2], 1)
    misses = collections.Counter(
        (r["task"], k) for r, o in rows if not r["spans"] for _, k in o["flagged_values"]
    )
    out["clean_flags_by_kind"] = {f"{t}/{k}": n for (t, k), n in misses.most_common()}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--held", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.parse_only:
        recs = records(which)
        c = collections.Counter((r["task"], bool(r["spans"])) for r in recs)
        print(json.dumps({f"{t}/{'hal' if h else 'clean'}": n for (t, h), n in sorted(c.items())}, indent=1))
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
