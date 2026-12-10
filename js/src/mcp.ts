/// <reference types="node" />
/**
 * An MCP stdio proxy that checks every tool call before the server sees it (Node only).
 *
 *     figured-mcp -- npx -y @modelcontextprotocol/server-filesystem ~/notes
 *
 * Put `figured-mcp --` in front of a server's command in your client's MCP config. The proxy starts the
 * server, relays every message unchanged, and inspects two kinds: a `tools/call` request, which it checks
 * before forwarding, and the result, which it records as a source. A refused call never reaches the
 * server; the client gets a tool result with `isError: true` and the reason, which the model reads.
 *
 * A proxy never sees the user's messages, so it checks only what it can know: a value that came out of a
 * tool result where a source rule forbids it (an address read from an email, a URL from a web page) is
 * refused; a value found nowhere may be one the user typed, and passes. A value taken from prose is
 * refused outright; one that was a whole field of a result needs confirmation, which the proxy asks the
 * user for through MCP elicitation when the client supports it, and otherwise refuses with the reason.
 *
 * Proxies started by the same client share what their servers returned (a small log in a private
 * per-user temporary directory), so an address read through one server is caught when the agent passes
 * it to another. `--session` names the group; `--no-share` keeps each proxy to its own server. The log is
 * the Python proxy's, in the same place and format, so Python and Node proxies under one client share it.
 */

import { spawn, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import type { Readable, Writable } from "node:stream";
import type { AuditLog } from "./agents/audit.ts";
import type { AgentPolicy, AgentPolicyOptions, Decision } from "./agents/monitor.ts";
import { Guard, key as callKey } from "./adapters/guard.ts";
import { openAuditLog } from "./node.ts";
import { PyFloat, dumps, isAlnumChar, isPlainObject, loads, repr, str, truthy } from "./py.ts";

const CONFIRM_KEY = "figured_confirm";
/** characters of one result written to the shared log */
export const MAX_SHARED = 200_000;

type Dict = Record<string, any>;

/**
 * Tool results of sibling proxies, as JSON lines appended to one file per session. Each proxy reads only
 * what was appended since it last looked.
 */
export class SharedLog {
  readonly path: string;
  /** this proxy, not just this process */
  readonly me: string;
  private readonly fd: number;
  private rfd: number | null = null;
  private offset = 0;

  constructor(session: string) {
    const root = path.join(os.tmpdir(), `figured-mcp-${typeof process.getuid === "function" ? process.getuid() : "u"}`);
    try {
      fs.mkdirSync(root, { mode: 0o700 });
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code !== "EEXIST") throw err;
    }
    try {
      fs.chmodSync(root, 0o700);
    } catch {
      // not ours to fix
    }
    sweep(root);
    this.path = path.join(root, `${safe(session)}.jsonl`);
    const { O_CREAT, O_APPEND, O_WRONLY } = fs.constants;
    this.fd = fs.openSync(this.path, O_CREAT | O_APPEND | O_WRONLY, 0o600);
    this.me = `${process.pid}-${randomBytes(4).toString("hex")}`;
  }

  append(server: string, tool: string, output: unknown): void {
    const text = typeof output === "string" ? output : dumps(output);
    // as Python writes it: json.dumps, ", " and ": " separators, non-ASCII escaped
    const line = dumps({ pid: this.me, server, tool, output: cut(text, MAX_SHARED) });
    fs.writeSync(this.fd, Buffer.from(line + "\n")); // one write on an O_APPEND file: lines do not mix
  }

  /** Entries other proxies appended since the last call. */
  readNew(): Dict[] {
    const out: Dict[] = [];
    let data: Buffer;
    try {
      this.rfd ??= fs.openSync(this.path, "r");
      const size = fs.fstatSync(this.rfd).size;
      if (size <= this.offset) return out;
      data = Buffer.allocUnsafe(size - this.offset);
      data = data.subarray(0, fs.readSync(this.rfd, data, 0, data.length, this.offset));
    } catch {
      return out;
    }
    const end = data.lastIndexOf(10) + 1; // a line still being written is read next time
    this.offset += end;
    if (!end) return out;
    for (const raw of data.toString("utf8", 0, end).split("\n")) {
      if (!raw) continue;
      let entry: unknown;
      try {
        entry = JSON.parse(raw);
      } catch {
        continue;
      }
      if (isPlainObject(entry) && entry.pid !== this.me) out.push(entry);
    }
    return out;
  }

  close(): void {
    for (const fd of [this.fd, this.rfd]) {
      try {
        if (fd !== null) fs.closeSync(fd);
      } catch {
        // already closed
      }
    }
    this.rfd = null;
  }
}

