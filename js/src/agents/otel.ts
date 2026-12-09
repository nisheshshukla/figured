/**
 * OpenTelemetry GenAI in and out, with no dependency on an OpenTelemetry package.
 *
 * In: a run recorded as OTLP/JSON spans that follow the GenAI semantic conventions (status Development,
 * read against the semantic-conventions-genai repository, whose shared attributes are those of
 * semantic-conventions v1.45.0). Chat spans carry `gen_ai.input.messages`, `gen_ai.output.messages` and
 * `gen_ai.system_instructions`; `execute_tool` spans carry `gen_ai.tool.name`, `gen_ai.tool.call.id`,
 * `gen_ai.tool.call.arguments` and `gen_ai.tool.call.result`. `messagesFromOtlp` turns the spans of one
 * run into chat messages that checkRun reads, so checkRun(otlp) works on a trace export as on a
 * transcript.
 *
 * Out: `gen_ai.evaluation.result` events, as plain objects of a name and attributes, for an
 * OpenTelemetry SDK's `span.addEvent(event.name, event.attributes)` on the span that was checked.
 */

import { PyFloat, dumps, fixed, isPlainObject, loads, num, isNumber, str } from "../py.ts";

export const EVALUATION = "gen_ai.evaluation.result";
const CHAT_ATTRS = ["gen_ai.input.messages", "gen_ai.output.messages", "gen_ai.system_instructions"];

type Part = Record<string, unknown>;
interface Message {
  role: string;
  parts: Part[];
}

export interface OtelEvent {
  name: string;
  attributes: Record<string, string | number | boolean>;
}

/** An OTLP/JSON export: {"resourceSpans": [...]}, or a list of them (one per batch). */
export function isOtlp(data: unknown): boolean {
  if (isPlainObject(data)) return Array.isArray(data.resourceSpans);
  return Array.isArray(data) && data.length > 0 && data.every((d) => isPlainObject(d) && isOtlp(d));
}

/**
 * The run the spans of an OTLP/JSON export record, as OpenAI chat messages, in order. Spans are taken in
 * the order they started. Each chat span's input messages usually repeat the whole conversation, so a
 * message is added only as often as it has not been seen yet; its output messages follow. A tool's
 * result comes from the chat input that carries it or from its `execute_tool` span, whichever comes
 * first, once per call; a tool span whose call no chat span recorded adds the call too.
 */
export function messagesFromOtlp(data: unknown): Record<string, unknown>[] {
  const run = new Run();
  for (const attrs of spans(data)) {
    const op = attrs["gen_ai.operation.name"];
    if (CHAT_ATTRS.some((k) => k in attrs)) {
      const instructions = parts(attrs["gen_ai.system_instructions"]);
      const batch: Message[] = instructions.length ? [{ role: "system", parts: instructions }] : [];
      batch.push(...messages(attrs["gen_ai.input.messages"]));
      run.add(batch);
      run.add(messages(attrs["gen_ai.output.messages"]), true);
    } else if (op === "execute_tool" || (op === undefined && "gen_ai.tool.name" in attrs)) {
      run.toolSpan(attrs);
    }
  }
  return run.chat();
}

class Counter extends Map<string, number> {
  n(k: string): number {
    return this.get(k) ?? 0;
  }
  inc(k: string): number {
    const v = this.n(k) + 1;
    this.set(k, v);
    return v;
  }
}

class Run {
  readonly messages: Message[] = [];
  readonly counts = new Counter();
  // per call id: calls made and results seen. Agents reuse an id now and then, so a result is new while
  // its id has fewer results than calls
  readonly calls = new Counter();
  readonly answers = new Counter();
  readonly fromSpans = new Counter();

  /** Messages a chat span carries; `fresh` for its output, a new turn even when it repeats one. */
  add(batch: Message[], fresh = false): void {
    const need = new Counter();
    for (let m of batch) {
      if (fresh) {
        this.append(m, key(m));
        continue;
      }
      if (m.role === "tool") {
        const kept = m.parts.filter((p) => !this.answered(p.id));
        if (!kept.length) continue;
        m = { ...m, parts: kept };
      }
      const k = key(m);
      if (need.inc(k) > this.counts.n(k)) this.append(m, k);
    }
  }

  /** Every call with this id already has its result (an id no recorded call made: not known). */
  private answered(cid: unknown): boolean {
    if (!truthy(cid)) return false;
    const c = str(cid);
    return this.calls.n(c) > 0 && this.answers.n(c) >= this.calls.n(c);
  }

