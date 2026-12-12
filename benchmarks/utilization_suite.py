"""Round 25 phase 3's measures, through the library's own API: `GroundReport.utilization()` and `figured.blame`.

Data: RAGBench validation, all twelve domains (`benchmarks/data/ragbench/` and `ragbench_x/`), every row with
TRACe labels; and, for blame against a real reference, FinQA's and TAT-QA's dev answers
(`benchmarks/data/finqa/dev.json`, MIT; `benchmarks/data/tatqa/tatqa_dataset_dev.json`, MIT).

- **utilization:** each labelled document sentence gets the score of the `utilization()` sentences that overlap
  it (the largest `words`; whether any value's quote starts in it). AUROC against TRACe's
  `all_utilized_sentence_keys`, as `round25_candidates.py trace` scores its prototype: `sent_auroc_words` on
  every row, `sent_auroc_values_with_values` on the rows whose answer states a value `ground` checks;
  `doc_auroc_words` per document. `values_coverage` is the share of answers that state such a value.
- **synthetic:** the review's cases (section 3.4), from adherent, complete rows that state a sourced value: the
  reference is the response; `generation` changes the value's last digit at every mention; `retrieval` gives the
  same wrong answer with every chunk that holds the value dropped; `retrieval_right_anyway` the reference over
  those chunks. `blame` must say ok, generation, retrieval and retrieval. The review's prototype changed the
  first mention only: an answer that writes the value twice then still states it once, rightly. Those cases are
  kept as `generation_first_mention` and `retrieval_first_mention`, reported.
- **reference:** RAGBench's finqa and tatqa validation rows joined to FinQA's and TAT-QA's gold answers by
  question text (white space and case aside; the candidate whose text shares most words with the row's
  documents, ambiguous ones dropped). `blame(question, documents, response, gold)` against TRACe's verdict:
  `retrieval` when no retrieved sentence is relevant, `generation` when some is and the response is not
  adherent, `ok` otherwise. A reported number, not a bar.
- **no_reference:** `blame` without a reference against the same TRACe verdict, all twelve domains.

Before the API exists (4abd5db) every measure is 0 (AUROC None).

    PYTHONPATH=src .venv/bin/python benchmarks/utilization_suite.py all --jobs 4 --json OUT
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

DATA = HERE / "data"
_FILES = [("ragbench", s) for s in ("finqa", "tatqa")] + [
    ("ragbench_x", s) for s in ("covidqa", "cuad", "delucionqa", "emanual", "expertqa", "hagrid", "hotpotqa",
                                "msmarco", "pubmedqa", "techqa")
]  # fmt: skip


# ------------------------------------------------------------------------------------------------- shared
def _api() -> tuple[Any, Any]:
    """`ground` and `blame`, or None for an API that does not exist yet."""
    import figured
    from figured import grounding

    blame = getattr(figured, "blame", None)
    return (grounding.ground if hasattr(grounding.GroundReport, "utilization") else None), (
        blame if callable(blame) else None
    )


def auroc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    ranks = [0.0] * len(allv)
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[k] = (i + j) / 2 + 1
        i = j + 1
    rp = sum(r for r, (_, y) in zip(ranks, allv, strict=True) if y)
    return round(100 * (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)), 2)


def pct(a: int, b: int) -> float:
    return round(100 * a / b, 2) if b else 0.0


def h(s: str) -> int:
    return int.from_bytes(hashlib.sha256(s.encode("utf-8")).digest()[:4], "big")


def records(limit: int = 0) -> list[dict[str, Any]]:
    """RAGBench validation rows with TRACe labels, all twelve domains (`limit` rows per domain, 0: all)."""
    out = []
    for folder, sub in _FILES:
        k = 0
        with open(DATA / folder / f"{sub}-validation.jsonl", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if r["adherence_score"] is None or r["documents_sentences"] is None:
                    continue
                out.append(r)
                k += 1
                if limit and k >= limit:
                    break
    return out


def _keyed(doc: str, sents: list[list[str]]) -> list[tuple[str, int, int]]:
    """Each labelled sentence of a document with where it stands in it (found in order)."""
    out, at = [], 0
    for key, text in sents:
        t = text.strip()
        k = doc.find(t, at) if t else -1
        if k < 0:
            k = doc.find(t) if t else -1
        if k < 0:
            out.append((key, -1, -1))
            continue
        out.append((key, k, k + len(t)))
        at = k + len(t)
    return out


def trace_label(r: dict[str, Any]) -> str:
    """TRACe's verdict: retrieval when no retrieved sentence is relevant, generation when the answer is not
    adherent, ok otherwise."""
    if not (r["all_relevant_sentence_keys"] or []):
        return "retrieval"
    return "ok" if r["adherence_score"] else "generation"


# ------------------------------------------------------------------------------------------------- utilization
def _util_work(r: dict[str, Any]) -> dict[str, Any]:
    ground, _ = _api()
    docs = list(r["documents"])
    util = set(r["all_utilized_sentence_keys"] or [])
    if ground is None:
        return {"has_values": False, "sents": [], "docs": [], "subset": r["dataset_name"]}
    rep = ground(r["response"], docs, question=r["question"])
    chunks = rep.utilization()
    sents, dd = [], []
    for j, (d, ls) in enumerate(zip(docs, r["documents_sentences"], strict=False)):
        ch = chunks[j]
        rows = ch["sentences"]
        quotes = [v["quote"]["start"] for v in ch["values"] if "quote" in v]
        for key, s, e in _keyed(d, ls):
            w = (
                max((x["words"] for x in rows if x["start"] < e and x["end"] > s), default=0.0)
                if s >= 0
                else 0.0
            )
            v = any(s <= q < e for q in quotes) if s >= 0 else False
            sents.append((key in util, w, v))
        tag = str(j)
        dd.append(
            (any(k.startswith(tag) and k[len(tag) :].isalpha() for k in util), ch["words"], len(ch["values"]))
        )
    return {"has_values": bool(rep.checks), "sents": sents, "docs": dd, "subset": r["dataset_name"]}


def measure_utilization(jobs: int = 4, limit: int = 0) -> dict[str, Any]:
    """Sentence- and document-utilized AUROC by words and by values against TRACe, RAGBench validation."""
    recs = records(limit)
    with ProcessPoolExecutor(min(jobs, 4)) as ex:
        rows = list(ex.map(_util_work, recs, chunksize=8))

    def sent(rs: list[dict[str, Any]], i: int) -> float | None:
        xs = [x for r in rs for x in r["sents"]]
        return auroc([float(x[i]) for x in xs if x[0]], [float(x[i]) for x in xs if not x[0]])

    def doc(rs: list[dict[str, Any]], i: int) -> float | None:
        xs = [x for r in rs for x in r["docs"]]
        return auroc([float(x[i]) for x in xs if x[0]], [float(x[i]) for x in xs if not x[0]])

    wv = [r for r in rows if r["has_values"]]
    out: dict[str, Any] = {
        "rows": len(rows),
        "values_coverage": pct(len(wv), len(rows)),
        "sent_auroc_words": sent(rows, 1),
        "sent_auroc_values": sent(rows, 2),
        "sent_auroc_words_with_values": sent(wv, 1),
        "sent_auroc_values_with_values": sent(wv, 2),
        "doc_auroc_words": doc(rows, 1),
        "doc_auroc_values_with_values": doc(wv, 2),
    }
    out["by_subset"] = {
        s: {"sent_auroc_words": sent(rs, 1), "sent_auroc_values": sent(rs, 2)}
        for s in sorted({r["subset"] for r in rows})
        for rs in [[r for r in rows if r["subset"] == s]]
    }
    return out


# ------------------------------------------------------------------------------------------------- synthetic
def _corrupt(value: str, salt: str) -> str:
    """A number one digit off: the last digit moved by 1 to 8 (never itself)."""
    ds = [i for i, c in enumerate(value) if c.isdigit()]
    if not ds:
        return value
    i = ds[-1]
    d = (int(value[i]) + 1 + h(salt) % 8) % 10
    return value[:i] + str(d) + value[i + 1 :]


_NORM = re.compile(r"[^0-9a-z]+")


def _norm(s: str) -> str:
    return _NORM.sub("", s.lower())


def _synthetic_work(r: dict[str, Any]) -> dict[str, str] | None:
    _, blame = _api()
    if blame is None:
        return None
    docs = list(r["documents"])
    q, resp = r["question"], r["response"]
    if not r["adherence_score"] or (r["completeness_score"] or 0) < 0.99 or len(docs) < 2:
        return None
    from figured import ground as g

    vals = [c for c in g(resp, docs, question=q).citations() if c["status"] == "sourced"]
    if not vals:
        return None
    v = vals[0]["value"]
    bad = _corrupt(v, r["id"])
    if bad == v or not _norm(bad) or any(_norm(bad) in _norm(d) for d in docs):
        return None
    wrong = resp.replace(v, bad)  # every mention
    first = resp.replace(v, bad, 1)  # the review's: the first mention only
    holders = [j for j, d in enumerate(docs) if (x := g(v, [d])).ok and x.checks]
    kept = [d for j, d in enumerate(docs) if j not in holders]
    cases = {
        "ok": blame(q, docs, resp, resp)["verdict"],
        "generation": blame(q, docs, wrong, resp)["verdict"],
        "generation_first_mention": blame(q, docs, first, resp)["verdict"],
        "mentions": str(resp.count(v)),
    }
    if kept and holders:
        cases["retrieval"] = blame(q, kept, wrong, resp)["verdict"]
        cases["retrieval_first_mention"] = blame(q, kept, first, resp)["verdict"]
        cases["retrieval_right_anyway"] = blame(q, kept, resp, resp)["verdict"]
    return cases


def measure_synthetic(jobs: int = 4, limit: int = 0) -> dict[str, Any]:
    """Blame's agreement on the review's synthetic cases, per case."""
    with ProcessPoolExecutor(min(jobs, 4)) as ex:
        syn = [x for x in ex.map(_synthetic_work, records(limit), chunksize=8) if x is not None]
    out: dict[str, Any] = {
        "rows": len(syn),
        "value_written_twice_or_more": sum(s["mentions"] != "1" for s in syn),
    }
    for k in (
        "ok", "generation", "retrieval", "retrieval_right_anyway", "generation_first_mention", "retrieval_first_mention"
    ):  # fmt: skip
        xs = [s[k] for s in syn if k in s]
        want = k.split("_")[0]
        out[k] = {
            "cases": len(xs),
            "agree": pct(sum(x == want for x in xs), len(xs)),
            "verdicts": {v: xs.count(v) for v in sorted(set(xs))},
        }
    return out


# ------------------------------------------------------------------------------------------------- reference
def _nq(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\\n", " ")).strip().lower()


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def _finqa_reference(qa: dict[str, Any]) -> str:
    return str(qa.get("answer") or qa.get("exe_ans") or "").strip()


def _tatqa_reference(q: dict[str, Any]) -> str:
    a = q["answer"]
    text = "; ".join(str(x) for x in a) if isinstance(a, list) else str(a)
    return text + "%" if q.get("scale") == "percent" and not text.endswith("%") else text


@functools.cache
def _gold(name: str) -> dict[str, list[tuple[str, str]]]:
    """Each dev question (normalized) with its candidates: (gold reference, the text of its document)."""
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    if name == "finqa":
        for e in json.loads((DATA / "finqa" / "dev.json").read_text(encoding="utf-8")):
            text = " ".join(e["pre_text"] + e["post_text"]) + " " + " ".join(" ".join(r) for r in e["table"])
            out[_nq(e["qa"]["question"])].append((_finqa_reference(e["qa"]), text))
    else:
        for doc in json.loads((DATA / "tatqa" / "tatqa_dataset_dev.json").read_text(encoding="utf-8")):
            text = " ".join(p["text"] for p in doc["paragraphs"]) + " "
            text += " ".join(" ".join(r) for r in doc["table"]["table"])
            for q in doc["questions"]:
                out[_nq(q["question"])].append((_tatqa_reference(q), text))
    return dict(out)


def joined() -> tuple[list[tuple[dict[str, Any], str]], dict[str, Any]]:
    """RAGBench's finqa and tatqa validation rows with their gold reference, and how the join went."""
    pairs: list[tuple[dict[str, Any], str]] = []
    stats: dict[str, Any] = {}
    for name in ("finqa", "tatqa"):
        if not (DATA / name).exists():
            stats[name] = "no data"
            continue
        gold = _gold(name)
        text = (DATA / "ragbench" / f"{name}-validation.jsonl").read_text(encoding="utf-8")
        rows = [json.loads(x) for x in text.splitlines() if x.strip()]
        hit = amb = 0
        for r in rows:
            cands = gold.get(_nq(r["question"]))
            if not cands:
                continue
            dw = _words(" ".join(r["documents"]))
            scored = sorted(
                ((len(_words(t) & dw) / max(1, len(_words(t))), i) for i, (_, t) in enumerate(cands)),
                reverse=True,
            )
            best = cands[scored[0][1]][0]
            if any(s >= scored[0][0] - 0.02 and cands[i][0] != best for s, i in scored[1:]):
                amb += 1
                continue
            if not best or r["adherence_score"] is None:
                continue
            hit += 1
            pairs.append((r, best))
        stats[name] = {"rows": len(rows), "joined": hit, "ambiguous_dropped": amb}
    return pairs, stats


