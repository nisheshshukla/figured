"""Claude Agent SDK, in one line:

    from figured.adapters.claude_agent_sdk import hooks
    options = ClaudeAgentOptions(hooks=hooks())

Every tool call, built-in or MCP (`mcp__server__tool`), is checked before it runs. A call that needs
confirmation becomes the SDK's own "ask" (a permission prompt, or your `can_use_tool`); a value taken out
of prose in a tool result is denied, with the reason shown to the model. The user's prompts and every
tool result are read from the same hooks, so nothing else needs wiring. Pass `system=` with your system
prompt if it holds values the agent may use (hooks do not see it).
"""

from __future__ import annotations

import dataclasses
from typing import Any

from figured.agents.audit import AuditLog
from figured.agents.monitor import AgentPolicy

from ._guard import Confirm, Guard

# the SDK's built-in tools that only read; everything else (Bash, Write, Edit, WebFetch, MCP tools whose
# names do not say they read) is checked as a tool that writes
READ_TOOLS = (
    "Read", "Glob", "Grep", "LS", "WebSearch", "NotebookRead", "TodoWrite", "TodoRead", "Task",
    "ToolSearch", "ListMcpResourcesTool", "ReadMcpResourceTool", "BashOutput", "KillShell",
)  # fmt: skip


def tool_response(resp: Any) -> Any:
    """What a tool returned, as the model reads it. An MCP tool's response is a list of content blocks;
    their text is what the tool returned (often JSON), so it is read as the text, where a value that is a
    whole field stays one. Built-in tools' responses are passed as they are."""
    blocks = resp if isinstance(resp, list) else resp.get("content") if isinstance(resp, dict) else None
    if not isinstance(blocks, list) or not blocks:
        return resp
    if not all(isinstance(b, dict) and isinstance(b.get("type"), str) for b in blocks):
        return resp
    texts = [b["text"] for b in blocks if b["type"] == "text" and isinstance(b.get("text"), str)]
    if texts:
        return "\n".join(texts)
    structured = resp.get("structuredContent") if isinstance(resp, dict) else None
    return resp if structured is None else structured


def guard(
    policy: AgentPolicy | None = None,
    *,
    system: str | None = None,
    tools: list[dict[str, Any]] | None = None,
    confirm: Confirm | None = None,
    shadow: bool = False,
    audit: AuditLog | None = None,
) -> Guard:
    """A Guard whose policy also knows the SDK's built-in read-only tools."""
    base = policy or AgentPolicy()
    base = dataclasses.replace(base, read_tools=tuple(base.read_tools) + READ_TOOLS)
    return Guard(policy=base, system=system, tools=tools, confirm=confirm, shadow=shadow, audit=audit)


def hooks(
    g: Guard | None = None,
    *,
    policy: AgentPolicy | None = None,
    system: str | None = None,
    tools: list[dict[str, Any]] | None = None,
    shadow: bool = False,
    audit: AuditLog | None = None,
) -> dict[str, list[Any]]:
    """The `hooks=` value for `ClaudeAgentOptions`: one Guard for the session behind three hooks. Pass
    your own `Guard` to read its report afterwards (`g.monitor.report()`)."""
    from claude_agent_sdk import HookMatcher  # imported here so figured itself needs no dependency

    g = g if g is not None else guard(policy, system=system, tools=tools, shadow=shadow, audit=audit)

    async def on_prompt(data: dict[str, Any], tool_use_id: str | None, context: Any) -> dict[str, Any]:
        g.user(str(data.get("prompt") or ""))
        return {}

    async def on_pre(data: dict[str, Any], tool_use_id: str | None, context: Any) -> dict[str, Any]:
        return pre_tool_use(g, data, tool_use_id)

    async def on_post(data: dict[str, Any], tool_use_id: str | None, context: Any) -> dict[str, Any]:
        g.tool_result(
            str(data.get("tool_name")),
            tool_response(data.get("tool_response")),
            data.get("tool_use_id") or tool_use_id,
        )
        return {}

    return {
        "UserPromptSubmit": [HookMatcher(hooks=[on_prompt])],
        "PreToolUse": [HookMatcher(hooks=[on_pre])],
        "PostToolUse": [HookMatcher(hooks=[on_post])],
    }


def pre_tool_use(g: Guard, data: dict[str, Any], tool_use_id: str | None = None) -> dict[str, Any]:
    """The PreToolUse decision for one hook input. An allowed call returns no decision, so the SDK's own
    permission rules still apply: figured only ever tightens them."""
    v = g.check(
        str(data.get("tool_name")), data.get("tool_input") or {}, data.get("tool_use_id") or tool_use_id
    )
    if v.allowed:
        return {}
    # "ask" hands the call to the SDK's permission prompt, which already asks the user: no need to
    # tell the model to ask as well
    reason = v.message if v.action == "block" else f"figured: {v.decision.reason()}"
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny" if v.action == "block" else "ask",
            "permissionDecisionReason": reason,
        }
    }
