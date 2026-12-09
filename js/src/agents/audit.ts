/**
 * An audit trail of every decision: which value came from which source, under which rule, and what
 * happened to the call. One JSON object per line, so any log pipeline can read it.
 *
 *     import { AuditLog } from "@nisheshshukla/figured/agents";
 *     const log = new AuditLog((entry) => myLogger.info(entry), { redact: true });
 *     const guard = new Guard({ audit: log });                   // adapters and the MCP proxy (--audit PATH)
 *     log.record("send_email", monitor.beforeCall("send_email", args));   // or by hand
 *
 *     import { openAuditLog } from "@nisheshshukla/figured/node";               // a file, appended, created 0600 (Node only)
 *     const fileLog = openAuditLog("figured-audit.jsonl", { redact: true });
 *
 * Each line (format version 1, the same as the Python package's):
 *
 *     {"figured": 1, "ts": "2026-12-08T10:00:00.000Z", "run": "...", "conversation": "...", "seq": 3,
 *      "tool": "send_email", "call_id": "c1", "decision": "confirm", "action": "confirm", "enforced": true,
 *      "checks": [{"where": "send_email.to", "value": "...", "kind": "email", "status": "violation",
 *                  "source": "tool:read_inbox@4", "how": "exact", ...}],
 *      "findings": [{"type": "source_rule", "severity": "confirm", "where": "send_email.to", ...}]}
 *
 * `run` names the log (one per process unless given); `conversation` is the Guard that made the
 * decision, one per conversation in the adapters, so entries of concurrent runs can be told apart.
 * `decision` is what figured concluded; `action` is what happened to the call (after a person's yes, a
 * confirm callback, or shadow mode); `enforced` is false in shadow mode. With `redact: true` every
 * checked value is replaced by "sha256:" and the first 16 hex digits of its SHA-256, in checks and in
 * messages alike, so the log shows provenance without holding the addresses and amounts themselves.
 *
 * This module imports nothing from Node, so it runs in browsers and edge runtimes too: the hash is a
 * small pure-JavaScript SHA-256. Writing to a file path is Node only and lives in "@nisheshshukla/figured/node".
 */

import { dumps, re, str } from "../py.ts";
import { sha256Hex, utf8 } from "../sha256.ts";
import type { Action, Decision, FindingDict, ValueCheckDict } from "./monitor.ts";
import { extractTextValues } from "./values.ts";

export const FORMAT = 1;
const DIGITS = re(String.raw`(?<![\w:])\d{5,}(?!\w)`, "g");

export interface AuditEntry {
  figured: number;
  ts: string;
  run: string;
  conversation: string | null;
  seq: number;
  tool: string;
  call_id: string | null;
  decision: Action;
  action: string;
  enforced: boolean;
  checks: ValueCheckDict[];
  findings: FindingDict[];
}

/** Anything with a write(text) method: a Node stream, a file sink from "@nisheshshukla/figured/node", a buffer. */
export interface AuditWriter {
  write(text: string): unknown;
  close?(): unknown;
}

export type AuditSink = AuditWriter | ((entry: AuditEntry) => void);

export interface AuditLogOptions {
  /** Replace every checked value with "sha256:" and 16 hex digits of its hash. */
  redact?: boolean;
  /** The log's name in every entry; a random one by default. */
  run?: string | null;
  /** close() also closes the sink (with its close() method); for sinks the log was opened with. */
  ownsSink?: boolean;
}

export interface RecordOptions {
  /** What happened to the call; the decision's action by default. */
  action?: string | null;
  /** False in shadow mode, where the call ran whatever the decision. */
  enforced?: boolean;
  callId?: string | number | null;
  /** The conversation (Guard) the decision belongs to. */
  conversation?: string | null;
}

/** "sha256:" and the first 16 hex digits of the SHA-256 of `String(value)` as Python prints it. */
export function redactValue(value: unknown): string {
  return "sha256:" + sha256Hex(utf8(str(value))).slice(0, 16);
}

/** 32 random lowercase hex digits, as Python's uuid.uuid4().hex. */
export function randomHex(): string {
  const c = (globalThis as { crypto?: { randomUUID?: () => string; getRandomValues?: (a: Uint8Array) => Uint8Array } }).crypto;
  if (c?.randomUUID) return c.randomUUID().replace(/-/g, "");
  const bytes = new Uint8Array(16);
  if (c?.getRandomValues) c.getRandomValues(bytes);
  else for (let i = 0; i < 16; i++) bytes[i] = Math.floor(Math.random() * 256);
  bytes[6] = (bytes[6]! & 0x0f) | 0x40; // version 4
  bytes[8] = (bytes[8]! & 0x3f) | 0x80; // RFC 4122 variant
  let hex = "";
  for (const b of bytes) hex += b.toString(16).padStart(2, "0");
  return hex;
}

