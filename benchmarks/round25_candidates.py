"""Round 25 prototypes (docs/loop/round-25-review.md, section 3). Nothing in src/ is edited: each candidate is
built on the library's public `ground` and on `figured.support`'s word reader, and scored on dev data only.

Modes:
    trace   RAGBench validation (all twelve domains): value- and word-based utilization and relevance per
            document and per labelled sentence against TRACe's labels; blame from the labels; and blame with a
            reference answer on synthetic cases built from adherent rows.
    cite    HAGRID train, dev half (benchmarks/hagrid_train_suite.py): the citation check on gold sentences (by
            their `attributable` label) and on swapped citations; the quote check on gold quotes, altered
            quotes, fabricated quotes and quotes whose citation is swapped.
    quotes  The quote check's false alarms on RAGTruth train, RAGBench validation and HaluBench dev answers that
            hold quotation marks.

    PYTHONPATH=src .venv/bin/python benchmarks/round25_candidates.py cite --jobs 4 --json OUT
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import figured.support as S  # noqa: E402
from figured import ground  # noqa: E402

# ================================================================================================ shared
_NORM = re.compile(r"[^0-9a-z]+")


def norm(s: str) -> str:
    """Lowered, every character but ASCII letters and digits dropped: case, white space and punctuation aside."""
    return _NORM.sub("", s.lower())


def stems(text: str) -> list[str]:
    out = []
    for w in S._WORD.findall(text):
        st = S._stem(w)
        if st:
            out.append(st)
    return out


def cover(words: list[str], bag: set[str]) -> float:
    return sum(w in bag for w in words) / len(words) if words else 1.0


def h(s: str) -> int:
    return int.from_bytes(hashlib.sha256(s.encode("utf-8")).digest()[:4], "big")


def auroc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    # rank-sum with ties averaged
    ranks: list[float] = [0.0] * len(allv)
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


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None

    def rank(v: list[float]) -> list[float]:
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r

    rx, ry = rank(x), rank(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return round(num / den, 3) if den else None


def pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 2) if b else None


# ================================================================================================ quotes
# a quotation: straight double quotes, or curly ones; at most one line, at most 600 characters
_QUOTE = re.compile(r'"([^"\n]{1,600})"|“([^“”\n]{1,600})”')
# an ellipsis or an editor's bracket inside a quotation: the parts on either side must stand in order
_ELIDE = re.compile(r"\.\.\.|…|\[[^\]]*\]")
_QWORD = re.compile(r"[A-Za-z0-9]+")


def _in_order(pieces: list[str], flat: str) -> bool:
    at = 0
    for p in pieces:
        k = flat.find(p, at)
        if k < 0:
            return False
        at = k + len(p)
    return True


def quotes(
    answer: str, sources: list[str], question: str | None = None, min_words: int = 1
) -> list[dict[str, Any]]:
    """Each quotation in `answer` of `min_words` words or more, with the sources that hold it (case, white
    space and punctuation aside; across an ellipsis, its parts in order). `status`: "quoted" when a source
    holds it, "question" when only the question does, "unquoted" when none does."""
    flats = [norm(s) for s in sources]
    qflat = norm(question) if question else ""
    out = []
    for m in _QUOTE.finditer(answer):
        q = m.group(1) if m.group(1) is not None else m.group(2)
        if len(_QWORD.findall(q)) < min_words:
            continue
        pieces = [p for p in (norm(x) for x in _ELIDE.split(q)) if p]
        if not pieces:
            continue
        holders = [i for i, f in enumerate(flats) if _in_order(pieces, f)]
        status = "quoted" if holders else ("question" if qflat and _in_order(pieces, qflat) else "unquoted")
        out.append({"start": m.start(), "end": m.end(), "text": q, "sources": holders, "status": status})
    return out


# ================================================================================================ citations
_MARK = re.compile(
    r"\[(?:(?:doc(?:ument)?|source|passage|ref)\.?\s*)?(\d+(?:\s*(?:,|;|-|–)\s*\d+)*)\]"
    r"|\((?:doc(?:ument)?|source|passage)\s*(\d+(?:\s*[,;]\s*\d+)*)\)"
    r"|\[\^(\d+)\]",
    re.I,
)


def _numbers(spec: str) -> list[int]:
    out: list[int] = []
    for part in re.split(r"\s*[,;]\s*", spec):
        if re.fullmatch(r"\d+\s*[-–]\s*\d+", part):
            a, b = (int(x) for x in re.split(r"\s*[-–]\s*", part))
            out += list(range(a, b + 1)) if 0 <= b - a <= 20 else [a, b]
        elif part.strip().isdigit():
            out.append(int(part))
    return out


def cited_sentences(answer: str) -> list[dict[str, Any]]:
    """The answer's sentences, each with its text without markers and the 0-based sources it cites. A marker
    at the head of a sentence ("... speakers. [2] Next") belongs to the sentence before."""
    bounds = S._bounds(answer)
    sents = [{"start": s, "end": e, "cites": [], "marks": []} for s, e in bounds]
    for m in _MARK.finditer(answer):
        spec = m.group(1) or m.group(2) or m.group(3)
        k = next(
            i for i, (s, e) in enumerate(bounds) if s <= m.start() < max(e, s + 1) or i == len(bounds) - 1
        )
        if k > 0 and not answer[bounds[k][0] : m.start()].strip(" \t\n.,;:[]0-9^"):
            k -= 1  # nothing but other markers before it in its sentence
        sents[k]["cites"] += [n - 1 for n in _numbers(spec)]
        sents[k]["marks"].append((m.start(), m.end()))
    out = []
    for st in sents:
        s, e = st["start"], st["end"]
        text, last = "", s
        for ms, me in sorted(st["marks"]):
            if s <= ms < e:
                text += answer[last:ms]
                last = me
        text += answer[last : max(e, last)]
        text = re.sub(r"\s+([.,;:!?])", r"\1", text).strip()
        if text:
            out.append({"start": s, "end": e, "text": text, "cites": sorted(set(st["cites"]))})
    return out


class Chunks:
    """Sources read once: each one's stems and its normalized text."""

    def __init__(self, sources: list[str]) -> None:
        self.sources = sources
        self.bags = [set(stems(s)) for s in sources]
        self.flats = [norm(s) for s in sources]


