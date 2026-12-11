/**
 * Ground a free-text answer in its sources.
 *
 * Every identifier, email, URL, date and amount the answer states must appear in something the system
 * retrieved (`sources`) or the user said (`question`), with the agent check's matching: lenient on
 * formatting ("ORD 88213", "March 14" for "2025-03-14"), strict on the value itself (a transposed
 * digit, a day off, an amount 7% off). Nothing laundered counts: the answer cannot vouch for itself.
 *
 *     import { ground } from "@nisheshshukla/figured";
 *     const r = ground("Order ORD-88231 arrives March 15.", [{ order_id: "ORD-88213", eta: "2025-03-14" }]);
 *     r.ok;         // false
 *     r.unsourced;  // ["ORD-88231", "March 15"]
 *
 * A value written as a format example ("e.g. ORD-12345", "such as #W0000000") is not a claim and is
 * not checked. Same results as figured.ground in Python.
 */

import { AgentPolicy, RunMonitor, type AgentPolicyOptions, type Finding, type FindingDict, type Kinds, type ValueCheck } from "./agents/monitor.ts";
import { evaluation, type OtelEvent } from "./agents/otel.ts";
import { datePosition, extractTimes, parseDates, timePosition } from "./agents/values.ts";
import { extractNumbers, type Figure } from "./extract.ts";
import { ljust, str } from "./py.ts";

export interface GroundValueDict {
  value: string;
  kind: string;
  status: "sourced" | "unsourced";
  source?: string;
}

export interface Quote {
  start: number;
  end: number;
  text: string;
}

export interface Citation {
  value: string;
  kind: string;
  status: "sourced" | "unsourced";
  start?: number;
  end?: number;
  source?: string;
  quote?: Quote;
}

export interface GroundReportDict {
  ok: boolean;
  checked: number;
  unsourced: string[];
  values: GroundValueDict[];
  findings: FindingDict[];
}

/** The values an answer states, each sourced or not, and where each was found. */
export class GroundReport {
  readonly answer: string;
  readonly checks: readonly ValueCheck[];
  readonly findings: readonly Finding[];
  /** each source's text by its reference ("source1@2"), for citations */
  readonly sources: ReadonlyMap<string, string>;
  constructor(answer: string, checks: readonly ValueCheck[] = [], findings: readonly Finding[] = [], sources: ReadonlyMap<string, string> = new Map()) {
    this.answer = answer;
    this.checks = checks;
    this.findings = findings;
    this.sources = sources;
  }

  get ok(): boolean {
    return this.unsourced.length === 0;
  }

  get unsourced(): string[] {
    return this.checks.filter((c) => c.status !== "sourced").map(shown);
  }

  /**
   * The label of the source a value was found in: "question", "system", a source's label, "answer"
   * (arithmetic written out in the answer) or "derived" (arithmetic in an earlier turn).
   */
  sourceOf(check: ValueCheck): string {
    let s = check.source ?? "";
    if (s.startsWith("tool:")) s = s.slice(5);
    const at = s.lastIndexOf("@");
    if (at >= 0) s = s.slice(0, at);
    return s === "text" ? "answer" : s === "user" ? "question" : s;
  }

  /**
   * Each checked value with where it stands in the answer (`start`, `end`), and for one found in a
   * source, that source and, when the value appears there as written, the words around it (`quote`:
   * `start`, `end` and `text`). What a reader needs to see an answer's evidence, or a UI to link it.
   * Positions count characters (code points), in Python and TypeScript alike.
   */
  citations(): Citation[] {
    const used = new Map<string, number>();
    const out: Citation[] = [];
    const figures = new Map<string, Figure[]>(); // each source's numbers, read once, to quote a number by value
    for (const c of this.checks) {
      const lit = shown(c);
      const n = used.get(lit) ?? 0;
      used.set(lit, n + 1);
      let at = -1;
      for (let i = 0; i <= n; i++) {
        at = lit ? this.answer.indexOf(lit, at + 1) : -1;
        if (at < 0) break;
      }
      const item: Citation = { value: lit, kind: c.kind, status: c.status === "sourced" ? "sourced" : "unsourced" };
      if (at >= 0) {
        item.start = codePoints(this.answer.slice(0, at));
        item.end = item.start + codePoints(lit);
      }
      if (c.status === "sourced") {
        item.source = this.sourceOf(c) || "derived";
        const raw = this.sources.get(c.source ?? "");
        const quote = raw !== undefined ? quoteOf(raw, lit, c.kind, scaledFigure(c), figures) : null;
        if (quote !== null) item.quote = quote;
      }
      out.push(item);
    }
    return out;
  }

