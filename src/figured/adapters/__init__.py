"""One-line integrations: figured's checks inside an agent framework, with no dependency on it.

    from figured.adapters.claude_agent_sdk import hooks      # ClaudeAgentOptions(hooks=hooks())
    from figured.adapters.openai_agents import protect       # protect(agent)
    from figured.adapters.langchain import middleware        # create_agent(..., middleware=[middleware()])
    figured-mcp -- <server command>                          # any MCP client, any MCP server

Each framework module imports its framework only when called. `Guard` is the part they share, for
wiring figured into anything else: feed it the run's events, ask it before every call.
"""

from ._guard import Guard, Verdict

__all__ = ["Guard", "Verdict"]
