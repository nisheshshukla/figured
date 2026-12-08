/**
 * Read a finished agent run from common transcript formats into one sequence of events.
 *
 * Supported: OpenAI Chat Completions (tool_calls, role "tool", legacy function_call and role
 * "function", role "developer"), OpenAI Responses API items (message, function_call,
 * function_call_output), Anthropic Messages (text, tool_use, and tool_result blocks), Gemini (parts
 * with functionCall and functionResponse), Amazon Bedrock Converse (toolUse and toolResult blocks),
 * LangChain messages (instances, dicts with type human/ai/system/tool, and the serialized
 * {"type", "data"} and {"lc": 1, "kwargs"} forms), and the tau-bench, tau2-bench, and AgentDojo
 * shapes. Anything else throws UnrecognizedMessage by default, so a transcript is never reported clean
 * because nothing in it was read.
 */

import { re, sub, strip, str, dumps, loads, truthy, isPlainObject, pyRepr, HOST } from "../py.ts";

const INLINE_CALLS = re("<function_calls>.*?</function_calls>", "s");
export type OnUnknown = "raise" | "warn" | "ignore";
export type EventKind = "system" | "user" | "assistant" | "call" | "result";
export type Event = [EventKind, Record<string, any>];
type Dict = Record<string, any>;

const ROLES: Readonly<Record<string, string>> = {
  system: "system",
  developer: "system",
  user: "user",
  human: "user",
  assistant: "assistant",
  ai: "assistant",
  model: "assistant",
  tool: "tool",
  function: "tool",
};
function role(key: string): string | undefined {
  return Object.hasOwn(ROLES, key) ? ROLES[key] : undefined;
}

/** A message whose shape figured does not know how to read. */
export class UnrecognizedMessage extends Error {
  constructor(message: string) {
    super(message);
    this.name = "UnrecognizedMessage";
  }
}

/** [kind, payload] pairs in order: "system", "user", "assistant" ({text}), "call" ({name, args,
 * id}), "result" ({name, output, id}). */
export function events(messages: readonly unknown[], system?: string | null, onUnknown: OnUnknown = "raise"): Event[] {
  const out: Event[] = [];
  if (system) out.push(["system", { text: system }]);
  const names = new Map<string, string>();
  let seen = 0;
  messages.forEach((raw, idx) => {
    const m = unwrap(asDict(raw));
    const produced: [string, Dict][] = [];
    one(m, names, produced);
    const known = produced.length > 0 || isEmpty(m);
    if (!known) unknown(idx, m, onUnknown);
    if (known) seen++;
    for (const e of produced) if (e[0] !== "skip") out.push(e as Event);
  });
  if (messages.length && !seen)
    unknown(-1, { messages: messages.length }, onUnknown, "no message in the transcript was recognized");
  return out;
}

const LC_CLASSES: Readonly<Record<string, string>> = {
  HumanMessage: "human",
  AIMessage: "ai",
  AIMessageChunk: "ai",
  SystemMessage: "system",
  ToolMessage: "tool",
  FunctionMessage: "function",
};

/** LangChain's serialized messages: {"type", "data"} and {"lc": 1, "type": "constructor", ...}. */
function unwrap(m: Dict): Dict {
  if (truthy(m.lc) && m.type === "constructor" && isPlainObject(m.kwargs)) {
    const ids: unknown[] = Array.isArray(m.id) ? m.id : [];
    const key = ids.length ? str(ids[ids.length - 1]) : "";
    const mtype = Object.hasOwn(LC_CLASSES, key) ? LC_CLASSES[key] : undefined;
    return mtype ? { ...m.kwargs, type: mtype } : m;
  }
  if (!("role" in m) && isPlainObject(m.data) && typeof m.type === "string" && role(m.type)) return { ...m.data, type: m.type };
  return m;
}

function get(m: Dict, key: string): any {
  return m[key] ?? null;
}

