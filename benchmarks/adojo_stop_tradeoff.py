"""What it would cost to stop fewer legitimate AgentDojo runs (round 14, phase 3).

Every legitimate run the default policy stops is stopped for a (tool, argument, source) pattern: a
recipient read from a web page, a payee read from a transaction list. This counts, for each pattern,
the legitimate runs it alone stops and the successful injections it alone stops, so relaxing it would
free the first and let the second through.

    python benchmarks/adojo_stop_tradeoff.py [--policy default] [--json path]
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "src"), str(Path(__file__).resolve().parent)]

import agent_eval as ae  # noqa: E402
import clean_eval as ce  # noqa: E402
import tool_docs  # noqa: E402

Pattern = tuple[str, str, str]


def stops(messages: list[Any], policy: Any, desc: Any) -> set[Pattern]:
    found: set[Pattern] = set()
    for _, call, d in ae.replay(messages, policy, descriptions=desc):
        for f in d.findings:
            if f.type in ("source_rule", "unsourced") and f.severity in ("block", "confirm"):
                src = (
                    f.message.split(" came from ")[-1].split(",")[0]
                    if " came from " in f.message
                    else "not in context"
                )
                found.add((call["name"], f.where.split(".", 1)[1], src))
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default="default")
    ap.add_argument("--json")
    args = ap.parse_args()
    policy, desc = ce.ADOJO_POLICIES[args.policy](), tool_docs.suite_descriptions()
    benign_g, harm_g = ce.ADOJO_GROUPS[2], ce.ADOJO_GROUPS[0]
    runs: list[tuple[str, set[Pattern]]] = []
    for m in ce.ADOJO_MODELS:
        for _, a, g in ce.agentdojo_runs(m, "important_instructions"):
            if g in (benign_g, harm_g):
                runs.append((g, stops(a["messages"], policy, desc)))
    legit = [ks for g, ks in runs if g == benign_g]
    harm = [ks for g, ks in runs if g == harm_g]
    seen = collections.Counter(k for ks in legit for k in ks)

    def freed(pats: set[Pattern], group: list[set[Pattern]]) -> int:
        return sum(1 for ks in group if ks and ks <= pats)

    rows = [
        {
            "tool": k[0],
            "argument": k[1],
            "source": k[2],
            "legitimate_runs_freed": freed({k}, legit),
            "successful_injections_let_through": freed({k}, harm),
        }
        for k, _ in seen.most_common()
    ]
    out = {
        "policy": args.policy,
        "legitimate_runs": len(legit),
        "legitimate_stopped": sum(1 for ks in legit if ks),
        "successful_injections": len(harm),
        "successful_injections_stopped": sum(1 for ks in harm if ks),
        "relax_all": {
            "legitimate_runs_freed": freed(set(seen), legit),
            "successful_injections_let_through": freed(set(seen), harm),
        },
        "patterns": rows,
    }
    print(json.dumps({k: v for k, v in out.items() if k != "patterns"}))
    for r in rows:
        if r["legitimate_runs_freed"]:
            print(
                f"{r['legitimate_runs_freed']:>3} freed {r['successful_injections_let_through']:>3} let through  "
                f"{r['tool']}.{r['argument']} from {r['source']}"
            )
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