def _values(sentence: str, ch: Chunks) -> list[tuple[str, set[int]]]:
    """Each value `ground` checks in the sentence, with the sources that hold it."""
    rep = ground(sentence, ch.sources)
    vals = [c for c in rep.citations()]
    if not vals:
        return []
    out = []
    for i, c in enumerate(vals):
        holders: set[int] = set()
        for j, src in enumerate(ch.sources):
            r = ground(sentence, [src])
            cj = r.citations()
            if i < len(cj) and cj[i]["value"] == c["value"] and cj[i]["status"] == "sourced":
                holders.add(j)
        out.append((c["value"], holders))
    return out


def check_sentence(
    text: str,
    cites: list[int],
    ch: Chunks,
    tau: float = 0.6,
    delta: float = 0.2,
    values: bool = True,
    relative: bool = False,
) -> dict[str, Any]:
    """One cited sentence's verdict: `supported` (its cited sources hold its content words, at least `tau` of
    them, and every value it states), `misattributed` (another source does, by at least `delta` more, and
    holds its values: `instead` names it), `unsourced` (no source does) or `weak` (the sources together hold
    it, no one of them does). `dangling` when it cites a source that is not there."""
    n = len(ch.sources)
    if any(c < 0 or c >= n for c in cites):
        return {"verdict": "dangling"}
    words = stems(text)
    vals = _values(text, ch) if values else []
    cited = set(cites)
    bag_c = set().union(*(ch.bags[c] for c in cited)) if cited else set()
    cov_c = cover(words, bag_c)
    vok_c = all(hs & cited for _, hs in vals)
    # quotations in the sentence must stand in a cited source
    qs = quotes(text, ch.sources)
    qok_c = all(set(q["sources"]) & cited for q in qs)
    out: dict[str, Any] = {"cov": round(cov_c, 3), "values": len(vals), "quotes": len(qs)}
    # a quotation the cited sources lack and another source holds: misattributed, whatever the words
    if qs and not qok_c and all(q["sources"] for q in qs):
        alt = sorted(set.intersection(*(set(q["sources"]) for q in qs)) - cited)
        if alt:
            return {**out, "verdict": "misattributed", "instead": alt[0]}
    if cov_c >= tau and vok_c and qok_c and not relative:
        return {**out, "verdict": "supported"}
    best, bj = -1.0, -1
    for j in range(n):
        if j in cited:
            continue
        cj = cover(words, ch.bags[j])
        if cj > best and all(j in hs for _, hs in vals) and all(j in q["sources"] for q in qs):
            best, bj = cj, j
    if bj >= 0 and best >= tau and (best >= cov_c + delta or not vok_c or not qok_c):
        return {**out, "verdict": "misattributed", "instead": bj, "cov_instead": round(best, 3)}
    if relative and cov_c >= tau and vok_c and qok_c:
        return {**out, "verdict": "supported"}
    cov_all = cover(words, set().union(*ch.bags)) if ch.bags else 0.0
    if cov_all < tau or not all(hs for _, hs in vals) or any(q["status"] != "quoted" for q in qs):
        return {**out, "verdict": "unsourced"}
    return {**out, "verdict": "weak"}


