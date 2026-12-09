/**
 * OpenAI Agents SDK (`@openai/agents`), in one line:
 *
 *     import { protect } from "@nisheshshukla/figured/adapters/openai-agents";
 *     protect(agent); // every function tool of the agent, and of the agents it hands off to
 *
 * Each function tool gets a tool input guardrail that checks the call and a tool output guardrail that
 * records the result. A refused call does not run; the model gets the reason in place of the result, and
 * for a call that needs confirmation it is told to ask the user (a yes then lets the same call through
 * once). The user's messages and earlier results are read from the run's input (as each agent starts),
 * and each run gets its own checks, so one protected agent can serve many conversations. For tools of an
 * MCP server, pass `toolInputGuardrails: [input], toolOutputGuardrails: [output]` from `guardrails()` to
 * the server.
 *
 * Plain objects and functions: nothing here imports the SDK.
 */

import type { AuditLog } from "../agents/audit.ts";
import type { AgentPolicy, AgentPolicyOptions } from "../agents/monitor.ts";
import { isPlainObject, str } from "../py.ts";
import { Guard, parseArgs, type Confirm } from "./guard.ts";

/**
 * One Guard per run, keyed by the run's RunContext: the SDK creates one per run (and keeps it when a run
 * resumes after an interruption), and hands that same object to every guardrail and hook of the run.
 */
export class Guards {
  readonly make: () => Guard;
  private runs = new WeakMap<object, Guard>();
  private fallback: Guard | null = null;
  /** the most recent run's Guard, to read its report */
  last: Guard | null = null;

  constructor(make: () => Guard) {
    this.make = make;
  }

  forContext(ctx: unknown): Guard {
    if (ctx === null || typeof ctx !== "object") {
      // no per-run object to key on: one Guard for everything
      this.last = this.fallback ??= this.make();
      return this.last;
    }
    let g = this.runs.get(ctx);
    if (g === undefined) this.runs.set(ctx, (g = this.make()));
    this.last = g;
    return g;
  }
}

/** The tool call the SDK hands a tool guardrail. */
interface ToolCall {
  name?: unknown;
  arguments?: unknown;
  callId?: unknown;
}
interface GuardrailData {
  context: unknown;
  toolCall: ToolCall;
  output?: unknown;
}
export interface GuardrailOutput {
  behavior: { type: "allow" } | { type: "rejectContent"; message: string };
  outputInfo?: unknown;
}
export interface ToolInputGuardrail {
  type: "tool_input";
  name: string;
  run: (data: GuardrailData) => Promise<GuardrailOutput>;
}
export interface ToolOutputGuardrail {
  type: "tool_output";
  name: string;
  run: (data: GuardrailData) => Promise<GuardrailOutput>;
}

const ALLOW: GuardrailOutput = Object.freeze({ behavior: Object.freeze({ type: "allow" as const }) });
/** marks figured's own guardrails, so protecting a tool again replaces them rather than adding more */
const MARK = Symbol.for("figured.guardrail");
/**
 * Each run's input as its agent last started, by run context, from every protected agent: a tool shared
 * by agents protected separately still reads the run it is called in.
 */
const TURN_INPUT = new WeakMap<object, unknown[]>();

/** The input and output tool guardrails for a set of runs, as `defineToolInputGuardrail` would build them. */
export function guardrails(guards: Guards): { input: ToolInputGuardrail; output: ToolOutputGuardrail } {
  const input: ToolInputGuardrail = {
    type: "tool_input",
    name: "figured",
    run: async ({ context, toolCall }) => {
      const g = guards.forContext(context);
      const turn = context !== null && typeof context === "object" ? TURN_INPUT.get(context) : undefined;
      if (turn !== undefined) g.sync(turn, inputItem);
      const v = g.check(str(toolCall.name), parseArgs(toolCall.arguments), callId(toolCall));
      if (v.allowed) return ALLOW;
      return { behavior: { type: "rejectContent", message: v.message }, outputInfo: v.decision.reason() };
    },
  };
  const output: ToolOutputGuardrail = {
    type: "tool_output",
    name: "figured",
    run: async ({ context, toolCall, output }) => {
      guards.forContext(context).toolResult(str(toolCall.name), output, callId(toolCall));
      return ALLOW;
    },
  };
  Object.defineProperty(input, MARK, { value: true });
  Object.defineProperty(output, MARK, { value: true });
  return { input, output };
}

