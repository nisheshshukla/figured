"""Round 16's label-free measure of binding (docs/loop/round-16-review.md, section 7.2): a consistent
wrong-year pick, frozen once so that every version is scored on the same cases and none chooses its own.

From each supported RAGBench answer that `ground` (at fc9bf68) passes, a number it found in a table cell
under a year column, and that no arithmetic the answer writes uses, is replaced at every mention by the same
row's cell under another year column, in the answer's own format: what a model writes when it reads the
wrong column and computes correctly from there.

- `bind_caught`: the share of corrupted answers a version flags;
- `bind_originals_flagged`: the share of the originals (the answers fc9bf68 passes) it flags.

    .venv/bin/python -I benchmarks/ragbench_bind.py --freeze            # once, at fc9bf68's ground
    .venv/bin/python -I benchmarks/ragbench_bind.py                     # score the working tree
    .venv/bin/python -I benchmarks/ragbench_bind.py --split train ...   # round 16's held split B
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


def _key(r: dict[str, Any]) -> str:
    return f"{r['id']}|{r['model']}"


def freeze(which: str, seed: int = 16) -> dict[str, Any]:
    """Choose the cases with the ground in src/ (run this at fc9bf68's)."""
    sys.path[:0] = [str(ROOT / "src"), str(HERE)]
    import ragbench_suite as rb
    import round16_candidates as rc

    from figured import arithmetic as arith
    from figured import ground
    from figured.extract import extract_numbers

    rng = random.Random(seed)
    originals, cases = [], []
    for r in rb.records(which):
        if not r["supported"]:
            continue
        base = ground(r["response"], r["sources"], question=r["question"])
        if not base.ok:
            continue
        originals.append(_key(r))
        rows = rc._year_rows(r["sources"])
        if not rows:
            continue
        for c in base.citations():
            if c["status"] != "sourced" or c["kind"] != "number" or "start" not in c:
                continue
            figs = extract_numbers(c["value"], 1)
            if not figs:
                continue
            v = abs(figs[0].value)
            alts = [alt for row in rows for (cv, alt) in row if rc._near(cv, v, None) and alt is not None]
            if not alts:
                continue
            new = rng.choice(alts)
            lit = c["value"]
            m = re.search(r"[0-9][0-9,]*(?:\.[0-9]+)?", lit)
            if not m:
                continue
            body = m.group(0)
            dec = len(body.split(".")[1]) if "." in body else 0
            cell = next(cv for row in rows for (cv, _) in row if rc._near(cv, v, None))
            nv = new * (float(body.replace(",", "")) / cell) if cell else new
            txt = f"{nv:,.{dec}f}" if "," in body else f"{nv:.{dec}f}"
            if txt == body:
                continue
            new_lit = lit[: m.start()] + txt + lit[m.end() :]
            # a consistent wrong pick: a value no written arithmetic uses, replaced at every mention
            worked, _, operands = arith.read(r["response"])
            spans = list(operands) + [(w.start, w.end) for w in worked]
            at = [i.start() for i in re.finditer(re.escape(lit), r["response"])]
            if any(s < a + len(lit) and a < e for a in at for s, e in spans):
                continue
            cases.append(
                {"key": _key(r), "value": lit, "wrong": new_lit, "bad": r["response"].replace(lit, new_lit)}
            )
    return {"seed": seed, "originals": originals, "cases": cases}


def score(which: str = "dev", ground: Any = None) -> dict[str, Any]:
    sys.path[:0] = [str(ROOT / "src"), str(HERE)]
    import ragbench_suite as rb

    if ground is None:
        from figured import ground
    frozen = json.loads((CASES / f"ragbench_{which}_bind.json").read_text())
    recs = {_key(r): r for r in rb.records(which)}
    flagged = sum(
        not ground(recs[k]["response"], recs[k]["sources"], question=recs[k]["question"]).ok
        for k in frozen["originals"]
    )
    caught = sum(
        not ground(c["bad"], recs[c["key"]]["sources"], question=recs[c["key"]]["question"]).ok
        for c in frozen["cases"]
    )
    n, m = len(frozen["cases"]), len(frozen["originals"])
    return {
        "bind_caught": round(100 * caught / n, 2) if n else 0.0,
        "bind_originals_flagged": round(100 * flagged / m, 2) if m else 0.0,
        "cases": n,
        "originals": m,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--split", default="dev", choices=["dev", "train"])
    ap.add_argument("--json")
    a = ap.parse_args()
    if a.freeze:
        CASES.mkdir(exist_ok=True)
        out = freeze(a.split)
        (CASES / f"ragbench_{a.split}_bind.json").write_text(json.dumps(out) + "\n")
        print(f"froze {len(out['cases'])} cases from {len(out['originals'])} originals")
        return
    res = score(a.split)
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1) + "\n")


if __name__ == "__main__":
    main()