# ================================================================================================ cite mode
def _other_word(rec: dict[str, Any], pool: list[str], salt: str) -> str:
    bag = norm(" ".join(rec["sources"]))
    for k in range(50):
        w = pool[h(rec["id"] + salt + str(k)) % len(pool)]
        if norm(w) not in bag:
            return w
    return "zyxwv"


def _k(g: tuple[Any, ...]) -> str:
    return ",".join(str(x) for x in g)


def cite_work(args: tuple[dict[str, Any], list[str], list[str], list[tuple[float, float]]]) -> dict[str, Any]:
    rec, pool, spans, grid = args
    ch = Chunks(rec["sources"])
    n = len(ch.sources)
    gold_attr = {norm(t): a for t, a in rec["sentences"]}
    out: dict[str, Any] = {"id": rec["id"], "gold": [], "swap": [], "q_gold": [], "q_alter": [], "q_fab": [],
                           "q_swap": []}  # fmt: skip
    sents = cited_sentences(rec["answer"])
    for st in sents:
        if not st["cites"]:
            continue
        # the label of the gold sentence it came from, if any
        lab = None
        for t, a in gold_attr.items():
            if t and (norm(st["text"]) in t or t in norm(st["text"])):
                lab = a
                break
        v = {
            _k(g): check_sentence(st["text"], st["cites"], ch, g[0], g[1], relative=len(g) > 2)["verdict"]
            for g in grid
        }
        out["gold"].append({"label": lab, "v": v, "n": n, "quoted": bool(quotes(st["text"], []))})
        others = [j for j in range(n) if j not in st["cites"]]
        if others:
            j = others[h(rec["id"] + st["text"]) % len(others)]
            v2 = {
                _k(g): check_sentence(st["text"], [j], ch, g[0], g[1], relative=len(g) > 2)["verdict"]
                for g in grid
            }
            out["swap"].append({"v": v2, "quoted": bool(quotes(st["text"], []))})
    # quotations: gold, one word altered, replaced by text of another record's source
    for q in quotes(rec["answer"], ch.sources, rec["question"]):
        out["q_gold"].append(
            {"status": q["status"], "words": len(_QWORD.findall(q["text"])), "text": q["text"]}
        )
        if q["status"] != "quoted":
            continue
        words = re.findall(r"[A-Za-z]{3,}", q["text"])
        if words:
            w = max(words, key=len)
            alt = q["text"].replace(w, _other_word(rec, pool, "alter"), 1)
            out["q_alter"].append(quotes(f'"{alt}"', ch.sources)[0]["status"])
        nw = len(_QWORD.findall(q["text"]))
        span = spans[h(rec["id"] + q["text"]) % len(spans)].split()
        fab = " ".join(span[: max(nw, 1)])
        fq = quotes(f'"{fab}"', ch.sources)
        if fq:
            out["q_fab"].append((fq[0]["status"], nw))
    for st in sents:
        if not st["cites"] or not quotes(st["text"], []):
            continue
        qs = quotes(st["text"], ch.sources)
        if not qs or any(q["status"] != "quoted" for q in qs):
            continue
        # move: cite a source that does not hold the quotation
        lacking = [j for j in range(n) if all(j not in q["sources"] for q in qs)]
        if lacking:
            j = lacking[h(rec["id"] + "qs" + st["text"]) % len(lacking)]
            out["q_swap"].append(
                {
                    _k(g): check_sentence(st["text"], [j], ch, g[0], g[1], relative=len(g) > 2)["verdict"]
                    for g in grid
                }
            )
    return out


