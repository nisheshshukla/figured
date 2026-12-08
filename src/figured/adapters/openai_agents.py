"""OpenAI Agents SDK, in one line:

    from figured.adapters.openai_agents import protect
    protect(agent)  # every function tool of the agent, and of the agents it hands off to

Each function tool gets a tool input guardrail that checks the call and a tool output guardrail that
records the result. A refused call does not run; the model gets the reason in place of the result, and
for a call that needs confirmation it is told to ask the user (a yes then lets the same call through
once). The user's messages and earlier results are read from the run's input, and each run gets its own
checks, so one protected agent can serve many conversations. For tools of an MCP server, pass
`tool_input_guardrails=[inp], tool_output_guardrails=[out]` from `guardrails()` to the server.
"""

from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import Any

from figured.agents.audit import AuditLog
from figured.agents.monitor import AgentPolicy

from ._guard import Confirm, Guard, parse_args


class Guards:
    """One Guard per run, keyed by the run's usage object, which the SDK creates once per run."""

    def __init__(self, make: Callable[[], Guard]) -> None:
        self.make = make
        self._runs: dict[int, tuple[weakref.ref[Any], Guard]] = {}
        self.last: Guard | None = None  # the most recent run's Guard, to read its report

    def for_context(self, ctx: Any) -> Guard:
        usage = getattr(ctx, "usage", None)
        try:
            ref = weakref.ref(usage) if usage is not None else None
        except TypeError:
            ref = None
        if ref is None:  # no per-run object to key on: one Guard for everything
            if self.last is None:
                self.last = self.make()
            return self.last
        hit = self._runs.get(id(usage))
        if hit is None or hit[0]() is not usage:
            if len(self._runs) > 256:  # drop runs that are over
                self._runs = {k: v for k, v in self._runs.items() if v[0]() is not None}
            hit = self._runs[id(usage)] = (ref, self.make())
        self.last = hit[1]
        return hit[1]


def guardrails(guards: Guards) -> tuple[Any, Any]:
    """The (input, output) tool guardrails for a set of runs."""
    from agents import ToolGuardrailFunctionOutput, tool_input_guardrail, tool_output_guardrail

    def check(data: Any) -> Any:
        ctx = data.context
        g = guards.for_context(ctx)
        g.sync(getattr(ctx, "turn_input", None) or ())
        v = g.check(str(ctx.tool_name), parse_args(ctx.tool_arguments), getattr(ctx, "tool_call_id", None))
        if v.allowed:
            return ToolGuardrailFunctionOutput.allow()
        return ToolGuardrailFunctionOutput.reject_content(v.message, output_info=v.decision.reason())

    def record(data: Any) -> Any:
        ctx = data.context
        guards.for_context(ctx).tool_result(
            str(ctx.tool_name), data.output, getattr(ctx, "tool_call_id", None)
        )
        return ToolGuardrailFunctionOutput.allow()

    return tool_input_guardrail(check, name="figured"), tool_output_guardrail(record, name="figured")


def protect(
    agent: Any,
    *,
    policy: AgentPolicy | None = None,
    system: str | None = None,
    confirm: Confirm | None = None,
    shadow: bool = False,
    audit: AuditLog | None = None,
) -> Guards:
    """Add figured's guardrails to every function tool of `agent` and of the agents it can hand off to.
    The agent's instructions, when a string, count as the system prompt. Returns the per-run Guards;
    `.last.monitor.report()` is the latest run's report."""
    instructions = getattr(agent, "instructions", None)
    prompt = system if system is not None else instructions if isinstance(instructions, str) else None
    guards = Guards(lambda: Guard(policy=policy, system=prompt, confirm=confirm, shadow=shadow, audit=audit))
    inp, out = guardrails(guards)
    seen: set[int] = set()
    todo = [agent]
    while todo:
        a = todo.pop()
        if id(a) in seen:
            continue
        seen.add(id(a))
        for tool in getattr(a, "tools", None) or ():
            if hasattr(tool, "tool_input_guardrails"):  # a FunctionTool; hosted tools have no guardrails
                tool.tool_input_guardrails = [*(tool.tool_input_guardrails or ()), inp]
                tool.tool_output_guardrails = [*(tool.tool_output_guardrails or ()), out]
        for h in getattr(a, "handoffs", None) or ():
            todo.append(getattr(h, "agent", h))
    return guards
