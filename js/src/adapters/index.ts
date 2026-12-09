/**
 * One-line integrations: figured's checks inside an agent framework, with no dependency on it.
 *
 *     import { hooks } from "@nisheshshukla/figured/adapters/claude-agent-sdk";   // query({ prompt, options: { hooks: hooks() } })
 *     import { protect } from "@nisheshshukla/figured/adapters/openai-agents";    // protect(agent)
 *     import { middleware } from "@nisheshshukla/figured/adapters/langchain";     // createAgent({ ..., middleware: [middleware()] })
 *     import { toolApproval } from "@nisheshshukla/figured/adapters/ai-sdk";      // generateText({ ..., toolApproval: toolApproval() })
 *     figured-mcp -- <server command>                              // any MCP client, any MCP server
 *
 * No adapter imports its framework. `Guard` is the part they share, for wiring figured into anything
 * else: feed it the run's events, ask it before every call.
 */

export { Guard, Verdict, parseArgs, type Confirm, type Convert, type GuardOptions, type VerdictAction } from "./guard.ts";