  /**
   * The answer with each checked value marked after it: "[source1]" for one found in a source, "[not in
   * sources]" for one that was not.
   */
  annotated(): string {
    const marks: [number, string][] = [];
    for (const c of this.citations()) if (c.end !== undefined) marks.push([c.end, c.status === "sourced" ? ` [${c.source}]` : " [not in sources]"]);
    marks.sort((a, b) => b[0] - a[0]); // stable, as Python's sort, so equal ends keep their reversed order
    const cps = Array.from(this.answer);
    for (const [end, mark] of marks) cps.splice(end, 0, mark);
    return cps.join("");
  }

  explain(): string {
    const bad = this.unsourced.length;
    const lines = [`${this.ok ? "OK" : "UNSOURCED"} · ${this.checks.length} checked · ${bad} unsourced`];
    for (const c of this.checks) {
      if (c.status === "sourced") lines.push(`  ✓ ${ljust(shown(c), 20)} ${ljust(c.kind, 11)} ${this.sourceOf(c) || "derived"}`);
      else lines.push(`  ✗ ${ljust(shown(c), 20)} ${ljust(c.kind, 11)} not in any source`);
    }
    for (const f of this.findings) lines.push(`  ! ${f.message}`);
    return lines.join("\n");
  }

  /**
   * The answer as one OpenTelemetry `gen_ai.evaluation.result` event: name "figured.ground", score the
   * share of values found in a source, label ok or unsourced.
   */
  toOtelEvents(): OtelEvent[] {
    const n = this.checks.length;
    const bad = this.unsourced;
    const why = bad.length ? `not in any source: ${bad.slice(0, 5).join(", ")}` : `${n} of ${n} values found in a source`;
    return [evaluation("figured.ground", n ? (n - bad.length) / n : 1, this.ok ? "ok" : "unsourced", why)];
  }

  toDict(): GroundReportDict {
    return {
      ok: this.ok,
      checked: this.checks.length,
      unsourced: this.unsourced,
      values: this.checks.map((c) => {
        const sourced = c.status === "sourced";
        const d: GroundValueDict = { value: shown(c), kind: c.kind, status: sourced ? "sourced" : "unsourced" };
        if (sourced && c.source) d.source = this.sourceOf(c);
        return d;
      }),
      findings: this.findings.map((f) => f.toDict()),
    };
  }

  toJSON(): GroundReportDict {
    return this.toDict();
  }
}

export interface GroundOptions {
  /** What the user said: a string or the user's turns. */
  question?: string | readonly string[] | null;
  /** A system prompt: its values count, its examples ("IDs look like #W0000000") do not. */
  system?: string | null;
  /**
   * The assistant's earlier turns in the same conversation: a total it worked out there from sourced
   * values may be quoted again; what it made up there is still not a source.
   */
  history?: readonly string[];
  /** One label per source, naming it in the report: several sources may share one ("get_order"). */
  labels?: readonly string[] | null;
  /** `kinds`, `relTolerance`, `constants` and `asOf` apply. */
  policy?: AgentPolicy | AgentPolicyOptions | null;
}

/**
 * Check that every value `answer` states appears in `sources` or `question`.
 *
 * `sources` is one source or an array of them: strings (retrieved passages), objects or rows (tool and
 * database results). A Map names its sources by key, and `labels` names them all at once; unnamed
 * sources are "source1", "source2", ...
 * With no `policy`, times of day are checked too ("4:30 PM" against a record's "16:30"); a policy of your
 * own checks them when its `kinds` include "time".
 */
// an answer written from sources states times as claims; an agent's own messages mostly give advice,
// time-zone conversions and durations, so RunMonitor leaves "time" out of its default kinds
const ANSWERS = new AgentPolicy({ kinds: [...(new AgentPolicy().kinds as ReadonlySet<Kinds>), "time"], textScale: true });