/** The first `n` characters of `s`, without splitting a surrogate pair. */
function cut(s: string, n: number): string {
  if (s.length <= n) return s;
  const c = s.charCodeAt(n - 1);
  return s.slice(0, c >= 0xd800 && c <= 0xdbff ? n - 1 : n);
}

/** Remove the logs of default sessions whose client process has exited. */
function sweep(root: string): void {
  let names: string[];
  try {
    names = fs.readdirSync(root);
  } catch {
    return;
  }
  for (const f of names) {
    if (!f.startsWith("ppid-") || !f.endsWith(".jsonl")) continue;
    const stem = f.slice(5, -6);
    if (!/^\d+$/.test(stem)) continue;
    try {
      process.kill(Number(stem), 0);
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code !== "ESRCH") continue;
      try {
        fs.unlinkSync(path.join(root, f));
      } catch {
        // gone already
      }
    }
  }
}

/** A session or server name as a file name: letters, digits, "-", "_", "."; at most 80. */
export function safe(name: string): string {
  let out = "";
  let n = 0;
  for (const c of name) {
    if (n++ === 80) break;
    out += isAlnumChar(c) || c === "-" || c === "_" || c === "." ? c : "_";
  }
  return out || "default";
}

export type ConfirmMode = "ask" | "refuse" | "allow";

export interface ProxyOptions {
  policy?: AgentPolicy | AgentPolicyOptions | null;
  /** A call needing confirmation: "ask" (elicitation, else refuse), "refuse", or "allow". */
  confirm?: ConfirmMode;
  share?: SharedLog | null;
  /** This server's name in the shared log (default: the name it gives itself, else the command). */
  name?: string;
  clientIn?: Readable;
  clientOut?: Writable;
  /** Check every call but run it; record what would have happened. */
  shadow?: boolean;
  /** Records every decision. */
  audit?: AuditLog | null;
}

export class Proxy {
  readonly cmd: readonly string[];
  readonly policy: AgentPolicy | AgentPolicyOptions | null;
  readonly confirm: ConfirmMode;
  readonly share: SharedLog | null;
  readonly shadow: boolean;
  readonly audit: AuditLog | null;
  name: string;
  named: boolean;
  readonly cin: Readable;
  readonly cout: Writable;
  guard: Guard | null = null;
  readonly tools = new Map<string, Dict>();
  /** request id -> [method, tool name] */
  readonly pending = new Map<unknown, [string, string]>();
  /** our elicitation id -> the held tools/call request and the decision it asks about */
  readonly elicits = new Map<string, [Dict, Decision]>();
  /** calls sent back as input-required (2026), by tool and arguments -> the decision they asked about */
  readonly asked = new Map<string, Decision>();
  /** the client said it can elicit (2025 initialize) */
  elicitation = false;
  /** the client's last tools/list `_meta`, reused when the proxy re-reads the list after a list_changed notification */
  listMeta: Dict | null = null;
  proc: ChildProcess | null = null;
  private ids = 0;

  constructor(serverCmd: readonly string[], options: ProxyOptions = {}) {
    this.cmd = serverCmd;
    this.policy = options.policy ?? null;
    this.confirm = options.confirm ?? "ask";
    this.share = options.share ?? null;
    this.shadow = options.shadow ?? false;
    this.audit = options.audit ?? null;
    this.name = options.name || path.parse(serverCmd[serverCmd.length - 1] ?? "").name || "server";
    this.named = Boolean(options.name);
    this.cin = options.clientIn ?? process.stdin;
    this.cout = options.clientOut ?? process.stdout;
  }

  // --- plumbing -------------------------------------------------------------------------------------

