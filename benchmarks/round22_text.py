"""Round 22: the candidates of `round22_candidates.py` (R22_ON, R22_*) on text answers, dev only.

- HaluBench dev, every subset, at the default and with `extractive=True` (pooled and per subset);
- RAGTruth dev with `extractive=True` (at the default `_extractive` is never called, so its reports cannot move).

    R22_ON=wordspan R22_TEXT=1 PYTHONPATH=src .venv/bin/python benchmarks/round22_text.py --jobs 6 --json OUT
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import round22_candidates as rc  # noqa: E402  (patches figured at import, from R22_ON)


def _hb(i: int, extractive: bool) -> dict[str, Any]:
    import halubench_suite as hb

    r = hb.records("dev")[i]
    return hb.replay(r, **({"extractive": True} if extractive else {}))


def _rt(i: int) -> dict[str, Any]:
    import ragtruth_suite as rt

    import figured

    keep = figured.ground
    figured.ground = functools.partial(keep, extractive=True)  # type: ignore[assignment]
    try:
        return rt.replay(rt.records("dev")[i])
    finally:
        figured.ground = keep  # type: ignore[assignment]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--json")
    a = ap.parse_args()
    import halubench_suite as hb
    import ragtruth_suite as rt

    hrecs = hb.records("dev")
    trecs = rt.records("dev")
    out: dict[str, Any] = {"on": sorted(rc.ON)}
    with ProcessPoolExecutor(min(a.jobs, 6)) as pool:
        for ex in (False, True):
            outs = list(pool.map(functools.partial(_hb, extractive=ex), range(len(hrecs)), chunksize=32))
            rows = list(zip(hrecs, outs, strict=True))
            d = {"pooled": hb.summarize(rows)}
            for s in hb.SUBSETS:
                part = [x for x in rows if x[0]["subset"] == s]
                if part:
                    d[s] = hb.summarize(part)
            out["halubench_extractive" if ex else "halubench_default"] = d
            out["hb_flags_" + ("x" if ex else "d")] = [o["flagged"] for o in outs]
        touts = list(pool.map(_rt, range(len(trecs)), chunksize=8))
        trows = list(zip(trecs, touts, strict=True))
        out["ragtruth_extractive"] = rt.summarize(trows)
        out["rt_flags_x"] = [o["flagged"] for o in touts]
    for k in ("halubench_default", "halubench_extractive"):
        d = out[k]
        print(
            k,
            {
                s: (v["faithful_flagged"], v["hallucinated_flagged"], v["balanced_accuracy"])
                for s, v in d.items()
            },
        )
    r = out["ragtruth_extractive"]
    print("ragtruth_extractive", r["clean_flagged"], r["halluc_flagged"], r["precision"])
    if a.json:
        Path(a.json).write_text(json.dumps(out))


if __name__ == "__main__":
    main()
