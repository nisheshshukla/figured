"""Round 15 exam: `ground` on RAGBench's financial answers (docs/loop/round-15-review.md, section 3).

RAGBench (Friel et al., 2024; CC-BY-4.0; huggingface.co/datasets/galileo-ai/ragbench at revision
97808f3e5fd16ede40bbff6c2949af8139b2eb7b), the FinQA and TAT-QA subsets: answers by gpt-3.5-turbo-0125
and claude-3-haiku-20240307 to questions over 10-K passages and tables, each response sentence labelled
supported or not by GPT-4 Turbo (not by people: a disagreement may be the label's fault). The split is
the dataset's own, by question: `validation` is figured's development half (1,766 FinQA and 3,336
TAT-QA answers); `test` is held out and read only with --held, once, after the round.

The data is parquet; this script reads JSONL converted from it with any parquet reader outside the
repository's environment (figured keeps no dependencies), one object per row, into
benchmarks/data/ragbench/{finqa,tatqa}-{validation,test}.jsonl. No model is called.

    .venv/bin/python -I benchmarks/ragbench_suite.py --parse-only   # counts only, figured not imported
    .venv/bin/python -I benchmarks/ragbench_suite.py                # dev half
    .venv/bin/python -I benchmarks/ragbench_suite.py --json PATH    # also write the result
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
DATA = HERE / "data" / "ragbench"
SUBSETS = ("finqa", "tatqa")

# a number as written in an answer: "$1,019,749", "33.65%", "4.5", "(7,227)"; years and list markers are
# counted too, so `numbers_checked` is a share of everything numeric the answer writes
_NUM = re.compile(r"(?<![A-Za-z0-9.])[$€£]?\s?[0-9][0-9,]*(?:\.[0-9]+)?%?")
# what `claims_checked` leaves out of that count: a bare year (1800 to 2099) and a list marker ("2." or "2)"
# opening a line)
_YEAR = re.compile(r"\s?(?:18|19|20)[0-9]{2}")
_MARKER_AFTER = re.compile(r"[.)](?:[ \t]|$)")


def records(which: str = "dev", root: Path = DATA) -> list[dict[str, Any]]:
    """The answers of one half, each with its subset, documents, question and labelled sentences."""
    want = {"dev": "validation", "held": "test", "train": "train"}[which]
    out = []
    for subset in SUBSETS:
        with open(root / f"{subset}-{want}.jsonl", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                bad = {k.strip().rstrip(".").strip() for k in r["unsupported_response_sentence_keys"] or []}
                out.append({
                    "id": r["id"], "subset": subset, "model": r["generation_model_name"],
                    "question": r["question"], "sources": list(r["documents"]), "response": r["response"],
                    "supported": bool(r["adherence_score"]),
                    "sentences": [(k, t, k in bad) for k, t in r["response_sentences"]],
                })  # fmt: skip
    return out


def sentence_spans(rec: dict[str, Any]) -> list[tuple[int, int, bool]]:
    """Each labelled sentence's place in the response (found in order), with whether it is unsupported."""
    out, at, text = [], 0, rec["response"]
    for _, sent, bad in rec["sentences"]:
        s = sent.strip()
        i = text.find(s, at) if s else -1
        if i < 0:
            i = text.find(s) if s else -1
        if i >= 0:
            out.append((i, i + len(s), bad))
            at = i + len(s)
    return out


def _within(pos: tuple[int, int], spans: list[tuple[int, int, bool]], bad: bool) -> bool:
    return any(pos[0] < e and s < pos[1] and b == bad for s, e, b in spans)