export function ground(answer: unknown, sources?: unknown, opts: GroundOptions = {}): GroundReport {
  const m = new RunMonitor(opts.policy ?? ANSWERS, { system: opts.system ?? null });
  const q = opts.question;
  if (q !== undefined && q !== null) for (const turn of typeof q === "string" ? [q] : q) m.user(turn);
  let pairs = labelled(sources);
  if (opts.labels !== undefined && opts.labels !== null) {
    const names = opts.labels;
    if (names.length !== pairs.length) throw new RangeError(`${names.length} labels for ${pairs.length} sources`);
    pairs = pairs.map(([, source], i) => [names[i]!, source]);
  }
  for (const [label, source] of pairs) m.toolResult(label, source);
  for (const turn of opts.history ?? []) m.assistant(turn);
  const before = m.report().findings.length;
  const text = typeof answer === "string" ? answer : str(answer);
  const checks = m.assistant(text);
  const findings = m.report().findings.slice(before).filter((f) => f.type === "unchecked");
  return new GroundReport(text, checks, findings, new Map(m.store.sources.map((s) => [s.ref(), s.raw])));
}

function labelled(sources: unknown): [string, unknown][] {
  if (sources === undefined || sources === null) return [];
  if (sources instanceof Map) return [...sources].map(([k, v]) => [String(k), v]);
  if (!Array.isArray(sources)) return [["source1", sources]];
  return sources.map((s, i) => [`source${i + 1}`, s]);
}

function codePoints(s: string): number {
  let n = 0;
  for (const _ of s) n++;
  return n;
}

const asciiLower = (s: string): string => s.replace(/[A-Z]/g, (c) => c.toLowerCase());

/**
 * Where `literal` appears in a source (ASCII case ignored), or for a time or a date the source's own way
 * of writing it ("16:30" for "4:30 PM"), with up to 40 characters either side.
 */
/** The figure a source writes for an amount found in the scale it states ("36,197 in millions, ..."). */
function scaledFigure(c: ValueCheck): number | null {
  if (c.kind !== "number" || c.how !== "scaled") return null;
  return Number(c.explanation.split(" ")[0]!.replace(/,/g, ""));
}

/** The first number in `raw` with the value `target`, however it is written ("2,369" for "$2,369"). */
function numberPosition(raw: string, target: number, figures: Map<string, Figure[]>): [number, number] | null {
  let figs = figures.get(raw);
  if (figs === undefined) figures.set(raw, (figs = extractNumbers(raw)));
  for (const f of figs) if (Math.abs(Math.abs(f.value) - target) <= 1e-9 * Math.max(1, target)) return [f.start, f.end];
  return null;
}

function quoteOf(raw: string, literal: string, kind: string, figure: number | null = null, figures: Map<string, Figure[]> = new Map()): Quote | null {
  if (!literal) return null;
  const low = asciiLower(raw);
  const at16 = low.indexOf(asciiLower(literal));
  let span: [number, number] | null = at16 >= 0 ? [at16, at16 + literal.length] : null;
  if (span === null && kind === "time") {
    const times = extractTimes(literal);
    span = times.length ? timePosition(low, times[0]![1]) : null;
  } else if (span === null && kind === "date") {
    const keys = parseDates(literal);
    span = keys.size ? datePosition(raw, keys) : null;
  } else if (span === null && kind === "number") {
    if (figure === null) {
      const nums = extractNumbers(literal, 1);
      figure = nums.length ? Math.abs(nums[0]!.value) : null;
    }
    if (figure !== null) span = numberPosition(raw, figure, figures);
  }
  if (span === null) return null;
  const cps = Array.from(raw);
  const start = codePoints(raw.slice(0, span[0]));
  const end = start + codePoints(raw.slice(span[0], span[1]));
  const a = Math.max(0, start - 40);
  const b = Math.min(cps.length, end + 40);
  const text = (a ? "…" : "") + cps.slice(a, b).join("").replace(/[ \t\n\r\f\v]+/g, " ").replace(/^ +| +$/g, "") + (b < cps.length ? "…" : "");
  return { start, end, text };
}

function shown(c: ValueCheck): string {
  return str(c.value);
}
