"""Round 25's measures for quotations and citations, through `ground` itself.

The cases are the review's (`docs/loop/round-25-review.md`, sections 3.1 and 3.2; built with the helpers of
`benchmarks/round25_candidates.py`), on HAGRID's dev half (`benchmarks/hagrid_suite.py`: both files, the
questions RAGBench's hagrid subset holds left out; `--loader train` reads the review's train-only loader
instead). What counts as caught is read from the report:

- **quotations** (`quotes=True`), in the whole answer: a quotation is caught when the report holds a `quote`
  check, not sourced, where it stands (`citations()`). `alter`: one word of a gold quotation a source holds is
  replaced by a word no source holds. `fabricated3`: a gold quotation of three words or more is replaced by as
  many words of another answer's passage. `gold_flagged`: the gold quotations flagged (reported, not barred).
- **citations** (`cited=True`): the review's units, each sentence of an answer that cites (as
  `rc.cited_sentences` reads it), grounded alone, its markers before its closing punctuation, against all of
  its query's passages. It is flagged when a row of `attribution()` that cites is `misattributed`, `unsourced`
  or `dangling`. `swap`: its markers replaced by one other passage. `moved`: a sentence whose quotations all
  stand in a passage, cited to one that holds none of them. `attributable_flagged` and
  `not_attributable_flagged`: the gold sentences, by HAGRID's human label of the sentence it came from.
- **false alarms** (`quotes=True`): of the answers holding a quotation (the review's rule), the good ones
  (by each set's own label) with a `quote` check not sourced. RAGTruth train, RAGBench validation (the ten
  general domains, and FinQA with TAT-QA), HaluBench dev.

Options are passed only when `ground` takes them, so before they exist every measure reads 0.

    PYTHONPATH=src .venv/bin/python benchmarks/attribution_suite.py all --jobs 4
    PYTHONPATH=src .venv/bin/python benchmarks/attribution_suite.py cites --opts '{"cited": true}'
"""

from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

import round25_candidates as rc  # noqa: E402

FLAGGED = frozenset(("misattributed", "unsourced", "dangling"))
QUOTES = {"quotes": True}
CITED = {"cited": True}


def _ground(opts: dict[str, Any]) -> Any:
    from figured import ground

    ok = inspect.signature(ground).parameters
    kw = {k: v for k, v in opts.items() if k in ok}
    return lambda answer, sources, question=None: ground(answer, sources, question=question, **kw)


def _pct(a: int, b: int) -> float:
    return round(100.0 * a / b, 2) if b else 0.0


# ---------------------------------------------------------------------------------------------- HAGRID
def hagrid(which: str = "dev", loader: str = "suite") -> list[dict[str, Any]]:
    """One record per answer: `id`, `question`, `sources` (marker [n] names sources[n-1]), `answer`, and
    `sentences` as (text, attributable or None)."""
    if loader == "train":
        import hagrid_train_suite as ht

        return ht.records(which)
    import hagrid_suite as hs

    out = []
    for r in hs.records(which):
        for k, a in enumerate(r["answers"]):
            out.append({
                "id": f"{r['id']}/{r['file']}/{k}", "question": r["query"],
                "sources": [t for _, t in r["quotes"]], "answer": a["answer"],
                "sentences": [(s["text"], s.get("attributable")) for s in a["sentences"]],
            })  # fmt: skip
    return out


def _quote_flagged(rep: Any, a: int, b: int) -> bool:
    """A `quote` check, not sourced, that overlaps the answer's characters a to b (where `citations()` places
    it). A corrupted quotation that holds a quotation mark of its own is read as two; either counts."""
    return any(
        c["kind"] == "quote" and c["status"] != "sourced" and c.get("start", b) < b and c.get("end", a) > a
        for c in rep.citations()
    )