  /** Start the server and relay until it exits; resolves to its exit code. */
  run(): Promise<number> {
    return new Promise((resolve) => {
      const proc = spawn(this.cmd[0]!, this.cmd.slice(1), { stdio: ["pipe", "pipe", "inherit"] });
      this.proc = proc;
      let timer: ReturnType<typeof setTimeout> | undefined;
      let done = false;
      const finish = (code: number): void => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        stopClient();
        // the server is gone: so is this proxy, even while the client's stdin stays open
        if (this.cin === process.stdin) process.stdin.destroy();
        resolve(code);
      };
      proc.stdin!.on("error", () => {}); // a server that exited: its exit code says why
      this.cout.on("error", () => {});
      proc.on("error", (err) => {
        process.stderr.write(`figured-mcp: cannot run ${this.cmd[0]}: ${err.message}\n`);
        finish(1);
      });
      proc.on("close", (code, signal) => finish(code ?? (signal ? -(os.constants.signals[signal] ?? 1) : 1)));
      lines(proc.stdout!, (line) => this.fromServer(line));
      const stopClient = lines(this.cin, (line) => this.fromClient(line), () => {
        proc.stdin!.end();
        timer = setTimeout(() => proc.kill("SIGTERM"), 5000);
      });
    });
  }

  toClient(msg: unknown): void {
    this.cout.write(Buffer.isBuffer(msg) ? msg : dump(msg) + "\n");
  }

  toServer(msg: unknown): void {
    this.proc!.stdin!.write(Buffer.isBuffer(msg) ? msg : dump(msg) + "\n");
  }

  // --- client -> server -----------------------------------------------------------------------------

  fromClient(line: Buffer | string): void {
    const raw = typeof line === "string" ? Buffer.from(line) : line;
    let msg: unknown;
    try {
      // as Python reads it: integers past 2^53 kept exact, 1.0 still a float
      msg = loads(raw.toString("utf8"), { bigInts: true });
    } catch {
      this.toServer(raw); // not ours to judge; the server will answer it
      return;
    }
    if (Array.isArray(msg)) {
      // a JSON-RPC batch: check each call in it
      const keep = msg.filter((m) => !(isPlainObject(m) && this.clientMessage(m, true)));
      if (keep.length) this.toServer(keep);
      return;
    }
    if (!(isPlainObject(msg) && this.clientMessage(msg))) this.toServer(raw);
  }

  /** Handle one message from the client; true when it was answered here and must not be forwarded. */
  private clientMessage(msg: Dict, batch = false): boolean {
    const method = msg.method;
    const mid = msg.id;
    if ((method === null || method === undefined) && typeof mid === "string" && this.elicits.has(mid)) {
      this.elicited(mid, msg);
      return true;
    }
    if (method === "initialize") {
      const caps = paramsOf(msg).capabilities || {};
      this.elicitation = isPlainObject(caps) && "elicitation" in caps;
    }
    if (method === "tools/list") {
      const meta = paramsOf(msg)._meta;
      if (isPlainObject(meta)) this.listMeta = Object.fromEntries(Object.entries(meta).filter(([k]) => k !== "progressToken"));
    }
    if (mid !== null && mid !== undefined && (method === "tools/list" || method === "tools/call")) {
      const tool = method === "tools/call" ? str(paramsOf(msg).name || "") : "";
      this.pending.set(idKey(mid), [method, tool]);
    }
    if (method !== "tools/call" || mid === null || mid === undefined) return false;
    const responses = paramsOf(msg).inputResponses;
    if (isPlainObject(responses) && CONFIRM_KEY in responses) return this.modernAnswer(msg, responses);
    return this.check(msg, batch);
  }

  private check(msg: Dict, batch: boolean): boolean {
    const params = paramsOf(msg);
    const name = str(params.name || "");
    const v = this.guardFor().check(name, truthy(params.arguments) ? params.arguments : {}, str(msg.id));
    if (v.allowed) return false;
    if (v.action === "confirm" && this.confirm === "allow") return false;
    if (v.action === "confirm" && this.confirm === "ask" && !batch) {
      const question = `${name} wants to run with a value the user has not given: ${v.decision.reason()}. Run it?`;
      if (modern(params)) {
        this.refusePending(msg);
        this.asked.set(callKey(name, truthy(params.arguments) ? params.arguments : {}), v.decision);
        this.toClient(inputRequired(msg.id, question));
        return true;
      }
      if (this.elicitation) {
        const eid = `figured-${++this.ids}`;
        this.elicits.set(eid, [msg, v.decision]);
        this.toClient({ jsonrpc: "2.0", id: eid, method: "elicitation/create", params: elicitation(question) });
        return true;
      }
    }
    let message = v.message;
    if (v.action === "confirm") {
      message = `figured: ${name} needs the user's confirmation, and this client cannot ask for it: ${v.decision.reason()}`;
    }
    this.refuse(msg, message);
    return true;
  }

  private elicited(eid: string, reply: Dict): void {
    const [held, decision] = this.elicits.get(eid)!;
    this.elicits.delete(eid);
    if (accepted(reply.result)) {
      this.approve(decision);
      this.toServer(held);
    } else this.refuse(held, `figured: the user declined ${str(paramsOf(held).name)}`);
  }

  /** A retried call carrying the user's answer to our confirmation (2026 input-required flow). */
  private modernAnswer(msg: Dict, responses: Dict): boolean {
    const params: Dict = { ...paramsOf(msg) };
    const k = callKey(str(params.name || ""), truthy(params.arguments) ? params.arguments : {});
    const decision = this.asked.get(k);
    this.asked.delete(k);
    if (!accepted(responses[CONFIRM_KEY])) {
      this.refuse(msg, `figured: the user declined ${str(params.name)}`);
      return true;
    }
    if (decision !== undefined) this.approve(decision);
    const rest: Dict = {};
    for (const [k, v] of Object.entries(responses)) if (k !== CONFIRM_KEY) rest[k] = v;
    if (Object.keys(rest).length) params.inputResponses = rest;
    else {
      delete params.inputResponses;
      delete params.requestState;
    }
    this.toServer({ ...msg, params });
    return true;
  }

  /** The user said yes: the values asked about count as theirs for the rest of the session. */
  private approve(decision: Decision): void {
    this.guardFor().monitor.approve(decision);
  }

  private refuse(msg: Dict, text: string): void {
    this.refusePending(msg);
    let result: Dict = { content: [{ type: "text", text }], isError: true };
    const meta = paramsOf(msg)._meta;
    if (isPlainObject(meta) && "io.modelcontextprotocol/protocolVersion" in meta) {
      result = { resultType: "complete", ...result }; // required from the 2026 revision on
    }
    this.toClient({ jsonrpc: "2.0", id: msg.id ?? null, result });
  }

  private refusePending(msg: Dict): void {
    this.pending.delete(idKey(msg.id));
  }

  private guardFor(): Guard {
    // tools the server listed, for their annotations; unknown tools are the server's to reject
    this.guard ??= new Guard({
      policy: this.policy,
      tools: [...this.tools.values()],
      blind: true,
      ignore: ["unknown_tool"],
      shadow: this.shadow,
      audit: this.audit,
    });
    if (this.share !== null) for (const e of this.share.readNew()) this.guard.toolResult(`${str(e.server)}.${str(e.tool)}`, e.output);
    return this.guard;
  }

  // --- server -> client -----------------------------------------------------------------------------

  fromServer(line: Buffer | string): void {
    const raw = typeof line === "string" ? Buffer.from(line) : line;
    let msg: unknown;
    try {
      msg = JSON.parse(raw.toString("utf8"));
    } catch {
      this.toClient(raw);
      return;
    }
    const ours: unknown[] = []; // answers to the proxy's own requests, which the client never asked for
    for (const m of Array.isArray(msg) ? msg : [msg]) {
      if (isPlainObject(m) && !("method" in m) && m.id !== null && m.id !== undefined) {
        if (this.serverResponse(m)) ours.push(m);
      } else if (isPlainObject(m) && m.method === LIST_CHANGED) {
        this.relist(); // the 2025 notification, or the same method on a 2026 subscriptions/listen stream
      }
    }
    if (!ours.length) this.toClient(raw);
    else if (Array.isArray(msg) && ours.length < msg.length) this.toClient(msg.filter((m) => !ours.includes(m)));
  }

  /** Re-read tools/list from the server, so a description changed mid-session reaches tool_changed. */
  private relist(cursor: string | null = null): void {
    const mid = `${RELIST}${++this.ids}`;
    const params: Dict = {};
    if (this.listMeta && Object.keys(this.listMeta).length) params._meta = { ...this.listMeta };
    if (cursor) params.cursor = cursor;
    this.pending.set(mid, ["relist", ""]);
    this.toServer({ jsonrpc: "2.0", id: mid, method: "tools/list", params });
  }

  /** Read a server's answer; true when it answers the proxy's own request. */
  private serverResponse(msg: Dict): boolean {
    const k = idKey(msg.id);
    const entry = this.pending.get(k);
    this.pending.delete(k);
    const ours = entry !== undefined && entry[0] === "relist";
    const result = msg.result;
    if (!isPlainObject(result)) return ours;
    if (!this.named) {
      // name this server as it names itself, for the shared log
      const meta = isPlainObject(result._meta) ? result._meta : {};
      const info = result.serverInfo || meta["io.modelcontextprotocol/serverInfo"];
      if (isPlainObject(info) && truthy(info.name)) {
        this.name = safe(str(info.name));
        this.named = true;
      }
    }
    if (entry === undefined) return ours;
    const [method, tool] = entry;
    if (method === "tools/list" || method === "relist") {
      const listed = (Array.isArray(result.tools) ? result.tools : []).filter((t): t is Dict => isPlainObject(t) && truthy(t.name));
      if (this.guard === null && listed.some((t) => { const old = this.tools.get(str(t.name)); return old !== undefined && old.description !== t.description; })) {
        this.guardFor(); // built from the descriptions first listed, so the change shows
      }
      // a description that differs from the one recorded is a rug pull: tool_changed
      if (this.guard !== null) this.guard.monitor.describeTools(listed);
      for (const t of listed) this.tools.set(str(t.name), t);
      const cursor = result.nextCursor;
      if (ours && typeof cursor === "string" && cursor) this.relist(cursor);
    } else if (method === "tools/call" && (result.resultType ?? "complete") === "complete") {
      const output = resultPayload(result);
      this.guardFor().toolResult(tool, output, str(msg.id));
      if (this.share !== null) this.share.append(this.name, tool, output);
    }
    return ours;
  }
}

