"""Round 17 candidates, prototyped in-process (docs/loop/round-17-review.md, section 7). Changes nothing on disk.

- `words`: a short answer (one sentence, at most `--max-words` content words) must take every content word from
  the sources or the question. Content words are `figured.support`'s (stems of words of three letters or more,
  less its stopwords, plus "yes" and "no"), scored here from one content word up instead of three. Two readings:
  `best` (the best single source sentence holds every word: `unsupported_share` > 0 flags) and `any` (some
  source sentence holds each word: `missing` non-empty flags). The finding is added on top of `ground`'s own
  verdict. Opt-in by design: it reads extractive answers, not prose.
- `extractive` (the rule proposed for phase 1): a one-sentence answer is supported when it is a span of a
  source after normalising case, punctuation and white space; otherwise every word of it (numbers left to
  `ground`) must stand in one source sentence, the question not counting. Compared here with the span check
  alone and with the `words` readings.
- `derive`: a figure an answer states that no source states is sourced when it follows in one or two steps
  (sum, difference, ratio, change, mean, average of two) from numbers in passage rows whose label shares a word
  with the question, at the precision written, or from a source figure in another scale (thousand, million).
  Otherwise it is flagged, percentages and decimals included.
- `terms`: the scale the question sets ("Answer in USD millions") and the source states ("in millions"):
  a figure written in the question's scale is compared at its precision after conversion, and ".00" after a
  whole figure is formatting.

    .venv/bin/python -I benchmarks/round17_candidates.py features --set halubench      # one pass, all sets
    .venv/bin/python -I benchmarks/round17_candidates.py words                         # the variants' table
    .venv/bin/python -I benchmarks/round17_candidates.py extractive
    .venv/bin/python -I benchmarks/round17_candidates.py derive
    .venv/bin/python -I benchmarks/round17_candidates.py terms
    .venv/bin/python -I benchmarks/round17_candidates.py speed

No model is called. Held halves are never read: every mode reads dev.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import statistics
import sys
import time
from multiprocessing import Pool
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import figured  # noqa: E402
import figured.support as S  # noqa: E402
from figured.extract import extract_numbers  # noqa: E402

SCRATCH = Path(__import__("tempfile").gettempdir()) / "figured_round17_features"

# ------------------------------------------------------------------------------------------------- words


def _short_support(answer: str, given: list[tuple[str, str]], letters: bool = False) -> dict[str, Any]:
    """`support()` over the answer with sentences scored from one content word, yes/no left out; with
    `letters`, numbers are left to `ground`'s value check and only words are read."""
    S.MIN_WORDS = 1
    stop, word = S._STOP, S._WORD
    S._STOP = stop | {"yes", "no"}
    if letters:
        S._WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
    S._STEMS.clear()
    try:
        rows = S.support(answer, given)
    finally:
        S._STOP, S._WORD = stop, word
        S.MIN_WORDS = 3
        S._STEMS.clear()
    words = sum(len(re.findall(r"[A-Za-z][A-Za-z0-9'\-]*|[0-9][0-9.,]*", r["text"])) for r in rows)
    return {
        "sentences": len(rows),
        "words": words,
        "best": max((r["unsupported_share"] for r in rows), default=0.0),
        "any": any(r["missing"] for r in rows),
    }


def _given(rec: dict[str, Any]) -> list[tuple[str, str]]:
    src = rec["sources"]
    if isinstance(src, str | dict):
        src = [src]
    out = [(f"source{i + 1}", s if isinstance(s, str) else json.dumps(s)) for i, s in enumerate(src)]
    q = rec.get("question")
    if q:
        out.append(("user", q))
    return out


def _features(item: tuple[str, dict[str, Any]]) -> dict[str, Any]:
    name, rec = item
    rep = figured.ground(rec["response"], rec["sources"], question=rec.get("question"))
    f = _short_support(rec["response"], _given(rec))
    f.update({k + "_l": v for k, v in _short_support(rec["response"], _given(rec), letters=True).items()})
    f.update(set=name, subset=rec.get("subset", ""), bad=rec["bad"], flagged=not rep.ok, id=rec["id"])
    return f


