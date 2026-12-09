"""Run helix-grounding over the cases trace_eval.py writes. Runs in helix's own environment:

    <helix venv>/bin/python -I benchmarks/trace/helix_adapter.py cases.jsonl out.jsonl

Each case is {"id", "table": [[header...], [row...], ...], "texts": {"clean": ..., "swap": ...}}.
GroundTruth follows docs/trace-eval-protocol.md: every value helix's own extractors find in a cell, every
plain number in a cell for every numeric kind with a wildcard unit, and every numeric column's total.
"""

from __future__ import annotations

import json
import re
import sys
import time

from helix_grounding import ClaimKind, GroundTruth, Verifier, default_extractors

NUM = re.compile(r"-?\d[\d,]*\.?\d*")
NUMERIC_KINDS = (ClaimKind.CURRENCY, ClaimKind.MEASUREMENT, ClaimKind.QUANTITY, ClaimKind.PERCENTAGE)


def number(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def truth_for(table: list[list[str]]) -> GroundTruth:
    truth = GroundTruth()
    extractors = default_extractors()
    columns: dict[int, list[float]] = {}
    for row in table:
        for j, cell in enumerate(row):
            text = str(cell)
            for ex in extractors:
                for claim in ex.extract(text):
                    if claim.kind in (ClaimKind.IDENTIFIER, ClaimKind.DATE):
                        if claim.kind is ClaimKind.DATE:
                            truth.allow_date(claim.value)
                        else:
                            truth.allow_token(str(claim.value), claim.kind)
                    else:
                        truth.allow(claim.kind, float(claim.value), claim.unit)
            for m in NUM.findall(text):
                v = number(m)
                if v is not None:
                    for kind in NUMERIC_KINDS:
                        truth.allow(kind, v)
            whole = number(text.strip().lstrip("$€£"))
            if whole is not None:
                columns.setdefault(j, []).append(whole)
    for values in columns.values():
        if len(values) >= 2:
            for kind in NUMERIC_KINDS:
                truth.allow_total(kind, values)
    return truth


def main() -> None:
    src, dst = sys.argv[1], sys.argv[2]
    verifier = Verifier()
    with open(src) as fin, open(dst, "w") as fout:
        for line in fin:
            case = json.loads(line)
            truth = truth_for(case["table"])
            out = {"id": case["id"], "results": {}}
            for name, text in case["texts"].items():
                t = time.perf_counter()
                try:
                    rep = verifier.verify(text, truth)
                    res = {
                        "grounded": rep.is_grounded,
                        "checked": rep.checked_count,
                        "ungrounded": [c.raw for c in rep.ungrounded],
                    }
                except ValueError as e:  # empty truth: no number anywhere in the table
                    res = {"grounded": None, "checked": 0, "ungrounded": [], "error": str(e)[:80]}
                res["us"] = (time.perf_counter() - t) * 1e6
                out["results"][name] = res
            fout.write(json.dumps(out) + "\n")


if __name__ == "__main__":
    main()