  private append(m: Message, k: string): void {
    this.messages.push(m);
    this.counts.inc(k);
    for (const p of m.parts) {
      if (!truthy(p.id)) continue;
      if (p.type === "tool_call_response") this.answers.inc(str(p.id));
      else if (p.type === "tool_call") this.calls.inc(str(p.id));
    }
  }

  toolSpan(attrs: Record<string, unknown>): void {
    const name = attrs["gen_ai.tool.name"];
    const raw = attrs["gen_ai.tool.call.id"];
    const cid = raw === undefined || raw === null || raw === "" ? null : str(raw);
    if (cid !== null && this.calls.n(cid) === 0) {
      // no chat span recorded the call: add it
      const call: Part = { type: "tool_call", id: cid, name, arguments: attrs["gen_ai.tool.call.arguments"] ?? null };
      const m = { role: "assistant", parts: [call] };
      this.append(m, key(m));
    }
    if (!("gen_ai.tool.call.result" in attrs) || this.answered(cid)) return;
    const part: Part = { type: "tool_call_response", id: cid, response: attrs["gen_ai.tool.call.result"] };
    if (truthy(name)) part._name = name;
    const m = { role: "tool", parts: [part] };
    const k = key(m);
    // without an id, a result counts once for each tool span that returned it: a chat span's input may
    // already have carried it
    const fromSpans = this.fromSpans.inc(k);
    if (cid !== null || this.counts.n(k) < fromSpans) this.append(m, k);
  }

  /** The messages as OpenAI chat messages; a result without a name takes its call's. */
  chat(): Record<string, unknown>[] {
    const out: Record<string, unknown>[] = [];
    const names = new Map<string, string>();
    const pending: string[] = [];
    for (const m of this.messages) {
      const text = m.parts
        .filter((p) => p.type === "text")
        .map((p) => ("content" in p ? str(p.content) : ""))
        .join("\n");
      if (m.role === "assistant") {
        const calls: Record<string, unknown>[] = [];
        for (const p of m.parts) {
          if (p.type !== "tool_call") continue;
          const name = truthy(p.name) ? str(p.name) : "";
          if (truthy(p.id)) names.set(str(p.id), name);
          pending.push(name);
          const args = p.arguments ?? null;
          calls.push({
            id: truthy(p.id) ? str(p.id) : null,
            type: "function",
            function: { name, arguments: typeof args === "string" ? args : dumps(args) },
          });
        }
        const msg: Record<string, unknown> = { role: "assistant", content: text || !calls.length ? text : null };
        if (calls.length) msg.tool_calls = calls;
        out.push(msg);
      } else if (m.role === "tool") {
        for (const p of m.parts) {
          if (p.type !== "tool_call_response") continue;
          const cid = truthy(p.id) ? str(p.id) : "";
          const own = truthy(p._name) ? str(p._name) : "";
          const name = own || names.get(cid) || (pending.length ? pending[0]! : "tool");
          const at = pending.indexOf(name);
          if (at >= 0) pending.splice(at, 1);
          const resp = p.response ?? null;
          out.push({ role: "tool", tool_call_id: cid, name, content: typeof resp === "string" ? resp : dumps(resp) });
        }
      } else if (m.role === "system" || m.role === "user") {
        out.push({ role: m.role, content: text });
      }
    }
    return out;
  }
}

/** Python's truthiness for a JSON value. */
function truthy(v: unknown): boolean {
  if (v === null || v === undefined || v === false || v === "" || v === 0) return false;
  if (v instanceof PyFloat) return v.value !== 0;
  if (Array.isArray(v)) return v.length > 0;
  if (isPlainObject(v)) return Object.keys(v).length > 0;
  return true;
}

function sorted(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(sorted);
  if (isPlainObject(v)) return Object.fromEntries(Object.keys(v).sort().map((k) => [k, sorted(v[k])]));
  return v;
}

function key(m: Message): string {
  const ps = m.parts.map((p) => Object.fromEntries(Object.entries(p).filter(([k, v]) => !k.startsWith("_") && !(k === "id" && !truthy(v)))));
  return dumps(sorted([m.role, ps]));
}

function parse(value: unknown): unknown {
  if (typeof value !== "string") return value;
  try {
    return loads(value);
  } catch {
    return undefined;
  }
}

/** System instructions: parts, structured or a JSON string; plain text is one text part. */
function parts(value: unknown): Part[] {
  const v = parse(value);
  if (v === undefined && typeof value === "string") return [{ type: "text", content: value }];
  return Array.isArray(v) ? (v.filter((p) => isPlainObject(p)) as Part[]) : [];
}

