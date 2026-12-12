"""Round 25 candidate: `ground` on cited RAG answers (HAGRID).

HAGRID v1.0 (Kamalloo et al., 2023; miracl/hagrid on Hugging Face, Apache-2.0, not gated): 2,638 English
MIRACL queries, each with the Wikipedia passages ("quotes") annotators marked relevant, numbered from 1,
and one to three GPT-3.5 answers that cite them with [1]-style markers. Every answer sentence carries
human labels: `attributable` (the sentence is supported by the quotes it cites) and `informative`; either
may be null (unlabelled). Read from `benchmarks/data/hagrid/{train,dev}.jsonl` as downloaded.

- Unit: an answer sentence; sources are the query's quotes, labelled by their number ("1", "2", ...), so a
  sourced value names the quote it was found in. The query is the question.
- Split: id = the query_id; held when the first byte of sha256(str(query_id)) is odd, dev when even, over
  both files, so a query's answers stay together. Held is read only with --held, once, after the round.
- Measures (dev): of sentences labelled attributable / not, how many `ground` flags; of the values sourced
  in a sentence that cites, how many were found in a quote the sentence cites (cited) and how many only in
  one it does not (retrieved, not cited); and how many checked values are the citation markers themselves.

    PYTHONPATH=src .venv/bin/python benchmarks/hagrid_suite.py --parse-only   # counts, figured not imported
    PYTHONPATH=src .venv/bin/python benchmarks/hagrid_suite.py --jobs 4       # dev half
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "hagrid"
FILES = ("train", "dev")
MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def half(qid: Any) -> str:
    return "dev" if hashlib.sha256(str(qid).encode()).digest()[0] % 2 == 0 else "held"


def cited(text: str) -> set[str]:
    return {n.strip() for m in MARKER.finditer(text) for n in m.group(1).split(",")}


@functools.lru_cache(maxsize=4)
def _norm(q: str) -> str:
    return re.sub(r"\W+", " ", q.lower()).strip()


@functools.lru_cache(maxsize=1)
def _in_ragbench() -> frozenset[str]:
    """Questions RAGBench's hagrid subset also holds (any split). figured was developed and checked against
    RAGBench, so they are left out of both halves: 503 of the held half's 1,335 questions, 517 of dev's."""
    out: set[str] = set()
    for split in ("validation", "test"):
        p = HERE / "data" / "ragbench_x" / f"hagrid-{split}.jsonl"
        if p.exists():
            out |= {_norm(json.loads(line)["question"]) for line in p.open(encoding="utf-8")}
    return frozenset(out)


def records(which: str) -> list[dict[str, Any]]:
    out = []
    seen = _in_ragbench()
    for f in FILES:
        for line in (DATA / f"{f}.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            if half(r["query_id"]) != which or _norm(r["query"]) in seen:
                continue
            out.append(
                {
                    "id": str(r["query_id"]),
                    "file": f,
                    "query": r["query"],
                    # quotes are labelled by position: `idx` starts at 0 in some queries and at 1 in others,
                    # while the answers' markers always count from 1
                    "quotes": [(str(i), q["text"]) for i, q in enumerate(r["quotes"], 1)],
                    "idx_from_zero": bool(r["quotes"]) and r["quotes"][0]["idx"] == 0,
                    "answers": r["answers"],
                }
            )
    return out


def counts(recs: list[dict[str, Any]]) -> dict[str, Any]:
    answers = [a for r in recs for a in r["answers"]]
    sents = [(r, s) for r in recs for a in r["answers"] for s in a["sentences"]]
    per_q = [len(r["quotes"]) for r in recs]
    out_of_range = sum(
        1 for r, s in sents if any(c not in {k for k, _ in r["quotes"]} for c in cited(s["text"]))
    )
    return {
        "questions": len(recs),
        "answers": len(answers),
        "answers_with_markers": sum(bool(cited(a["answer"])) for a in answers),
        "answers_attributable": {
            str(k): sum(a.get("attributable") == k for a in answers) for k in (1, 0, None)
        },
        "sentences": len(sents),
        "sentences_with_markers": sum(bool(cited(s["text"])) for _, s in sents),
        "sentences_attributable": {
            str(k): sum(s.get("attributable") == k for _, s in sents) for k in (1, 0, None)
        },
        "sentences_citing_missing_quote": out_of_range,
        "questions_quote_idx_from_zero": sum(r["idx_from_zero"] for r in recs),
        "passages_per_question": {
            "mean": round(statistics.mean(per_q), 2) if per_q else 0,
            "median": statistics.median(per_q) if per_q else 0,
            "max": max(per_q, default=0),
        },
    }


def _label(ref: Any) -> str:
    """The quote label in a check's source reference ("tool:3@2" -> "3")."""
    m = re.fullmatch(r"[^:]*:(.*?)(?:@\d+)?", str(ref or ""))
    return m.group(1) if m else str(ref or "")