const LIST_CHANGED = "notifications/tools/list_changed";
const RELIST = "figured-list-";

function paramsOf(msg: Dict): Dict {
  return isPlainObject(msg.params) ? msg.params : {};
}

/** A request id as a map key: the same whichever way its JSON was parsed. */
function idKey(id: unknown): unknown {
  if (id instanceof PyFloat) return id.value;
  if (typeof id === "bigint") return Number(id);
  return id;
}

/** Each line of a stream, with its newline, as it arrives; returns a function that stops listening. */
function lines(stream: Readable, onLine: (line: Buffer) => void, onEnd?: () => void): () => void {
  let rest: Buffer | null = null;
  const onData = (chunk: Buffer | string): void => {
    let buf = typeof chunk === "string" ? Buffer.from(chunk) : chunk;
    if (rest !== null) {
      buf = Buffer.concat([rest, buf]);
      rest = null;
    }
    let start = 0;
    let i: number;
    while ((i = buf.indexOf(10, start)) !== -1) {
      onLine(buf.subarray(start, i + 1));
      start = i + 1;
    }
    if (start < buf.length) rest = buf.subarray(start);
  };
  const onClose = (): void => {
    if (rest !== null && rest.length) {
      const last = rest;
      rest = null;
      onLine(last);
    }
    onEnd?.();
  };
  stream.on("data", onData);
  stream.once("end", onClose);
  return () => {
    stream.off("data", onData);
    stream.off("end", onClose);
  };
}

