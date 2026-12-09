"""Command line.

    figured "answer text" --rows rows.json [--tolerance 0.015] [--json]
    figured eval PATH... [--fail-on block>0] [--json report.json] [--junit junit.xml] [--baseline old.json]

`figured TEXT` exits 1 when any figure is untraceable. `figured eval` checks every case in the files
and folders given (see figured.evals) and exits 1 when a threshold is crossed (by default: any case
that is not ok) or a case that passed in the baseline fails now, and 2 when nothing could be read.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from figured.core import trace


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["eval"]:
        return eval_main(argv[1:])
    p = argparse.ArgumentParser(prog="figured", description="Check that the numbers in a text trace to rows.")
    p.add_argument("text", help="the generated text, or '-' to read it from stdin")
    p.add_argument(
        "--rows", required=True, help="JSON file: a list of objects, a list of arrays, or {columns, rows}"
    )
    p.add_argument("--tolerance", type=float, default=None, help="relative tolerance, default 0.015")
    p.add_argument(
        "--allow-unmatched-percent", action="store_true", help="let a percentage that matches nothing pass"
    )
    p.add_argument(
        "--derivations",
        default=None,
        help='"all" adds pairwise arithmetic (sums, differences, ratios, percentages) to cells and sums',
    )
    p.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = p.parse_args(argv)

    text = sys.stdin.read() if args.text == "-" else args.text
    rows = json.loads(Path(args.rows).read_text())
    overrides: dict[str, Any] = {}
    if args.tolerance is not None:
        overrides["rel_tolerance"] = args.tolerance
    if args.allow_unmatched_percent:
        overrides["unmatched_percent"] = "pass"
    if args.derivations:
        overrides["derivations"] = "all" if args.derivations == "all" else set(args.derivations.split(","))
    report = trace(text, rows, **overrides)
    print(json.dumps(report.to_dict(), indent=2) if args.json else report.explain())
    return 0 if report.ok else 1


def eval_main(argv: list[str]) -> int:
    from figured.agents import AgentPolicy
    from figured.evals import load_cases, run_eval

    p = argparse.ArgumentParser(
        prog="figured eval", description="Check every transcript and answer in the given files."
    )
    p.add_argument("paths", nargs="+", help=".json / .jsonl files or folders of them")
    p.add_argument("--policy", help='JSON file of AgentPolicy.build arguments, e.g. {"source_rules": {...}}')
    p.add_argument(
        "--fail-on",
        action="append",
        default=[],
        metavar="EXPR",
        help='a failure condition, repeatable: "block>0", "failed_rate>2%%", "untraced_rate>=0.05" '
        "(default: failed>0)",
    )
    p.add_argument("--json", type=Path, help="write the full report as JSON (usable as a later --baseline)")
    p.add_argument("--junit", type=Path, help="write a JUnit XML report, one test per case")
    p.add_argument("--baseline", type=Path, help="a previous --json report: fail on cases that passed there")
    p.add_argument(
        "--tolerance", type=float, default=None, help="trace's relative tolerance for answer cases"
    )
    p.add_argument("--quiet", action="store_true", help="print only the verdict line")
    args = p.parse_args(argv)

    cases = load_cases(args.paths)
    if not cases:
        print("figured eval: no .json or .jsonl cases found", file=sys.stderr)
        return 2
    policy = AgentPolicy.build(**json.loads(Path(args.policy).read_text())) if args.policy else None
    opts = {"rel_tolerance": args.tolerance} if args.tolerance is not None else {}
    report = run_eval(cases, policy, **opts)
    try:
        crossed = report.check(args.fail_on or ["failed>0"])
    except ValueError as e:
        print(f"figured eval: {e}", file=sys.stderr)
        return 2
    regressions: list[str] = []
    if args.baseline:
        diff = report.compare(json.loads(args.baseline.read_text()))
        regressions = diff["new_failures"]
    if args.json:
        args.json.write_text(json.dumps(report.to_dict(), indent=2, default=str) + "\n")
    if args.junit:
        args.junit.write_text(report.junit_xml())
    print(report.summary().splitlines()[0] if args.quiet else report.summary())
    for c in crossed:
        print(f"FAIL {c}")
    if regressions:
        print(
            f"FAIL {len(regressions)} cases passed in the baseline and fail now: "
            + ", ".join(regressions[:10])
        )
    return 1 if crossed or regressions else 0


if __name__ == "__main__":
    raise SystemExit(main())