/** Messages from an attribute: structured, or a JSON string. */
function messages(value: unknown): Message[] {
  const v = parse(value);
  if (!Array.isArray(v)) return [];
  const out: Message[] = [];
  for (const m of v) {
    if (!isPlainObject(m) || !["system", "user", "assistant", "tool"].includes(m.role as string)) continue;
    const ps = Array.isArray(m.parts) ? (m.parts.filter((p) => isPlainObject(p)) as Part[]) : [];
    out.push({ role: m.role as string, parts: ps });
  }
  return out;
}

function start(v: unknown): bigint {
  try {
    if (typeof v === "string" && /^\s*[+-]?\d+\s*$/.test(v)) return BigInt(v.trim());
    if (typeof v === "number" && Number.isFinite(v)) return BigInt(Math.trunc(v));
  } catch {
    /* not a time */
  }
  return 0n;
}

/** The attributes of every span in the export, decoded, in the order the spans started. */
function spans(data: unknown): Record<string, unknown>[] {
  const found: [bigint, number, Record<string, unknown>][] = [];
  for (const exp of Array.isArray(data) ? data : [data]) {
    if (!isPlainObject(exp) || !Array.isArray(exp.resourceSpans)) continue;
    for (const rs of exp.resourceSpans) {
      if (!isPlainObject(rs) || !Array.isArray(rs.scopeSpans)) continue;
      for (const ss of rs.scopeSpans) {
        if (!isPlainObject(ss) || !Array.isArray(ss.spans)) continue;
        for (const span of ss.spans) {
          if (!isPlainObject(span)) continue;
          found.push([truthy(span.startTimeUnixNano) ? start(span.startTimeUnixNano) : 0n, found.length, attributes(span.attributes)]);
        }
      }
    }
  }
  found.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1]));
  return found.map((f) => f[2]);
}

function attributes(attrs: unknown): Record<string, unknown> {
  if (isPlainObject(attrs)) return { ...attrs };
  const out: Record<string, unknown> = {};
  for (const kv of Array.isArray(attrs) ? attrs : []) if (isPlainObject(kv) && "key" in kv) out[str(kv.key)] = value(kv.value);
  return out;
}

/** An OTLP/JSON AnyValue as a plain value. */
function value(v: unknown): unknown {
  if (!isPlainObject(v)) return v;
  if ("stringValue" in v) return v.stringValue;
  if ("boolValue" in v) return truthy(v.boolValue);
  if ("intValue" in v) {
    const s = typeof v.intValue === "string" ? v.intValue.trim() : v.intValue;
    if (typeof s === "string" && /^[+-]?\d+(?:_\d+)*$/.test(s)) return Number(s.replaceAll("_", ""));
    if (typeof s === "number" && Number.isInteger(s)) return s;
    return v.intValue;
  }
  if ("doubleValue" in v) {
    const d = v.doubleValue;
    const x = isNumber(d) ? num(d) : typeof d === "string" && d.trim() !== "" && !Number.isNaN(Number(d)) ? Number(d) : null;
    return x === null ? null : new PyFloat(x);
  }
  if ("arrayValue" in v) {
    const a = isPlainObject(v.arrayValue) ? v.arrayValue.values : null;
    return Array.isArray(a) ? a.map(value) : [];
  }
  if ("kvlistValue" in v) {
    const out: Record<string, unknown> = {};
    const l = isPlainObject(v.kvlistValue) ? v.kvlistValue.values : null;
    for (const kv of Array.isArray(l) ? l : []) if (isPlainObject(kv)) out[str(kv.key)] = value(kv.value);
    return out;
  }
  if ("bytesValue" in v) return v.bytesValue;
  return null;
}

/** One `gen_ai.evaluation.result` event: a name and its attributes. */
export function evaluation(
  name: string,
  score: number,
  label: string,
  explanation: string,
  extra: Record<string, string | number | boolean | null | undefined> = {},
): OtelEvent {
  const attributes: Record<string, string | number | boolean> = {
    "gen_ai.evaluation.name": name,
    "gen_ai.evaluation.score.value": Number(fixed(score, 6)),
    "gen_ai.evaluation.score.label": label,
    "gen_ai.evaluation.explanation": explanation,
  };
  for (const [k, v] of Object.entries(extra)) if (v !== null && v !== undefined) attributes[k] = v;
  return { name: EVALUATION, attributes };
}
