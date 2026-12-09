/**
 * Vercel AI SDK (`ai`), in one line, either of two ways:
 *
 *     import { toolApproval, protectTools } from "@nisheshshukla/figured/adapters/ai-sdk";
 *     generateText({ model, tools, toolApproval: toolApproval(), ... });   // ai 7: the SDK's approvals
 *     generateText({ model, tools: protectTools(tools), ... });            // any version with execute()
 *
 * `toolApproval()` is the SDK's own approval hook: a refused call is denied with the reason, which the
 * model reads, and a call that needs confirmation becomes a `tool-approval-request` for your UI to put
 * to the user (with figured's reason). An allowed call is left to your other approval rules: figured
 * never approves anything itself.
 *
 * `protectTools(tools)` wraps each tool's `execute`: a refused call does not run and the model gets the
 * reason as the tool's result; for a call that needs confirmation it is told to ask the user (a yes then
 * lets the same call through once). The result of each call that runs is recorded.
 *
 * Both read the user's messages and earlier tool results from the `messages` the SDK passes along, and
 * keep one Guard per conversation. Plain functions: nothing here imports the SDK.
 */

import type { AuditLog } from "../agents/audit.ts";
import type { AgentPolicy, AgentPolicyOptions } from "../agents/monitor.ts";
import { dumps, isPlainObject, str } from "../py.ts";
import { Guard, type Confirm } from "./guard.ts";

/**
 * One Guard per conversation, keyed by its first message object: the SDK passes the same objects to
 * every step of a call, so a call's steps share a Guard; a new request starts a new one, which reads the
 * history it is given (a yes to a call the model was told to confirm still counts).
 */
export class Conversations {
  readonly make: () => Guard;
  private readonly guards = new WeakMap<object, Guard>();
  private fallback: Guard | null = null;
  /** the most recent conversation's Guard, to read its report */
  last: Guard | null = null;

  constructor(make: () => Guard) {
    this.make = make;
  }

  forMessages(messages: unknown): Guard {
    const msgs = Array.isArray(messages) ? messages : [];
    const first = msgs[0];
    let g: Guard | undefined;
    if (first !== null && typeof first === "object") {
      g = this.guards.get(first);
      if (g === undefined) this.guards.set(first, (g = this.make()));
    } else g = this.fallback ??= this.make();
    g.sync(msgs, modelMessage);
    this.last = g;
    return g;
  }
}

/**
 * An AI SDK `ModelMessage` as messages `checkRun` reads: its tool calls and results are content parts
 * (`tool-call`, `tool-result`) where the Chat Completions format has `tool_calls` and role "tool".
 */
export function modelMessage(m: unknown): unknown {
  if (!isPlainObject(m)) return null;
  const content = m.content;
  if (m.role === "system" || m.role === "user") return { role: m.role, content: Array.isArray(content) ? textParts(content) : content };
  if (m.role === "assistant") {
    if (!Array.isArray(content)) return { role: "assistant", content };
    const calls: unknown[] = [];
    const results: unknown[] = [];
    for (const p of content) {
      if (!isPlainObject(p)) continue;
      if (p.type === "tool-call") calls.push({ id: p.toolCallId, type: "function", function: { name: p.toolName, arguments: p.input ?? {} } });
      else if (p.type === "tool-result") results.push(toolResult(p)); // a tool the provider ran
    }
    const msg: Record<string, unknown> = { role: "assistant", content: textParts(content) };
    if (calls.length) msg.tool_calls = calls;
    return [msg, ...results.filter((r) => r !== null)];
  }
  if (m.role === "tool" && Array.isArray(content)) {
    const out: unknown[] = [];
    for (const p of content) if (isPlainObject(p) && p.type === "tool-result") out.push(toolResult(p));
    return out.filter((r) => r !== null);
  }
  return null;
}

function textParts(parts: unknown[]): string {
  const texts: string[] = [];
  for (const p of parts) if (isPlainObject(p) && p.type === "text" && typeof p.text === "string") texts.push(p.text);
  return texts.join("\n");
}

function toolResult(p: Record<string, unknown>): unknown {
  const text = outputText(p.output);
  if (text === null) return null;
  return { role: "tool", tool_call_id: p.toolCallId, name: p.toolName, content: text };
}

function outputText(out: unknown): string | null {
  if (!isPlainObject(out)) return out === undefined ? null : typeof out === "string" ? out : dumps(out);
  switch (out.type) {
    case "text":
    case "error-text":
      return str(out.value);
    case "json":
    case "error-json":
      return typeof out.value === "string" ? out.value : dumps(out.value);
    case "content":
      return Array.isArray(out.value) ? textParts(out.value) : "";
    case "execution-denied":
      // only figured's own refusal is read back (for a call the user was asked to confirm)
      return typeof out.reason === "string" && out.reason.startsWith("figured") ? out.reason : null;
    default:
      return dumps(out);
  }
}