def replay(rec: dict[str, Any], ground: Any = None) -> dict[str, Any]:
    if ground is None:
        from figured import ground
    t0 = time.perf_counter()
    rep = ground(rec["response"], rec["sources"], question=rec["question"])
    us = (time.perf_counter() - t0) * 1e6
    spans = sentence_spans(rec)
    cites = rep.citations()
    placed = [c for c in cites if "start" in c]
    flagged = [c for c in placed if c["status"] != "sourced"]  # unsourced or miscomputed
    nums = [m.span() for m in _NUM.finditer(rec["response"])]
    checked_nums = sum(1 for a, b in nums if any(c["start"] < b and a < c["end"] for c in placed))
    claims = [(a, b) for a, b in nums if not _year_or_marker(rec["response"], a, b)]
    checked_claims = sum(1 for a, b in claims if any(c["start"] < b and a < c["end"] for c in placed))
    bad_sents = [(s, e) for s, e, b in spans if b]
    return {
        "flagged": not rep.ok,
        "checked": len(rep.checks),
        "unsourced": rep.unsourced,
        "flag_in_bad": sum(1 for c in flagged if _within((c["start"], c["end"]), spans, True)),
        "flag_in_good": sum(1 for c in flagged if _within((c["start"], c["end"]), spans, False)),
        "bad_sents": len(bad_sents),
        "bad_reach": sum(1 for s, e in bad_sents if any(c["start"] < e and s < c["end"] for c in placed)),
        "bad_caught": sum(1 for s, e in bad_sents if any(c["start"] < e and s < c["end"] for c in flagged)),
        "good_sents": sum(1 for _, _, b in spans if not b),
        "good_flagged": sum(
            1 for s, e, b in spans if not b and any(c["start"] < e and s < c["end"] for c in flagged)
        ),
        "nums": len(nums),
        "nums_checked": checked_nums,
        "claims": len(claims),
        "claims_checked": checked_claims,
        "us": us,
    }


def _year_or_marker(text: str, a: int, b: int) -> bool:
    if _YEAR.fullmatch(text[a:b].rstrip(",")):
        return True
    line = text.rfind("\n", 0, a) + 1
    return not text[line:a].strip() and _MARKER_AFTER.match(text, b) is not None


def _pct(a: float, b: float) -> float:
    return round(100.0 * a / b, 2) if b else 0.0


def summarize(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    bad = [o for r, o in rows if not r["supported"]]
    good = [o for r, o in rows if r["supported"]]
    tp, fp = sum(o["flagged"] for o in bad), sum(o["flagged"] for o in good)
    prec = _pct(tp, tp + fp)
    rec_ = _pct(tp, len(bad))
    f1 = round(2 * prec * rec_ / (prec + rec_), 2) if prec + rec_ else 0.0
    fin, fgood = sum(o["flag_in_bad"] for _, o in rows), sum(o["flag_in_good"] for _, o in rows)
    bs = sum(o["bad_sents"] for _, o in rows)
    return {
        "answers": len(rows),
        "unsupported": len(bad),
        "halluc_flagged": rec_,
        "clean_flagged": _pct(fp, len(good)),
        "precision": prec,
        "f1": f1,
        "balanced_accuracy": round((rec_ + 100 - _pct(fp, len(good))) / 2, 2),
        "reach": _pct(sum(o["bad_reach"] for _, o in rows), bs),
        "sentences_caught": _pct(sum(o["bad_caught"] for _, o in rows), bs),
        "supported_sentences_flagged": _pct(
            sum(o["good_flagged"] for _, o in rows), sum(o["good_sents"] for _, o in rows)
        ),
        "flagged_value_precision": _pct(fin, fin + fgood),
        "numbers_checked": _pct(sum(o["nums_checked"] for _, o in rows), sum(o["nums"] for _, o in rows)),
        "claims_checked": _pct(sum(o["claims_checked"] for _, o in rows), sum(o["claims"] for _, o in rows)),
        "values_checked_per_answer": round(statistics.mean(o["checked"] for _, o in rows), 2),
        "speed_us_p50": round(statistics.median(o["us"] for _, o in rows), 1),
    }


def score(which: str = "dev", ground: Any = None) -> dict[str, Any]:
    recs = records(which)
    rows = [(r, replay(r, ground)) for r in recs]
    out: dict[str, Any] = {"split": which, "pooled": summarize(rows)}
    for subset in SUBSETS:
        out[subset] = summarize([x for x in rows if x[0]["subset"] == subset])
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
        c = collections.Counter((r["subset"], r["supported"]) for r in recs)
        print(
            json.dumps({f"{k[0]}.{'supported' if k[1] else 'unsupported'}": v for k, v in sorted(c.items())})
        )
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
