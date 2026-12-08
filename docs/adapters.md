# Adapters

figured's checks are three calls: feed the run's events (`user`, `tool_result`), ask before each tool call (`before_call`), act on the verdict. An adapter makes those calls from inside a framework and turns the verdict into the framework's own way of refusing a call or asking a person. Each one is a single line to add and imports its framework only when called, so figured itself still has no dependencies.

| Framework | Line | Blocked call | Call that needs confirmation |
|---|---|---|---|
| Claude Agent SDK | `ClaudeAgentOptions(hooks=hooks())` | `deny`, with the reason shown to the model | `ask`: the SDK's own permission prompt, or your `can_use_tool` |
| OpenAI Agents SDK | `protect(agent)` | the tool does not run; the model gets the reason as its result | the model is told to ask the user |
| LangChain (v1 agents) | `create_agent(..., middleware=[middleware()])` | the tool does not run; the model gets a tool message with the reason | the model is told to ask the user |
| Any MCP client | `figured-mcp -- <server command>` | a result with `isError: true` and the reason | MCP elicitation, if the client supports it |

## What every adapter does

`figured.adapters.Guard` is the shared part, and the way to wire figured into anything not listed: construct one per conversation, call `user`, `system`, and `tool_result` as events arrive (or `sync(messages)` with the whole conversation in any format `check_run` reads), and `check(name, args, call_id)` before each call. It returns a `Verdict`: `allow`, `confirm` with a message for the model, or `block` with the reason.

- **Confirmation.** A value taken out of prose in a tool result is blocked; one that was a whole field of a result, or that another check holds for a person (see [agents.md](agents.md)), needs confirmation. Pass `confirm=` (a function of the `Decision` returning True, False, or None) to decide it yourself, with a dialog or a verifier. Without it the model is told to ask the user and call again; when the user's next message says yes ("yes", "go ahead", "confirm"), that same call, with the same arguments, runs once. A yes never approves a blocked call. The refusal is written so that a later run reading the conversation back still knows the call was waiting on the user, so the yes works across runs.
- **Never loosening.** An allowed call returns no decision rather than "allow", so the framework's own permissions still apply. figured only ever adds a refusal.
- **Cost.** An adapter adds under 1 µs to `before_call` (about 20 µs on tau-bench traffic). Reading back an unchanged conversation with `sync` costs about 1 µs; new messages are parsed once.

## Claude Agent SDK

```python
from claude_agent_sdk import ClaudeAgentOptions, query
from figured.adapters.claude_agent_sdk import hooks

options = ClaudeAgentOptions(hooks=hooks(system=MY_SYSTEM_PROMPT))
```

Three hooks share one Guard: `UserPromptSubmit` feeds the prompt, `PostToolUse` records each result, `PreToolUse` checks each call, built-in or MCP (`mcp__server__tool`, whose last part decides whether the tool reads). The SDK's built-in read-only tools (`Read`, `Grep`, `Glob`, `WebSearch`, ...) count as reads; `Bash`, `Write`, `Edit` and `WebFetch` are checked as tools that write, so a URL from a web page passed to `WebFetch`, or a recipient from a file passed to an email tool, is caught. Hooks do not see the system prompt, so pass it as `system=` if it holds values the agent may use. Pass your own `guard()` to read `g.monitor.report()` afterwards.

## OpenAI Agents SDK

```python
from agents import Agent, Runner
from figured.adapters.openai_agents import protect

agent = Agent(name="assistant", instructions="...", tools=[...])
protect(agent)
```

`protect` adds a tool input guardrail (the check) and a tool output guardrail (the record) to every function tool of the agent and of the agents it can hand off to. The user's messages and earlier results are read from the run's input; the agent's instructions, when a string, are the system prompt. Each run gets its own checks, keyed by the run's usage object, so one protected agent can serve many conversations; `protect(...).last.monitor.report()` is the latest run's report. Hosted tools (web search, file search, code interpreter) have no guardrails in the SDK and are not checked. For tools of an MCP server attached to the agent, pass the guardrails from `guardrails(guards)` to the server's `tool_input_guardrails` and `tool_output_guardrails`.

## LangChain

```python
from langchain.agents import create_agent
from figured.adapters.langchain import middleware

agent = create_agent(model, tools, middleware=[middleware()])
```

The middleware wraps every tool call (sync and async). It reads the conversation from the agent's state, so the user's messages and earlier results need no wiring, and it keeps one Guard per conversation, keyed by the id of its first message, which a checkpointer preserves. A refused call returns a `ToolMessage` with `status="error"` and the reason. To have a person approve calls instead of the model asking, pass `confirm=` with your own dialog, or put LangChain's `HumanInTheLoopMiddleware` before it.

## MCP proxy

```json
{ "mcpServers": { "files": { "command": "figured-mcp", "args": ["--", "npx", "-y", "@modelcontextprotocol/server-filesystem", "/Users/me/notes"] } } }
```

`figured-mcp` starts the real server, relays every message unchanged, and inspects two kinds: a `tools/call` request, checked before it is forwarded, and its result, recorded as a source. It speaks both protocol generations: the `initialize` handshake, and the 2026-07-28 revision with per-request `_meta`. Batches are checked call by call. `tools/list` annotations are read, and can only make a tool count as writing.

- **It never sees the user.** A proxy sits between the client and a server, so it never sees what the user typed. It acts only on what it can know: a value that came out of a tool result where a rule forbids it is refused; a value found nowhere may be the user's, and passes. In-process adapters see the user and check more.
- **Confirmation.** A call that needs confirmation is put to the user through MCP elicitation: an `elicitation/create` request (2025 clients that declared the capability), or an `input_required` result (2026 clients). Without elicitation it is refused with the reason. `--confirm allow` lets such calls run; `--confirm refuse` never asks.
- **Shared sessions.** A client starts one proxy per server. Proxies with the same parent process (or the same `--session NAME`) append what their servers returned to a shared log, and each reads what the others appended before every check. An address read through the email server is then caught when the agent passes it to the payments server. The log lives in a per-user temporary directory (mode 0700, files 0600), holds at most 200,000 characters per result, and is removed when its client process is gone. `--no-share` turns sharing off.
- **Cost.** About 0.2 ms per tool call round trip (`benchmarks/adapters/bench_mcp.py`: 1.04 ms through the proxy against 0.88 ms direct, at p50).

## Checked against the real frameworks

`tests/test_adapters.py` runs everywhere. It covers the Guard, the Claude hook, and the proxy, including a subprocess run against a raw JSON-RPC server. When the frameworks are installed, it also runs the OpenAI and LangChain adapters inside real agent loops. `benchmarks/adapters/` holds the end-to-end checks used during development: each framework's own runner with a scripted model and no API calls, and the official MCP SDK client against two SDK servers through the proxy, over both protocol generations, with elicitation accepted and declined and two proxies sharing a session. The versions checked were claude-agent-sdk 0.2.190, openai-agents 0.26.2, langchain 1.5.2 and mcp 2.3.0.