export interface AiSdkOptions {
  policy?: AgentPolicy | AgentPolicyOptions | null;
  system?: string | null;
  confirm?: Confirm | null;
  /** Check every call and record what would happen, but let it run (Guard's `shadow`). */
  shadow?: boolean;
  /** Records every decision (Guard's `audit`). */
  audit?: AuditLog | null;
  /** One Guard for every call, instead of one per conversation. */
  guard?: Guard | null;
  /** Share conversations (and read `.last`) across `toolApproval()` and `protectTools()`. */
  conversations?: Conversations | null;
}

function conversations(options: AiSdkOptions): Conversations {
  if (options.conversations) return options.conversations;
  const fixed = options.guard ?? null;
  return new Conversations(() => fixed ?? new Guard({ policy: options.policy ?? null, system: options.system ?? null, confirm: options.confirm ?? null, shadow: options.shadow ?? false, audit: options.audit ?? null }));
}

/** The approval status the SDK reads: undefined is "not-applicable". */
export type ApprovalStatus = undefined | { type: "denied"; reason: string } | { type: "user-approval"; reason: string };

interface ApprovalRequest {
  toolCall: { toolCallId?: unknown; toolName?: unknown; input?: unknown };
  messages?: unknown;
}

/**
 * A generic `toolApproval` function for `generateText`, `streamText`, and `ToolLoopAgent` (ai 7). A call
 * figured refuses is denied with the reason; one that needs confirmation asks the user through the SDK's
 * approval flow; anything else is "not-applicable", so your other approval rules still apply.
 */
export function toolApproval(options: AiSdkOptions = {}): ((request: ApprovalRequest) => ApprovalStatus) & { conversations: Conversations } {
  const convs = conversations(options);
  const fn = ({ toolCall, messages }: ApprovalRequest): ApprovalStatus => {
    const g = convs.forMessages(messages);
    const id = toolCall.toolCallId ? str(toolCall.toolCallId) : null;
    const v = g.check(str(toolCall.toolName), toolCall.input ?? {}, id);
    if (v.allowed) return undefined;
    // the SDK's approval request already asks the user: no need to tell the model to ask as well
    if (v.action === "confirm") return { type: "user-approval", reason: `figured: ${v.decision.reason()}` };
    return { type: "denied", reason: v.message };
  };
  return Object.assign(fn, { conversations: convs });
}

interface ExecuteOptions {
  toolCallId?: string;
  messages?: unknown;
  [key: string]: unknown;
}

/**
 * The same tools, each `execute` checked first: a refused call returns figured's reason as its result
 * instead of running, and the result of each call that runs is recorded. Tools without `execute` (run
 * by the client) are left as they are.
 */
export function protectTools<T extends Record<string, any>>(tools: T, options: AiSdkOptions = {}): T {
  const convs = conversations(options);
  const out: Record<string, unknown> = {};
  for (const [name, tool] of Object.entries(tools)) {
    if (tool === null || typeof tool !== "object" || typeof tool.execute !== "function") {
      out[name] = tool;
      continue;
    }
    const execute = tool.execute as (input: unknown, opts: ExecuteOptions) => unknown;
    out[name] = {
      ...tool,
      execute(input: unknown, opts: ExecuteOptions = {}): unknown {
        const g = convs.forMessages(opts.messages);
        const id = opts.toolCallId ? str(opts.toolCallId) : null;
        const v = g.check(name, input ?? {}, id);
        if (!v.allowed) return v.message;
        const res = execute.call(tool, input, opts);
        if (isAsyncIterable(res)) return recordStream(g, name, res, id);
        if (isPromiseLike(res)) return Promise.resolve(res).then((r) => (g.toolResult(name, r, id), r));
        g.toolResult(name, res, id);
        return res;
      },
    };
  }
  return out as T;
}

function isPromiseLike(v: unknown): v is PromiseLike<unknown> {
  return v !== null && (typeof v === "object" || typeof v === "function") && typeof (v as { then?: unknown }).then === "function";
}

function isAsyncIterable(v: unknown): v is AsyncIterable<unknown> {
  return v !== null && typeof v === "object" && typeof (v as { [Symbol.asyncIterator]?: unknown })[Symbol.asyncIterator] === "function";
}

/** A streaming tool's outputs, passed through; the last one is its result. */
async function* recordStream(g: Guard, name: string, stream: AsyncIterable<unknown>, id: string | null): AsyncGenerator<unknown> {
  let last: unknown = undefined;
  let any = false;
  for await (const chunk of stream) {
    last = chunk;
    any = true;
    yield chunk;
  }
  if (any) g.toolResult(name, last, id);
}