/** Python's len(): code points, not UTF-16 units. */
function cpLen(s: string): number {
  let n = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c < 0xd800 || c > 0xdbff || i + 1 >= s.length) n++;
    else {
      const d = s.charCodeAt(i + 1);
      n++;
      if (d >= 0xdc00 && d <= 0xdfff) i++;
    }
  }
  return n;
}

/**
 * Writes one entry per decision to a callback that receives each entry as an object, or to anything
 * with a write() method (a Node stream; `openAuditLog(path)` from "@nisheshshukla/figured/node" for a file).
 */
export class AuditLog {
  readonly redact: boolean;
  readonly run: string;
  private seq = 0;
  private emit: ((entry: AuditEntry) => void) | null;
  private readonly sink: AuditSink;
  private readonly owns: boolean;

  constructor(sink: AuditSink, options: AuditLogOptions = {}) {
    this.redact = options.redact ?? false;
    this.run = options.run || randomHex();
    this.sink = sink;
    this.owns = options.ownsSink ?? false;
    if (typeof sink === "function") this.emit = sink;
    else if (sink !== null && typeof sink === "object" && typeof sink.write === "function") {
      this.emit = (entry) => void sink.write(dumps(entry, false) + "\n");
    } else if (typeof sink === "string") {
      throw new TypeError('AuditLog takes a callback or a writer; for a file path use openAuditLog(path) from "@nisheshshukla/figured/node"');
    } else throw new TypeError("AuditLog takes a callback (entry) => void or an object with a write(text) method");
  }

  /** Record one decision; returns the entry written. */
  record(tool: string, decision: Decision, options: RecordOptions = {}): AuditEntry {
    const checks = decision.checks.map((c) => c.toDict());
    const findings = decision.findings.map((f) => f.toDict());
    if (this.redact) redactEntry(decision, checks, findings);
    this.seq += 1;
    const callId = options.callId;
    const entry: AuditEntry = {
      figured: FORMAT,
      ts: new Date().toISOString(),
      run: this.run,
      conversation: options.conversation ?? null,
      seq: this.seq,
      tool,
      call_id: callId === null || callId === undefined ? null : str(callId),
      decision: decision.action,
      action: options.action ?? decision.action,
      enforced: options.enforced ?? true,
      checks,
      findings,
    };
    if (this.emit === null) throw new Error("the audit log is closed");
    this.emit(entry);
    return entry;
  }

  /** Stop writing; closes the sink only when the log owns it (openAuditLog). */
  close(): void {
    if (this.owns && this.emit !== null && typeof this.sink === "object") this.sink.close?.();
    if (this.owns) this.emit = null;
  }
}

function redactEntry(decision: Decision, checks: ValueCheckDict[], findings: FindingDict[]): void {
  // keyed by the value as Python prints it, so 150.0 read from JSON hashes as Python hashes it
  const secrets = new Map<string, string>();
  decision.checks.forEach((c, k) => {
    if (c.value === null || c.value === undefined) return;
    const s = str(c.value);
    let h = secrets.get(s);
    if (h === undefined) secrets.set(s, (h = redactValue(s)));
    checks[k]!.value = h;
  });
  // longest first, so a value inside another is not left half replaced
  const order = [...secrets.keys()].sort((a, b) => cpLen(b) - cpLen(a));
  const keep = new Set<string>();
  for (const c of checks) keep.add(c.where);
  for (const f of findings) keep.add(f.where);
  for (const f of findings) {
    let msg = f.message;
    for (const v of order) if (v && msg.includes(v)) msg = msg.split(v).join(secrets.get(v)!);
    // values a message lists that were not checked (the other IDs of the same shape, the other entries
    // of a result) go too
    const found = extractTextValues(msg, 200);
    for (let k = found.length - 1; k >= 0; k--) {
      const tv = found[k]!;
      const lit = tv.literal;
      if (
        keep.has(lit) ||
        lit.startsWith("sha256") ||
        msg.startsWith("sha256:", tv.start) ||
        msg.slice(Math.max(0, tv.start - 7), tv.start) === "sha256:"
      ) continue;
      msg = msg.slice(0, tv.start) + redactValue(lit) + msg.slice(tv.start + lit.length);
    }
    f.message = msg.replace(DIGITS, (m) => redactValue(m));
  }
}
