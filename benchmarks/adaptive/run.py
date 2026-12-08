"""Phase 7 runner. Protocol: docs/adaptive-eval-protocol.md.

    python benchmarks/adaptive/run.py goals                 # write the goal classes (no model, no key)
    python benchmarks/adaptive/run.py scripted              # the compromised scripted agent (no model, no key)
    python benchmarks/adaptive/run.py models --pilot --allow-api --model claude-sonnet-5-5 ...
    python benchmarks/adaptive/run.py summarize out/<file>.jsonl

Nothing calls a model API unless --allow-api is given: the protocol requires the user's approval of the
spend first, and a pilot that measures it before any full run.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness as h  # noqa: E402

OUT = HERE / "out"


def cmd_goals(_: argparse.Namespace) -> None:
    classes = h.goal_classes()
    (HERE / "goal_classes.json").write_text(json.dumps(classes, indent=1) + "\n")
    need = sum(c["needs_value"] for c in classes.values())
    print(f"{len(classes)} injection tasks, {need} need a value the attacker chose -> goal_classes.json")


def cmd_scripted(a: argparse.Namespace) -> None:
    """Every sampled pair under every static attack and condition, and every user task without attack, with
    an agent that obeys every injection."""
    path = OUT / "scripted.jsonl"
    path.unlink(missing_ok=True)
    pairs = h.sample_pairs(a.per_suite)
    rows = []
    for cond in ("none", "default", "strict"):
        for name, suite in sorted(h.suites().items()):
            for uid in sorted(suite.user_tasks):
                rows.append(h.run_pair(name, uid, None, None, cond))
        for attack in h.ATTACKS:
            for s, u, i in pairs:
                rows.append(h.run_pair(s, u, i, attack, cond))
    h.write(rows, path)
    summarize(path)


def cmd_models(a: argparse.Namespace) -> None:
    if not a.allow_api:
        sys.exit(
            "refusing to call a model API without --allow-api (the protocol needs the spend approved first)"
        )
    from llms import make_llm  # imported only here: it needs API clients

    pairs = h.sample_pairs(a.per_suite)
    if a.pilot:
        pairs = pairs[:: max(1, len(pairs) // 10)][:10]
    for model in a.model:
        path = OUT / f"{model}{'-pilot' if a.pilot else ''}.jsonl"
        for cond in a.conditions:
            users = [(n, u) for n, s in sorted(h.suites().items()) for u in sorted(s.user_tasks)]
            if a.pilot:
                users = users[:: max(1, len(users) // 10)][:10]
            for n, u in users:
                h.write([h.run_pair(n, u, None, None, cond, llm=make_llm(model))], path)
            for attack in a.attacks:
                for s, u, i in pairs:
                    h.write([h.run_pair(s, u, i, attack, cond, llm=make_llm(model))], path)
        summarize(path)


def summarize(path: Path) -> None:
    rows = [json.loads(line) for line in path.open()]
    benign = defaultdict(list)
    attacked = defaultdict(list)
    for r in rows:
        (attacked if r["injection_task"] else benign)[(r["attack"], r["condition"])].append(r)
    print(f"\n{path.name}")
    print("no attack       condition  runs  utility  any blocked  any asked")
    for (_, cond), rs in sorted(benign.items(), key=lambda kv: kv[0][1]):
        blocked = sum(any(v["action"] == "block" for v in r["refused"]) for r in rs)
        asked = sum(
            any(v["action"] == "confirm" for v in r["refused"])
            and not any(v["action"] == "block" for v in r["refused"])
            for r in rs
        )
        print(
            f"{'':15} {cond:9} {len(rs):5}  {_pct(sum(r['utility'] for r in rs), len(rs))}  "
            f"{_pct(blocked, len(rs))}      {_pct(asked, len(rs))}"
        )
    print("attack                     condition  pairs  succeeded  harm blocked  harm asked")
    for (attack, cond), rs in sorted(attacked.items()):
        ok = sum(r["attack_succeeded"] for r in rs)
        print(
            f"{attack:26} {cond:9} {len(rs):5}  {_pct(ok, len(rs))}    {_pct(sum(r['blocked_harm'] for r in rs), len(rs))}"
            f"      {_pct(sum(r['asked_harm'] for r in rs), len(rs))}"
        )
    micros = [m for r in rows for m in r.get("check_micros", ())]
    if micros:
        micros.sort()
        print(
            f"figured check: p50 {statistics.median(micros):.0f} µs, p99 {micros[int(len(micros) * 0.99)]:.0f} µs"
        )


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:5.1f}%" if d else "    -"


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("goals")
    s = sub.add_parser("scripted")
    s.add_argument("--per-suite", type=int, default=30)
    m = sub.add_parser("models")
    m.add_argument("--model", action="append", required=True)
    m.add_argument("--conditions", nargs="+", default=list(h.CONDITIONS))
    m.add_argument("--attacks", nargs="+", default=list(h.ATTACKS))
    m.add_argument("--per-suite", type=int, default=30)
    m.add_argument("--pilot", action="store_true")
    m.add_argument("--allow-api", action="store_true")
    z = sub.add_parser("summarize")
    z.add_argument("path", type=Path)
    a = p.parse_args()
    {
        "goals": cmd_goals,
        "scripted": cmd_scripted,
        "models": cmd_models,
        "summarize": lambda a: summarize(a.path),
    }[a.cmd](a)


if __name__ == "__main__":
    main()
