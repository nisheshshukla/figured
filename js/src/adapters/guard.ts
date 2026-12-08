/**
 * What every adapter shares: one RunMonitor per run, fed the run's events, asked before every call.
 *
 * An adapter only translates. It hands the user's messages, the tool results, and each tool call to a
 * `Guard`, and turns the `Verdict` it gets back into whatever its framework uses to refuse a call or ask
 * a person: a hook decision, a guardrail rejection, a tool message, a JSON-RPC result.
 */

import type { AuditLog } from "../agents/audit.ts";
import { randomHex } from "../agents/audit.ts";
import { readEvents } from "../agents/formats.ts";
import { AFFIRM, NEGATE, AgentPolicy, Decision, RunMonitor, type AgentPolicyOptions } from "../agents/monitor.ts";
import { PyFloat, decodeBytes, isPlainObject, loads, str, truthy, unmark } from "../py.ts";

export type VerdictAction = "allow" | "confirm" | "block";
/**
 * Called when a call needs confirmation: true runs it (and approves the values it was asked about for the
 * rest of the run), false refuses it, null (or undefined) leaves the decision to the model, which is told
 * to ask the user (and a "yes" from the user then lets that call through and approves its values).
 */
export type Confirm = (decision: Decision) => boolean | null | undefined;

const RANK: Readonly<Record<string, number>> = { allow: 0, warn: 1, confirm: 2, block: 3 };
export const ASKED = "needs the user's confirmation before it runs";
/** a call asked about in an earlier run, whose checks are not known */
const NOTHING = new Decision("allow", [], []);

/** What to do with one tool call. */
export class Verdict {
  readonly action: VerdictAction;
  /** what to tell the model; empty when the call may run */
  readonly message: string;
  readonly decision: Decision;
  /** in shadow mode, what would have happened; the call runs anyway. null when enforcing */
  readonly shadow: VerdictAction | null;
  constructor(action: VerdictAction, message: string, decision: Decision, shadow: VerdictAction | null = null) {
    this.action = action;
    this.message = message;
    this.decision = decision;
    this.shadow = shadow;
  }
  get allowed(): boolean {
    return this.action === "allow";
  }
}

export interface GuardOptions {
  /** A monitor to use; by default one is built from `policy`, `system`, and `tools`. */
  monitor?: RunMonitor | null;
  policy?: AgentPolicy | AgentPolicyOptions | null;
  system?: string | null;
  tools?: readonly unknown[] | null;
  /** Decides calls that need confirmation (a dialog, a verifier). */
  confirm?: Confirm | null;
  /** For a place that never sees the user's messages, such as an MCP proxy. */
  blind?: boolean;
  /** Finding types this place cannot judge, such as unknown_tool in a proxy. */
  ignore?: readonly string[];
  /**
   * Check every call and record what would have happened (`Verdict.shadow`, `stats`, the audit log),
   * but let it run: for rolling a policy out before it enforces.
   */
  shadow?: boolean;
  /** Records every decision. */
  audit?: AuditLog | null;
}

/** Turns one message of a framework's own shape into messages `checkRun` reads (or null to skip it). */
export type Convert = (message: unknown) => unknown;

/**
 * One run's checks, for adapters. `confirm` decides calls that need confirmation (a dialog, a
 * verifier); without it the model is told to ask the user, and a yes lets the same call through once.
 *
 * `blind: true` is for a place that never sees the user's messages, such as an MCP proxy: a value found
 * nowhere may be one the user typed, so only a value that came from a source a rule forbids counts.
 *
 * A yes from the user, or from `confirm`, also approves the values that call was asked about for the
 * rest of the run (`RunMonitor.approve`), so the same recipient is not asked about twice; `trust()`
 * does the same for every value from a source. `shadow: true` checks every call and lets it run: what
 * would have happened is in `Verdict.shadow`, `stats`, and the audit log, for rolling a policy out
 * before it enforces. `audit` takes an `AuditLog` that records every decision.
 */
export class Guard {
  readonly monitor: RunMonitor;
  confirm: Confirm | null;
  blind: boolean;
  ignore: readonly string[];
  shadow: boolean;
  audit: AuditLog | null;
  /** this conversation, in the audit log */
  readonly id: string = randomHex();
  /** what each check concluded */
  readonly stats: Record<VerdictAction, number> = { allow: 0, confirm: 0, block: 0 };
  private readonly asked = new Map<string, Decision>(); // calls the model was told to confirm with the user
  private readonly approved = new Set<string>(); // of those, the ones the user then said yes to
  private readonly synced: string[] = []; // kind + "\0" + text of messages fed by sync()
  private rawN = 0;
  private lastRaw: unknown = undefined;
  private readonly names = new Map<string, string>(); // call id -> tool name, for results that carry only the id
  private readonly args = new Map<string, unknown>(); // call id -> arguments, of calls read from a transcript
  private readonly recorded = new Set<string>(); // call ids whose results were already fed