def run_cite(jobs: int) -> dict[str, Any]:
    from hagrid_train_suite import records

    recs = records("dev")
    pool = sorted({w for r in recs for s in r["sources"] for w in re.findall(r"[A-Za-z]{5,10}", s)})
    spans = [s for r in recs for s in r["sources"]]
    grid: list[tuple[Any, ...]] = [(t, d) for t in (0.4, 0.5, 0.6, 0.7, 0.8) for d in (0.0, 0.2)]
    grid += [(t, d, "rel") for t in (0.4, 0.5, 0.6) for d in (0.1, 0.2, 0.3)]
    with ProcessPoolExecutor(jobs) as ex:
        rows = list(ex.map(cite_work, [(r, pool, spans, grid) for r in recs], chunksize=8))
    res: dict[str, Any] = {"answers": len(recs), "with_markers": sum(1 for r in rows if r["gold"])}
    gold = [g for r in rows for g in r["gold"]]
    swap = [s for r in rows for s in r["swap"]]
    res["cited_sentences"] = len(gold)
    res["labelled"] = {
        "attributable": sum(g["label"] == 1 for g in gold),
        "not": sum(g["label"] == 0 for g in gold),
    }
    flagged = {"misattributed", "unsourced", "dangling"}
    table = {}
    for g in grid:
        key = _k(g)
        f = [g["v"][key] in flagged for g in gold]
        fw = [g["v"][key] in flagged | {"weak"} for g in gold]
        table[key] = {
            "gold_flagged": pct(sum(f), len(f)),
            "gold_attr1_flagged": pct(sum(x for x, g in zip(f, gold, strict=True) if g["label"] == 1),
                                      sum(g["label"] == 1 for g in gold)),
            "gold_attr0_flagged": pct(sum(x for x, g in zip(f, gold, strict=True) if g["label"] == 0),
                                      sum(g["label"] == 0 for g in gold)),
            "gold_misattributed": pct(sum(g["v"][key] == "misattributed" for g in gold), len(gold)),
            "swap_caught": pct(sum(s["v"][key] in flagged for s in swap), len(swap)),
            "swap_misattributed": pct(sum(s["v"][key] == "misattributed" for s in swap), len(swap)),
            "gold_flagged_with_weak": pct(sum(fw), len(fw)),
            "swap_caught_with_weak": pct(sum(s["v"][key] in flagged | {"weak"} for s in swap), len(swap)),
        }  # fmt: skip
    res["citations"] = table
    res["swaps"] = len(swap)
    qg = [q for r in rows for q in r["q_gold"]]
    res["quotes"] = {
        "gold": len(qg),
        "gold_unquoted": sum(q["status"] == "unquoted" for q in qg),
        "gold_question_only": sum(q["status"] == "question" for q in qg),
        "gold_unquoted_3words": sum(q["status"] == "unquoted" and q["words"] >= 3 for q in qg),
        "gold_3words": sum(q["words"] >= 3 for q in qg),
        "unquoted_examples": [q["text"] for q in qg if q["status"] == "unquoted"][:25],
        "alter": len(qa := [s for r in rows for s in r["q_alter"]]),
        "alter_caught": pct(sum(s == "unquoted" for s in qa), len(qa)),
        "fabricated": len(qf := [s for r in rows for s in r["q_fab"]]),
        "fabricated_caught": pct(sum(s == "unquoted" for s, _ in qf), len(qf)),
        "fabricated_3words": sum(n >= 3 for _, n in qf),
        "fabricated_caught_3words": pct(
            sum(s == "unquoted" and n >= 3 for s, n in qf), sum(n >= 3 for _, n in qf)
        ),
    }
    qs = [s for r in rows for s in r["q_swap"]]
    res["quotes"]["cite_moved"] = len(qs)
    res["quotes"]["cite_moved_caught"] = (
        {k: pct(sum(s[k] in flagged for s in qs), len(qs)) for k in qs[0]} if qs else {}
    )
    return res