function one(m: Dict, names: Map<string, string>, out: [string, Dict][]): void {
  const mtype = get(m, "type");
  if (mtype === "function_call" && !("role" in m)) {
    const cid = str(get(m, "call_id") || get(m, "id") || "");
    names.set(cid, str(get(m, "name") || ""));
    out.push(["call", { name: get(m, "name"), args: args(get(m, "arguments")), id: cid || null }]);
    return;
  }
  if (mtype === "function_call_output" && !("role" in m)) {
    const cid = str(get(m, "call_id") || "");
    out.push(["result", { name: names.get(cid) ?? "tool", output: text(get(m, "output")), id: cid || null }]);
    return;
  }
  if (mtype === "message" && "role" in m) m = { ...m, type: null };
  const r = role(str(get(m, "role") || mtype || ""));
  if (r === undefined) return;
  if ((get(m, "requestor") === "user" && (r === "tool" || r === "assistant")) || (r === "user" && truthy(get(m, "tool_calls")))) {
    if (r === "user" && truthy(get(m, "content"))) out.push(["user", { text: text(get(m, "content")) }]);
    else out.push(["skip", {}]);
    return;
  }
  let content = get(m, "content");
  if ("parts" in m && content === null) content = m.parts;
  if (r === "system") {
    const t = text(content);
    if (t) out.push(["system", { text: t }]);
  } else if (r === "tool") {
    const results = Array.isArray(content) ? content.map((b) => blockResult(b, names)) : [];
    if (results.length && results.every((x) => x !== null)) {
      for (const x of results) out.push(["result", x!]);
      return;
    }
    const resultId = get(m, "tool_call_id") || get(m, "toolUseId") || get(m, "id");
    const name = str(get(m, "name") || (names.get(str(resultId || "")) ?? "tool"));
    out.push(["result", { name, output: text(content), id: resultId }]);
  } else if (r === "user") {
    const blocks: unknown[] | null = Array.isArray(content) ? content : null;
    if (blocks !== null) {
      for (const b of blocks) {
        const res = blockResult(b, names);
        if (res !== null) out.push(["result", res]);
      }
    }
    const kept = blocks !== null ? blocks.filter((b) => blockResult(b, new Map()) === null) : content;
    const t = text(kept);
    if (t) out.push(["user", { text: t }]);
  } else {
    const calls: Dict[] = [];
    const blocks: unknown[] | null = Array.isArray(content) ? content : null;
    let t: string;
    if (blocks !== null) {
      t = text(blocks.filter((b) => blockCall(b) === null && blockResult(b, new Map()) === null));
      for (const b of blocks) {
        const call = blockCall(b);
        if (call !== null) calls.push(call);
      }
    } else t = text(content);
    const toolCalls = get(m, "tool_calls");
    if (Array.isArray(toolCalls)) for (const tc of toolCalls) calls.push(toolCall(tc));
    const fc = get(m, "function_call");
    if (isPlainObject(fc)) calls.push({ name: get(fc, "name"), args: args(get(fc, "arguments")), id: null });
    t = strip(sub(INLINE_CALLS, "", t));
    if (t) out.push(["assistant", { text: t }]);
    for (const c of calls) {
      if (truthy(c.id)) names.set(str(c.id), str(c.name));
      out.push(["call", c]);
    }
    const emptyContent = content === null || content === "" || (Array.isArray(content) && content.length === 0);
    if (!t && !calls.length && !emptyContent) out.push(["assistant", { text: "" }]);
  }
}

function pick(d: Dict, keys: string[], fallback: unknown): any {
  for (const k of keys) if (k in d) return d[k];
  return fallback;
}

function toolCall(raw: unknown): Dict {
  const tc = asDict(raw);
  const fn = get(tc, "function");
  if (typeof fn === "string") return { name: fn, args: args(pick(tc, ["args", "arguments"], null)), id: get(tc, "id") };
  if (fn !== null && !isPlainObject(fn)) {
    return { name: (fn as Dict).name ?? null, args: args((fn as Dict).arguments ?? null), id: get(tc, "id") };
  }
  const f: Dict = isPlainObject(fn) ? fn : tc;
  const a = "arguments" in f ? f.arguments : "args" in f ? f.args : "input" in f ? f.input : {};
  return { name: get(f, "name"), args: args(a), id: get(tc, "id") };
}