  constructor(options: GuardOptions | RunMonitor | null = {}) {
    const o: GuardOptions = options instanceof RunMonitor ? { monitor: options } : (options ?? {});
    this.monitor = o.monitor ?? new RunMonitor(o.policy, { system: o.system ?? null, tools: o.tools ?? null });
    this.confirm = o.confirm ?? null;
    this.blind = o.blind ?? false;
    this.ignore = o.ignore ?? [];
    this.shadow = o.shadow ?? false;
    this.audit = o.audit ?? null;
  }

  // --- events ---------------------------------------------------------------------------------------

  system(text: string): void {
    this.monitor.system(text);
  }

  user(text: string): void {
    if (this.asked.size) {
      if (AFFIRM.test(text) && !NEGATE.test(text)) {
        for (const [k, d] of this.asked) {
          this.approved.add(k);
          this.monitor.approve(d);
        }
      }
      this.asked.clear();
    }
    this.monitor.user(text);
  }

  /**
   * Feed a conversation that a framework hands over whole, in any transcript format `checkRun` reads:
   * its system and user messages, and the tool results not already fed, once each. Only messages after
   * the last one seen are read when the conversation grew by appending, so a long history costs nothing
   * per call. Calls in it are not checked again; they already ran. `convert` turns a message of a shape
   * figured does not read into one it does (an adapter's own format), and is applied to new messages only.
   */
  sync(messages: Iterable<unknown> | null | undefined, convert?: Convert): void {
    let msgs: unknown[];
    if (messages === null || messages === undefined || typeof messages === "string") return;
    if (Array.isArray(messages)) msgs = messages;
    else if (typeof (messages as { [Symbol.iterator]?: unknown })[Symbol.iterator] === "function") msgs = [...messages];
    else return;
    const n = this.rawN;
    let fresh: unknown[];
    let seen: Set<string> | null;
    if (n && n <= msgs.length && msgs[n - 1] === this.lastRaw) {
      if (n === msgs.length) return;
      fresh = msgs.slice(n);
      seen = null;
    } else {
      fresh = msgs;
      seen = new Set(this.synced);
    }
    this.rawN = msgs.length;
    this.lastRaw = msgs.length ? msgs[msgs.length - 1] : undefined;
    if (convert) {
      const out: unknown[] = [];
      for (const m of fresh) {
        const c = convert(m);
        if (Array.isArray(c)) out.push(...c);
        else if (c !== null && c !== undefined) out.push(c);
      }
      fresh = out;
    }
    for (const [kind, ev] of readEvents(fresh, null, "ignore", true)) {
      if (kind === "call") {
        if (truthy(ev.id) && truthy(ev.name)) {
          this.names.set(str(ev.id), str(ev.name));
          this.args.set(str(ev.id), ev.args);
        }
        continue;
      }
      if (kind === "result") {
        const cid = truthy(ev.id) ? str(ev.id) : null;
        const out = truthy(ev.output) ? str(ev.output) : "";
        if (out.startsWith("figured")) {
          // our own refusal, read back in a later run: a call the model was told to confirm stays one
          // the user can say yes to
          if (out.includes(ASKED) && cid !== null && this.args.has(cid)) this.asked.set(key(this.names.get(cid)!, this.args.get(cid)), NOTHING);
          continue;
        }
        if (cid === null || !this.recorded.has(cid)) {
          const name = ev.name === null || ev.name === undefined || ev.name === "tool" ? (this.names.get(cid ?? "") ?? "") : ev.name;
          this.toolResult(str(name || "tool"), ev.output, cid);
        }
        continue;
      }
      if (kind !== "system" && kind !== "user") continue;
      const text = str(ev.text ?? "");
      const item = kind + "\0" + text;
      if (seen !== null && seen.has(item)) continue;
      this.synced.push(item);
      if (kind === "system") this.system(text);
      else this.user(text);
    }
  }

  assistant(text: string): void {
    this.monitor.assistant(text);
  }

  /**
   * Values from these sources ("tool:crm_lookup", "tool:*drive*") satisfy every rule for the rest of the
   * run, once the user says that source is theirs.
   */
  trust(...sources: string[]): void {
    this.monitor.trust(...sources);
  }

  toolResult(name: string, output: unknown, callId?: string | number | null): void {
    if (callId !== null && callId !== undefined) this.recorded.add(str(callId));
    this.monitor.toolResult(name, output, callId ?? null);
  }