const rawJSON = (JSON as unknown as { rawJSON(text: string): unknown }).rawJSON;

/** JSON as Python's json.dumps(separators=(",", ":")) writes it: exact big integers, 1.0 as 1.0. */
export function dump(msg: unknown): string {
  return JSON.stringify(msg, function (this: Dict, k: string, v: unknown) {
    const orig = this[k];
    if (orig instanceof PyFloat && Number.isFinite(orig.value)) return rawJSON(repr(orig.value));
    if (typeof v === "bigint") return rawJSON(v.toString());
    return v;
  });
}

function modern(params: Dict): boolean {
  const meta = params._meta;
  if (!isPlainObject(meta) || !("io.modelcontextprotocol/clientCapabilities" in meta)) return false;
  const caps = meta["io.modelcontextprotocol/clientCapabilities"] || {};
  return isPlainObject(caps) && isPlainObject(caps.elicitation);
}

function elicitation(question: string): Dict {
  return {
    mode: "form",
    message: question,
    requestedSchema: {
      type: "object",
      properties: { confirm: { type: "boolean", title: "Run this call", default: false } },
      required: ["confirm"],
    },
  };
}

function inputRequired(mid: unknown, question: string): Dict {
  return {
    jsonrpc: "2.0",
    id: mid,
    result: {
      resultType: "input_required",
      inputRequests: { [CONFIRM_KEY]: { method: "elicitation/create", params: elicitation(question) } },
      requestState: "figured",
    },
  };
}

function accepted(answer: unknown): boolean {
  if (!isPlainObject(answer)) return false;
  const content = answer.content || {};
  return answer.action === "accept" && isPlainObject(content) && content.confirm === true;
}

/**
 * What a tool returned, as the model reads it: the text blocks, else the structured content. (A server
 * that returns structured content also sends it serialized as text; some wrap a plain return value as
 * {"result": ...}, which would hide its fields.)
 */