def _quote_work(args: tuple[dict[str, Any], list[str], list[str], dict[str, Any]]) -> dict[str, Any]:
    rec, pool, spans, opts = args
    g = _ground(opts)
    ans, srcs, q = rec["answer"], rec["sources"], rec["question"]
    out: dict[str, Any] = {"gold": [], "alter": [], "fab": []}
    found = rc.quotes(ans, srcs, q)
    if not found:
        return out
    rep = g(ans, srcs, q)
    for qt in found:
        nw = len(rc._QWORD.findall(qt["text"]))
        a, b = qt["start"] + 1, qt["end"] - 1  # the quotation's text, inside its marks
        out["gold"].append((qt["status"], nw, _quote_flagged(rep, a, b)))
        if qt["status"] != "quoted":
            continue
        words = re.findall(r"[A-Za-z]{3,}", qt["text"])
        if words:
            w = max(words, key=len)
            alt = qt["text"].replace(w, rc._other_word(rec, pool, "alter"), 1)
            out["alter"].append(_quote_flagged(g(ans[:a] + alt + ans[b:], srcs, q), a, a + len(alt)))
        span = spans[rc.h(rec["id"] + qt["text"]) % len(spans)].split()
        fab = " ".join(span[: max(nw, 1)])
        if fab:
            out["fab"].append((nw, _quote_flagged(g(ans[:a] + fab + ans[b:], srcs, q), a, a + len(fab))))
    return out


def hagrid_quotes(
    opts: dict[str, Any] = QUOTES, loader: str = "suite", jobs: int = 4, which: str = "dev"
) -> dict[str, Any]:
    """`which="held"`: HAGRID's held half, round 25's held bars, read once."""
    recs = hagrid(which, loader)
    pool = sorted({w for r in recs for s in r["sources"] for w in re.findall(r"[A-Za-z]{5,10}", s)})
    spans = [s for r in recs for s in r["sources"]]
    rows = _map(_quote_work, [(r, pool, spans, opts) for r in recs], jobs)
    gold = [x for r in rows for x in r["gold"]]
    alter = [x for r in rows for x in r["alter"]]
    fab3 = [ok for r in rows for n, ok in r["fab"] if n >= 3]
    fab = [ok for r in rows for _, ok in r["fab"]]
    return {
        "quote_alter_caught": _pct(sum(alter), len(alter)),
        "quote_fabricated3_caught": _pct(sum(fab3), len(fab3)),
        "quote_fabricated_caught": _pct(sum(fab), len(fab)),
        "quote_gold_flagged": _pct(sum(f for _, _, f in gold), len(gold)),
        "quote_gold_unheld_flagged": _pct(
            sum(f for s, _, f in gold if s == "unquoted"), sum(s == "unquoted" for s, _, _ in gold)
        ),
        "quote_gold_held_flagged": _pct(
            sum(f for s, _, f in gold if s != "unquoted"), sum(s != "unquoted" for s, _, _ in gold)
        ),
        "cases": {
            "answers": len(recs),
            "gold": len(gold),
            "alter": len(alter),
            "fabricated": len(fab),
            "fabricated3": len(fab3),
        },
    }


def _verdicts(rep: Any) -> list[str]:
    """The verdict of each row of `attribution()` that cites (none before it exists)."""
    rows = rep.attribution() if hasattr(rep, "attribution") else []
    return [r["verdict"] for r in rows if r.get("cites")]


_END = re.compile(r"[.!?]+[\"'\u201d\u2019)]*$")


def units(answer: str) -> list[dict[str, Any]]:
    """The review's units (`rc.cited_sentences`), each sentence with its text and the 0-based sources it cites,
    with two fixes: sentences are split with the markers blanked, so "in 1824.[1] Next" is two, and a marker
    at the head of a sentence is taken out of its text as well as moved to the sentence before."""
    marks = list(rc._MARK.finditer(answer))
    flat = list(answer)
    for m in marks:
        flat[m.start() : m.end()] = " " * (m.end() - m.start())
    read = "".join(flat)
    bounds = rc.S._bounds(read)
    cites: list[list[int]] = [[] for _ in bounds]
    k = 0
    for m in marks:
        while k + 1 < len(bounds) and bounds[k + 1][0] <= m.start():
            k += 1
        at = k - 1 if k and not read[bounds[k][0] : m.start()].strip(" \t\n.,;:") else k
        cites[at] += [n - 1 for n in rc._numbers(m.group(1) or m.group(2) or m.group(3))]
    out = []
    for (s, e), cs in zip(bounds, cites, strict=True):
        text = re.sub(r"[ \t]+([.,;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", read[s:e])).strip()
        if text:
            out.append({"text": text, "cites": sorted(set(cs))})
    return out


