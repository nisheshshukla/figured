"""Round 15's label-free measures on RAGBench (docs/loop/round-15-review.md, sections 3 and 6).

Two fixed sets of corrupted answers, chosen once and written to benchmarks/cases/, so every version is
scored on the same cases and no version chooses its own:

- numbers: supported answers that `ground` at 58f7931 passes; each number it finds in a source is
  written 7% off, or with two adjacent digits swapped. A version is scored on the cases whose original it
  passes: `num_7` and `num_swap` are the share of those it flags.
- results: supported answers whose written arithmetic is correct (per the review's reader,
  `round15_candidates.worked`); the first result is written 7% off or with two digits swapped.
  `result_7` and `result_swap` are the share of corrupted answers flagged; `originals_flagged` is the
  share of their uncorrupted originals flagged, which must stay low for the first two to mean anything.

    .venv/bin/python -I benchmarks/ragbench_corruptions.py --freeze        # once, at 58f7931's ground
    .venv/bin/python -I benchmarks/ragbench_corruptions.py                 # score the working tree
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CASES = HERE / "cases"


def _corrupt(lit: str, how: str, rng: random.Random) -> str | None:
    m = re.search(r"[0-9][0-9,]*(?:\.[0-9]+)?", lit)
    if not m:
        return None
    body = m.group(0)
    digits = body.replace(",", "")
    if how == "7":
        dec = len(digits.split(".")[1]) if "." in digits else 0
        v = float(digits) * (1.07 if rng.random() < 0.5 else 0.93)
        new = f"{v:,.{dec}f}" if "," in body else f"{v:.{dec}f}"
    else:
        pos = [
            i
            for i in range(len(body) - 1)
            if body[i].isdigit() and body[i + 1].isdigit() and body[i] != body[i + 1]
        ]
        if not pos:
            return None
        i = rng.choice(pos)
        new = body[:i] + body[i + 1] + body[i] + body[i + 2 :]
    if new == body:
        return None
    return lit[: m.start()] + new + lit[m.end() :]


def freeze(which: str) -> dict[str, Any]:
    """Choose both sets with the ground in src/ (run this at 58f7931's) and the review's arithmetic reader."""
    sys.path[:0] = [str(ROOT / "src"), str(HERE)]
    import ragbench_suite as rb
    import round15_candidates as rc

    from figured import ground

    recs = [r for r in rb.records(which) if r["supported"]]
    rng = random.Random(15)
    numbers = []
    for r in recs:
        rep = ground(r["response"], r["sources"], question=r["question"])
        if not rep.ok:
            continue
        lits = sorted({str(c.value) for c in rep.checks if c.kind == "number" and c.status == "sourced"})
        for lit in lits:
            at = r["response"].find(lit)
            if at < 0:
                continue
            for how in ("7", "swap"):
                bad = _corrupt(lit, how, rng)
                if bad is not None:
                    numbers.append(
                        {
                            "id": r["id"],
                            "model": r["model"],
                            "how": how,
                            "start": at,
                            "end": at + len(lit),
                            "text": bad,
                        }
                    )
    rng = random.Random(15)
    results = []
    for r in recs:
        good, wrong = rc.worked(r["response"])
        if wrong or not good:
            continue
        a, b = sorted(good)[0]
        seg = r["response"][a:b]
        lit = seg.strip()
        for how in ("7", "swap"):
            bad = _corrupt(lit, how, rng)
            if bad is not None:
                results.append(
                    {
                        "id": r["id"],
                        "model": r["model"],
                        "how": how,
                        "start": a,
                        "end": b,
                        "text": seg.replace(lit, bad),
                    }
                )
    return {"split": which, "numbers": numbers, "results": results}


def _key(r: dict[str, Any]) -> str:
    return f"{r['id']}|{r['model']}"


def _pct(a: int, b: int) -> float:
    return round(100.0 * a / b, 2) if b else 0.0


def score(which: str = "dev", ground: Any = None) -> dict[str, Any]:
    sys.path[:0] = [str(ROOT / "src"), str(HERE)]
    import ragbench_suite as rb

    if ground is None:
        from figured import ground
    cases = json.loads((CASES / f"ragbench_{which}_corruptions.json").read_text())
    # RAGBench gives each question twice, one answer per model: an answer is its id and its model
    recs = {_key(r): r for r in rb.records(which)}
    passes: dict[str, bool] = {}

    def ok(rid: str, text: str | None = None) -> bool:  # rid: an answer's key
        r = recs[rid]
        if text is None:
            if rid not in passes:
                passes[rid] = ground(r["response"], r["sources"], question=r["question"]).ok
            return passes[rid]
        return bool(ground(text, r["sources"], question=r["question"]).ok)

    out: dict[str, Any] = {}
    hit = {"7": [0, 0], "swap": [0, 0]}
    for c in cases["numbers"]:
        k = _key(c)
        if not ok(k):
            continue
        t = recs[k]["response"]
        hit[c["how"]][1] += 1
        hit[c["how"]][0] += not ok(k, t[: c["start"]] + c["text"] + t[c["end"] :])
    out["num_7"], out["num_swap"] = _pct(*hit["7"]), _pct(*hit["swap"])
    out["num_cases"] = {k: v[1] for k, v in hit.items()}
    hit = {"7": [0, 0], "swap": [0, 0]}
    originals = sorted({_key(c) for c in cases["results"]})
    for c in cases["results"]:
        k = _key(c)
        t = recs[k]["response"]
        hit[c["how"]][1] += 1
        hit[c["how"]][0] += not ok(k, t[: c["start"]] + c["text"] + t[c["end"] :])
    out["result_7"], out["result_swap"] = _pct(*hit["7"]), _pct(*hit["swap"])
    out["originals_flagged"] = _pct(sum(not ok(i) for i in originals), len(originals))
    out["result_cases"] = {"7": hit["7"][1], "swap": hit["swap"][1], "originals": len(originals)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--held", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.freeze:
        CASES.mkdir(exist_ok=True)
        out = freeze(which)
        (CASES / f"ragbench_{which}_corruptions.json").write_text(json.dumps(out) + "\n")
        print(f"froze {len(out['numbers'])} number cases and {len(out['results'])} result cases")
        return
    res = score(which)
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