function callId(call: ToolCall): string | null {
  return typeof call.callId === "string" && call.callId ? call.callId : null;
}

/**
 * One item of the SDK's run input (`AgentInputItem`) as a message `checkRun` reads: its function calls
 * and results use `callId` and `function_call_result`, where the Responses API uses `call_id` and
 * `function_call_output`.
 */
export function inputItem(item: unknown): unknown {
  if (!isPlainObject(item)) return typeof item === "string" ? { role: "user", content: item } : null;
  if (item.type === "function_call") return { type: "function_call", call_id: item.callId, name: item.name, arguments: item.arguments };
  if (item.type === "function_call_result") return { type: "function_call_output", call_id: item.callId, output: outputText(item.output) };
  if ("role" in item) return item;
  return null; // hosted tool calls, reasoning, and the like: nothing a value can come from that figured reads
}

function outputText(out: unknown): string {
  if (typeof out === "string") return out;
  const parts = Array.isArray(out) ? out : [out];
  const texts: string[] = [];
  for (const p of parts) if (isPlainObject(p) && typeof p.text === "string") texts.push(p.text);
  return texts.join("\n");
}

export interface ProtectOptions {
  policy?: AgentPolicy | AgentPolicyOptions | null;
  /** The system prompt; by default the agent's instructions, when they are a string. */
  system?: string | null;
  confirm?: Confirm | null;
  /** Check every call and record what would happen, but let it run (Guard's `shadow`). */
  shadow?: boolean;
  /** Records every decision (Guard's `audit`). */
  audit?: AuditLog | null;
}

interface AgentLike {
  instructions?: unknown;
  tools?: unknown;
  handoffs?: unknown;
  on?: (event: string, listener: (...args: any[]) => void) => unknown;
}

/**
 * Add figured's guardrails to every function tool of `agent` and of the agents it can hand off to. The
 * agent's instructions, when a string, count as the system prompt. Returns the per-run Guards;
 * `.last.monitor.report()` is the latest run's report.
 */
export function protect(agent: object, options: ProtectOptions = {}): Guards {
  const instructions = (agent as AgentLike).instructions;
  const prompt = options.system ?? (typeof instructions === "string" ? instructions : null);
  const guards = new Guards(() => new Guard({ policy: options.policy ?? null, system: prompt, confirm: options.confirm ?? null, shadow: options.shadow ?? false, audit: options.audit ?? null }));
  const { input, output } = guardrails(guards);
  // the run's input (earlier turns, the user's message), kept when each agent starts and read at the
  // next check
  const onStart = (ctx: unknown, _agent: unknown, turnInput?: unknown): void => {
    if (ctx !== null && typeof ctx === "object" && Array.isArray(turnInput)) TURN_INPUT.set(ctx, turnInput);
  };
  const seen = new Set<object>();
  const todo: object[] = [agent];
  while (todo.length) {
    const a = todo.pop()! as AgentLike;
    if (seen.has(a)) continue;
    seen.add(a);
    if (typeof a.on === "function") a.on("agent_start", onStart);
    for (const tool of iter(a.tools)) {
      // a function tool; hosted tools have no guardrails in the SDK
      if (isObject(tool) && tool.type === "function") {
        tool.inputGuardrails = [...iter(tool.inputGuardrails).filter(notOurs), input];
        tool.outputGuardrails = [...iter(tool.outputGuardrails).filter(notOurs), output];
      }
    }
    for (const h of iter(a.handoffs)) {
      const target = isObject(h) && isObject(h.agent) ? h.agent : h;
      if (isObject(target)) todo.push(target);
    }
  }
  return guards;
}

function notOurs(g: unknown): boolean {
  return !(isObject(g) && (g as Record<symbol, unknown>)[MARK] === true);
}

function isObject(v: unknown): v is Record<string, any> {
  return v !== null && typeof v === "object";
}

function iter(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}