def _cited(text: str, cites: list[int]) -> str:
    """A sentence (its markers taken out) citing `cites` (0-based), its markers before its closing punctuation."""
    m = _END.search(text)
    base, tail = (text[: m.start()], text[m.start() :]) if m else (text, "")
    return base.rstrip() + " " + "".join(f"[{c + 1}]" for c in cites) + tail


def _cite_work(args: tuple[dict[str, Any], dict[str, Any]]) -> dict[str, Any]:
    """Each unit that cites (`units`), grounded alone with its markers, and with them swapped."""
    rec, opts = args
    g = _ground(opts)
    srcs, q = rec["sources"], rec["question"]
    n = len(srcs)
    labels = {rc.norm(t): a for t, a in rec["sentences"]}
    out: dict[str, Any] = {"gold": [], "swap": [], "moved": []}

    def flagged(text: str, cites: list[int]) -> bool:
        return any(x in FLAGGED for x in _verdicts(g(_cited(text, cites), srcs, q)))

    for st in units(rec["answer"]):
        text, cites = st["text"], st["cites"]
        if not cites:
            continue
        t = rc.norm(text)
        label = next((a for k, a in labels.items() if k and (t in k or k in t)), None)
        out["gold"].append((label, flagged(text, cites)))
        others = [j for j in range(n) if j not in cites]
        if others:
            out["swap"].append(flagged(text, [others[rc.h(rec["id"] + text) % len(others)]]))
        qs = rc.quotes(text, srcs)
        if qs and all(x["status"] == "quoted" for x in qs):
            lacking = [j for j in range(n) if all(j not in x["sources"] for x in qs)]
            if lacking:
                out["moved"].append(flagged(text, [lacking[rc.h(rec["id"] + "qs" + text) % len(lacking)]]))
    return out


def hagrid_cites(
    opts: dict[str, Any] = CITED, loader: str = "suite", jobs: int = 4, which: str = "dev"
) -> dict[str, Any]:
    """`which="held"`: HAGRID's held half, round 25's held bars, read once."""
    recs = hagrid(which, loader)
    rows = _map(_cite_work, [(r, opts) for r in recs], jobs)
    gold = [x for r in rows for x in r["gold"]]
    swap = [x for r in rows for x in r["swap"]]
    moved = [x for r in rows for x in r["moved"]]
    a1 = [f for lab, f in gold if lab == 1]
    a0 = [f for lab, f in gold if lab == 0]
    return {
        "cite_swap_caught": _pct(sum(swap), len(swap)),
        "cite_quote_moved_caught": _pct(sum(moved), len(moved)),
        "cite_attributable_flagged": _pct(sum(a1), len(a1)),
        "cite_not_attributable_flagged": _pct(sum(a0), len(a0)),
        "cite_gold_flagged": _pct(sum(f for _, f in gold), len(gold)),
        "cases": {
            "answers": len(recs),
            "cited_sentences": len(gold),
            "attributable": len(a1),
            "not_attributable": len(a0),
            "swap": len(swap),
            "moved": len(moved),
        },
    }