def _load(name: str) -> list[dict[str, Any]]:
    if name == "halubench":
        import halubench_suite as hb

        return [{"id": r["id"], "subset": r["subset"], "response": r["answer"], "sources": [r["passage"]],
                 "question": r["question"], "bad": not r["faithful"]} for r in hb.records("dev")]  # fmt: skip
    if name == "ragbench_x":
        import ragbench_x_suite as rx

        return [dict(r, bad=not r["supported"]) for r in rx.records("dev")]
    if name == "ragbench":
        import ragbench_suite as rb

        return [dict(r, bad=not r["supported"]) for r in rb.records("dev")]
    if name == "ragtruth":
        import ragtruth_suite as rt

        return [dict(r, subset=r["task"], bad=bool(r["spans"])) for r in rt.records("dev")]
    raise SystemExit(name)


def features(names: list[str], jobs: int) -> list[dict[str, Any]]:
    items = [(n, r) for n in names for r in _load(n)]
    with Pool(jobs) as pool:
        return pool.map(_features, items, chunksize=16)


def words_table(feats: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    groups = sorted({(f["set"], f["subset"]) for f in feats})
    for how, k, lt in itertools.product(("best", "any"), (15, 10_000), ("", "_l")):
        key = f"{how}{lt} " + (f"<= {k}" if k < 10_000 else "one sentence")
        res = {}
        for g in groups:
            fs = [f for f in feats if (f["set"], f["subset"]) == g]

            def hit(f: dict[str, Any], how: str = how, k: int = k, lt: str = lt) -> bool:
                return f["flagged"] or (
                    f["sentences" + lt] == 1
                    and f["words" + lt] <= k
                    and (f["best" + lt] > 0 if how == "best" else f["any" + lt])
                )

            good = [f for f in fs if not f["bad"]]
            bad = [f for f in fs if f["bad"]]
            fp = 100 * sum(map(hit, good)) / max(1, len(good))
            tp = 100 * sum(map(hit, bad)) / max(1, len(bad))
            res["/".join(g)] = {"faithful_flagged": round(fp, 2), "hallucinated_flagged": round(tp, 2),
                                "balanced_accuracy": round((100 + tp - fp) / 2, 2)}  # fmt: skip
        out[key] = res
    head = {}
    for g in groups:
        fs = [f for f in feats if (f["set"], f["subset"]) == g]
        good = [f for f in fs if not f["bad"]]
        bad = [f for f in fs if f["bad"]]
        fp = 100 * sum(f["flagged"] for f in good) / max(1, len(good))
        tp = 100 * sum(f["flagged"] for f in bad) / max(1, len(bad))
        head["/".join(g)] = {"faithful_flagged": round(fp, 2), "hallucinated_flagged": round(tp, 2),
                             "balanced_accuracy": round((100 + tp - fp) / 2, 2),
                             "short_share": round(100 * sum(f["sentences"] == 1 and f["words"] <= 15 for f in fs) / len(fs), 2)}  # fmt: skip
    out["HEAD"] = head
    return out


# -------------------------------------------------------------------------------------------- extractive


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s%.$-]", " ", s.lower())).strip().rstrip(".").strip()


def _extractive_one(r: dict[str, Any]) -> tuple[Any, ...]:
    rep = figured.ground(r["answer"], [r["passage"]], question=r["question"])
    a = _norm(r["answer"])
    span = bool(a) and a in _norm(r["passage"])
    fq = _short_support(r["answer"], [("source1", r["passage"]), ("user", r["question"])], letters=True)
    fn = _short_support(r["answer"], [("source1", r["passage"])], letters=True)
    return (r["subset"], r["faithful"], not rep.ok, span, fq["sentences"] == 1 and fq["best"] > 0,
            fn["sentences"] == 1 and fn["best"] > 0)  # fmt: skip


EXTRACTIVE_RULES = {
    "span (flag when not a span)": lambda x: x[2] or not x[3],
    "words, question counts": lambda x: x[2] or x[4],
    "words, passage only": lambda x: x[2] or x[5],
    "span or words, passage only (proposed)": lambda x: x[2] or (not x[3] and x[5]),
}


def extractive(recs: list[dict[str, Any]], jobs: int) -> dict[str, Any]:
    import halubench_suite as hb

    with Pool(jobs) as pool:
        out = pool.map(_extractive_one, recs, chunksize=16)
    res: dict[str, Any] = {}
    for name, f in EXTRACTIVE_RULES.items():
        res[name] = {}
        for s in hb.SUBSETS:
            o = [x for x in out if x[0] == s]
            g, b = [x for x in o if x[1]], [x for x in o if not x[1]]
            fp, tp = 100 * sum(map(f, g)) / len(g), 100 * sum(map(f, b)) / len(b)
            res[name][s] = {"faithful_flagged": round(fp, 2), "hallucinated_flagged": round(tp, 2),
                            "balanced_accuracy": round((100 + tp - fp) / 2, 2)}  # fmt: skip
    return res


