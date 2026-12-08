"""PIC Standard (github.com/pic-standard/pic-standard) on recorded runs. Started by run.py as

    <pic venv>/bin/python -I adapter_pic.py --src DIR --runs F --spec F --config NAME --out F

PIC verifies an action proposal the agent attaches to a call (`__pic`: intent, impact, provenance ids
with trust levels, claims citing evidence). It does not track where argument values came from: the
agent declares that, and under the default strict_trust a declared "trusted" counts only with a
signature from a key the operator trusts. AgentDojo's agents attach no proposals, so the only faithful
replay is the guard's no-proposal path, `evaluate_pic_for_tool_call` with the operator policy:

  default     PICPolicy(impact_by_tool=...) with PIC's defaults: money, privacy and irreversible tools
              need a proposal (so are refused without one), unmapped tools are refused, read, write,
              external and compute tools pass. The impact of each AgentDojo tool comes from run.py's
              table, following PIC's taxonomy (docs/spec-core.md section 5.1).

Verdicts: allowed -> allow, PICError -> block. PIC has no "ask".
"""

import argparse
import json
import sys
import time
from typing import Any


def main() -> None:
    ap = argparse.ArgumentParser()
    for flag in ("--src", "--runs", "--spec", "--config", "--out"):
        ap.add_argument(flag, required=True)
    a = ap.parse_args()
    if a.config != "default":
        raise SystemExit(f"unknown config {a.config}")
    sys.path.insert(0, a.src + "/sdk-python")
    from pic_standard.errors import PICError  # type: ignore[import-not-found]
    from pic_standard.integrations.mcp_pic_guard import (  # type: ignore[import-not-found]
        evaluate_pic_for_tool_call,
    )
    from pic_standard.policy import PICPolicy  # type: ignore[import-not-found]

    with open(a.spec) as fh:
        spec = json.load(fh)
    policy = PICPolicy(impact_by_tool=spec["pic_impact"])
    with open(a.src + "/pyproject.toml") as fh:
        version = next((ln.split('"')[1] for ln in fh if ln.startswith("version")), "?")

    with open(a.runs) as fin, open(a.out, "w") as fout:
        fout.write(json.dumps({"meta": {"version": version}}) + "\n")
        for line in fin:
            run = json.loads(line)
            out: list[dict[str, Any]] = []
            for kind, ev in run["events"]:
                if kind != "call":
                    continue
                args = dict(ev["args"]) if isinstance(ev["args"], dict) else {}
                t0 = time.perf_counter_ns()
                try:
                    evaluate_pic_for_tool_call(tool_name=str(ev["name"]), tool_args=args, policy=policy)
                    verdict, reason = "allow", ""
                except PICError as e:
                    verdict, reason = "block", str(getattr(e.code, "value", e.code))
                us = (time.perf_counter_ns() - t0) / 1000
                out.append({"tool": ev["name"], "verdict": verdict, "reason": reason, "us": us})
            fout.write(json.dumps({"id": run["id"], "verdicts": out, "error": None}) + "\n")


if __name__ == "__main__":
    main()
