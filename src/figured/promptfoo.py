"""A promptfoo assertion. promptfoo loads assertions from files, so add a one-line file to your project:

    # figured_assert.py
    from figured.promptfoo import get_assert

and point the assertion at it:

    assert:
      - type: python
        value: file://figured_assert.py
        config: {check: trace}        # optional: "trace", "ground" or "run"; see below

check "trace" (the default when the test has a `rows` var): every number in the output must trace to
`vars.rows` (a list or a JSON string; `config.rowsVar` names another var). check "ground" (the default
when the test has a `sources` var): every identifier, email, URL, date and amount in the output must
appear in `vars.sources` (`config.sourcesVar`) or `vars.question`. check "run": the transcript
in `vars.messages` (`config.messagesVar`), or the output itself when it is a JSON transcript, is
replayed through check_run; `config.policy` is passed to AgentPolicy.build. By default only status
"ok" passes; `config.allow`, e.g. ["ok", "warn"], lets warnings through.
"""

from __future__ import annotations

import json
from typing import Any

from figured.agents import AgentPolicy
from figured.evals import CaseResult, evaluate_case


def grading(result: CaseResult, allow: tuple[str, ...] = ("ok",)) -> dict[str, Any]:
    """A CaseResult as promptfoo's GradingResult."""
    passed = result.status in allow
    score = result.traced / result.checked if result.checked else (1.0 if passed else 0.0)
    first = result.findings[0] if result.findings else {}
    reason = (
        f"{result.status}: {result.traced}/{result.checked} values traced"
        if result.status != "error"
        else f"error: {result.explanation}"
    )
    if first:
        reason += " · " + str(first.get("message") or f"{first.get('value')} not traced")
    return {
        "pass": passed,
        "score": round(score, 6),
        "reason": reason,
        "componentResults": [
            {"pass": False, "score": 0.0, "reason": str(f.get("message") or f"{f.get('value')} not traced")}
            for f in result.findings
        ],
    }


def get_assert(output: Any, context: Any) -> dict[str, Any]:
    ctx = context if isinstance(context, dict) else vars(context) if hasattr(context, "__dict__") else {}
    cfg = ctx.get("config") or {}
    tvars = ctx.get("vars") or {}
    rows_var = cfg.get("rowsVar", "rows")
    sources_var = cfg.get("sourcesVar", "sources")
    check = cfg.get("check") or (
        "trace" if rows_var in tvars else "ground" if sources_var in tvars else "run"
    )
    allow = tuple(cfg.get("allow") or ("ok",))
    answer = output if isinstance(output, str) else json.dumps(output)
    if check == "ground":
        policy = AgentPolicy.build(**cfg["policy"]) if cfg.get("policy") else None
        grounded = {
            "answer": answer,
            "sources": _json(tvars.get(sources_var, [])),
            "question": tvars.get("question"),
            "system": tvars.get("system"),
        }
        return grading(evaluate_case(grounded, policy), allow)
    if check == "trace":
        rows = _json(tvars.get(rows_var, []))
        case: Any = {"answer": answer, "rows": rows}
        if cfg.get("options"):
            case["options"] = cfg["options"]
        return grading(evaluate_case(case), allow)
    messages = tvars.get(cfg.get("messagesVar", "messages"))
    messages = _json(messages) if messages is not None else _json(output)
    policy = AgentPolicy.build(**cfg["policy"]) if cfg.get("policy") else None
    return grading(evaluate_case({"messages": messages, "system": tvars.get("system")}, policy), allow)


def _json(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v