# ------------------------------------------------------------------------------------------------ derive

_DSTOP = set(
    [
        "what",
        "which",
        "with",
        "from",
        "that",
        "this",
        "have",
        "been",
        "were",
        "their",
        "there",
        "they",
        "them",
        "than",
        "then",
        "into",
        "onto",
        "over",
        "under",
        "about",
        "after",
        "before",
        "between",
        "based",
        "using",
        "information",
        "provided",
        "primarily",
        "statement",
        "statements",
        "answer",
        "question",
        "following",
        "total",
        "fiscal",
        "year",
        "years",
        "basis",
        "amount",
        "value",
        "company",
        "report",
        "reported",
        "please",
        "give",
        "round",
        "your",
        "calculate",
        "extract",
        "shown",
        "clearly",
        "line",
        "items",
        "item",
        "define",
        "defined",
        "defines",
        "definition",
        "percent",
        "percentage",
        "ratio",
        "usd",
        "millions",
        "billions",
        "thousands",
        "million",
        "billion",
        "thousand",
        "decimal",
        "places",
        "places",
        "two",
        "unadjusted",
        "adjusted",
        "assume",
        "assuming",
        "only",
        "access",
        "would",
        "like",
        "analyst",
    ]
)


def _w(s: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z]{3,}", s.lower()) if w not in _DSTOP}


def _is_year(f: Any) -> bool:
    return bool(not f.is_percent and not f.is_currency and re.fullmatch(r"\d{4}", f.literal.strip())
                and 1900 <= f.value <= 2099)  # fmt: skip


def _unit(f: Any) -> float:
    if f.unit:
        return f.unit
    m = re.search(r"\.(\d+)", f.literal)
    return 10 ** -len(m.group(1)) if m else 1.0


def _cells(passage: str, qw: set[str]) -> list[float]:
    out, seen, label = [], set(), ""
    for ln in passage.split("\n"):
        text = re.sub(r"[\d$,.()%\-]+", " ", ln).strip()
        if re.search(r"[A-Za-z]{3,}", text):
            label = text
        if not (_w(label) & qw):
            continue
        for f in extract_numbers(ln):
            v = abs(f.value)
            if not _is_year(f) and v and v not in seen:
                seen.add(v)
                out.append(v)
    return out[:120]


def _close(x: float, v: float, u: float) -> bool:
    return abs(x - v) <= u / 2 + 1e-9


def _derivable(v: float, u: float, pct: bool, cs: list[float]) -> bool:
    tg = [(v, u)] + ([(v / 100, u / 100)] if pct else [(v * 100, u * 100)])
    for a, b in itertools.permutations(cs, 2):
        for x, scaled in ((a + b, 1), (a - b, 1), (a / b, 0), ((a - b) / b, 0), ((a + b) / 2, 1)):
            for s in (1, 1e-3, 1e3) if scaled else (1,):
                if any(_close(x * s, t, tu) for t, tu in tg):
                    return True
    if len(cs) <= 40:
        for a, b, c in itertools.permutations(cs, 3):
            for x in (a / ((b + c) / 2), (a + b) / c, (a - b) / c):
                if any(_close(x, t, tu) for t, tu in tg):
                    return True
    return False


def _derive_one(rec: dict[str, Any]) -> dict[str, Any]:
    a, q, p = rec["answer"], rec["question"], rec["passage"]
    rep = figured.ground(a, [p], question=q)
    allc = [abs(f.value) for f in extract_numbers(p + "\n" + q) if not _is_year(f)]
    cs = _cells(p, _w(q) | _w(a)) + [abs(f.value) for f in extract_numbers(q) if not _is_year(f)]
    flagged = []
    for f in extract_numbers(a):
        if _is_year(f):
            continue
        v, u = abs(f.value), _unit(f)
        if not f.is_percent and not f.is_currency and v == int(v) and v <= 10:
            continue
        if any(_close(c * s, v, u) for c in allc for s in (1, 1e-3, 1e3, 1e-6, 1e6)):
            continue
        if _derivable(v, u, f.is_percent, cs):
            continue
        flagged.append(f.literal)
    other = any(c.kind != "number" and c.status != "sourced" for c in rep.checks) or bool(rep.findings)
    return {
        "subset": rec["subset"],
        "bad": not rec["faithful"],
        "head": not rep.ok,
        "cand": bool(flagged) or other,
    }