def _reference_work(item: tuple[dict[str, Any], str, dict[str, Any]]) -> tuple[str, str, str] | None:
    r, ref, opts = item
    _, blame = _api()
    if blame is None:
        return None
    b = blame(r["question"], list(r["documents"]), r["response"], ref, **opts)
    return (r["dataset_name"], trace_label(r), b["verdict"])


def _confusion(rows: list[tuple[str, str, str]]) -> dict[str, Any]:
    conf: dict[str, int] = defaultdict(int)
    for _, lab, v in rows:
        conf[f"{lab}->{v}"] += 1
    decided = [x for x in rows if x[2] != "unknown"]
    gen_pred = [x for x in rows if x[2] == "generation"]
    gen_lab = [x for x in rows if x[1] == "generation"]
    return {
        "rows": len(rows),
        "agree": pct(sum(x[1] == x[2] for x in rows), len(rows)),
        "decided": pct(len(decided), len(rows)),
        "agree_decided": pct(sum(x[1] == x[2] for x in decided), len(decided)),
        "generation_precision": pct(sum(x[1] == "generation" for x in gen_pred), len(gen_pred)),
        "generation_recall": pct(sum(x[2] == "generation" for x in gen_lab), len(gen_lab)),
        "labels": {k: sum(x[1] == k for x in rows) for k in ("ok", "generation", "retrieval")},
        "confusion": dict(sorted(conf.items())),
    }


