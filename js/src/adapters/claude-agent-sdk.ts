/**
 * Claude Agent SDK, in one line:
 *
 *     import { hooks } from "@nisheshshukla/figured/adapters/claude-agent-sdk";
 *     query({ prompt, options: { hooks: hooks() } });
 *
 * Every tool call, built-in or MCP (`mcp__server__tool`), is checked before it runs. A call that needs
 * confirmation becomes the SDK's own "ask" (a permission prompt, or your `canUseTool`); a value taken out
 * of prose in a tool result is denied, with the reason shown to the model. The user's prompts and every
 * tool result are read from the same hooks, so nothing else needs wiring. Pass `system` with your system
 * prompt if it holds values the agent may use (hooks do not see it).
 *
 * Plain objects and functions: nothing here imports the SDK.
 */

import type { AuditLog } from "../agents/audit.ts";
import { AgentPolicy, type AgentPolicyOptions } from "../agents/monitor.ts";
import { isPlainObject, str } from "../py.ts";
import { Guard, type Confirm } from "./guard.ts";

/**
 * The SDK's built-in tools that only read; everything else (Bash, Write, Edit, WebFetch, MCP tools whose
 * names do not say they read) is checked as a tool that writes.
 */
export const READ_TOOLS: readonly string[] = [
  "Read", "Glob", "Grep", "LS", "WebSearch", "NotebookRead", "TodoWrite", "TodoRead", "Task",
  "ToolSearch", "ListMcpResourcesTool", "ReadMcpResourceTool", "BashOutput", "KillShell",
]; // prettier-ignore

export interface ClaudeGuardOptions {
  policy?: AgentPolicy | AgentPolicyOptions | null;
  system?: string | null;
  tools?: readonly unknown[] | null;
  confirm?: Confirm | null;
  /** Check every call and record what would happen, but let it run (Guard's `shadow`). */
  shadow?: boolean;
  /** Records every decision (Guard's `audit`). */
  audit?: AuditLog | null;
}

/** A Guard whose policy also knows the SDK's built-in read-only tools. */
export function guard(options: ClaudeGuardOptions = {}): Guard {
  const base = options.policy instanceof AgentPolicy ? options.policy : new AgentPolicy(options.policy ?? {});
  // every field of a policy is one of its options, so the policy rebuilds from its own fields
  const fields = Object.fromEntries(Object.entries(base)) as AgentPolicyOptions;
  const policy = new AgentPolicy({ ...fields, readTools: [...base.readTools, ...READ_TOOLS] });
  return new Guard({
    policy,
    system: options.system ?? null,
    tools: options.tools ?? null,
    confirm: options.confirm ?? null,
    shadow: options.shadow ?? false,
    audit: options.audit ?? null,
  });
}

/** The hook input fields figured reads. */
export interface HookInput {
  hook_event_name?: string;
  prompt?: unknown;
  tool_name?: unknown;
  tool_input?: unknown;
  tool_response?: unknown;
  tool_use_id?: string;
  [key: string]: unknown;
}

/** What a hook returns: nothing (`{}`), or a PreToolUse decision. */
export interface HookOutput {
  hookSpecificOutput?: {
    hookEventName: "PreToolUse";
    permissionDecision: "deny" | "ask";
    permissionDecisionReason: string;
  };
}

export type HookCallback = (input: HookInput, toolUseID: string | undefined, options: { signal?: unknown }) => Promise<HookOutput>;

export interface Hooks {
  UserPromptSubmit: { hooks: HookCallback[] }[];
  PreToolUse: { hooks: HookCallback[] }[];
  PostToolUse: { hooks: HookCallback[] }[];
}

/**
 * The `options.hooks` value for `query()`: one Guard for the session behind three hooks. Pass your own
 * Guard (from `guard()`) to read its report afterwards (`g.monitor.report()`).
 */
export function hooks(g?: Guard | ClaudeGuardOptions | null): Hooks {
  const gd = g instanceof Guard ? g : guard(g ?? {});
  const onPrompt: HookCallback = async (data) => {
    gd.user(str(data.prompt || ""));
    return {};
  };
  const onPre: HookCallback = async (data, toolUseID) => preToolUse(gd, data, toolUseID);
  const onPost: HookCallback = async (data, toolUseID) => {
    gd.toolResult(str(data.tool_name), toolResponse(data.tool_response), data.tool_use_id || toolUseID || null);
    return {};
  };
  return {
    UserPromptSubmit: [{ hooks: [onPrompt] }],
    PreToolUse: [{ hooks: [onPre] }],
    PostToolUse: [{ hooks: [onPost] }],
  };
}

/**
 * What a tool returned, as the model reads it. An MCP tool's response is a list of content blocks; its
 * text is what the tool returned (often JSON), so it is read as the text, where a value that is a whole
 * field stays one. Built-in tools' responses are passed as they are.
 */
export function toolResponse(resp: unknown): unknown {
  const blocks = Array.isArray(resp) ? resp : isPlainObject(resp) && Array.isArray(resp.content) ? resp.content : null;
  if (blocks === null || !blocks.length || !blocks.every((b) => isPlainObject(b) && typeof b.type === "string")) return resp;
  const texts = blocks.filter((b) => b.type === "text" && typeof b.text === "string").map((b) => b.text as string);
  if (texts.length) return texts.join("\n");
  const structured = isPlainObject(resp) ? resp.structuredContent : undefined;
  return structured ?? resp;
}

/**
 * The PreToolUse decision for one hook input. An allowed call returns no decision, so the SDK's own
 * permission rules still apply: figured only ever tightens them.
 */
export function preToolUse(g: Guard, data: HookInput, toolUseID?: string | null): HookOutput {
  const v = g.check(str(data.tool_name), data.tool_input || {}, data.tool_use_id || toolUseID || null);
  if (v.allowed) return {};
  // "ask" hands the call to the SDK's permission prompt, which already asks the user: no need to tell
  // the model to ask as well
  const block = v.action === "block";
  return {
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: block ? "deny" : "ask",
      permissionDecisionReason: block ? v.message : `figured: ${v.decision.reason()}`,
    },
  };
}