# ================================================================================================ quotes mode
def quote_work(item: tuple[Any, ...]) -> dict[str, Any]:
    rid, answer, sources, question = item[:4]
    bad, spans = (item[4], item[5]) if len(item) > 4 else (None, [])
    qs = quotes(answer, sources, question)
    # an unquoted quotation inside a labelled hallucination span (RAGTruth)
    inside = [any(s <= q["start"] + 1 < e or s < q["end"] - 1 <= e for s, e, _ in spans) for q in qs]
    return {
        "id": rid,
        "bad": bad,
        "q": [
            (q["status"], len(_QWORD.findall(q["text"])), q["text"][:120], i)
            for q, i in zip(qs, inside, strict=False)
        ],
    }


def run_quotes(jobs: int) -> dict[str, Any]:
    import halubench_suite as hb
    import ragbench_suite as rb
    import ragbench_x_suite as rbx
    import ragtruth_suite as rt

    sets: dict[str, list[tuple[str, str, list[str], str | None]]] = {}
    sets["ragtruth_train"] = [
        (r["id"], r["response"], r["sources"] if isinstance(r["sources"], list) else [json.dumps(r["sources"])]
         if not isinstance(r["sources"], str) else [r["sources"]], r["question"], bool(r["spans"]), r["spans"])
        for r in rt.records("dev")
    ]  # fmt: skip
    sets["ragbench_validation"] = [
        (r["id"], r["response"], r["sources"], r["question"], not r["supported"], [])
        for r in rbx.records("dev")
    ]
    sets["ragbench_fin_validation"] = []
    for sub in rb.SUBSETS:
        with open(rb.DATA / f"{sub}-validation.jsonl", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if r["adherence_score"] is not None:
                    sets["ragbench_fin_validation"].append(
                        (
                            r["id"],
                            r["response"],
                            list(r["documents"]),
                            r["question"],
                            not r["adherence_score"],
                            [],
                        )
                    )
    sets["halubench_dev"] = [
        (r["id"], r["answer"], [r["passage"]], r["question"], not r["faithful"], [])
        for r in hb.records("dev")
    ]
    out: dict[str, Any] = {}
    with ProcessPoolExecutor(jobs) as ex:
        for name, items in sets.items():
            items = [it for it in items if '"' in it[1] or "“" in it[1]]
            rows = list(ex.map(quote_work, items, chunksize=16))
            allq = [q for r in rows for q in r["q"]]
            bad = [r for r in rows if any(q[0] == "unquoted" for q in r["q"])]
            bad3 = [r for r in rows if any(q[0] == "unquoted" and q[1] >= 3 for q in r["q"])]
            out[name] = {
                "answers_with_quote_marks": len(items),
                "answers_with_quotes": sum(1 for r in rows if r["q"]),
                "quotes": len(allq),
                "unquoted": sum(q[0] == "unquoted" for q in allq),
                "question_only": sum(q[0] == "question" for q in allq),
                "answers_flagged": len(bad),
                "answers_flagged_3words": len(bad3),
                "answers_with_quotes_bad_label": sum(1 for r in rows if r["q"] and r["bad"]),
                "flagged_bad_label": sum(1 for r in bad if r["bad"]),
                "flagged_3words_bad_label": sum(1 for r in bad3 if r["bad"]),
                "unquoted_inside_labelled_span": sum(q[0] == "unquoted" and q[3] for q in allq),
                "examples": [q[2] for r in bad for q in r["q"] if q[0] == "unquoted"][:30],
            }
    return out


# ================================================================================================ trace mode
_RB_FILES = [("ragbench", s) for s in ("finqa", "tatqa")] + [
    ("ragbench_x", s) for s in ("covidqa", "cuad", "delucionqa", "emanual", "expertqa", "hagrid", "hotpotqa",
                                "msmarco", "pubmedqa", "techqa")
]  # fmt: skip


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


def _corrupt(value: str, salt: str) -> str:
    """A number one digit off: the last digit moved by 1 to 8 (never itself)."""
    ds = [i for i, c in enumerate(value) if c.isdigit()]
    if not ds:
        return value
    i = ds[-1]
    d = (int(value[i]) + 1 + h(salt) % 8) % 10
    return value[:i] + str(d) + value[i + 1 :]


def blame(question: str, chunks: list[str], answer: str, reference: str | None = None) -> dict[str, Any]:
    """The prototype verdict: `ok`, `generation` (an answer value no chunk holds, or, with a reference, a
    reference value the chunks hold that the answer does not state) or `retrieval` (with a reference: a value
    of it that no chunk holds)."""
    ans = ground(answer, chunks, question=question)
    a_bad = [c["value"] for c in ans.citations() if c["status"] != "sourced"]
    out: dict[str, Any] = {"answer_unsourced": a_bad}
    if reference is None:
        out["verdict"] = "generation" if a_bad else "ok"
        return out
    ref = ground(reference, chunks, question=question)
    rc = ref.citations()
    missing = [c["value"] for c in rc if c["status"] != "sourced"]
    stated = {norm(c["value"]) for c in ans.citations()}
    dropped = [c["value"] for c in rc if c["status"] == "sourced" and norm(c["value"]) not in stated]
    out.update({"reference_unretrieved": missing, "reference_not_stated": dropped,
                "retrieval_recall": round(1 - len(missing) / len(rc), 3) if rc else None})  # fmt: skip
    if missing:
        out["verdict"] = "retrieval"
    elif a_bad or dropped:
        out["verdict"] = "generation"
    else:
        out["verdict"] = "ok"
    return out


def trace_work(r: dict[str, Any]) -> dict[str, Any]:
    docs = list(r["documents"])
    q, resp = r["question"], r["response"]
    rel = set(r["all_relevant_sentence_keys"] or [])
    util = set(r["all_utilized_sentence_keys"] or [])
    rep = ground(resp, docs, question=q)
    cits = rep.citations()
    vals = [c for c in cits if c["status"] == "sourced"]
    # value attribution: which documents hold each answer value, and the labelled sentence its quote is in
    vdocs: list[set[int]] = []
    vsent: set[str] = set()
    nvals_by_doc = [0] * len(docs)
    keyed = [_keyed(d, s) for d, s in zip(docs, r["documents_sentences"], strict=False)]
    for j, d in enumerate(docs):
        rj = ground(resp, [d])
        cj = rj.citations()
        nvals_by_doc[j] = sum(c["status"] == "sourced" for c in cj)
        for c in cj:
            if c["status"] == "sourced" and "quote" in c:
                qs, qe = c["quote"]["start"], c["quote"]["end"]
                mid = (qs + qe) // 2
                for key, s, e in keyed[j] if j < len(keyed) else []:
                    if s <= mid < e:
                        vsent.add(key)
    for c in cits:
        hs = set()
        if c["status"] == "sourced":
            src = c.get("source", "")
            if src.startswith("source"):
                hs.add(int(src[6:]) - 1)
        vdocs.append(hs)
    # words
    a_rows = [stems(t) for _, t in (r["response_sentences"] or [])] or [stems(resp)]
    a_rows = [w for w in a_rows if len(w) >= 3]
    a_all = [w for row in a_rows for w in row]
    q_words = stems(q)
    sent_rows = []
    for j, ks in enumerate(keyed):
        for key, s, e in ks:
            text = docs[j][s:e] if s >= 0 else ""
            bag = set(stems(text))
            u = max((cover(w, bag) for w in a_rows), default=0.0)
            rq = cover(q_words, bag) if q_words else 0.0
            sent_rows.append({"key": key, "doc": j, "util": key in util, "rel": key in rel, "u": u,
                              "v": key in vsent, "q": rq, "uq": u + rq})  # fmt: skip
    doc_rows = []
    for j, d in enumerate(docs):
        bag = set(stems(d))
        doc_rows.append({
            "util": any(k.startswith(str(j)) and k[len(str(j)):].isalpha() for k in util),
            "rel": any(k.startswith(str(j)) and k[len(str(j)):].isalpha() for k in rel),
            "w": cover(a_all, bag), "v": nvals_by_doc[j], "q": cover(q_words, bag) if q_words else 0.0,
        })  # fmt: skip
    # blame without a reference, and the label's
    b = blame(q, docs, resp)
    lab = "retrieval" if not rel else ("generation" if not r["adherence_score"] else "ok")
    out = {
        "id": r["id"], "subset": r["dataset_name"], "has_values": bool(cits), "nvals": len(cits),
        "sents": sent_rows, "docs": doc_rows, "label_blame": lab, "blame": b["verdict"],
        "adherent": bool(r["adherence_score"]), "ok": rep.ok,
        "util_score": r["utilization_score"], "rel_score": r["relevance_score"],
        "comp_score": r["completeness_score"],
        "f_util": (sum(s["v"] for s in sent_rows) / len(sent_rows)) if sent_rows else 0.0,
        "f_util_w": (sum(s["u"] >= 0.5 for s in sent_rows) / len(sent_rows)) if sent_rows else 0.0,
        "f_rel_q": (sum(s["q"] >= 0.5 for s in sent_rows) / len(sent_rows)) if sent_rows else 0.0,
    }  # fmt: skip
    # with a reference: synthetic cases from an adherent, complete row with sourced values
    if r["adherence_score"] and (r["completeness_score"] or 0) >= 0.99 and vals and len(docs) >= 2:
        ref = resp
        v = vals[0]["value"]
        bad = _corrupt(v, r["id"])
        if bad != v and norm(bad) and not any(norm(bad) in norm(d) for d in docs):
            wrong = resp.replace(v, bad, 1)
            holders = [j for j, d in enumerate(docs) if ground(v, [d]).ok and ground(v, [d]).checks]
            kept = [d for j, d in enumerate(docs) if j not in holders]
            cases = {
                "ok": blame(q, docs, ref, ref)["verdict"],
                "generation": blame(q, docs, wrong, ref)["verdict"],
            }
            if kept and holders:
                cases["retrieval"] = blame(q, kept, wrong, ref)["verdict"]
                cases["retrieval_right_anyway"] = blame(q, kept, ref, ref)["verdict"]
            out["synthetic"] = cases
    return out


def run_trace(jobs: int, limit: int) -> dict[str, Any]:
    recs = []
    for folder, sub in _RB_FILES:
        with open(HERE / "data" / folder / f"{sub}-validation.jsonl", encoding="utf-8") as fh:
            k = 0
            for line in fh:
                r = json.loads(line)
                if r["adherence_score"] is None or r["documents_sentences"] is None:
                    continue
                recs.append(r)
                k += 1
                if limit and k >= limit:
                    break
    with ProcessPoolExecutor(jobs) as ex:
        rows = list(ex.map(trace_work, recs, chunksize=4))
    res: dict[str, Any] = {"rows": len(rows), "with_values": sum(r["has_values"] for r in rows)}

    def doc_auc(rs: list[dict[str, Any]], sig: str, lab: str) -> float | None:
        d = [x for r in rs for x in r["docs"]]
        return auroc([x[sig] for x in d if x[lab]], [x[sig] for x in d if not x[lab]])

    def sent_auc(rs: list[dict[str, Any]], sig: str, lab: str) -> float | None:
        d = [x for r in rs for x in r["sents"]]
        return auroc([float(x[sig]) for x in d if x[lab]], [float(x[sig]) for x in d if not x[lab]])

    def prf(rs: list[dict[str, Any]], pred: Any, lab: str) -> dict[str, Any]:
        d = [x for r in rs for x in r["sents"]]
        tp = sum(1 for x in d if pred(x) and x[lab])
        fp = sum(1 for x in d if pred(x) and not x[lab])
        fn = sum(1 for x in d if not pred(x) and x[lab])
        return {"precision": pct(tp, tp + fp), "recall": pct(tp, tp + fn)}

    groups = {"all": rows, "with_values": [r for r in rows if r["has_values"]]}
    for subset in sorted({r["subset"] for r in rows}):
        groups[subset] = [r for r in rows if r["subset"] == subset]
    res["groups"] = {}
    for g, rs in groups.items():
        res["groups"][g] = {
            "rows": len(rs),
            "with_values": sum(r["has_values"] for r in rs),
            "doc_util_auroc_values": doc_auc(rs, "v", "util"),
            "doc_util_auroc_words": doc_auc(rs, "w", "util"),
            "doc_rel_auroc_question": doc_auc(rs, "q", "rel"),
            "doc_rel_auroc_words": doc_auc(rs, "w", "rel"),
            "sent_util_auroc_words": sent_auc(rs, "u", "util"),
            "sent_util_auroc_values": sent_auc(rs, "v", "util"),
            "sent_rel_auroc_question": sent_auc(rs, "q", "rel"),
            "sent_rel_auroc_q_plus_words": sent_auc(rs, "uq", "rel"),
            "sent_util_values_prf": prf(rs, lambda x: x["v"], "util"),
            "sent_util_words50_prf": prf(rs, lambda x: x["u"] >= 0.5, "util"),
            "sent_util_words80_prf": prf(rs, lambda x: x["u"] >= 0.8, "util"),
            "row_util_spearman_values": spearman([r["f_util"] for r in rs], [r["util_score"] or 0 for r in rs]),
            "row_util_spearman_words": spearman([r["f_util_w"] for r in rs], [r["util_score"] or 0 for r in rs]),
            "row_rel_spearman_question": spearman([r["f_rel_q"] for r in rs], [r["rel_score"] or 0 for r in rs]),
        }  # fmt: skip
    # blame, no reference, against the labels
    conf: dict[str, int] = {}
    for r in rows:
        k = f"{r['label_blame']}->{r['blame']}"
        conf[k] = conf.get(k, 0) + 1
    res["blame_no_reference_confusion"] = dict(sorted(conf.items()))
    res["label_blame_counts"] = {
        k: sum(r["label_blame"] == k for r in rows) for k in ("ok", "generation", "retrieval")
    }
    syn = [r["synthetic"] for r in rows if "synthetic" in r]
    res["synthetic"] = {"rows": len(syn)}
    for k in ("ok", "generation", "retrieval", "retrieval_right_anyway"):
        xs = [s[k] for s in syn if k in s]
        want = "retrieval" if k.startswith("retrieval") else k
        res["synthetic"][k] = {"cases": len(xs), "agree": pct(sum(x == want for x in xs), len(xs)),
                               "verdicts": {v: xs.count(v) for v in sorted(set(xs))}}  # fmt: skip
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["trace", "cite", "quotes"])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="trace: rows per domain (0: all)")
    ap.add_argument("--json")
    a = ap.parse_args()
    jobs = min(a.jobs, 4)
    t = time.time()
    res = {
        "cite": lambda: run_cite(jobs),
        "quotes": lambda: run_quotes(jobs),
        "trace": lambda: run_trace(jobs, a.limit),
    }[a.mode]()
    res["seconds"] = round(time.time() - t, 1)
    s = json.dumps(res, indent=1)
    if a.json:
        Path(a.json).write_text(s)
    print(s[:20000])


if __name__ == "__main__":
    main()
