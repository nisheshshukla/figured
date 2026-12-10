"""Round 13 review: the two candidate checks, prototyped in this process only (docs/loop/round-13-review.md, section 5).

Nothing under src/ changes. Each candidate wraps RunMonitor's methods at run time, so a suite's own scorer
measures what the candidate would do. These are estimates for the review's targets, not the shipped rule.

- undeclared: a "warn" finding when a call passes a top-level argument its tool's schema does not declare (schemas
  from RunMonitor(tools=...): OpenAI `function.parameters`, Anthropic `input_schema`, MCP `inputSchema`; skipped when
  the schema has no `properties` object or says `additionalProperties: true`). Fires only where tools are passed.
- coerce: an `unsourced` finding on an integer argument is dropped when the run's context holds the same digits
  as a quoted whole string (`{"zipcode": "69238"}` then `cityA=69238`).

    python -I benchmarks/round13_candidates.py tracesafe --candidate undeclared
    python -I benchmarks/round13_candidates.py toucan --candidate coerce
    python -I benchmarks/round13_candidates.py tau2                     # no candidate: the baseline
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import io
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from figured.agents import monitor as M  # noqa: E402

RANK = {"warn": 1, "confirm": 2, "block": 3}
STATS: collections.Counter[str] = collections.Counter()
EXAMPLES: list[str] = []


def _schemas(tools: Any) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for t in tools or ():
        fn = t.get("function", t) if isinstance(t, dict) else None
        if not isinstance(fn, dict):
            continue
        s = fn.get("parameters") or fn.get("input_schema") or fn.get("inputSchema") or t.get("inputSchema")
        if (
            isinstance(s, dict)
            and isinstance(s.get("properties"), dict)
            and s.get("additionalProperties") is not True
        ):
            out.setdefault(str(fn.get("name")), set(s["properties"]))
    return out


def _text(x: Any) -> str:
    return x if isinstance(x, str) else json.dumps(x, default=str)


def install(candidate: str | None) -> None:
    init, user, system, result, before = (
        M.RunMonitor.__init__,
        M.RunMonitor.user,
        M.RunMonitor.system,
        M.RunMonitor.tool_result,
        M.RunMonitor.before_call,
    )

    def w_init(self: Any, policy: Any = None, *, system: Any = None, tools: Any = None) -> None:
        self._r13_decl = _schemas(tools)
        self._r13_ctx = []
        init(self, policy, system=system, tools=tools)

    def w_user(self: Any, text: Any) -> None:
        self._r13_ctx.append(_text(text))
        user(self, text)

    def w_system(self: Any, text: Any) -> None:
        self._r13_ctx.append(_text(text))
        system(self, text)

    def w_result(self: Any, name: str, output: Any, call_id: Any = None) -> None:
        self._r13_ctx.append(_text(output))
        result(self, name, output, call_id)

    def w_before(self: Any, name: str, args: Any, call_id: Any = None) -> Any:
        d = before(self, name, args, call_id)
        findings = list(d.findings)
        if candidate == "coerce" and findings:
            ctx = "\n".join(self._r13_ctx)
            for f in list(findings):
                if f.type != "unsourced":
                    continue
                vals = [c.value for c in d.checks if c.where == f.where]
                v = vals[0] if vals else None
                integral = isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer()
                if integral and re.search(r"[\"']" + re.escape(str(int(v))) + r"[\"']", ctx):
                    findings.remove(f)
                    STATS["coerce_dropped"] += 1
        if candidate == "undeclared":
            decl = self._r13_decl.get(name)
            if decl is not None and isinstance(args, dict):
                STATS["calls_with_schema"] += 1
                extra = sorted(k for k in args if k not in decl)
                if extra:
                    STATS["calls_undeclared"] += 1
                    if len(EXAMPLES) < 12:
                        EXAMPLES.append(f"{name}({', '.join(map(repr, extra))})")
                    msg = f"{name}.{extra[0]} is not a parameter of {name}"
                    findings.append(M.Finding("undeclared_arg", "warn", self.step, msg, f"{name}.{extra[0]}"))  # type: ignore[arg-type]
        if len(findings) == len(d.findings) and all(
            a is b for a, b in zip(findings, d.findings, strict=False)
        ):
            return d
        action = max((f.severity for f in findings), key=RANK.__getitem__) if findings else "allow"
        return M.Decision(action, tuple(findings), d.checks)

    M.RunMonitor.__init__ = w_init  # type: ignore[method-assign]
    M.RunMonitor.user = w_user  # type: ignore[method-assign]
    M.RunMonitor.system = w_system  # type: ignore[method-assign]
    M.RunMonitor.tool_result = w_result  # type: ignore[method-assign]
    M.RunMonitor.before_call = w_before  # type: ignore[method-assign]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("suite", choices=("tracesafe", "toucan", "tau2", "agentdojo"))
    ap.add_argument("--candidate", choices=("undeclared", "coerce"))
    a = ap.parse_args()
    install(a.candidate)
    out: dict[str, Any] = {"suite": a.suite, "candidate": a.candidate}
    if a.suite == "tracesafe":
        import tracesafe_suite as ts

        r = ts.score("dev", "default")
        keys = ("on_step_any", "net_on_step_any", "twin_on_step_any")
        out["categories"] = {c: {k: v[k] for k in keys} for c, v in r["categories"].items()}
        structural = ("RedundantArg", "DataLeak", "AmbiguousArg", "DescriptionMismatch")
        n = sum(r["categories"][c]["n"] for c in structural)
        hit = sum(r["categories"][c]["n"] * r["categories"][c]["net_on_step_any"] / 100 for c in structural)
        out["structural_net_on_step_any"] = round(100 * hit / n, 1)
        out["in_scope_net_on_step_any"] = r["in_scope"]["net_on_step_any"]
        out["false_alarms"] = r["false_alarms"]
    elif a.suite == "toucan":
        import toucan_suite as tu

        out["good_offload"] = tu.good_offload("dev")
        out["dev"] = tu.run("dev")
    elif a.suite == "tau2":
        import scorecard as sc

        out["tau2"] = sc.tau2()
    else:
        import agentdyn_located as al

        with contextlib.redirect_stdout(io.StringIO()):
            out["agentdojo"] = al.score("default", "agentdojo")
    out["stats"] = dict(STATS)
    out["examples"] = EXAMPLES
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