def replay(rec: dict[str, Any]) -> list[dict[str, Any]]:
    from figured import ground

    rows = []
    for a in rec["answers"]:
        for s in a["sentences"]:
            text, cites = s["text"], cited(s["text"])
            rep = ground(text, rec["quotes"], question=rec["query"])
            flagged = [str(c.value) for c in rep.checks if c.status != "sourced"]
            srcs = [_label(c.source) for c in rep.checks if c.status == "sourced"]
            # a value sourced in some quote may be reported against an uncited one that also holds it:
            # check again against the cited quotes alone to tell retrieved-and-cited from retrieved-only
            only = [q for q in rec["quotes"] if q[0] in cites]
            n_sourced = sum(c.status == "sourced" for c in rep.checks)
            in_cited = (
                sum(c.status == "sourced" for c in ground(text, only, question=rec["query"]).checks)
                if cites and only
                else 0
            )
            markers = {n for m in MARKER.finditer(text) for n in m.group(1).replace(" ", "").split(",")}
            rows.append(
                {
                    "attributable": s.get("attributable"),
                    "n_checked": len(rep.checks),
                    "flagged": flagged,
                    "marker_checked": sum(
                        1 for c in rep.checks if str(c.value) in markers and f"[{c.value}]" in text
                    ),
                    "cites": bool(cites),
                    "sourced_cited": sum(1 for x in srcs if cites and x in cites),
                    "sourced_uncited": sum(1 for x in srcs if cites and x not in cites),
                    "sourced_all": n_sourced if cites else 0,
                    "sourced_cited_only": min(in_cited, n_sourced) if cites else 0,
                }
            )
    return rows


def _pct(a: float, b: float) -> float:
    return round(100.0 * a / b, 2) if b else 0.0


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    res: dict[str, Any] = {"sentences": len(rows)}
    for k, name in ((1, "attributable"), (0, "not_attributable"), (None, "unlabelled")):
        part = [x for x in rows if x["attributable"] == k]
        with_v = [x for x in part if x["n_checked"]]
        res[name] = {
            "sentences": len(part),
            "with_checked_value": len(with_v),
            "flagged": sum(bool(x["flagged"]) for x in part),
            "flagged_pct_of_with_value": _pct(sum(bool(x["flagged"]) for x in with_v), len(with_v)),
        }
    sc, su = sum(x["sourced_cited"] for x in rows), sum(x["sourced_uncited"] for x in rows)
    res["values_checked"] = sum(x["n_checked"] for x in rows)
    res["values_flagged"] = sum(len(x["flagged"]) for x in rows)
    res["markers_checked_as_values"] = sum(x["marker_checked"] for x in rows)
    res["sourced_in_citing_sentences"] = {"first_source_cited": sc, "first_source_uncited": su}
    sa, so = sum(x["sourced_all"] for x in rows), sum(x["sourced_cited_only"] for x in rows)
    res["retrieved_vs_cited"] = {
        "sourced_against_all_quotes": sa,
        "also_sourced_against_cited_quotes_only": so,
        "retrieved_not_cited_pct": _pct(sa - so, sa),
    }
    for k, name in ((1, "attributable"), (0, "not_attributable")):
        part = [x for x in rows if x["attributable"] == k]
        a_, o_ = sum(x["sourced_all"] for x in part), sum(x["sourced_cited_only"] for x in part)
        res["retrieved_vs_cited"][f"{name}_retrieved_not_cited_pct"] = _pct(a_ - o_, a_)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    recs = records(which)
    if a.parse_only:
        print(json.dumps({"split": which, **counts(recs)}, indent=1))
        return
    sys.path.insert(0, str(ROOT / "src"))
    if a.jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(min(a.jobs, 4)) as pool:
            outs = list(pool.map(replay, recs, chunksize=16))
    else:
        outs = [replay(r) for r in recs]
    out = {"split": which, **summarize([x for o in outs for x in o])}
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
