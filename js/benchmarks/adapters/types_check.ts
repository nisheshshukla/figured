/**
 * The adapters against the frameworks' own types: each must be accepted where the framework takes it.
 * Type-checked only, never run. Copy it into the DEPS directory (see deps.ts; figured installed there
 * from `npm pack`) and run, from there:
 *
 *     tsc --noEmit --strict --target es2022 --module nodenext --moduleResolution nodenext --skipLibCheck --types node types_check.ts
 */
import type { Options } from "@anthropic-ai/claude-agent-sdk";
import { hooks } from "@nisheshshukla/figured/adapters/claude-agent-sdk";
import { Agent, tool } from "@openai/agents";
import { protect } from "@nisheshshukla/figured/adapters/openai-agents";
import { createAgent, tool as lcTool } from "langchain";
import { middleware } from "@nisheshshukla/figured/adapters/langchain";
import { generateText, tool as aiTool, type ToolSet } from "ai";
import { protectTools, toolApproval } from "@nisheshshukla/figured/adapters/ai-sdk";
import { z } from "zod";

const claudeHooks: Options["hooks"] = hooks();

const send = tool({ name: "send_email", description: "send", parameters: z.object({ to: z.string() }), execute: async () => "sent" });
const agent: Agent = protect(new Agent({ name: "mail", instructions: "x", tools: [send] })) as unknown as Agent;
void agent;
protect(new Agent({ name: "mail", instructions: "x", tools: [send] }));

const lcSend = lcTool(async () => "sent", { name: "send_email", description: "send", schema: z.object({ to: z.string() }) });
createAgent({ model: "openai:gpt-4o", tools: [lcSend], middleware: [middleware()] });

const tools = { send_email: aiTool({ description: "send", inputSchema: z.object({ to: z.string() }), execute: async () => "sent" }) } satisfies ToolSet;
declare const model: Parameters<typeof generateText>[0]["model"];
generateText({ model, tools: protectTools(tools), prompt: "x" });
generateText({ model, tools, toolApproval: toolApproval(), prompt: "x" });
void claudeHooks;