# ------------------------------------------------------------------------------------------ false alarms
def _rag(name: str) -> list[tuple[str, str, Any, str | None, bool]]:
    """(id, answer, sources, question, bad) for the answers of a dev set that hold a quotation."""
    import json as _json

    if name == "ragtruth":
        import ragtruth_suite as rt

        items = [
            (r["id"], r["response"], r["sources"], r["question"], bool(r["spans"])) for r in rt.records("dev")
        ]
    elif name == "ragbench_x":
        import ragbench_x_suite as rbx

        items = [
            (r["id"], r["response"], r["sources"], r["question"], not r["supported"])
            for r in rbx.records("dev")
        ]
    elif name == "ragbench_fin":
        import ragbench_suite as rb

        items = []
        for sub in rb.SUBSETS:
            with open(rb.DATA / f"{sub}-validation.jsonl", encoding="utf-8") as fh:
                for line in fh:
                    r = _json.loads(line)
                    if r["adherence_score"] is not None:
                        items.append(
                            (
                                r["id"],
                                r["response"],
                                list(r["documents"]),
                                r["question"],
                                not r["adherence_score"],
                            )
                        )
    elif name == "halubench":
        import halubench_suite as hb

        items = [
            (r["id"], r["answer"], [r["passage"]], r["question"], not r["faithful"])
            for r in hb.records("dev")
        ]
    else:
        raise ValueError(name)
    return [it for it in items if rc.quotes(it[1], [])]


def _alarm_work(args: tuple[tuple[str, str, Any, str | None, bool], dict[str, Any]]) -> tuple[bool, bool]:
    (_, answer, sources, question, bad), opts = args
    rep = _ground(opts)(answer, sources, question)
    return bad, any(c.kind == "quote" and c.status != "sourced" for c in rep.checks)


RAG_SETS = ("halubench", "ragtruth", "ragbench_x", "ragbench_fin")


def quote_alarms(name: str, opts: dict[str, Any] = QUOTES, jobs: int = 4) -> dict[str, Any]:
    items = _rag(name)
    rows = _map(_alarm_work, [(it, opts) for it in items], jobs, chunksize=16)
    good = [f for bad, f in rows if not bad]
    badf = [f for bad, f in rows if bad]
    flagged = [bad for bad, f in rows if f]
    return {
        "quote_good_flagged": _pct(sum(good), len(good)),
        "quote_bad_flagged": _pct(sum(badf), len(badf)),
        "quote_flagged_precision": _pct(sum(flagged), len(flagged)),
        "cases": {
            "answers_with_quotation": len(rows),
            "good": len(good),
            "bad": len(badf),
            "flagged": len(flagged),
        },
    }


# ------------------------------------------------------------------------------------------------- run
def _map(fn: Any, items: list[Any], jobs: int, chunksize: int = 8) -> list[Any]:
    if jobs <= 1:
        return [fn(x) for x in items]
    with ProcessPoolExecutor(min(jobs, 4)) as ex:
        return list(ex.map(fn, items, chunksize=chunksize))


def hagrid_dev(loader: str = "suite", jobs: int = 4) -> dict[str, float]:
    """The scorecard's `hagrid_dev` group: quotations with `quotes=True`, citations with `cited=True`."""
    q = hagrid_quotes(QUOTES, loader, jobs)
    c = hagrid_cites(CITED, loader, jobs)
    return {k: v for d in (q, c) for k, v in d.items() if k != "cases"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=["quotes", "cites", "alarms", "all"])
    ap.add_argument("--opts", help="ground's options as JSON (default: the measure's own)")
    ap.add_argument("--loader", choices=["suite", "train"], default="suite")
    ap.add_argument("--sets", default=",".join(RAG_SETS))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--json")
    a = ap.parse_args()
    opts = json.loads(a.opts) if a.opts else None
    t = time.time()
    res: dict[str, Any] = {}
    if a.what in ("quotes", "all"):
        res["hagrid_quotes"] = hagrid_quotes(QUOTES if opts is None else opts, a.loader, a.jobs)
    if a.what in ("cites", "all"):
        res["hagrid_cites"] = hagrid_cites(CITED if opts is None else opts, a.loader, a.jobs)
    if a.what in ("alarms", "all"):
        for name in a.sets.split(","):
            res[f"{name}_alarms"] = quote_alarms(name, QUOTES if opts is None else opts, a.jobs)
    res["seconds"] = round(time.time() - t, 1)
    s = json.dumps(res, indent=1)
    if a.json:
        Path(a.json).write_text(s + "\n")
    print(s)


if __name__ == "__main__":
    main()