# ------------------------------------------------------------------------------------------------- terms

_SC = {"thousands": 1e3, "millions": 1e6, "billions": 1e9}
_QS = re.compile(
    r"\b(?:in|answer in|in units of|state answer in)\s+(?:usd|us\$|\$|dollars)?\s*(thousands|millions|billions)\b",
    re.I,
)
_SS = re.compile(r"\bin\s+(thousands|millions|billions)\b", re.I)


def _terms_one(rec: dict[str, Any]) -> dict[str, Any]:
    a, q, p = rec["answer"], rec["question"], rec["passage"]
    rep = figured.ground(a, [p], question=q)
    head = not rep.ok
    qm, sm = _QS.search(q), _SS.search(p)
    un = [c for c in rep.checks if c.status != "sourced"]
    fixed = 0
    if head and qm and sm and not rep.findings:
        k = _SC[sm.group(1).lower()] / _SC[qm.group(1).lower()]
        cells = [abs(f.value) for f in extract_numbers(p)]
        for c in un:
            figs = extract_numbers(str(c.value)) if c.kind == "number" else []
            if not figs:
                continue
            m = re.search(r"\.(\d+)", figs[0].literal)
            dec = 0 if not m or set(m.group(1)) == {"0"} else len(m.group(1))
            if any(abs(cv * k - abs(figs[0].value)) <= 10**-dec / 2 + 1e-9 for cv in cells):
                fixed += 1
    return {
        "subset": rec["subset"],
        "bad": not rec["faithful"],
        "head": head,
        "cand": head and fixed < len(un),
    }


def _table(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out = {}
    for s in sorted({r["subset"] for r in rows}):
        rs = [r for r in rows if r["subset"] == s]
        good = [r for r in rs if not r["bad"]]
        bad = [r for r in rs if r["bad"]]
        d = {}
        for k in ("head", "cand"):
            fp = 100 * sum(r[k] for r in good) / len(good)
            tp = 100 * sum(r[k] for r in bad) / len(bad)
            d[k] = {"faithful_flagged": round(fp, 2), "hallucinated_flagged": round(tp, 2),
                    "balanced_accuracy": round((100 + tp - fp) / 2, 2)}  # fmt: skip
        out[s] = d
    return out


# ------------------------------------------------------------------------------------------------- speed


def speed(n: int = 2000) -> dict[str, Any]:
    """Median time of `ground` alone and of `ground` plus the `words` reading, interleaved, on HaluBench dev."""
    import halubench_suite as hb

    recs = hb.records("dev")[:n]
    a, b = [], []
    for r in recs:
        t0 = time.perf_counter()
        figured.ground(r["answer"], [r["passage"]], question=r["question"])
        t1 = time.perf_counter()
        figured.ground(r["answer"], [r["passage"]], question=r["question"])
        _short_support(r["answer"], [("source1", r["passage"]), ("user", r["question"])])
        t2 = time.perf_counter()
        a.append(t1 - t0)
        b.append(t2 - t1)
    return {"answers": len(recs), "ground_p50_us": round(statistics.median(a) * 1e6, 1),
            "ground_plus_words_p50_us": round(statistics.median(b) * 1e6, 1)}  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("features", "words", "extractive", "derive", "terms", "speed"))
    ap.add_argument("--set", default="halubench,ragbench_x,ragbench,ragtruth")
    ap.add_argument("--jobs", type=int, default=12)
    ap.add_argument("--json")
    a = ap.parse_args()
    import halubench_suite as hb

    if a.mode == "features":
        feats = features(a.set.split(","), a.jobs)
        Path(str(SCRATCH) + ".json").write_text(json.dumps(feats))
        out: Any = {"answers": len(feats)}
    elif a.mode == "words":
        out = words_table(json.loads(Path(str(SCRATCH) + ".json").read_text()))
    elif a.mode == "extractive":
        out = extractive(hb.records("dev"), a.jobs)
    elif a.mode in ("derive", "terms"):
        recs = [
            r for r in hb.records("dev") if r["subset"] in ("DROP", "FinanceBench", "covidQA", "pubmedQA")
        ]
        with Pool(a.jobs) as pool:
            rows = pool.map(_derive_one if a.mode == "derive" else _terms_one, recs, chunksize=4)
        out = _table(rows)
    else:
        out = speed()
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
