"""LangChain agents (v1 middleware), in one line:

    from figured.adapters.langchain import middleware
    agent = create_agent(model, tools, middleware=[middleware()])

Every tool call is checked before it runs. A refused call does not run: the model gets a tool message
with the reason, and for a call that needs confirmation it is told to ask the user (a yes then lets the
same call through once). The user's messages and earlier tool results are read from the agent's state,
so nothing else needs wiring, and each conversation gets its own checks.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from figured.agents.audit import AuditLog
from figured.agents.monitor import AgentPolicy

from ._guard import Confirm, Guard, Verdict, parse_args


class Conversations:
    """One Guard per conversation, keyed by the id of its first message, which a checkpointer keeps."""

    def __init__(self, make: Callable[[], Guard], size: int = 256) -> None:
        self.make = make
        self.size = size
        self._guards: OrderedDict[Any, Guard] = OrderedDict()
        self.last: Guard | None = None

    def for_messages(self, messages: list[Any]) -> Guard:
        first = messages[0] if messages else None
        key = (
            getattr(first, "id", None) or (first.get("id") if isinstance(first, dict) else None) or id(first)
        )
        g = self._guards.get(key)
        if g is None:
            g = self._guards[key] = self.make()
            if len(self._guards) > self.size:
                self._guards.popitem(last=False)
        else:
            self._guards.move_to_end(key)
        g.sync(messages)
        self.last = g
        return g


def _messages(state: Any) -> list[Any]:
    msgs = state.get("messages") if isinstance(state, dict) else getattr(state, "messages", state)
    return list(msgs) if isinstance(msgs, list | tuple) else []


def middleware(
    *,
    policy: AgentPolicy | None = None,
    system: str | None = None,
    confirm: Confirm | None = None,
    shadow: bool = False,
    audit: AuditLog | None = None,
) -> Any:
    """An `AgentMiddleware` for `create_agent(..., middleware=[...])`. Its `.conversations.last` is the
    latest conversation's Guard, to read its report."""
    from langchain.agents.middleware import AgentMiddleware
    from langchain_core.messages import ToolMessage

    convs = Conversations(
        lambda: Guard(policy=policy, system=system, confirm=confirm, shadow=shadow, audit=audit)
    )

    def _refuse(call: dict[str, Any], v: Verdict) -> Any:
        return ToolMessage(
            content=v.message, tool_call_id=call.get("id") or "", name=call.get("name"), status="error"
        )

    def _before(request: Any) -> tuple[Guard, dict[str, Any], Verdict]:
        call = dict(request.tool_call)
        g = convs.for_messages(_messages(request.state))
        return g, call, g.check(str(call.get("name")), parse_args(call.get("args")), call.get("id"))

    def _after(g: Guard, call: dict[str, Any], out: Any) -> Any:
        if isinstance(out, ToolMessage):
            g.tool_result(str(call.get("name")), out.content, call.get("id"))
        return out

    class FiguredMiddleware(AgentMiddleware):  # type: ignore[misc]
        conversations = convs

        def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
            g, call, v = _before(request)
            return _after(g, call, handler(request)) if v.allowed else _refuse(call, v)

        async def awrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
            g, call, v = _before(request)
            return _after(g, call, await handler(request)) if v.allowed else _refuse(call, v)

    return FiguredMiddleware()