function resultPayload(result: Dict): unknown {
  const texts: string[] = [];
  for (const c of Array.isArray(result.content) ? result.content : []) {
    if (isPlainObject(c) && c.type === "text" && typeof c.text === "string") texts.push(c.text);
  }
  const text = texts.join("\n");
  if (text || result.structuredContent === null || result.structuredContent === undefined) return text;
  return result.structuredContent;
}

// --- command line -----------------------------------------------------------------------------------

const USAGE =
  "usage: figured-mcp [-h] [--confirm {ask,refuse,allow}] [--session SESSION] [--no-share] [--name NAME] [--shadow] [--audit PATH] [--redact] -- command ...";
const HELP = `${USAGE}

Check MCP tool calls before the server runs them.

options:
  -h, --help            show this help message and exit
  --confirm {ask,refuse,allow}
                        a call needing confirmation: ask the user through the client (default), refuse
                        it, or run it
  --session SESSION     name shared by proxies that see one conversation
  --no-share            do not share tool results with sibling proxies
  --name NAME           this server's name in messages (default: the command)
  --shadow              check every call but run it; record what would happen
  --audit PATH          append every decision to PATH as JSON lines
  --redact              in the audit log, hash the values instead of writing them
`;

export class UsageError extends Error {}

export interface Args {
  confirm: ConfirmMode;
  session: string | null;
  noShare: boolean;
  name: string;
  shadow: boolean;
  audit: string | null;
  redact: boolean;
  command: string[];
  help: boolean;
}

/**
 * The proxy's own options before "--", and the server command after it. Without "--", argv is the
 * command, unless it starts with an option ("figured-mcp --help"), when it is all options.
 */
export function parseArgs(argv: readonly string[]): Args {
  const i = argv.indexOf("--");
  const optionsOnly = i === -1 && (argv[0] ?? "").startsWith("-");
  const own = i === -1 ? (optionsOnly ? [...argv] : []) : argv.slice(0, i);
  const command = i === -1 ? (optionsOnly ? [] : [...argv]) : argv.slice(i + 1);
  const a: Args = { confirm: "ask", session: null, noShare: false, name: "", shadow: false, audit: null, redact: false, command, help: false };
  const unknown: string[] = [];
  for (let j = 0; j < own.length; j++) {
    const arg = own[j]!;
    const eq = arg.startsWith("--") ? arg.indexOf("=") : -1;
    const flag = eq === -1 ? arg : arg.slice(0, eq);
    const value = (): string => {
      if (eq !== -1) return arg.slice(eq + 1);
      const next = own[j + 1];
      if (next === undefined || next.startsWith("-")) throw new UsageError(`argument ${flag}: expected one argument`);
      j++;
      return next;
    };
    if (flag === "-h" || flag === "--help") a.help = true;
    else if (flag === "--no-share" && eq === -1) a.noShare = true;
    else if (flag === "--shadow" && eq === -1) a.shadow = true;
    else if (flag === "--redact" && eq === -1) a.redact = true;
    else if (flag === "--audit") a.audit = value();
    else if (flag === "--session") a.session = value();
    else if (flag === "--name") a.name = value();
    else if (flag === "--confirm") {
      const v = value();
      if (v !== "ask" && v !== "refuse" && v !== "allow") {
        throw new UsageError(`argument --confirm: invalid choice: '${v}' (choose from 'ask', 'refuse', 'allow')`);
      }
      a.confirm = v;
    } else unknown.push(arg);
  }
  if (a.help) return a;
  if (unknown.length) throw new UsageError(`unrecognized arguments: ${unknown.join(" ")}`);
  if (!command.length) throw new UsageError("give the server command after --");
  return a;
}

/** Run the proxy from command-line arguments; resolves to the exit code. */
export async function main(argv: readonly string[] = process.argv.slice(2)): Promise<number> {
  let a: Args;
  try {
    a = parseArgs(argv);
  } catch (err) {
    if (!(err instanceof UsageError)) throw err;
    process.stderr.write(`${USAGE}\nfigured-mcp: error: ${err.message}\n`);
    return 2;
  }
  if (a.help) {
    process.stdout.write(HELP);
    return 0;
  }
  const share = a.noShare ? null : new SharedLog(a.session ?? `ppid-${process.ppid}`);
  const audit = a.audit ? openAuditLog(a.audit, { redact: a.redact }) : null;
  try {
    return await new Proxy(a.command, { confirm: a.confirm, share, name: a.name, shadow: a.shadow, audit }).run();
  } finally {
    audit?.close();
  }
}