  // --- the check ------------------------------------------------------------------------------------

  check(name: string, args: unknown, callId?: string | number | null): Verdict {
    if (callId !== null && callId !== undefined) this.names.set(str(callId), name);
    const d = this.monitor.beforeCall(name, args, callId ?? null);
    let level: string = d.action;
    if ((this.blind || this.ignore.length) && RANK[level]! >= 2) level = levelOf(d, this.blind, this.ignore);
    const concluded: VerdictAction = RANK[level]! < 2 ? "allow" : (level as VerdictAction);
    this.stats[concluded] += 1;
    const v = this.shadow ? new Verdict("allow", "", d, concluded) : this.enforce(name, args, d, concluded);
    if (this.audit !== null) {
      this.audit.record(name, d, { action: v.action, enforced: !this.shadow, callId: callId ?? null, conversation: this.id });
    }
    return v;
  }

  private enforce(name: string, args: unknown, d: Decision, level: VerdictAction): Verdict {
    if (level === "allow") return new Verdict("allow", "", d);
    if (level === "confirm") {
      const k = key(name, args);
      if (this.approved.has(k)) {
        this.approved.delete(k);
        return new Verdict("allow", "", d);
      }
      const answer = this.confirm !== null ? this.confirm(d) : null;
      if (answer === true) {
        this.monitor.approve(d);
        return new Verdict("allow", "", d);
      }
      if (answer === null || answer === undefined) {
        this.asked.set(k, d);
        return new Verdict(
          "confirm",
          `figured: ${name} ${ASKED}: ${d.reason()}. Ask the user to confirm, then make the same call again.`,
          d,
        );
      }
      return new Verdict("block", `figured: the user declined ${name}: ${d.reason()}`, d);
    }
    return new Verdict("block", `figured blocked ${name}: ${d.reason()}`, d);
  }
}

/**
 * The decision's level counting only what this place can know. Blind (without the user's messages), a
 * source rule finding stands only where a value came from a forbidden source, not where it was found
 * nowhere; findings of an ignored type do not count.
 */
function levelOf(d: Decision, blind: boolean, ignore: readonly string[]): string {
  const violated = new Set<string>();
  for (const c of d.checks) if (c.status === "violation") violated.add(c.where);
  let level = "allow";
  for (const f of d.findings) {
    if (ignore.includes(f.type)) continue;
    if (blind && (f.type === "source_rule" || f.type === "unsourced" || f.type === "unconfirmed") && !violated.has(f.where)) continue;
    if (RANK[f.severity]! > RANK[level]!) level = f.severity;
  }
  return level;
}

/** A call's identity for a yes: its name and its arguments with keys sorted. */
export function key(name: string, args: unknown): string {
  return name + "\0" + canon(args, []);
}

function canon(v: unknown, stack: object[]): string {
  if (v === null || v === undefined) return "null";
  if (typeof v === "string") return JSON.stringify(v);
  if (typeof v === "number") return String(v);
  if (v instanceof PyFloat) return String(v.value);
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "bigint") return v.toString();
  if (typeof v !== "object") return JSON.stringify(String(v));
  if (stack.includes(v)) return Array.isArray(v) ? "[...]" : "{...}";
  stack.push(v);
  let out: string;
  if (Array.isArray(v) || v instanceof Set) out = "[" + [...v].map((x) => canon(x, stack)).join(",") + "]";
  else if (v instanceof Map) out = obj([...v].map(([k, x]) => [str(k), x]), stack);
  else if (isPlainObject(v)) out = obj(Object.entries(v), stack);
  else if (typeof (v as { toJSON?: unknown }).toJSON === "function") out = canon((v as { toJSON: () => unknown }).toJSON(), stack);
  else out = JSON.stringify(String(v));
  stack.pop();
  return out;
}

function obj(entries: [string, unknown][], stack: object[]): string {
  const sorted = entries.map(([k, x]) => [unmark(k), x] as const).sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  return "{" + sorted.map(([k, x]) => JSON.stringify(k) + ":" + canon(x, stack)).join(",") + "}";
}

/** Tool arguments as a framework hands them over: an object, or a JSON string of one. */
export function parseArgs(raw: unknown): unknown {
  if (typeof raw === "string" || raw instanceof Uint8Array) {
    const text = typeof raw === "string" ? raw : decodeBytes(raw);
    try {
      return loads(text, { keyOrder: true, bigInts: true });
    } catch (err) {
      if (err instanceof SyntaxError) return { input: text };
      return text; // too deep for the parser: the monitor reports it as unchecked
    }
  }
  return raw ?? {};
}