def measure_reference(jobs: int = 4, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Blame with FinQA's and TAT-QA's gold answers as the reference, against TRACe's verdict."""
    pairs, stats = joined()
    items = [(r, ref, opts or {}) for r, ref in pairs]
    with ProcessPoolExecutor(min(jobs, 4)) as ex:
        rows = [x for x in ex.map(_reference_work, items, chunksize=8) if x is not None]
    out: dict[str, Any] = {"join": stats, "all": _confusion(rows)}
    for s in sorted({x[0] for x in rows}):
        out[s] = _confusion([x for x in rows if x[0] == s])
    return out


def _no_reference_work(r: dict[str, Any]) -> tuple[str, str, str] | None:
    _, blame = _api()
    if blame is None:
        return None
    return (
        r["dataset_name"],
        trace_label(r),
        blame(r["question"], list(r["documents"]), r["response"])["verdict"],
    )


def measure_no_reference(jobs: int = 4, limit: int = 0) -> dict[str, Any]:
    """Blame without a reference against TRACe's verdict, all twelve domains."""
    with ProcessPoolExecutor(min(jobs, 4)) as ex:
        rows = [x for x in ex.map(_no_reference_work, records(limit), chunksize=8) if x is not None]
    return _confusion(rows)


def scorecard(jobs: int = 4) -> dict[str, float]:
    """The lines for the scorecard's `ragbench_x_dev` group (0 before the API exists)."""
    u = measure_utilization(jobs)
    s = measure_synthetic(jobs)
    out: dict[str, float] = {
        "utilization_sentence_auroc_words": u["sent_auroc_words"] or 0.0,
        "utilization_sentence_auroc_values_with_values": u["sent_auroc_values_with_values"] or 0.0,
        "values_coverage": u["values_coverage"] if u["sent_auroc_words"] else 0.0,
    }
    for k in (
        "ok", "generation", "retrieval", "retrieval_right_anyway", "generation_first_mention", "retrieval_first_mention"
    ):  # fmt: skip
        out[f"blame_synthetic_{k}_agree"] = s[k]["agree"]
    for tag, opts in (("", {}), ("_percentages", {"percentages": True})):
        ref = measure_reference(jobs, opts)["all"]
        out[f"blame_reference{tag}_agree"] = ref["agree"]
        out[f"blame_reference{tag}_agree_decided"] = ref["agree_decided"]
        out[f"blame_reference{tag}_decided"] = ref["decided"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "mode", choices=["utilization", "synthetic", "reference", "no_reference", "scorecard", "all"]
    )
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="rows per domain (0: all)")
    ap.add_argument("--opts", default="{}", help="reference: options for blame, as JSON")
    ap.add_argument("--json")
    a = ap.parse_args()
    jobs = min(a.jobs, 4)
    t = time.time()
    res: dict[str, Any] = {}
    if a.mode in ("utilization", "all"):
        res["utilization"] = measure_utilization(jobs, a.limit)
    if a.mode in ("synthetic", "all"):
        res["synthetic"] = measure_synthetic(jobs, a.limit)
    if a.mode in ("reference", "all"):
        res["reference"] = measure_reference(jobs, json.loads(a.opts))
    if a.mode in ("no_reference", "all"):
        res["no_reference"] = measure_no_reference(jobs, a.limit)
    if a.mode == "scorecard":
        res["scorecard"] = scorecard(jobs)
    res["seconds"] = round(time.time() - t, 1)
    s = json.dumps(res, indent=1)
    if a.json:
        Path(a.json).write_text(s)
    print(s)


if __name__ == "__main__":
    main()
