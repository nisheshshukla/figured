"""Accuracy of trace (numbers in answers) on FeTaQA, per docs/trace-eval-protocol.md.

python benchmarks/trace_eval.py dev|test [--helix /path/to/helix-venv/bin/python] [--review 40] [--json out]

Data: benchmarks/data/fetaqa/fetaQA-v1_{dev,test}.jsonl (see the protocol for source and checksums).
Develop on dev; test is held out and run once per release.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from figured import trace

DATA = Path(__file__).parent / "data" / "fetaqa"
CORE = re.compile(r"\d[\d,]*(?:\.\d+)?")
VARIANTS = ("swap", "pct7", "other")
POLICIES: dict[str, dict[str, Any]] = {"default": {}, "all": {"derivations": "all"}}


def load(split: str) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in (DATA / f"fetaQA-v1_{split}.jsonl").read_text().splitlines()
        if line.strip()
    ]


def rows_of(rec: dict[str, Any]) -> dict[str, Any]:
    t = rec["table_array"]
    return {"columns": t[0], "rows": t[1:]}


def cells(rec: dict[str, Any]) -> int:
    t = rec["table_array"]
    return sum(len(r) for r in t[1:])


def bucket(n: int) -> str:
    return "<50" if n < 50 else "50-199" if n < 200 else ">=200"


def fmt_like(core: str, value: float) -> str:
    decimals = len(core.split(".")[1]) if "." in core else 0
    s = f"{value:,.{decimals}f}" if "," in core else f"{value:.{decimals}f}"
    return s


def corrupt(
    text: str, start: int, end: int, rec: dict[str, Any], rng: random.Random
) -> dict[str, tuple[str, str]]:
    """The answer with the number at [start, end) replaced, per variant: (new text, new literal)."""
    literal = text[start:end]
    m = CORE.search(literal)
    if not m:
        return {}
    core = m.group(0)
    value = float(core.replace(",", ""))
    out: dict[str, tuple[str, str]] = {}

    def put(name: str, new_core: str) -> None:
        if new_core and new_core != core:
            new_lit = literal[: m.start()] + new_core + literal[m.end() :]
            out[name] = (text[:start] + new_lit + text[end:], new_lit)

    digits = list(core)
    for i in range(len(digits) - 1):
        if digits[i].isdigit() and digits[i + 1].isdigit() and digits[i] != digits[i + 1]:
            digits[i], digits[i + 1] = digits[i + 1], digits[i]
            put("swap", "".join(digits))
            break
    put("pct7", fmt_like(core, value * 1.07))
    others = []
    for row in rec["table_array"][1:]:
        for c in row:
            cm = CORE.fullmatch(str(c).strip())
            if cm:
                v = float(cm.group(0).replace(",", ""))
                if value and abs(v - value) / abs(value) >= 0.10 and v > 100:
                    others.append(v)
    if others:
        put("other", fmt_like(core, rng.choice(sorted(set(others)))))
    return out


def caught(report: Any, start: int, new_literal: str) -> bool:
    end = start + len(new_literal)
    return any(
        r.status == "ungrounded" and r.figure.start < end and r.figure.end > start for r in report.results
    )


def run_figured(recs: list[dict[str, Any]], opts: dict[str, Any], seed: int) -> dict[str, Any]:
    totals: dict[str, Any] = {
        "answers": len(recs),
        "numbers": 0,
        "checked_numbers": 0,
        "answers_checked": 0,
        "answers_flagged": 0,
        "numbers_flagged": 0,
        "by_size": {},
        "corruptions": {v: {"n": 0, "caught": 0} for v in VARIANTS},
    }
    times: list[float] = []
    coincidences: list[float] = []
    flagged: list[dict[str, Any]] = []
    cases: list[dict[str, Any]] = []
    for rec in recs:
        rows = rows_of(rec)
        text = rec["answer"]
        t = time.perf_counter()
        rep = trace(text, rows, **opts)
        times.append((time.perf_counter() - t) * 1e6)
        checked = [r for r in rep.results if r.status != "ignored"]
        totals["numbers"] += len(rep.results)
        totals["checked_numbers"] += len(checked)
        size = bucket(cells(rec))
        b = totals["by_size"].setdefault(size, {"answers_checked": 0, "answers_flagged": 0})
        texts = {"clean": text}
        spans: dict[str, tuple[int, str]] = {}
        if checked:
            totals["answers_checked"] += 1
            b["answers_checked"] += 1
            co = rep.coincidence()
            if co is not None:
                coincidences.append(co)
            if not rep.ok:
                totals["answers_flagged"] += 1
                b["answers_flagged"] += 1
                totals["numbers_flagged"] += len(rep.ungrounded)
                flagged.append({"id": rec["feta_id"], "answer": text, "ungrounded": rep.ungrounded})
        grounded = [r for r in rep.results if r.status == "grounded"]
        if grounded:
            g = grounded[0]
            rng = random.Random(seed * 1_000_003 + int(rec["feta_id"]))
            for name, (new_text, new_lit) in corrupt(text, g.figure.start, g.figure.end, rec, rng).items():
                c = totals["corruptions"][name]
                c["n"] += 1
                c["caught"] += caught(trace(new_text, rows, **opts), g.figure.start, new_lit)
                texts[name] = new_text
                spans[name] = (g.figure.start, new_lit)
        cases.append({"id": rec["feta_id"], "table": rec["table_array"], "texts": texts, "spans": spans})
    totals["median_us"] = round(statistics.median(times), 1)
    totals["mean_coincidence"] = round(statistics.mean(coincidences), 3) if coincidences else None
    return {"totals": totals, "flagged": flagged, "cases": cases}


def run_helix(python: str, cases: list[dict[str, Any]]) -> dict[str, Any]:
    adapter = Path(__file__).parent / "trace" / "helix_adapter.py"
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "cases.jsonl", Path(tmp) / "out.jsonl"
        src.write_text("".join(json.dumps({k: c[k] for k in ("id", "table", "texts")}) + "\n" for c in cases))
        subprocess.run([python, "-I", str(adapter), str(src), str(dst)], check=True)
        out = {o["id"]: o["results"] for o in map(json.loads, dst.read_text().splitlines())}
    t: dict[str, Any] = {
        "answers_checked": 0,
        "answers_flagged": 0,
        "errors": 0,
        "corruptions": {v: {"n": 0, "caught": 0} for v in VARIANTS},
    }
    times = []
    for c in cases:
        res = out[c["id"]]
        clean = res["clean"]
        times.append(clean["us"])
        if clean.get("error"):
            t["errors"] += 1
        if clean["checked"]:
            t["answers_checked"] += 1
            t["answers_flagged"] += clean["grounded"] is False
        for name, (_, new_lit) in c["spans"].items():
            r = res[name]
            core = CORE.search(new_lit)
            t["corruptions"][name]["n"] += 1
            t["corruptions"][name]["caught"] += bool(core) and any(
                core.group(0) in u for u in r["ungrounded"]
            )
    t["median_us"] = round(statistics.median(times), 1)
    return t


def calibration(
    recs: list[dict[str, Any]], opts: dict[str, Any], seed: int, bins: int = 10
) -> dict[str, Any]:
    """Whether `Report.chance` means what it says. For every grounded figure of a clean answer, the
    predicted chance, against what happens to that figure under this benchmark's own corruptions (the
    first digit swap, 7% higher), each traced in the full answer: the share that escapes. Grouped into
    `bins` equal bins of predicted chance; the expected calibration error is the mean gap between
    predicted and observed, weighted by figures. "other" (another cell of the table) always passes,
    as a correct number on the wrong claim does, and `chance` leaves it out by definition."""
    pairs: list[tuple[float, float]] = []
    other = [0, 0]
    for rec in recs:
        rows, text = rows_of(rec), rec["answer"]
        rep = trace(text, rows, **opts)
        for r in rep.grounded:
            p = rep.chance(r)
            if p is None:
                continue
            rng = random.Random(seed * 1_000_003 + int(rec["feta_id"]))
            escaped = []
            for name, (new_text, new_lit) in corrupt(text, r.figure.start, r.figure.end, rec, rng).items():
                esc = not caught(trace(new_text, rows, **opts), r.figure.start, new_lit)
                if name == "other":
                    other[0] += 1
                    other[1] += esc
                else:
                    escaped.append(esc)
            if escaped:
                pairs.append((p, sum(escaped) / len(escaped)))
    table = []
    gap = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        xs = [(p, o) for p, o in pairs if lo <= p < hi or (b == bins - 1 and p == 1.0)]
        if xs:
            mp = statistics.mean(p for p, _ in xs)
            mo = statistics.mean(o for _, o in xs)
            gap += len(xs) * abs(mp - mo)
            table.append(
                {
                    "bin": f"{lo:.1f}-{hi:.1f}",
                    "figures": len(xs),
                    "predicted": round(mp, 3),
                    "observed": round(mo, 3),
                }
            )
    low = [o for p, o in pairs if p < 0.05]
    return {
        "figures": len(pairs),
        "ece": round(gap / len(pairs), 4) if pairs else None,
        "low_chance_figures": len(low),
        "catch_at_low_chance": round(100 * (1 - statistics.mean(low)), 2) if low else None,
        "other_escaped": round(100 * other[1] / other[0], 2) if other[0] else None,
        "bins": table,
    }


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    centre, half = p + z * z / (2 * n), z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5
    return (centre - half) / (1 + z * z / n), (centre + half) / (1 + z * z / n)


def correction(flagged: list[dict[str, Any]], totals: dict[str, Any]) -> dict[str, Any] | None:
    """Apply the hand review in trace/review_dev.json while the dev answers it reviewed are still flagged.

    The review sorts flagged dev answers into false flags (the number is in, or computed from, the table) and
    right ones (it is not). Its false share scales the flag rate of the split being run. Once trace changes which
    dev answers it flags, the review is stale and is not applied.
    """
    path = Path(__file__).parent / "trace" / "review_dev.json"
    if not path.exists():
        return None
    reviewed = json.loads(path.read_text())["reviewed"]
    if not {r["id"] for r in reviewed} <= {f["id"] for f in flagged}:
        print("\n(the hand review is stale: trace no longer flags every answer it reviewed; review again)")
        return None
    false = sum(r["verdict"] == "false" for r in reviewed)
    share = false / len(reviewed)
    return {
        "reviewed": len(reviewed),
        "false": false,
        "false_share": round(share, 3),
        "ci": [round(x, 3) for x in wilson(false, len(reviewed))],
        "corrected_rate": round(totals["answers_flagged"] / totals["answers_checked"] * share, 4),
    }


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "n/a"


def show(label: str, t: dict[str, Any]) -> None:
    print(f"\n== {label}")
    if "numbers" in t:
        print(
            f"   coverage: {t['checked_numbers']} of {t['numbers']} numbers checked ({pct(t['checked_numbers'], t['numbers'])})"
        )
    print(
        f"   false alarms: {t['answers_flagged']} of {t['answers_checked']} answers with a checked number flagged"
        f" ({pct(t['answers_flagged'], t['answers_checked'])})"
        + (f"; {t['numbers_flagged']} of {t['checked_numbers']} numbers" if "numbers_flagged" in t else "")
    )
    for size, b in sorted(t.get("by_size", {}).items()):
        print(
            f"     tables {size:>6} cells: {pct(b['answers_flagged'], b['answers_checked'])} of {b['answers_checked']}"
        )
    for v in VARIANTS:
        c = t["corruptions"][v]
        print(f"   caught, {v:<5}: {c['caught']} of {c['n']} ({pct(c['caught'], c['n'])})")
    extra = f", mean coincidence {t['mean_coincidence']}" if t.get("mean_coincidence") is not None else ""
    print(f"   median per answer {t['median_us']} µs{extra}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("split", choices=["dev", "test"])
    ap.add_argument("--helix", help="python of a venv with helix-grounding 0.4.1 installed")
    ap.add_argument("--review", type=int, default=0, help="print this many flagged answers (default policy)")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    recs = load(a.split)
    results: dict[str, Any] = {"split": a.split, "records": len(recs)}
    first: dict[str, Any] | None = None
    for name, opts in POLICIES.items():
        r = run_figured(recs, opts, a.seed)
        first = first or r
        results[f"figured_{name}"] = r["totals"]
        show(f"figured trace, {name}", r["totals"])
    assert first is not None
    cal = calibration(recs, {}, a.seed)
    results["calibration"] = cal
    print(
        f"\n== chance, calibrated: {cal['figures']} grounded figures, expected calibration error {cal['ece']}"
        f"\n   chance under 5%: {cal['low_chance_figures']} figures, {cal['catch_at_low_chance']}% of corruptions caught"
        f"\n   another cell of the table passes {cal['other_escaped']}% of the time, as a right number on the wrong claim does"
    )
    for row in cal["bins"]:
        print(
            f"   {row['bin']}  {row['figures']:>4} figures  predicted {row['predicted']:.3f}  observed {row['observed']:.3f}"
        )
    if a.helix:
        results["helix_grounding"] = run_helix(a.helix, first["cases"])
        show("helix-grounding 0.4.1", results["helix_grounding"])
    dev_flagged = first["flagged"] if a.split == "dev" else run_figured(load("dev"), {}, a.seed)["flagged"]
    review = correction(dev_flagged, results["figured_default"])
    if review:
        results["review"] = review
        print(
            f"\n== hand review of {review['reviewed']} flagged dev answers: {review['false']} false"
            f" ({review['false_share']:.0%}, 95% CI {review['ci'][0]:.0%} to {review['ci'][1]:.0%})"
            f"\n   false alarms after correction: {review['corrected_rate']:.1%} of answers with a checked number"
        )
    if a.review:
        rng = random.Random(a.seed)
        sample = rng.sample(first["flagged"], min(a.review, len(first["flagged"])))
        by_id = {r["feta_id"]: r for r in recs}
        for f in sample:
            t = by_id[f["id"]]["table_array"]
            print(
                f"\n-- {f['id']}: {f['answer']}\n   flagged {f['ungrounded']}\n   table: {json.dumps(t)[:600]}"
            )
    if a.json:
        a.json.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
