"""Numbers written the way CLDR writes them: does `trace` read what a model or a report generator prints?

python benchmarks/numfmt_suite.py [--generate] [--write] [--json PATH] [--show N]

The values are numeric cells of FeTaQA's dev tables of 1,000 or more (not four-digit integers written
without a comma, which are years and IDs there), up to 220 for each order of magnitude. The renderings come from outside figured: Node's ICU
(`Intl.NumberFormat`, which implements CLDR), through benchmarks/numfmt_gen.mjs, in ten English locales
whose decimal mark is "." and nine styles: plain decimal; currency in USD, GBP, EUR and INR; percent (for
cells written as percentages); compact short ("1.2M", in en-IN "12L"), compact long ("1.2 million") and
compact currency ("$1.2M"). Each rendering is put in a sentence with five rows of its table around the cell.

Two measures:
- correct_grounded: the rendering of the cell's own value grounds.
- corrupt_caught: the same formatter applied to the value 7% higher, and to the value with two adjacent
  digits swapped, is flagged. A corruption is left out when its rendering equals the correct one or the
  rendering of another numeric cell in those rows (nothing could tell them apart).

Cases alternate by table between the development half, scored in the improvement loop, and the held-out
half. `--generate` rebuilds tests/vectors/numfmt.json (needs the FeTaQA data and node); `--write` only
refreshes the Python verdicts stored with each case, which TypeScript replays.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

from figured import trace  # noqa: E402

VECTORS = HERE.parent / "tests" / "vectors" / "numfmt.json"
LOCALES = ["en-US", "en-GB", "en-CA", "en-AU", "en-NZ", "en-IE", "en-SG", "en-IN", "en-NG", "en-PH"]
STYLES: dict[str, dict[str, Any]] = {
    "decimal": {},
    "currency_usd": {"style": "currency", "currency": "USD"},
    "currency_gbp": {"style": "currency", "currency": "GBP"},
    "currency_eur": {"style": "currency", "currency": "EUR"},
    "currency_inr": {"style": "currency", "currency": "INR"},
    "compact_short": {"notation": "compact"},
    "compact_long": {"notation": "compact", "compactDisplay": "long"},
    "compact_currency": {"notation": "compact", "style": "currency", "currency": "USD"},
}
# a table cell that is a plain number, and one written as a percentage
CELL = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
PCT_CELL = re.compile(r"(\d+(?:\.\d+)?) ?%")
SENTENCE = "The value was {}."
PER_TABLE = 4
# plain cells per order of magnitude (thousands, ten thousands, hundred thousands, millions and up), so
# grouping and compact notation are tested where they differ; and cells written as percentages
PER_MAGNITUDE, PERCENT = 220, 150
# a four-digit integer written without a comma is nearly always a year or an ID in these tables
YEARISH = re.compile(r"\d{4}")
COMBOS = 3


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _swap(digits: str) -> str | None:
    """The number written with its first two adjacent, different digits swapped."""
    d = list(digits)
    for i in range(len(d) - 1):
        if d[i].isdigit() and d[i + 1].isdigit() and d[i] != d[i + 1]:
            d[i], d[i + 1] = d[i + 1], d[i]
            return "".join(d)
    return None


def generate() -> dict[str, Any]:
    import trace_eval as te

    rng = random.Random(7)
    picks: list[tuple[int, int, int, str]] = []  # record, row, column, kind
    recs = te.load("dev")
    for ri, rec in enumerate(recs):
        found = []
        for i, row in enumerate(rec["table_array"][1:], 1):
            for j, c in enumerate(row):
                s = str(c).strip()
                if CELL.fullmatch(s) and abs(_num(s)) >= 1000 and not YEARISH.fullmatch(s):
                    found.append((ri, i, j, "plain"))
                elif PCT_CELL.fullmatch(s):
                    found.append((ri, i, j, "percent"))
        rng.shuffle(found)
        picks += found[:PER_TABLE]
    rng.shuffle(picks)
    magnitudes: dict[int, list[tuple[int, int, int, str]]] = defaultdict(list)
    for p in picks:
        if p[3] == "plain":
            v = abs(_num(str(recs[p[0]]["table_array"][p[1]][p[2]]).strip()))
            magnitudes[min(len(str(int(v))), 7)].append(p)
    plain = [p for ps in magnitudes.values() for p in ps[:PER_MAGNITUDE]]
    percent = [p for p in picks if p[3] == "percent"][:PERCENT]
    requests: list[dict[str, Any]] = []
    meta: list[dict[str, Any]] = []
    for ri, i, j, kind in sorted(plain + percent):
        rec = recs[ri]
        table = rec["table_array"]
        lo = max(1, i - 2)
        window = table[lo : lo + 5]
        cell = str(table[i][j]).strip()
        if kind == "percent":
            m = PCT_CELL.fullmatch(cell)
            assert m
            digits = m.group(1)
            decimals = len(digits.split(".")[1]) if "." in digits else 0
            value = _num(digits) / 100
            swapped = _swap(digits)
            swap = _num(swapped) / 100 if swapped else None
            combos = [
                (loc, "percent", {"style": "percent", "maximumFractionDigits": decimals + 1})
                for loc in LOCALES
            ]
        else:
            value = _num(cell)
            swapped = _swap(cell.replace(",", ""))
            swap = _num(swapped) if swapped else None
            combos = [(loc, s, o) for loc in LOCALES for s, o in STYLES.items()]
        others = []
        for row in window:
            for c in row:
                s = str(c).strip()
                if s != cell and (CELL.fullmatch(s) or PCT_CELL.fullmatch(s)):
                    others.append(
                        _num(s) if CELL.fullmatch(s) else _num(PCT_CELL.fullmatch(s).group(1)) / 100
                    )  # type: ignore[union-attr]
        for loc, style, opts in rng.sample(combos, COMBOS):
            vals = [value, value * 1.07, swap if swap is not None else value, *others]
            requests.append({"locale": loc, "options": opts, "values": vals})
            meta.append(
                {
                    "table": rec["feta_id"],
                    "half": "dev" if rec["feta_id"] % 2 == 0 else "held",
                    "locale": loc,
                    "style": style,
                    "options": opts,
                    "value": value,
                    "has_swap": swap is not None,
                    "rows": {"columns": table[0], "rows": window},
                }
            )
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "requests.json", Path(tmp) / "renderings.json"
        src.write_text(json.dumps(requests))
        subprocess.run(["node", str(HERE / "numfmt_gen.mjs"), str(src), str(dst)], check=True)
        out = json.loads(dst.read_text())
    cases, seen = [], set()
    for m, r in zip(meta, out["renderings"], strict=True):
        correct, pct7, swap = r[0], r[1], r[2]
        if (m["table"], correct) in seen:
            continue
        seen.add((m["table"], correct))
        taken = {correct, *r[3:]}
        has_swap = m.pop("has_swap")
        case = {"id": len(cases), **m, "correct": correct}
        case["pct7"] = pct7 if pct7 not in taken else None
        case["swap"] = swap if has_swap and swap not in taken else None
        cases.append(case)
    return {"source": {k: out[k] for k in ("node", "icu", "cldr")}, "cases": cases}


def _span(text: str) -> tuple[int, int, int]:
    """Where the rendering sits in its sentence, and where its digits start and end."""
    s = SENTENCE.index("{}")
    digits = [k for k, ch in enumerate(text) if ch.isdigit()]
    return s, s + digits[0], s + digits[-1] + 1


def grounded(rendering: str, rows: Any) -> bool:
    _, ds, de = _span(rendering)
    rep = trace(SENTENCE.format(rendering), rows)
    return any(r.status == "grounded" and r.figure.start <= ds and r.figure.end >= de for r in rep.results)


def caught(rendering: str, rows: Any) -> bool:
    s = SENTENCE.index("{}")
    e = s + len(rendering)
    rep = trace(SENTENCE.format(rendering), rows)
    return any(r.status == "ungrounded" and r.figure.start < e and r.figure.end > s for r in rep.results)


def verdicts(case: dict[str, Any]) -> dict[str, bool | None]:
    rows = case["rows"]
    return {
        "grounded": grounded(case["correct"], rows),
        "pct7_caught": caught(case["pct7"], rows) if case["pct7"] else None,
        "swap_caught": caught(case["swap"], rows) if case["swap"] else None,
    }


def pct(a: int, b: int) -> float:
    return round(100 * a / b, 2) if b else 0.0


def score(cases: list[dict[str, Any]]) -> dict[str, Any]:
    by: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    total = [0, 0, 0, 0]
    for c in cases:
        v = verdicts(c)
        for t in (total, by[c["style"]]):
            t[0] += 1
            t[1] += bool(v["grounded"])
            for k in ("pct7_caught", "swap_caught"):
                if v[k] is not None:
                    t[2] += 1
                    t[3] += bool(v[k])
    return {
        "cases": total[0],
        "corruptions": total[2],
        "correct_grounded": pct(total[1], total[0]),
        "corrupt_caught": pct(total[3], total[2]),
        "by_style": {
            k: {"cases": t[0], "correct_grounded": pct(t[1], t[0]), "corrupt_caught": pct(t[3], t[2])}
            for k, t in sorted(by.items())
        },
    }


def run(half: str = "dev") -> dict[str, Any]:
    data = json.loads(VECTORS.read_text())
    return score([c for c in data["cases"] if c["half"] == half])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--generate", action="store_true", help="rebuild tests/vectors/numfmt.json from FeTaQA and ICU"
    )
    ap.add_argument(
        "--write", action="store_true", help="refresh the Python verdicts in tests/vectors/numfmt.json"
    )
    ap.add_argument("--half", default="dev", choices=["dev", "held"])
    ap.add_argument("--json", type=Path)
    ap.add_argument("--show", type=int, default=0, help="print up to N misses")
    a = ap.parse_args()
    if a.generate:
        data = generate()
        a.write = True
    else:
        data = json.loads(VECTORS.read_text())
    if a.write:
        for c in data["cases"]:
            c["expect"] = verdicts(c)
        lines = ",\n".join(json.dumps(c, ensure_ascii=False) for c in data["cases"])
        VECTORS.write_text('{"source": ' + json.dumps(data["source"]) + ', "cases": [\n' + lines + "\n]}\n")
    res = score([c for c in data["cases"] if c["half"] == a.half])
    res = {"source": data["source"], "half": a.half, **res}
    print(json.dumps(res, indent=2))
    if a.show:
        n = 0
        for c in data["cases"]:
            if c["half"] != a.half:
                continue
            v = verdicts(c)
            miss = [k for k, x in v.items() if x is False]
            if miss and n < a.show:
                n += 1
                print(c["style"], c["locale"], c["value"], miss, c["correct"], c["pct7"], c["swap"])
    if a.json:
        a.json.write_text(json.dumps(res, indent=2) + "\n")


if __name__ == "__main__":
    main()