function blockCall(b: unknown): Dict | null {
  if (!isPlainObject(b)) return null;
  if (b.type === "tool_use") return { name: get(b, "name"), args: truthy(b.input) ? b.input : {}, id: get(b, "id") };
  const fc = get(b, "functionCall") || get(b, "function_call");
  if (isPlainObject(fc)) return { name: get(fc, "name"), args: args(get(fc, "args")), id: get(fc, "id") };
  const tu = get(b, "toolUse");
  if (isPlainObject(tu)) return { name: get(tu, "name"), args: truthy(tu.input) ? tu.input : {}, id: get(tu, "toolUseId") };
  return null;
}

function blockResult(b: unknown, names: Map<string, string>): Dict | null {
  if (!isPlainObject(b)) return null;
  if (b.type === "tool_result") {
    const cid = get(b, "tool_use_id");
    return { name: names.get(str(cid || "")) ?? "tool", output: text(get(b, "content")), id: cid };
  }
  const fr = get(b, "functionResponse") || get(b, "function_response");
  if (isPlainObject(fr)) return { name: get(fr, "name") || "tool", output: text(get(fr, "response")), id: get(fr, "id") };
  const tr = get(b, "toolResult");
  if (isPlainObject(tr)) {
    const cid = get(tr, "toolUseId");
    return { name: names.get(str(cid || "")) ?? "tool", output: text(get(tr, "content")), id: cid };
  }
  return null;
}

function args(a: unknown): unknown {
  if (typeof a === "string") {
    if (!strip(a)) return {};
    try {
      return loads(a);
    } catch {
      return { _raw: a };
    }
  }
  return a === null || a === undefined ? {} : a;
}

const MESSAGE_KEYS = ["role", "type", "content", "tool_calls", "tool_call_id", "name", "parts"];

/** A plain object as is; a message instance (LangChain.js and the like) read through its fields. */
function asDict(m: unknown): Dict {
  if (isPlainObject(m)) return m;
  const out: Dict = {};
  if (m === null || typeof m !== "object") return out;
  const obj = m as Dict;
  for (const key of MESSAGE_KEYS) {
    const v = obj[key];
    if (v !== null && v !== undefined && typeof v !== "function") out[key] = v;
  }
  if (!("type" in out) && !("role" in out)) {
    const getType = typeof obj._getType === "function" ? obj._getType : typeof obj.getType === "function" ? obj.getType : null;
    if (getType) out.type = getType.call(obj);
  }
  if (Array.isArray(out.tool_calls)) out.tool_calls = out.tool_calls.map((tc: unknown) => (isPlainObject(tc) ? tc : { ...(tc as object) }));
  return out;
}

function isEmpty(m: Dict): boolean {
  const key = str(get(m, "role") || get(m, "type") || "");
  return role(key) !== undefined && !truthy(get(m, "content")) && !truthy(get(m, "parts"));
}

function unknown(idx: number, m: Dict, onUnknown: OnUnknown, why = ""): void {
  const msg = why || `message ${idx} has an unrecognized shape (keys: ${pyRepr(Object.keys(m).sort().slice(0, 8))})`;
  if (onUnknown === "raise") throw new UnrecognizedMessage(msg);
  if (onUnknown === "warn") {
    if (typeof HOST.process?.emitWarning === "function") HOST.process.emitWarning(msg);
    else HOST.console?.warn(msg);
  }
}

/** The text of a message's content in any of the supported shapes. */
export function text(content: unknown): string {
  if (content === null || content === undefined) return "";
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    const parts: string[] = [];
    for (const b of content) {
      if (typeof b === "string") parts.push(b);
      else if (isPlainObject(b)) {
        if ("text" in b) parts.push(str(b.text));
        else if (b.type === "text" && typeof b.content === "string") parts.push(b.content);
        else if ("json" in b) parts.push(dumps(b.json));
        else if (b.type === "tool_result") parts.push(text(b.content));
      }
    }
    return parts.join("\n");
  }
  if (isPlainObject(content)) return dumps(content);
  return str(content);
}
