/**
 * LangChain agents (v1 middleware), in one line:
 *
 *     import { middleware } from "@nisheshshukla/figured/adapters/langchain";
 *     const agent = createAgent({ model, tools, middleware: [middleware()] });
 *
 * Every tool call is checked before it runs. A refused call does not run: the model gets a tool message
 * with the reason, and for a call that needs confirmation it is told to ask the user (a yes then lets the
 * same call through once). The user's messages and earlier tool results are read from the agent's state,
 * so nothing else needs wiring, and each conversation gets its own checks.
 *
 * The middleware is a plain object. The refusal has to be a real `ToolMessage`, so the class is imported
 * from `@langchain/core/messages` when the first call is refused, or taken from the `ToolMessage` option.
 */

import type { AuditLog } from "../agents/audit.ts";
import type { AgentPolicy, AgentPolicyOptions } from "../agents/monitor.ts";
import { isPlainObject, str } from "../py.ts";
import { Guard, parseArgs, type Confirm, type Verdict } from "./guard.ts";

/** One Guard per conversation, keyed by the id of its first message, which a checkpointer keeps. */
export class Conversations {
  readonly make: () => Guard;
  readonly size: number;
  private readonly guards = new Map<unknown, Guard>();
  last: Guard | null = null;

  constructor(make: () => Guard, size = 256) {
    this.make = make;
    this.size = size;
  }

  forMessages(messages: readonly unknown[]): Guard {
    const first = messages.length ? messages[0] : null;
    const id = first !== null && typeof first === "object" ? (first as { id?: unknown }).id : undefined;
    const k = id || first; // the message itself when it has no id
    let g = this.guards.get(k);
    if (g === undefined) {
      this.guards.set(k, (g = this.make()));
      if (this.guards.size > this.size) this.guards.delete(this.guards.keys().next().value);
    } else {
      this.guards.delete(k); // most recently used last
      this.guards.set(k, g);
    }
    g.sync(messages);
    this.last = g;
    return g;
  }
}

function messagesOf(state: unknown): unknown[] {
  const msgs = state !== null && typeof state === "object" ? (state as { messages?: unknown }).messages : state;
  return Array.isArray(msgs) ? msgs : [];
}

/** The constructor of `@langchain/core`'s ToolMessage, as much of it as figured uses. */
export type ToolMessageClass = new (fields: { content: string; tool_call_id: string; name?: string; status?: "error" | "success" }) => unknown;

export interface MiddlewareOptions {
  policy?: AgentPolicy | AgentPolicyOptions | null;
  system?: string | null;
  confirm?: Confirm | null;
  /** Check every call and record what would happen, but let it run (Guard's `shadow`). */
  shadow?: boolean;
  /** Records every decision (Guard's `audit`). */
  audit?: AuditLog | null;
  /** `ToolMessage` from `@langchain/core/messages`, if figured should not import it itself. */
  ToolMessage?: ToolMessageClass;
}

interface ToolCall {
  name?: unknown;
  args?: unknown;
  id?: unknown;
}
interface ToolCallRequest {
  toolCall: ToolCall;
  state?: unknown;
}

export interface FiguredMiddleware {
  readonly name: "FiguredMiddleware";
  readonly conversations: Conversations;
  wrapToolCall<R extends ToolCallRequest>(request: R, handler: (request: R) => unknown): Promise<any>;
}

const CORE_MESSAGES = "@langchain/core/messages";

/**
 * A middleware for `createAgent({ ..., middleware: [...] })`. Its `conversations.last` is the latest
 * conversation's Guard, to read its report.
 */
export function middleware(options: MiddlewareOptions = {}): FiguredMiddleware {
  const convs = new Conversations(() => new Guard({ policy: options.policy ?? null, system: options.system ?? null, confirm: options.confirm ?? null, shadow: options.shadow ?? false, audit: options.audit ?? null }));
  let ToolMessage: ToolMessageClass | undefined = options.ToolMessage;

  async function refuse(call: ToolCall, v: Verdict): Promise<unknown> {
    ToolMessage ??= ((await import(CORE_MESSAGES)) as { ToolMessage: ToolMessageClass }).ToolMessage;
    const name = call.name === null || call.name === undefined ? undefined : str(call.name);
    return new ToolMessage({ content: v.message, tool_call_id: call.id ? str(call.id) : "", name, status: "error" });
  }

  return {
    // the brand createMiddleware() puts on a middleware (Symbol.for, so it matches any copy of langchain)
    [Symbol.for("AgentMiddleware")]: true,
    name: "FiguredMiddleware",
    conversations: convs,
    async wrapToolCall(request, handler) {
      const call = request.toolCall ?? {};
      const g = convs.forMessages(messagesOf(request.state));
      const id = call.id ? str(call.id) : null;
      const v = g.check(str(call.name), parseArgs(call.args), id);
      if (!v.allowed) return refuse(call, v);
      const out = await handler(request);
      if (isToolMessage(out)) g.toolResult(str(call.name), (out as { content: unknown }).content, id);
      return out;
    },
  } as FiguredMiddleware;
}

function isToolMessage(m: unknown): boolean {
  if (m === null || typeof m !== "object" || isPlainObject(m)) return false;
  const t = (m as { type?: unknown; _getType?: () => unknown }).type ?? (m as { _getType?: () => unknown })._getType?.();
  return t === "tool";
}
