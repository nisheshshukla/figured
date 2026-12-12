"""Round 23 prototypes (docs/loop/round-23-review.md, section 3). Nothing in src/ is edited: each candidate wraps a
function of the library in-process and is scored on dev data only. Candidates are switched on by the environment
variable R23_ON (comma-separated), read at import, so pool workers patch themselves too.

`shortx`: at the default, a text answer that is short (at most R23_N whitespace words, default 6) and one
sentence (`support` reads one row, or `G._one_sentence` holds) gets the `extractive=True` check it would get
under the option: a span of a source, or every content word in one source sentence. Variants:
  R23_MISS=1: flag only when a content word stands in no source (HEAD's `missing` list), not merely when no one
    sentence holds them all.
  R23_NOCHAT=1: skip an answer with a first- or second-person word ("I", "you", "we", "your", ...) or ending
    in "?" or "!", which is a reply to a person, not an extracted answer.
  R23_Q=1: only when a question is given.
  R23_QOK=1: the question counts as a source for the word test (an answer may echo it: "second half").

    PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py halubench --jobs 6 --json OUT     # HEAD
    R23_ON=shortx R23_N=6 PYTHONPATH=src .venv/bin/python benchmarks/round23_candidates.py halubench --jobs 6
Modes: halubench, ragtruth, ragbench, ragbench_x, tau2, fetaqa.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import figured.grounding as G  # noqa: E402

ON = {x for x in os.environ.get("R23_ON", "").split(",") if x}
_N = int(os.environ.get("R23_N", "6"))
_MISS = os.environ.get("R23_MISS", "") == "1"
_NOCHAT = os.environ.get("R23_NOCHAT", "") == "1"
_ONLY_Q = os.environ.get("R23_Q", "") == "1"
_QOK = os.environ.get("R23_QOK", "") == "1"  # the question's words count as sourced (an answer may echo it)
_IN_FIELDS = [False]
_CHAT = re.compile(r"\b(i|i'm|i've|i'll|me|my|we|our|us|you|your|you're|please|sorry|thanks|thank)\b", re.I)

_orig_check_text = G._check_text
_orig_extraction = G._extraction


def _extraction(*a: Any, **k: Any) -> Any:
    _IN_FIELDS[0] = True
    try:
        return _orig_extraction(*a, **k)
    finally:
        _IN_FIELDS[0] = False


def _gate(m: Any, text: str) -> bool:
    if len(text.split()) > _N or not text.strip():
        return False
    if _NOCHAT and (_CHAT.search(text) or text.rstrip().endswith(("?", "!"))):
        return False
    return not (_ONLY_Q and not any(s.kind == "user" for s in m.store.sources))


def _check_text(m: Any, text: str, opts: Any, extractive: bool, flats: Any = None) -> Any:
    checks, findings = _orig_check_text(m, text, opts, extractive, flats)
    if extractive or _IN_FIELDS[0] or not _gate(m, text):
        return checks, findings
    given = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"]
    if not given:
        return checks, findings
    if _QOK:
        given += [(s.ref(), s.raw) for s in m.store.sources if s.kind == "user"]
        flats = None
    n = len(checks)
    G._extractive(text, checks, findings, given, m.step, flats)
    if _MISS and len(checks) > n and not checks[n].explanation.startswith("no source holds"):
        del checks[n:]
        findings[:] = [f for f in findings if f.type != "unsupported_words"]
    return checks, findings


if "shortx" in ON:
    G._check_text = _check_text  # type: ignore[assignment]
    G._extraction = _extraction  # type: ignore[assignment]


# ------------------------------------------------------------------------------------------------ numrole
# A number of a text answer that a source writes, but never in the role the answer gives it. The answer's role
# words are the content words (four letters or more, not a stop word) within R23_RW tokens of the number in its
# clause (no crossing of , ; : . or a line break). Each source mention of the number (the same digits, commas
# aside, as a whole token) has a window of R23_SW tokens in its sentence. The number is flagged (unsourced, how
# "role") when no mention's window holds a role word (5-letter stem) and some OTHER number in the source has
# one in its window: positive evidence that the role belongs to another value. With R23_ALLNUM=1 numbers under
# 100, which the text check leaves alone, are read too (they get a check only when flagged).
_RW = int(os.environ.get("R23_RW", "3"))
_SW = int(os.environ.get("R23_SW", "8"))
_ALLNUM = os.environ.get("R23_ALLNUM", "") == "1"
_TOK = re.compile(r"\d[\d,]*(?:\.\d+)?|[A-Za-z][A-Za-z'\-]*|[,;:.!?\n]")
_STOP = frozenset(
    [
        "the",
        "and",
        "that",
        "this",
        "with",
        "from",
        "were",
        "was",
        "have",
        "has",
        "had",
        "been",
        "for",
        "are",
        "its",
        "their",
        "there",
        "they",
        "them",
        "than",
        "then",
        "which",
        "what",
        "when",
        "where",
        "who",
        "will",
        "would",
        "could",
        "should",
        "about",
        "after",
        "before",
        "over",
        "under",
        "into",
        "onto",
        "upon",
        "also",
        "more",
        "most",
        "less",
        "least",
        "some",
        "such",
        "only",
        "very",
        "just",
        "each",
        "every",
        "other",
        "another",
        "same",
        "both",
        "said",
        "says",
        "year",
        "years",
        "percent",
        "per",
        "cent",
        "million",
        "billion",
        "thousand",
        "total",
        "about",
        "around",
        "nearly",
        "almost",
        "roughly",
        "approximately",
    ]
)
_STOPPERS = frozenset(",;:.!?\n")


def _num(t: str) -> str | None:
    if not t[0].isdigit():
        return None
    s = t.replace(",", "").rstrip(".")
    return s[:-2] if s.endswith(".0") else s


def _stem(w: str) -> str:
    return w.lower()[:5]


def _role(toks: list[str], i: int, w: int) -> set[str]:
    out: set[str] = set()
    for step in (-1, 1):
        j, seen = i + step, 0
        while 0 <= j < len(toks) and seen < w:
            t = toks[j]
            if t in _STOPPERS:
                break
            if t[0].isalpha():
                seen += 1
                if len(t) >= 4 and t.lower() not in _STOP:
                    out.add(_stem(t))
            j += step
    return out


@functools.lru_cache(maxsize=64)
def _src_index(raw: str) -> tuple[dict[str, list[set[str]]], list[tuple[str, set[str]]]]:
    toks = _TOK.findall(raw)
    by: dict[str, list[set[str]]] = {}
    alln: list[tuple[str, set[str]]] = []
    for i, t in enumerate(toks):
        n = _num(t)
        if n is None:
            continue
        r = _role(toks, i, _SW)
        by.setdefault(n, []).append(r)
        alln.append((n, r))
    return by, alln


_STATS = {"read": 0, "flagged": 0}


def _numrole(m: Any, text: str, checks: list[Any]) -> None:
    raws = [s.raw for s in m.store.sources if s.kind == "tool"]
    if not raws:
        return
    idx = [_src_index(r if isinstance(r, str) else str(r)) for r in raws]
    toks = _TOK.findall(text)
    checked = {}
    for k, c in enumerate(checks):
        if c.kind == "number" and c.status == "sourced":
            checked.setdefault(_num(G._shown(c).lstrip("$€£ ")) or "", k)
    done: set[str] = set()
    for i, t in enumerate(toks):
        n = _num(t)
        if n is None or n in done:
            continue
        done.add(n)
        k = checked.get(n)
        if k is None and (not _ALLNUM or "." in n or (len(n) == 4 and n[:2] in ("19", "20"))):
            continue
        role = _role(toks, i, _RW)
        if not role:
            continue
        mentions = [r for by, _ in idx for r in by.get(n, [])]
        if not mentions:
            continue
        _STATS["read"] += 1
        if any(role & r for r in mentions):
            continue
        rivals = sorted({o for _, alln in idx for o, r in alln if o != n and role & r})
        if not rivals:
            continue
        _STATS["flagged"] += 1
        why = (
            f"no source writes {t} with "
            + ", ".join(sorted(role))
            + "; "
            + ", ".join(rivals[:3])
            + " instead"
        )
        if k is not None:
            c = checks[k]
            checks[k] = G.ValueCheck(c.step, c.where, c.value, "number", "unsourced", c.source, "role", why)
        else:
            checks.append(G.ValueCheck(m.step, "text", t, "number", "unsourced", None, "role", why))


def _check_text_role(m: Any, text: str, opts: Any, extractive: bool, flats: Any = None) -> Any:
    checks, findings = _orig_check_text2(m, text, opts, extractive, flats)
    if not _IN_FIELDS[0]:
        _numrole(m, text, checks)
    return checks, findings


_orig_check_text2 = G._check_text
if "numrole" in ON:
    G._check_text = _check_text_role  # type: ignore[assignment]
    G._extraction = _extraction  # type: ignore[assignment]


# ------------------------------------------------------------------------------------------------ mln
# "mln" and "bln" read as scale words, as "mn" and "bn" are ("5 mln bucks" is 5,000,000).
if "mln" in ON:
    import figured.extract as X

    X.SCALES.update({"mln": 1e6, "bln": 1e9})
    X._NUMBER = re.compile(X._NUMBER.pattern.replace("|mn|mm|bn|", "|mln|bln|mn|mm|bn|"), X._NUMBER.flags)


# ------------------------------------------------------------------------------------------------ suites


def _hb(i: int) -> dict[str, Any]:
    import halubench_suite as hb

    return hb.replay(hb.records("dev")[i])


def _rt(i: int) -> dict[str, Any]:
    import ragtruth_suite as rt

    return rt.replay(rt.records("dev")[i])


def _rb(i: int) -> dict[str, Any]:
    import ragbench_suite as rb

    return rb.replay(rb.records("dev")[i])


def _se(i: int) -> dict[str, Any]:
    import summedits_suite as se

    return se.replay(se.records("dev")[i])


def _substring(rec: dict[str, Any]) -> bool:
    """The simple baseline: flagged unless the answer, flattened, is a span of the passage, flattened."""
    return G._flatten(rec["answer"]) not in G._flatten(rec["passage"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--json")
    a = ap.parse_args()
    jobs = min(a.jobs, 6)
    out: dict[str, Any] = {"on": sorted(ON), "n": _N, "miss": _MISS, "nochat": _NOCHAT, "q": _ONLY_Q}
    if a.mode == "halubench":
        import halubench_suite as hb

        recs = hb.records("dev")
        with ProcessPoolExecutor(jobs) as pool:
            outs = list(pool.map(_hb, range(len(recs)), chunksize=32))
        rows = list(zip(recs, outs, strict=True))
        d = {"pooled": hb.summarize(rows)}
        for s in hb.SUBSETS:
            d[s] = hb.summarize([x for x in rows if x[0]["subset"] == s])
        sub = [(r, {"flagged": _substring(r), "support": 0.0}) for r in recs]
        d["substring_pooled"] = hb.summarize(sub)
        for s in hb.SUBSETS:
            d["substring_" + s] = hb.summarize([x for x in sub if x[0]["subset"] == s])
        out["result"] = d
        out["flags"] = [o["flagged"] for o in outs]
        for k, v in d.items():
            print(k, v["faithful_flagged"], v["hallucinated_flagged"], v["balanced_accuracy"])
    elif a.mode == "ragtruth":
        import ragtruth_suite as rt

        recs = rt.records("dev")
        with ProcessPoolExecutor(jobs) as pool:
            outs = list(pool.map(_rt, range(len(recs)), chunksize=16))
        out["result"] = rt.summarize(list(zip(recs, outs, strict=True)))
        out["flags"] = [o["flagged"] for o in outs]
        r = out["result"]
        print("ragtruth", r["clean_flagged"], r["halluc_flagged"], r["precision"])
    elif a.mode == "ragbench":
        import ragbench_suite as rb

        recs = rb.records("dev")
        with ProcessPoolExecutor(jobs) as pool:
            outs = list(pool.map(_rb, range(len(recs)), chunksize=16))
        out["result"] = rb.summarize(list(zip(recs, outs, strict=True)))
        out["flags"] = [o["flagged"] for o in outs]
        r = out["result"]
        print("ragbench", r["clean_flagged"], r["halluc_flagged"], r["balanced_accuracy"])
    elif a.mode == "ragbench_x":
        import ragbench_x_suite as rx

        d = rx.score("dev")
        out["result"] = d
        p = d["pooled"]
        print("ragbench_x", p["clean_flagged"], p["halluc_flagged"], p["balanced_accuracy"])
        for k, v in d.items():
            if isinstance(v, dict) and "clean_flagged" in v:
                print(" ", k, v["clean_flagged"], v["halluc_flagged"])
    elif a.mode == "summedits":
        import summedits_suite as se

        recs = se.records("dev")
        with ProcessPoolExecutor(jobs) as pool:
            outs = list(pool.map(_se, range(len(recs)), chunksize=16))
        rows = list(zip(recs, outs, strict=True))
        seed = {r["doc"]: r["answer"] for r in recs if r["seed"]}
        digits = lambda s: sorted(re.findall(r"\d+", s))  # noqa: E731
        numedit = [
            x for x in rows if x[0]["doc"] in seed and digits(x[0]["answer"]) != digits(seed[x[0]["doc"]])
        ]
        d = {"pooled": se.summarize(rows), "number_edits": se.summarize(numedit)}
        for s in se.DOMAINS:
            part = [x for x in rows if x[0]["subset"] == s]
            if part:
                d[s] = se.summarize(part)
        out["result"] = d
        out["flags"] = [o["flagged"] for o in outs]
        out["kinds"] = [o["kinds"] for o in outs]
        for k, v in d.items():
            print(k, v["answers"], v["faithful_flagged"], v["hallucinated_flagged"], v["balanced_accuracy"])
    elif a.mode == "tau2":
        import clean_eval as ce
        import ground_eval as ge

        runs = []
        for domain in ("airline", "retail"):
            tools, _ = ce.tau2_schemas(domain)
            for name in ce.TAU2_MODELS[domain]:
                runs += ce.load_tau2(name, tools)
        r = ge.evaluate(runs)
        out["result"] = {k: v for k, v in r.items() if isinstance(v, int | float | str)}
        print("tau2", r["replies_flagged"], r["corruptions_caught"])
    elif a.mode == "fetaqa":
        import trace_eval as te

        recs = te.load("dev")
        r = te.run_figured(recs, {}, 7)["totals"]
        out["result"] = {"answers_flagged": r["answers_flagged"], "answers_checked": r["answers_checked"]}
        print("fetaqa", r["answers_flagged"], r["answers_checked"])
    if a.json:
        Path(a.json).write_text(json.dumps(out))


if __name__ == "__main__":
    main()
