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

import { AgentPolicy, Finding, RunMonitor, ValueCheck, type AgentPolicyOptions, type FindingDict, type Kinds } from "./agents/monitor.ts";
import { evaluation, type OtelEvent } from "./agents/otel.ts";
import { READ_ONCE, type SourceStore } from "./agents/store.ts";
import { datePosition, extractTimes, isExample, parseDates, timePosition } from "./agents/values.ts";
import * as arith from "./arithmetic.ts";
import * as binding from "./binding.ts";
import { utilization as utilizationOf, type Utilization } from "./blame.ts";
import { fmt } from "./derive.ts";
import * as lab from "./labels.ts";
import { extractNumbers, type Figure } from "./extract.ts";
import * as pct from "./percentages.ts";
import * as quoting from "./quotes.ts";
import * as citing from "./cite.ts";
import { finditer, ljust, re, str, strip } from "./py.ts";
import { check as relationsCheck } from "./relations.ts";
import { score as supportScore, support as supportRows, type SupportSentence } from "./support.ts";

/**
 * "miscomputed": a result the arithmetic written beside it does not give; "contradicted": a number a source
 * holds that the answer gives the wrong year or direction; "omitted": a field left empty whose label the
 * document prints with a value (`omissions`); "inconsistent": a field whose number breaks a relation the
 * document's own numbers keep (`consistency`)
 */
export type GroundStatus = "sourced" | "unsourced" | "miscomputed" | "contradicted" | "omitted" | "inconsistent";

export interface GroundValueDict {
  /** for a structured answer, the path of the value's field ("lines[0].amount") */
  path?: string;
  value: string;
  kind: string;
  status: GroundStatus;
  source?: string;
}

export interface Quote {
  start: number;
  end: number;
  text: string;
}

export interface Citation {
  /** for a structured answer, the path of the value's field ("lines[0].amount"), in place of a position */
  path?: string;
  value: string;
  kind: string;
  status: GroundStatus;
  start?: number;
  end?: number;
  /** why a contradicted value is wrong: "under 2018 in its table, not 2019 (2019: 89)" */
  explanation?: string;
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
  /** the sources, then the question, as [reference, text]: what `support()` reads */
  readonly given: readonly (readonly [string, string])[];
  /** for a structured answer, the path of the field each check is from ("invoice.lines[0].amount") */
  readonly paths: readonly string[];
  /** for a structured answer, the path of each field `answer` lists, one per line */
  readonly fields: readonly string[];
  /** with `omissions`, the line each omitted field is quoted from, by its path */
  private readonly omitted: ReadonlyMap<string, Quote>;
  private supportRows: SupportSentence[] | null = null;
  /** with `cited`: the answer as its values were read (markers blanked), and each sentence's attribution */
  read: string | null = null;
  attributionRows: citing.Attribution[] = [];
  constructor(
    answer: string,
    checks: readonly ValueCheck[] = [],
    findings: readonly Finding[] = [],
    sources: ReadonlyMap<string, string> = new Map(),
    given: readonly (readonly [string, string])[] = [],
    paths: readonly string[] = [],
    fields: readonly string[] = [],
    omitted: ReadonlyMap<string, Quote> = new Map(),
  ) {
    this.answer = answer;
    this.checks = checks;
    this.findings = findings;
    this.sources = sources;
    this.given = given;
    this.paths = paths;
    this.fields = fields;
    this.omitted = omitted;
  }

  /**
   * Each sentence of the answer with three content words or more, and the one source sentence that holds
   * most of them (`support.ts`): `start`, `end`, `text`; `unsupported_share`, the share of its words that
   * sentence lacks; `missing`, the words no source sentence holds; and, when one holds any, `source` and
   * `quote`. A ranking signal with a citation, not a verdict: it counts words, so a paraphrase scores badly
   * and a negation well. Computed on request, never part of `ok`.
   */
  support(): SupportSentence[] {
    this.supportRows ??= supportRows(this.answer, this.given);
    return this.supportRows;
  }

  /**
   * The worst sentence's `unsupported_share` (`support()`): 0 when every scored sentence's words are in one
   * source sentence, 1 when none is; 0 when no sentence is scored.
   */
  supportScore(): number {
    return supportScore(this.support());
  }

  /**
   * With `cited`, each sentence of the answer (cite.ts): `start`, `end`, `text` (without its markers); `cites`, the
   * labels of the sources its markers name; `values`, each value it states with every source that holds it
   * (`sources`), not only the first; `source` and `quote`, the source sentence holding most of its words, as
   * `support()` finds it; and `verdict`: "supported", "misattributed" (with `instead`, the source that holds it),
   * "unsourced", "weak", "dangling" or "uncited". Empty without `cited`.
   */
  attribution(): citing.Attribution[] {
    return this.attributionRows;
  }

  /**
   * Each source (the question aside), with the answer values it holds alone, the largest share of one answer
   * sentence's content words it holds, and its sentences ranked by the same (`blame.ts`). Which chunks the
   * answer used: a report, computed on request, never part of `ok`.
   */
  utilization(): Utilization[] {
    return utilizationOf(this);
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
   * Positions count characters (code points), in Python and TypeScript alike. For a structured answer, each
   * value carries the `path` of its field instead of a place; an omitted field (`omissions`) quotes the line
   * that labels its value.
   */
  citations(): Citation[] {
    const used = new Map<string, number>();
    const out: Citation[] = [];
    const figures = new Map<string, Figure[]>(); // each source's numbers, read once, to quote a number by value
    const read = this.read ?? this.answer;
    for (const [k, c] of this.checks.entries()) {
      const lit = shown(c);
      let at = -1;
      if (!this.paths.length) {
        const n = used.get(lit) ?? 0;
        used.set(lit, n + 1);
        for (let i = 0; i <= n; i++) {
          at = lit ? read.indexOf(lit, at + 1) : -1;
          if (at < 0) break;
        }
      }
      const item: Citation = this.paths.length ? { path: this.paths[k]!, value: lit, kind: c.kind, status: statusOf(c) } : { value: lit, kind: c.kind, status: statusOf(c) };
      if (at >= 0) {
        item.start = codePoints(this.answer.slice(0, at));
        item.end = item.start + codePoints(lit);
      }
      if (EXPLAINED.has(c.how) || c.status === "omitted" || c.status === "inconsistent") item.explanation = c.explanation;
      if (c.status === "omitted") {
        item.source = this.sourceOf(c);
        const q = this.omitted.get(this.paths[k]!);
        if (q !== undefined) item.quote = { ...q };
      } else if (c.status === "sourced" || (c.how === "misbound" && c.source)) {
        item.source = this.sourceOf(c) || "derived";
        // a percentage worked out from the source's numbers: nothing there to quote
        const raw = c.kind === "percent" && c.how !== "exact" ? undefined : this.sources.get(c.source ?? "");
        let quote = raw === undefined ? null : c.kind === "quote" ? quoting.quote(raw, lit) : quoteOf(raw, lit, c.kind, scaledFigure(c), figures);
        if (quote === null && raw !== undefined && c.how === "misbound") quote = cellQuote(raw, lit, figures);
        if (quote !== null) item.quote = quote;
      }
      out.push(item);
    }
    return out;
  }

  /**
   * The answer with each checked value marked after it: "[source1]" for one found in a source, "[not in
   * sources]" for one that was not. For a structured answer, each field on its line ("path: value") with the
   * marks of its values after it; an omitted field's mark quotes the line that labels its value ("[omitted:
   * TOTAL 31,500]").
   */
  annotated(): string {
    if (this.fields.length) {
      const after = new Map<string, string>();
      for (const c of this.citations()) {
        const mark = c.status === "omitted" && c.quote !== undefined ? ` [omitted: ${c.quote.text}]` : (MARKS[c.status] ?? ` [${c.source}]`);
        after.set(c.path!, (after.get(c.path!) ?? "") + mark);
      }
      return this.answer
        .split("\n")
        .map((line, i) => line + (after.get(this.fields[i]!) ?? ""))
        .join("\n");
    }
    const marks: [number, string][] = [];
    for (const c of this.citations()) if (c.end !== undefined) marks.push([c.end, MARKS[c.status] ?? ` [${c.source}]`]);
    marks.sort((a, b) => b[0] - a[0]); // stable, as Python's sort, so equal ends keep their reversed order
    const cps = Array.from(this.answer);
    for (const [end, mark] of marks) cps.splice(end, 0, mark);
    return cps.join("");
  }

  explain(): string {
    const bad = this.unsourced.length;
    const lines = [`${this.ok ? "OK" : "UNSOURCED"} · ${this.checks.length} checked · ${bad} unsourced`];
    for (const [k, c] of this.checks.entries()) {
      const s = this.paths.length ? `${this.paths[k]}: ${shown(c)}` : shown(c);
      if (c.status === "sourced") lines.push(`  ✓ ${ljust(s, 20)} ${ljust(c.kind, 11)} ${this.sourceOf(c) || "derived"}`);
      else if (EXPLAINED.has(c.how) || c.status === "omitted" || c.status === "inconsistent") lines.push(`  ✗ ${ljust(s, 20)} ${ljust(c.kind, 11)} ${c.explanation}`);
      else lines.push(`  ✗ ${ljust(s, 20)} ${ljust(c.kind, 11)} not in any source`);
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
      values: this.checks.map((c, k) => {
        const sourced = c.status === "sourced";
        const d: GroundValueDict = this.paths.length ? { path: this.paths[k]!, value: shown(c), kind: c.kind, status: statusOf(c) } : { value: shown(c), kind: c.kind, status: statusOf(c) };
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
  /**
   * Arithmetic the answer writes out is recomputed: a result it gives is sourced at every mention, and one
   * it does not give is an `arithmetic` finding ("(14,920 + 15,570 + 17,769) / 3 = 16,086.3333, not
   * $16,420.33 million"). "lenient" (the default) lets a quotient, mean or percentage be within 0.5%;
   * "exact" holds it to the last digit written; "off" skips this.
   */
  arithmetic?: arith.ArithmeticMode;
  /**
   * Check the percentages the answer states too (figured/percentages): each must be in a source or the
   * question, or follow from them (two percentages, two numbers in one row, column or sentence) or from the
   * answer's own arithmetic.
   */
  percentages?: boolean;
  /** Check the years the answer states (on by default): each must be in a source or the question. */
  years?: boolean;
  /**
   * Mark the numbers a source holds that the answer contradicts (on by default): one it gives a year that a
   * table puts under another, and a change told the wrong way round ("decreased from 5 to 9").
   */
  contradictions?: boolean;
  /**
   * For answers taken from the sources (extraction, extractive QA): an answer of one sentence must be a span
   * of a source, or else every word of it must stand in one source sentence (the question does not count).
   * One that is neither is a `sentence` check, unsourced, and an `unsupported_words` finding naming the words
   * no source holds and the closest source sentence. It flags paraphrase: leave it off for answers a model
   * writes in its own words.
   */
  extractive?: boolean;
  /**
   * Check a list of records in a structured answer against the rows of the sources (off by default): a
   * record's values stand on one line of a list, its row. A number written outside its record's block (its row
   * and the lines after it, up to the next record's row) and on another record's row, whose same field holds
   * that value, was read from the wrong row: it is `contradicted`, and the explanation names the record it
   * belongs to. A record's row is the one line most of its located values share (numbers, and strings of six
   * characters or more holding a digit); whole numbers under 100 neither vote nor are flagged. A record with at
   * most one located value (a receipt's line: a name, a count, a price) has its row where its names stand:
   * string fields with no digit, of four characters or more, each written on exactly one line of the source,
   * all on the same line; it is not flagged for a value ten records of the list or more hold in that field (a
   * page number). Text answers are not affected.
   */
  rows?: boolean;
  /**
   * Hold a string field of a structured answer that is not a span of a source to more than "every word in one
   * source sentence" (off by default): its words, its checked numbers and dates aside, must stand near each
   * other in one source, each within W characters of one place its rarest word is written (W is 200, or three
   * times the words' length if longer). A table in a PDF's text layer has no full stops, so a whole page can be
   * one "sentence": a name taken from another document passes there when its words are scattered through this
   * one. One that is not near is a `sentence` check, unsourced, and an `unsupported_words` finding. It flags a
   * string a model composes from far-apart parts (a heading and a row); with `rows` on as well, a record's string
   * passes when every word of it stands on or beside its row, or on the nearest line above the row that holds no
   * digit (its group's heading). Text answers are not affected.
   */
  near?: boolean;
  /**
   * Flag a field of a structured answer left null or blank while the document plainly writes a value for it
   * (off by default). Outside any list, the field's name must be the whole label of exactly one line of a
   * source, followed by a value of the field's type ("TOTAL 31,500" for `total`, "SUB_TOTAL : 434.42" for
   * `sub_total`, "10.3 Governing Law. This Agreement ..." for `governing_law`). In a list of records, at least 3
   * of the 12 records around it hold a number in the field, 2/3 of those with a row write it on their row, and
   * its own row writes a number none of its fields holds. Each such field is a check of kind "field", status
   * `omitted`, with an `omitted` finding ("the document writes "TOTAL 31,500" but total is empty"), and its
   * citation quotes the line. The report is not ok.
   *
   * A field outside any list is also held to its label, whatever this option: when its own label's line writes
   * another value, and its value stands on the label line of another field of the answer (`total` holding the
   * number printed after "SUB_TOTAL :"), its checks are `contradicted` (how "misbound"), and the explanation
   * names both labels ("the document writes 434.42 after "SUB_TOTAL", not after "TOTAL"").
   */
  omissions?: boolean;
  /**
   * Check the relations a structured answer's field names imply (off by default; relations.ts): line amounts that
   * sum to the subtotal or the total, subtotal + tax + service - discount = total, quantity × unit price = line
   * amount, percentages that sum to 100. A failed relation is flagged only when the document keeps it: one field,
   * changed to the number the document prints after that field's label or on its record's row, makes it hold. That
   * field gets a `relation` check, `inconsistent`, whose explanation names the document's number, and an
   * `inconsistent` finding. A failed relation the document does not keep, and a start date after its end, are
   * `relation_note` findings at severity "info", which leave `ok` alone. Text answers are not affected.
   */
  consistency?: boolean;
  /**
   * Check the quotations of a text answer word for word (quotes.ts): text between "..." or “...” on one line
   * must stand in a source, or else the question, case, white space and punctuation aside (across an ellipsis or
   * an editor's bracket, its parts in order). Each is a `quote` check, sourced in the first that holds it, its
   * span as `citations()`' quote; one none holds is unsourced, with a `misquoted` finding naming the closest
   * source sentence. A title the model names from memory ("Pretty in Pink") is flagged too: no passage writes it.
   */
  quotes?: boolean;
  /**
   * Read the answer's citation markers (cite.ts): "[1]", "[2, 3]", "[Doc 2]", "(Source 3)", "[^1]", 1-based, so
   * "[1]" names the first source. They are blanked before the values are read, so "[2]" is never a number.
   * `attribution()` gives each sentence the sources it cites, every source holding each of its values, and a
   * verdict: each value it states must be held by a cited source, a quotation in it must stand in one, and they
   * must hold 40% of its content words. One that is not, or that another source holds with 30% more of its words,
   * is `misattributed` when another source holds it (a finding names it), `unsourced` when none does; one citing a
   * source that is not there is `dangling`. These are findings, not checks: `ok` is unchanged.
   */
  cited?: boolean;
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
  let pairs = labelled(sources);
  if (opts.labels !== undefined && opts.labels !== null) {
    const names = opts.labels;
    if (names.length !== pairs.length) throw new RangeError(`${names.length} labels for ${pairs.length} sources`);
    pairs = pairs.map(([, source], i) => [names[i]!, source]);
  }
  const monitor = (): RunMonitor => {
    const m = new RunMonitor(opts.policy ?? ANSWERS, { system: opts.system ?? null });
    const q = opts.question;
    if (q !== undefined && q !== null) for (const turn of typeof q === "string" ? [q] : q) m.user(turn);
    for (const [label, source] of pairs) m.toolResult(label, source);
    for (const turn of opts.history ?? []) m.assistant(turn);
    return m;
  };
  if (Array.isArray(answer) || isPlain(answer)) return extraction(answer, monitor, opts);
  const m = monitor();
  const text = typeof answer === "string" ? answer : str(answer);
  const marks = opts.cited ? citing.markers(text) : [];
  const read = marks.length ? citing.blanked(text, marks) : text;
  const [checks, findings] = checkText(m, read, opts, opts.extractive ?? false);
  const tools = opts.quotes || opts.cited ? m.store.sources.filter((s) => s.kind === "tool").map((s): [string, string] => [s.ref(), s.raw]) : [];
  if (opts.quotes) {
    const asks = m.store.sources.filter((s) => s.kind === "user").map((s): [string, string] => [s.ref(), s.raw]);
    quoting.check(read, checks, findings, tools, asks, m.step);
  }
  const rep = new GroundReport(text, checks, findings, new Map(m.store.sources.map((s) => [s.ref(), s.raw])), givenOf(m));
  if (!opts.cited) return rep;
  rep.read = read;
  // the values source j alone sources, by where they stand
  const holding = (j: number): Set<string> => {
    const [label, source] = pairs[j]!;
    const r = ground(read, [source], { labels: [label], question: opts.question, system: opts.system, history: opts.history, policy: opts.policy, arithmetic: opts.arithmetic, percentages: opts.percentages, years: opts.years, contradictions: opts.contradictions });
    return new Set(r.citations().filter((c) => c.status === "sourced" && c.start !== undefined && c.source !== "question").map((c) => `${c.start}\u0000${c.value}`));
  };
  // each source's text as the store holds it (an empty one is not held)
  let k = 0;
  const raws = pairs.map(([, s]) => (typeof s === "string" && !s ? "" : (tools[k++]?.[1] ?? "")));
  const rows = citing.attribution(text, read, marks, pairs.map(([label]) => label), raws, rep.citations(), holding, tools);
  rep.attributionRows = rows;
  for (const r of rows) if (citing.FLAGGED.has(r.verdict)) findings.push(new Finding(r.verdict as "misattributed" | "unsourced" | "dangling", "warn", m.step, citing.why(r, raws.length), "text"));
  return rep;
}

/** The sources, then the question: what `support()` reads. */
function givenOf(m: RunMonitor): [string, string][] {
  const tools = m.store.sources.filter((s) => s.kind === "tool").map((s): [string, string] => [s.ref(), s.raw]);
  return [...tools, ...m.store.sources.filter((s) => s.kind === "user").map((s): [string, string] => [s.ref(), s.raw])];
}

function isPlain(x: unknown): x is Record<string, unknown> {
  if (typeof x !== "object" || x === null) return false;
  const proto = Object.getPrototypeOf(x) as unknown;
  return proto === Object.prototype || proto === null;
}

/** The checks of one text against the sources `m` holds, and its findings. */
function checkText(m: RunMonitor, text: string, opts: GroundOptions, ext: boolean, flats: string[] | null = null): [ValueCheck[], Finding[]] {
  const before = m.report().findings.length;
  const checks = m.assistant(text);
  const findings = m.report().findings.slice(before).filter((f) => f.type === "unchecked");
  const mode = opts.arithmetic ?? "lenient";
  const good = mode !== "off" ? recompute(text, checks, findings, mode, m.step) : [];
  if (opts.percentages) {
    const given: [string, string][] = m.store.sources.filter((s) => s.kind === "tool" || s.kind === "user").map((s) => [s.ref(), s.raw]);
    percentages(text, checks, given, good, mode, m.step);
  }
  if (opts.years ?? true) years(text, checks, m.store, m.step);
  if (opts.contradictions ?? true) {
    const given: [string, string][] = m.store.sources.filter((s) => s.kind === "tool" || s.kind === "user").map((s) => [s.ref(), s.raw]);
    contradictions(text, checks, given, m.step);
  }
  const tools: [string, string][] = m.store.sources.filter((s) => s.kind === "tool").map((s): [string, string] => [s.ref(), s.raw]);
  const asks = m.store.sources.filter((s) => s.kind === "user").map((s) => s.raw);
  if (asks.length && tools.length) questionScale(checks, tools, asks);
  if (ext) extractive(text, checks, findings, tools, m.step, flats);
  return [checks, findings];
}

// ------------------------------------------------------------------------------------- structured answers

const BREAKS = /[\r\n]+/g;
const WS = " \t\n\r\f\v";
const LETTER = /[A-Za-z]/;

/**
 * The scalars of a JSON value with their paths ("a.b[0].c"), in order; nulls, booleans and blank strings are
 * left out (a blank, a checkbox: no value to find).
 */
function leaves(x: unknown, path = ""): [string, string | number][] {
  if (Array.isArray(x)) return x.flatMap((v, i) => leaves(v, `${path}[${i}]`));
  if (isPlain(x)) return Object.entries(x).flatMap(([k, v]) => leaves(v, path ? `${path}.${k}` : k));
  if (x === null || x === undefined || typeof x === "boolean") return [];
  const v = typeof x === "number" || typeof x === "string" ? x : str(x);
  return typeof v !== "string" || strip(v, WS) ? [[path, v]] : [];
}

const WRITTEN = /[0-9][0-9,]*(?:\.[0-9]+)?/;

/** A figure's value, and for one with a scale word its digits as written ("412" of "$412 million"). */
function asWritten(f: Figure): number[] {
  const out = [Math.abs(f.value)];
  if (f.hasScale) {
    const m = WRITTEN.exec(f.literal);
    if (m) out.push(Number(m[0].replaceAll(",", "")));
  }
  return out;
}

/**
 * A structured answer, field by field. A number must be a number a source writes, sign aside, to 1e-9
 * relative ("22,027", "$22,027.00" and "(22,027)" all hold 22027); counts are not exempt, since a field's
 * value is never prose. A string is checked as a text answer is, extractively: a span of a source, or every
 * word in one source sentence, with each value it states sourced.
 */
function extraction(answer: unknown, monitor: () => RunMonitor, opts: GroundOptions): GroundReport {
  const before = READ_ONCE.memo;
  READ_ONCE.memo = { numbers: new Map(), dates: new Map() }; // the monitor is rebuilt below: each source read once
  let rep: GroundReport;
  let tools: [string, string][];
  try {
    [rep, tools] = fields(answer, monitor, opts);
  } finally {
    READ_ONCE.memo = before;
  }
  if (opts.rows === true && rep.paths.length) {
    rowsCheck(answer, rep);
    if (opts.near === true) composed(answer, rep);
  }
  if (tools.length && rep.paths.length) misboundCheck(answer, rep, tools.map(([, raw]) => raw));
  if (opts.omissions === true && tools.length) {
    rep = omitted(
      answer,
      rep,
      tools.map(([, raw]) => lab.doc(raw)),
      tools,
    );
  }
  if (opts.consistency === true) relationsCheck(answer, rep);
  return rep;
}

/**
 * A field outside any list whose value the document writes after another field's label, while its own label's
 * line writes another value (`labels.misbound`): each of its sourced checks is unsourced, how "misbound", and
 * the explanation names both labels.
 */
function misboundCheck(answer: unknown, rep: GroundReport, texts: string[]): void {
  const bound = lab.misbound(answer, texts);
  if (!bound.size) return;
  const checks = rep.checks as ValueCheck[];
  rep.paths.forEach((path, i) => {
    const hit = bound.get(path);
    const c = checks[i]!;
    if (hit === undefined || c.status !== "sourced") return;
    const [v, other, own] = hit;
    const why = `the document writes ${typeof v === "string" ? v : String(v)} after "${other}", not after "${own}"`;
    checks[i] = new ValueCheck(c.step, c.where, c.value, c.kind, "unsourced", c.source, "misbound", why);
  });
}

/**
 * omissions: a check, status "omitted", and a finding for each null or blank field a source writes a value for
 * (`labels.omissions`), and the field on its line of the answer, in the answer's order.
 */
function omitted(answer: unknown, rep: GroundReport, docs: lab.Doc[], tools: [string, string][]): GroundReport {
  const found = lab.omissions(answer, docs);
  if (!found.length) return rep;
  const checks = [...rep.checks];
  const paths = [...rep.paths];
  const findings = [...rep.findings];
  const quotes = new Map<string, Quote>();
  const add = new Map<string, string>();
  for (const o of found) {
    const d = docs[o.source]!;
    const text = lab.quote(d, o.start, o.end);
    const why = `the document writes "${text}" but ${o.path} is empty`;
    const value = o.value ?? "null";
    checks.push(new ValueCheck(0, "text", value, "field", "omitted", tools[o.source]![0], o.how, why));
    paths.push(o.path);
    findings.push(new Finding("omitted", "warn", 0, why, "text"));
    quotes.set(o.path, { start: d.point(o.start), end: d.point(o.end), text });
    add.set(o.path, value.replace(BREAKS, " "));
  }
  const lines = rep.fields.length ? rep.answer.split("\n") : [];
  const out: string[] = [];
  const fieldsOut: string[] = [];
  let k = 0;
  for (const path of slots(answer)) {
    if (k < rep.fields.length && rep.fields[k] === path) {
      out.push(lines[k]!);
      fieldsOut.push(path);
      k++;
    } else if (add.has(path)) {
      out.push(`${path}: ${add.get(path)!}`);
      add.delete(path);
      fieldsOut.push(path);
    }
  }
  return new GroundReport(out.join("\n"), checks, findings, rep.sources, rep.given, paths, fieldsOut, quotes);
}

/** The path of each field of a JSON value, in order: `leaves`'s, with nulls and blank strings. */
function slots(x: unknown, path = ""): string[] {
  if (Array.isArray(x)) return x.flatMap((v, i) => slots(v, `${path}[${i}]`));
  if (isPlain(x)) return Object.entries(x).flatMap(([k, v]) => slots(v, path ? `${path}.${k}` : k));
  return typeof x === "boolean" ? [] : [path];
}

// rows: a value read from another record's row of a list
const ROW_MIN = 3; // located values a record needs before its row is known
const ANCHOR_MAXLOC = 1; // located values a record may have for its names to anchor its row
const ANCHOR_MIN = 4; // characters a name needs to anchor a row
const SHARED = 10; // records of a list holding one value in one field: a page or a rate, no one record's
const DIGIT = /[0-9]/;
const UPPER = /[A-Z]+/g;

type LineNumbers = [Map<number, Set<number>>, string, number[], Map<string, Set<number>>];

// a long source's numbers are read once, for every answer checked against it (the last 64; never changed)
const FIGURES = new Map<string, Figure[]>();

/** The numbers a source writes. */
function figuresOf(raw: string): Figure[] {
  if (raw.length <= 2000) return extractNumbers(raw);
  const hit = FIGURES.get(raw);
  if (hit !== undefined) {
    FIGURES.delete(raw);
    FIGURES.set(raw, hit);
    return hit;
  }
  const got = extractNumbers(raw);
  if (FIGURES.size >= 64) FIGURES.delete(FIGURES.keys().next().value!);
  FIGURES.set(raw, got);
  return got;
}

/** Each number a source writes (as `asWritten` reads it), with the lines it stands on (where it starts); the text, ASCII lowercased; and where each line starts. */
function lineNumbers(raw: string): LineNumbers {
  const starts = [0];
  for (let at = raw.indexOf("\n"); at >= 0; at = raw.indexOf("\n", at + 1)) starts.push(at + 1);
  const by = new Map<number, Set<number>>();
  for (const f of figuresOf(raw)) {
    const k = lineAt(starts, f.start);
    for (const v of asWritten(f)) {
      const s = by.get(v);
      if (s) s.add(k);
      else by.set(v, new Set([k]));
    }
  }
  return [by, raw.replace(UPPER, (m) => m.toLowerCase()), starts, new Map()];
}

const ALNUM = /[a-z0-9]/;

/** The lines where `t` (lowercased) stands as written in `low`, not inside a longer word. */
function linesOfText(t: string, [, low, starts, found]: LineNumbers): Set<number> {
  const hit = found.get(t);
  if (hit !== undefined) return hit;
  const out = new Set<number>();
  const first = ALNUM.test(t[0]!);
  const last = ALNUM.test(t[t.length - 1]!);
  for (let s = low.indexOf(t); s >= 0; s = low.indexOf(t, s + 1)) {
    if (first && s > 0 && ALNUM.test(low[s - 1]!)) continue; // inside a longer word
    if (last && s + t.length < low.length && ALNUM.test(low[s + t.length]!)) continue;
    out.add(lineAt(starts, s));
  }
  found.set(t, out);
  return out;
}

// a long source's line index is read once, for every answer checked against it (the last 64)
const LINES = new Map<string, LineNumbers>();

function linesOf(raw: string): LineNumbers {
  if (raw.length <= 2000) return lineNumbers(raw);
  const hit = LINES.get(raw);
  if (hit !== undefined) {
    LINES.delete(raw);
    LINES.set(raw, hit);
    return hit;
  }
  const got = lineNumbers(raw);
  if (LINES.size >= 64) LINES.delete(LINES.keys().next().value!);
  LINES.set(raw, got);
  return got;
}

/** A whole number under 100: a count or a line number, which stands on many rows by chance. */
function small(v: number): boolean {
  return Number.isInteger(v) && Math.abs(v) < 100;
}

/** The last index in sorted `xs` whose value is at most `v`. */
function lineAt(xs: readonly number[], v: number): number {
  let lo = 0;
  let hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid]! <= v) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

/**
 * The lines of `raw` each located value of a record stands on: a number (not 0, not `small`), or a string of
 * six characters or more holding a digit (an ID, a date: it anchors the row, and is not flagged).
 */
function located(record: ReadonlyMap<string, unknown>, lines: LineNumbers): Map<string, Set<number>> {
  const by = lines[0];
  const out = new Map<string, Set<number>>();
  for (const [k, v] of record) {
    let got: Set<number> | undefined;
    if (typeof v === "number") {
      if (v !== 0 && !small(v)) got = by.get(Math.abs(v));
    } else if (typeof v === "string") {
      const t0 = strip(v, WS);
      if ([...t0].length >= 6 && !v.includes("\n") && DIGIT.test(v)) {
        got = linesOfText(t0.replace(UPPER, (m) => m.toLowerCase()), lines);
      }
    }
    if (got !== undefined && got.size) out.set(k, got);
  }
  return out;
}

/** A record's row: the one line most of its located values share, two at least, of three located at least; null when two lines tie. */
function rowOf(where: ReadonlyMap<string, Set<number>>): number | null {
  if (where.size < ROW_MIN) return null;
  const count = new Map<number, number>();
  for (const lines of where.values()) for (const line of lines) count.set(line, (count.get(line) ?? 0) + 1);
  let best = 0;
  for (const c of count.values()) if (c > best) best = c;
  const tops = [...count].filter(([, c]) => c === best).map(([line]) => line);
  if (best < 2 || 2 * best <= where.size || tops.length > 1) return null;
  return tops[0]!;
}

/**
 * The line a record's names stand on: each string field with no digit, of `ANCHOR_MIN` characters or more and a
 * letter, written on exactly one line of the source (not inside a longer word); null unless there is one and they agree.
 */
function anchor(record: ReadonlyMap<string, unknown>, lines: LineNumbers): number | null {
  const spots = new Set<number>();
  for (const v of record.values()) {
    if (typeof v !== "string" || v.includes("\n") || DIGIT.test(v)) continue;
    const t = strip(v, WS);
    if ([...t].length < ANCHOR_MIN || !LETTER.test(t)) continue;
    const got = linesOfText(t.replace(UPPER, (m) => m.toLowerCase()), lines);
    if (got.size === 1) for (const line of got) spots.add(line);
  }
  return spots.size === 1 ? spots.values().next().value! : null;
}

/** A record's row, its located values, and whether its names gave the row: the row its located values give, or, with at most `ANCHOR_MAXLOC` of them, the line its names stand on when they agree on one. */
function home(
  record: ReadonlyMap<string, unknown>,
  lines: LineNumbers,
): [number | null, Map<string, Set<number>>, boolean] {
  const where = located(record, lines);
  if (where.size <= ANCHOR_MAXLOC) {
    const row = anchor(record, lines);
    if (row !== null) return [row, where, true];
  }
  return [rowOf(where), where, false];
}

/** [record path, field, other record's path] for each number field of a list's record read from another record's row. */
function misread(items: readonly [string, Map<string, unknown>][], raw: string): [string, string, string][] {
  const lines = linesOf(raw);
  const homes = items.map(([path, record]) => [path, record, ...home(record, lines)] as const);
  const held = new Map<string, number>(); // `${field}|${value}`: the records of the list holding it
  for (const [, record] of items) {
    for (const [k, v] of record) {
      if (typeof v !== "number") continue;
      const key = `${k}|${Math.abs(v)}`;
      held.set(key, (held.get(key) ?? 0) + 1);
    }
  }
  const rows = [...new Set(homes.flatMap(([, , h]) => (h === null ? [] : [h])))].sort((a, b) => a - b);
  const owner = new Map<string, Set<number>>(); // `${row}|${field}`: the values the records on that row hold
  const holder = new Map<number, string>(); // row: the first record on it
  for (const [path, record, h] of homes) {
    if (h === null) continue;
    if (!holder.has(h)) holder.set(h, path);
    for (const [k, v] of record) {
      if (typeof v !== "number") continue;
      const key = `${h}|${k}`;
      const s = owner.get(key);
      if (s) s.add(Math.abs(v));
      else owner.set(key, new Set([Math.abs(v)]));
    }
  }
  const out: [string, string, string][] = [];
  for (const [path, record, h, where, named] of homes) {
    if (h === null) continue;
    const end = rows.find((r) => r > h) ?? Number.MAX_SAFE_INTEGER;
    for (const [k, lines] of where) {
      const v = record.get(k);
      if (typeof v !== "number" || small(v)) continue;
      if ([...lines].some((line) => h <= line && line < end)) continue; // in its own block
      const value = Math.abs(v);
      if (named && held.get(`${k}|${value}`)! >= SHARED) continue; // a value many records hold names no one record's row
      const other = [...lines].sort((a, b) => a - b).find((r) => r !== h && owner.get(`${r}|${k}`)?.has(value));
      if (other !== undefined) out.push([path, k, holder.get(other)!]);
    }
  }
  return out;
}

/** [list path, record path, scalar fields] for each object directly inside an array, at any depth. */
function records(x: unknown, path = ""): [string, string, Map<string, unknown>][] {
  const out: [string, string, Map<string, unknown>][] = [];
  if (Array.isArray(x)) {
    x.forEach((v, i) => {
      const p = `${path}[${i}]`;
      if (isPlain(v)) out.push([path, p, new Map(Object.entries(v).filter(([, w]) => !Array.isArray(w) && !isPlain(w)))]);
      out.push(...records(v, p));
    });
  } else if (isPlain(x)) {
    for (const [k, v] of Object.entries(x)) out.push(...records(v, path ? `${path}.${k}` : k));
  }
  return out;
}

/** rows: mark each number field of a list's record that was read from another record's row. */
function rowsCheck(answer: unknown, rep: GroundReport): void {
  const lists = new Map<string, [string, Map<string, unknown>][]>();
  for (const [at, path, record] of records(answer)) {
    const l = lists.get(at);
    if (l) l.push([path, record]);
    else lists.set(at, [[path, record]]);
  }
  const index = new Map<string, number>();
  rep.paths.forEach((p, i) => index.set(p, i));
  const tools = rep.given.filter(([ref]) => !ref.startsWith("user")).map(([, raw]) => raw);
  const checks = rep.checks as ValueCheck[];
  for (const items of lists.values()) {
    if (items.length < 2) continue;
    for (const raw of tools) {
      for (const [path, k, other] of misread(items, raw)) {
        const i = index.get(`${path}.${k}`);
        const c = i === undefined ? undefined : checks[i];
        if (c === undefined || c.status !== "sourced" || c.kind !== "number") continue;
        const why = `on the row of ${other}, whose ${k} it is, not on ${path}'s row`;
        checks[i!] = new ValueCheck(c.step, c.where, c.value, "number", "unsourced", c.source, "misbound", why);
      }
    }
  }
}

/** The report on each field, and the sources as [reference, text]. */
function fields(answer: unknown, monitor: () => RunMonitor, opts: GroundOptions): [GroundReport, [string, string][]] {
  let m = monitor();
  const known = m.store.sources.length;
  let numbers: [number, number, string][] | null = null; // [value, place, reference]: read on first need
  let flats: string[] | null = null;
  const lines: string[] = [];
  const fields: string[] = [];
  const checks: ValueCheck[] = [];
  const paths: string[] = [];
  const findings: Finding[] = [];
  for (const [path, v] of leaves(answer)) {
    fields.push(path);
    if (typeof v === "string") {
      lines.push(`${path}: ${v.replace(BREAKS, " ")}`);
      flats ??= m.store.sources.filter((s) => s.kind === "tool").map((s) => flat(s.raw));
      const [got, found] = checkText(m, v, opts, false);
      if (got.length === 0 && DIGIT.test(v)) {
        // digits no check reached: "25.000", "x2", "04/06/"
        const raws = m.store.sources.filter((s) => s.kind === "tool").map((s) => s.raw);
        digitsCheck(v, raws, flats, got, found, m.step);
      }
      let rest = v;
      for (const c of got) rest = rest.replace(shown(c), " ");
      if (LETTER.test(rest)) {
        // words beyond its checked values ("March 14, 2024" has none)
        const tools = m.store.sources.filter((s) => s.kind === "tool").map((s): [string, string] => [s.ref(), s.raw]);
        const n = got.length;
        extractive(v, got, found, tools, m.step, flats, true);
        if (opts.near === true && got.length === n) nearCheck(v, rest, got, found, m.step, flats);
      }

      wordlessCheck(v, flats ?? [], got, found, m.step);
      if (m.store.sources.length !== known) m = monitor(); // a total it worked out is no source for the next field
      checks.push(...got);
      for (let i = 0; i < got.length; i++) paths.push(path);
      findings.push(...found);
      continue;
    }
    const lit = String(v);
    lines.push(`${path}: ${lit}`);
    if (numbers === null) {
      const all: [number, number, string][] = [];
      m.store.sources.forEach((s, k) => {
        if (s.kind === "tool" || s.kind === "user" || s.kind === "system") for (const f of figuresOf(s.raw)) for (const x of asWritten(f)) all.push([x, k, s.ref()]);
      });
      numbers = all.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0));
    }
    const want = Math.abs(v);
    const tol = 1e-9 * Math.max(1, want);
    let lo = 0;
    let hi = numbers.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (numbers[mid]![0] < want - tol) lo = mid + 1;
      else hi = mid;
    }
    let hit: [number, number, string] | null = null; // the first source writing it, of those within the tolerance
    for (let i = lo; i < numbers.length && numbers[i]![0] - want <= tol; i++) if (hit === null || numbers[i]![1] < hit[1]) hit = numbers[i]!;
    checks.push(hit ? new ValueCheck(m.step, "text", lit, "number", "sourced", hit[2], "exact") : new ValueCheck(m.step, "text", lit, "number", "unsourced"));
    paths.push(path);
  }
  const tools = m.store.sources.filter((s) => s.kind === "tool").map((s): [string, string] => [s.ref(), s.raw]);
  return [new GroundReport(lines.join("\n"), checks, findings, new Map(m.store.sources.map((s) => [s.ref(), s.raw])), givenOf(m), paths, fields), tools];
}

function labelled(sources: unknown): [string, unknown][] {
  if (sources === undefined || sources === null) return [];
  if (sources instanceof Map) return [...sources].map(([k, v]) => [String(k), v]);
  if (!Array.isArray(sources)) return [["source1", sources]];
  return sources.map((s, i) => [`source${i + 1}`, s]);
}

// the scale a question asks an answer in ("Answer in USD millions", "in billions") and one a source states its
// figures in ("(in thousands)")
const ASKED_SCALE = re(String.raw`\b(?:in|answer in|in units of|state answer in)[ \t\n\r\f\v]+(?:usd|us\$|\$|dollars)?[ \t\n\r\f\v]*(thousands|millions|billions)\b`, "i");
const STATED_SCALE = re(String.raw`\bin[ \t\n\r\f\v]+(thousands|millions|billions)\b`, "i");
const SCALE: Record<string, number> = { thousands: 1e3, millions: 1e6, billions: 1e9 };
const DECIMALS = /\.([0-9]+)/;

/**
 * An unsourced number that is a source's figure in the scale the question asks for, at the precision the
 * answer writes it ("$55.60" for 55,596 "in millions" when the question says "Answer in USD billions"; ".00"
 * after a whole figure is formatting): sourced, `scaled`.
 */
function questionScale(checks: ValueCheck[], given: [string, string][], asks: string[]): void {
  const todo = checks.flatMap((c, i) => (c.kind === "number" && c.status !== "sourced" && !c.how ? [i] : []));
  if (!todo.length) return;
  let want: string | null = null;
  for (const q of asks) {
    const hit = ASKED_SCALE.exec(q);
    if (hit) {
      want = hit[1]!.toLowerCase();
      break;
    }
  }
  if (want === null) return;
  const stating: [string, string, Figure[]][] = []; // [reference, scale word, its numbers]
  for (const [ref, raw] of given) {
    const hit = STATED_SCALE.exec(raw);
    if (hit) stating.push([ref, hit[1]!.toLowerCase(), extractNumbers(raw)]);
  }
  for (const i of todo) {
    const c = checks[i]!;
    const figs = extractNumbers(str(c.value), 1);
    if (!figs.length) continue;
    const v = Math.abs(figs[0]!.value);
    const d = DECIMALS.exec(figs[0]!.literal);
    const places = d === null || /^0+$/.test(d[1]!) ? 0 : d[1]!.length;
    const slack = 10 ** -places / 2 + 1e-9;
    for (const [ref, word, nums] of stating) {
      const k = SCALE[word]! / SCALE[want]!;
      const cell = nums.find((f) => Math.abs(Math.abs(f.value) * k - v) <= slack);
      if (cell !== undefined) {
        const why = `${fmt(Math.abs(cell.value))} in ${word}, in ${want} as the question asks`;
        checks[i] = new ValueCheck(c.step, c.where, c.value, c.kind, "sourced", ref, "scaled", why);
        break;
      }
    }
  }
}

// `extractive`: an answer is a span of a source when it is one after both are flattened: each character but an
// ASCII letter, digit, "_", "%", ".", "$" or "-" made a space, runs of space made one, lowered, a final "." cut
const NOT_SPAN = /[^A-Za-z0-9_%.$\- \t\n\r\f\v]/g;
const SPACES = /[ \t\n\r\f\v]+/g;
const YES: ReadonlySet<string> = new Set(["yes"]); // "no" is under three letters, never a content word

// a long source is flattened once, for every field and answer checked against it (the last 64)
const FLATS = new Map<string, string>();

function flat(s: string): string {
  if (s.length <= 2000) return flatten(s);
  const hit = FLATS.get(s);
  if (hit !== undefined) {
    FLATS.delete(s);
    FLATS.set(s, hit);
    return hit;
  }
  const got = flatten(s);
  if (FLATS.size >= 64) FLATS.delete(FLATS.keys().next().value!);
  FLATS.set(s, got);
  return got;
}

function flatten(s: string): string {
  let t = s.replace(NOT_SPAN, " ").replace(SPACES, " ").toLowerCase();
  let a = 0;
  let b = t.length;
  while (a < b && t[a] === " ") a++;
  while (b > a && t[b - 1] === " ") b--;
  while (b > a && t[b - 1] === ".") b--;
  while (b > a && t[b - 1] === " ") b--;
  t = t.slice(a, b);
  return t;
}

/**
 * A one-sentence answer that is not a span of a source and whose words no one source sentence holds: a
 * `sentence` check and an `unsupported_words` finding.
 */
function extractive(text: string, checks: ValueCheck[], findings: Finding[], given: [string, string][], step: number, flats: string[] | null = null, field = false): void {
  const f = flat(text);
  if (f && flats !== null && flats.some((g) => g.includes(f))) return; // a span: the same as below, sooner
  const rows = supportRows(text, given, { minWords: 1, letters: true, drop: YES });
  if (rows.length > 1) {
    sentences(text, f, rows, checks, findings, given, step, field);
    return;
  }
  if (rows.length !== 1 || rows[0]!.unsupported_share === 0) return;
  if (f && given.some(([, raw]) => flat(raw).includes(f))) return;
  const r = rows[0]!;
  let why = r.missing.length ? "no source holds " + r.missing.map((w) => `"${w}"`).join(", ") : "no one source sentence holds all its words";
  if (r.quote) why += `; the closest, in ${r.source}: "${r.quote.text}"`;
  checks.push(new ValueCheck(step, "text", r.text, "sentence", "unsourced", null, "extractive", why));
  findings.push(new Finding("unsupported_words", "warn", step, `"${r.text}": ${why}`, "text"));
}

// an answer or field read as two sentences or more
const BREAK = /[.!?][ \t\n\r\f\v]+|\n+/g;
const BEFORE = /([A-Za-z/&]+)$/;
const LOWER = /^\p{Ll}$/u;
// prettier-ignore
const ABBREVIATIONS = new Set([
  "inc", "co", "corp", "ltd", "llc", "lp", "llp", "plc", "mr", "mrs", "ms", "dr", "jr", "sr", "st",
  "no", "nos", "vs", "etc", "al", "cie", "bv", "nv", "sa", "ag", "gmbh", "pte", "pty", "dept",
  "univ", "assn", "intl", "bros", "mfg", "fka", "dba", "aka",
]);

/**
 * Every break `support` reads in `text` follows an initial ("W."), an abbreviation ("Inc.", "f/k/a.") or runs into
 * a lower-case letter: one sentence written with abbreviations.
 */
function oneSentence(text: string): boolean {
  for (const m of text.matchAll(BREAK)) {
    if (m[0][0] !== ".") return false;
    const before = BEFORE.exec(text.slice(0, m.index));
    const word = before ? before[1]!.toLowerCase().replaceAll("/", "") : "";
    const end = m.index + m[0].length;
    const after = end < text.length ? String.fromCodePoint(text.codePointAt(end)!) : "";
    if (word.length === 1 || ABBREVIATIONS.has(word) || (after && LOWER.test(after))) continue;
    return false;
  }
  return true;
}

/**
 * `extractive` for a text `support` reads as two sentences or more (`rows`, one per sentence), not a span of a
 * source. A field: a word of it that stands in no source. A text answer that is one sentence written with
 * abbreviations: a sentence whose words no one source sentence holds.
 */
function sentences(text: string, f: string, rows: SupportSentence[], checks: ValueCheck[], findings: Finding[], given: [string, string][], step: number, field: boolean): void {
  if (f && given.some(([, raw]) => flat(raw).includes(f))) return;
  if (!field && !oneSentence(text)) return; // a paragraph of real sentences: support() reads it, as before
  const bad = field ? rows : rows.filter((r) => r.unsupported_share > 0);
  const missing = [...new Set(bad.flatMap((r) => r.missing))];
  let why: string;
  if (missing.length) why = "no source holds " + missing.map((w) => `"${w}"`).join(", ");
  else if (field || !bad.length) return;
  else why = "no one source sentence holds all its words";
  checks.push(new ValueCheck(step, "text", text, "sentence", "unsourced", null, "extractive", why));
  findings.push(new Finding("unsupported_words", "warn", step, `"${text}": ${why}`, "text"));
}

// near: a string field's words near each other in one source
const NEAR_MIN = 200; // characters: the least window; a longer value's is three times its length
const WORDS = /[a-z0-9]+/g;
const PLACES = new Map<string, Map<string, number[]>>(); // each flattened source's words and where they start (the last 64)

function wordPlaces(f: string): Map<string, number[]> {
  const hit = PLACES.get(f);
  if (hit !== undefined) {
    PLACES.delete(f);
    PLACES.set(f, hit);
    return hit;
  }
  const out = new Map<string, number[]>();
  for (const m of f.matchAll(WORDS)) {
    const at = out.get(m[0]);
    if (at) at.push(m.index);
    else out.set(m[0], [m.index]);
  }
  if (PLACES.size >= 64) PLACES.delete(PLACES.keys().next().value!);
  PLACES.set(f, out);
  return out;
}

/** Every word of `words` (flattened) within W characters of one place `f` writes its rarest word. */
function near(words: string, f: string): boolean {
  const ws = [...new Set(words.match(WORDS) ?? [])];
  if (ws.length < 2) return true;
  const idx = wordPlaces(f);
  const spots = ws.map((w) => idx.get(w));
  if (!spots.every((x) => x !== undefined && x.length > 0)) return false;
  const at = spots as number[][];
  const w = Math.max(NEAR_MIN, 3 * words.length);
  const order = at.map((_, i) => i).sort((a, b) => at[a]!.length - at[b]!.length);
  for (const p of at[order[0]!]!) {
    let ok = true;
    for (const i of order.slice(1)) {
      const s = at[i]!;
      let lo = 0;
      let hi = s.length;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        if (s[mid]! < p - w) lo = mid + 1;
        else hi = mid;
      }
      if (lo >= s.length || s[lo]! > p + w) {
        ok = false;
        break;
      }
    }
    if (ok) return true;
  }
  return false;
}

/**
 * A string field `extractive` passed that is not a span and whose words (`rest`: the field with its checked
 * values taken out) stand near each other in no source: a `sentence` check and a finding.
 */
function nearCheck(text: string, rest: string, checks: ValueCheck[], findings: Finding[], step: number, flats: string[] | null): void {
  const f = flat(text);
  if (flats === null || !f || flats.some((g) => g.includes(f))) return;
  const words = flat(rest);
  if (flats.some((g) => near(words, g))) return;
  const why = "its words stand in the sources, but never near each other";
  checks.push(new ValueCheck(step, "text", text, "sentence", "unsourced", null, "extractive", why));
  findings.push(new Finding("unsupported_words", "warn", step, `"${text}": ${why}`, "text"));
}

// a string field that holds a number: its digits as written
const RUN = /[0-9]+(?:[.,][0-9]+)*/g;
const RUN_LETTERS = 3; // letters a field may hold beside its digits ("Rp 25.000", "x2", "13342B105")
const LETTER_G = /\p{L}/gu;
const RUNS_IN = new Map<string, Set<string>>(); // each source's runs of digits (the last 256)
const SIDE_BY_SIDE = new Map<string, RegExp>(); // (the last 4096)

function runsIn(raw: string): Set<string> {
  const hit = RUNS_IN.get(raw);
  if (hit !== undefined) {
    RUNS_IN.delete(raw);
    RUNS_IN.set(raw, hit);
    return hit;
  }
  const out = new Set(raw.match(RUN) ?? []);
  if (RUNS_IN.size >= 256) RUNS_IN.delete(RUNS_IN.keys().next().value!);
  RUNS_IN.set(raw, out);
  return out;
}

function sideBySide(runs: string[]): RegExp {
  const key = runs.join("\u0000");
  let re = SIDE_BY_SIDE.get(key);
  if (re === undefined) {
    re = new RegExp("(?<![0-9])" + runs.map((x) => x.replace(/[.]/g, "\\.")).join("[^0-9A-Za-z]{1,3}") + "(?![0-9])");
    if (SIDE_BY_SIDE.size >= 4096) SIDE_BY_SIDE.delete(SIDE_BY_SIDE.keys().next().value!);
    SIDE_BY_SIDE.set(key, re);
  }
  return re;
}

/**
 * A string field with digits, at most three letters, and no check: a number the schema types as a string
 * ("25.000", "Rp 25.000", "x2", a date cut short as "04/06/"). Its run of digits must be written as such in a
 * source; two or more runs in one source, in order, each pair apart by one to three characters that are neither
 * letter nor digit. Or the field is a span of a source, flattened ("13342B105" written "13342B 105"). Otherwise an
 * unsourced `number` check.
 */
function digitsCheck(text: string, raws: string[], flats: string[] | null, checks: ValueCheck[], findings: Finding[], step: number): void {
  if ((text.match(LETTER_G) ?? []).length > RUN_LETTERS) return;
  const runs = text.match(RUN) ?? [];
  if (runs.length === 1) {
    if (raws.some((r) => runsIn(r).has(runs[0]!))) return;
  } else if (raws.some((r) => runs.every((x) => r.includes(x)) && sideBySide(runs).test(r))) return;
  const f = flat(text);
  if (f && (flats ?? []).some((g) => g.includes(f))) return;
  const missing = runs.filter((x) => !raws.some((r) => runsIn(r).has(x)));
  const shownRuns = (missing.length ? missing : runs).map((x) => `"${x}"`).join(", ");
  const why = missing.length ? `no source writes ${shownRuns}` : `no source writes ${shownRuns} together, in that order`;
  checks.push(new ValueCheck(step, "text", text, "number", "unsourced", null, "as_written", why));
  findings.push(new Finding("unsourced", "warn", step, `"${text}": ${why}`, "text"));
}

// a string field with letters, no content word and no check: as written in a source
const WORDLESS_WHY = "no source writes this value, punctuation and spacing aside";

/**
 * A string field with letters, no content word and no check ("Sa 6p-630p", "2025-2A", "WHO"): nothing else reads
 * it. It must be a span of a source, flattened, unless it is only initials ("N M", "L.U.R."), which a form splits
 * and joins at will, or the same value written twice ("530a-6a 530a-6a") and one of its halves is a span.
 * Otherwise an unsourced `sentence` check.
 */
function wordlessCheck(text: string, flats: string[], checks: ValueCheck[], findings: Finding[], step: number): void {
  if (checks.length || !LETTER.test(text)) return;
  const f = flat(text);
  if (!f || flats.some((g) => g.includes(f))) return;
  if (supportRows(text, [], { minWords: 1, letters: true, drop: YES }).length) return; // a content word: extractive reads it
  const tokens = f.match(WORDS) ?? [];
  if (tokens.every((t) => t.length === 1 && !DIGIT.test(t))) return;
  const chars = tokens.join("");
  const half = Math.floor(chars.length / 2);
  if (half && chars.slice(0, half) === chars.slice(half)) {
    let seen = 0;
    let cut = 0;
    while (seen < half) if (ALNUM.test(f[cut++]!)) seen++;
    const a = flat(f.slice(0, cut));
    const b = flat(f.slice(cut));
    if (flats.some((g) => (a && g.includes(a)) || (b && g.includes(b)))) return;
  }
  checks.push(new ValueCheck(step, "text", text, "sentence", "unsourced", null, "as_written", WORDLESS_WHY));
  findings.push(new Finding("unsourced", "warn", step, `"${text}": ${WORDLESS_WHY}`, "text"));
}

// near with rows: a record's string composed from its row and its group heading
const NEAR_WHY = "its words stand in the sources, but never near each other";
const LETTER_ANY = /\p{L}/u;

function lineText(raw: string, starts: readonly number[], k: number): string {
  return raw.slice(starts[k], k + 1 < starts.length ? starts[k + 1]! - 1 : raw.length);
}

/**
 * The words on a record's row and the line either side of it, and on the nearest line above the row that holds no
 * digit and some letter: its group heading (the issuer of a bond schedule). Only the nearest: one further up can
 * be the heading of the group before, and a name taken from it is a misread.
 */
function rowWords(raw: string, starts: readonly number[], row: number): Set<string> {
  const parts: string[] = [];
  for (let k = Math.max(0, row - 1); k < Math.min(starts.length, row + 2); k++) parts.push(lineText(raw, starts, k));
  for (let k = row - 1; k >= 0; k--) {
    const t = lineText(raw, starts, k);
    if (!DIGIT.test(t) && LETTER_ANY.test(t)) {
      parts.push(t);
      break;
    }
  }
  return new Set(flatten(parts.join("\n")).match(WORDS) ?? []);
}

/**
 * near and rows: a record's string field `near` flagged passes when every word of it, its checked values aside,
 * stands on or beside the record's row or in the heading above it, in one source.
 */
function composed(answer: unknown, rep: GroundReport): void {
  const checks = rep.checks as ValueCheck[];
  const paths = rep.paths as string[];
  const near = new Map<string, number>();
  checks.forEach((c, i) => {
    if (c.how === "extractive" && c.explanation === NEAR_WHY) near.set(paths[i]!, i);
  });
  if (!near.size) return;
  const own = new Map<string, ValueCheck[]>();
  checks.forEach((c, i) => {
    const p = paths[i]!;
    if (near.has(p) && c.kind !== "sentence") {
      const l = own.get(p);
      if (l) l.push(c);
      else own.set(p, [c]);
    }
  });
  const tools = rep.given.filter(([ref]) => !ref.startsWith("user")).map(([, raw]) => raw);
  const drop = new Set<number>();
  for (const [, path, record] of records(answer)) {
    const keys = [...record.keys()].filter((k) => near.has(`${path}.${k}`));
    if (!keys.length) continue;
    for (const raw of tools) {
      const lines = linesOf(raw);
      const [row] = home(record, lines);
      if (row === null) continue;
      const have = rowWords(raw, lines[2], row);
      for (const k of keys) {
        let rest = record.get(k) as string;
        for (const c of own.get(`${path}.${k}`) ?? []) rest = rest.replace(shown(c), " ");
        if ((flat(rest).match(WORDS) ?? []).every((w) => have.has(w))) drop.add(near.get(`${path}.${k}`)!);
      }
    }
  }
  if (!drop.size) return;
  const gone = [...drop].sort((a, b) => a - b).map((i) => `"${str(checks[i]!.value)}": ${NEAR_WHY}`);
  for (const i of [...drop].sort((a, b) => b - a)) {
    checks.splice(i, 1);
    paths.splice(i, 1);
  }
  const findings = rep.findings as Finding[];
  for (const msg of gone) {
    const j = findings.findIndex((f) => f.type === "unsupported_words" && f.message === msg);
    findings.splice(j, 1);
  }
}

/**
 * A value's status: "sourced", "unsourced", "miscomputed" for a result its own arithmetic does not give,
 * "contradicted" for a number a source holds that the answer gives the wrong year or direction (or a field's
 * value the document writes after another field's label), "omitted" for a field left empty whose label the
 * document prints with a value, or "inconsistent" for a field whose number breaks a relation the document's own
 * numbers keep.
 */
function statusOf(c: ValueCheck): GroundStatus {
  if (c.status === "sourced" || c.status === "omitted" || c.status === "inconsistent") return c.status;
  if (c.how === "misbound" || c.how === "direction") return "contradicted";
  return c.how === "arithmetic" ? "miscomputed" : "unsourced";
}

const MARKS: Partial<Record<GroundStatus, string>> = { unsourced: " [not in sources]", miscomputed: " [miscomputed]", contradicted: " [contradicted]", omitted: " [omitted]", inconsistent: " [inconsistent]" };
/** the checks whose explanation `explain()` and `citations()` give */
const EXPLAINED: ReadonlySet<string> = new Set(["misbound", "direction", "extractive", "verbatim"]);

const DIGITS = /[0-9][0-9,]*(?:\.[0-9]+)?/;
const NOT_DIGIT = /[^0-9.]/g;

/**
 * A number check's value and the place value of its last digit as written, zeros included ("6,000" is to
 * the unit, "$1.2 million" to 100,000): a sum or mean an answer works out gives every digit.
 */
function numberOf(c: ValueCheck): [number, number] | null {
  const figs = extractNumbers(str(c.value), 1);
  if (!figs.length) return null;
  const f = figs[0]!;
  const digits = DIGITS.exec(f.literal);
  const plain = digits ? Number(digits[0].replace(/,/g, "")) : 0;
  if (!plain) return [Math.abs(f.value), f.unit || 1];
  const dot = digits![0].indexOf(".");
  const dec = dot >= 0 ? digits![0].length - dot - 1 : 0;
  return [Math.abs(f.value), Math.abs(f.value) / plain / 10 ** dec];
}

/**
 * The values of results the written arithmetic gives: as read ("$1.32 billion" is 1.32e9), and as their
 * digits alone (1.32), since an answer may mention a result either way.
 */
function resultsOf(text: string, good: readonly arith.Worked[]): number[] {
  const out: number[] = [];
  for (const { start: s, end: e } of good) {
    const figs = extractNumbers(text.slice(s, e), 1);
    if (figs.length) out.push(Math.abs(figs[0]!.value));
    const digits = text.slice(s, e).replace(NOT_DIGIT, "");
    if (digits && (digits.match(/\./g) ?? []).length <= 1 && digits !== ".") out.push(Number(digits));
  }
  return out;
}

function derived(c: ValueCheck, how: string): ValueCheck {
  return new ValueCheck(c.step, c.where, c.value, c.kind, "sourced", "text", how, "");
}

/**
 * Recompute the arithmetic `text` writes out, in place: results it gives are sourced wherever they are
 * mentioned, values that are sums, means or differences of sourced values the answer states are sourced,
 * and results it does not give become `arithmetic` findings.
 */
/** Returns the results the written arithmetic gives. */
function recompute(text: string, checks: ValueCheck[], findings: Finding[], mode: arith.ArithmeticMode, step: number): arith.Worked[] {
  const read = new Map<string, [number, number] | null>();
  const number = (c: ValueCheck): [number, number] | null => {
    const key = str(c.value);
    if (!read.has(key)) read.set(key, numberOf(c));
    return read.get(key)!;
  };
  // a result the answer works out, mentioned before or after the arithmetic that gives it
  const workedOut: number[] = [];
  for (const c of checks)
    if (c.kind === "number" && c.status === "sourced" && (c.source === "text" || c.source === "derived")) {
      const v = number(c);
      if (v !== null) workedOut.push(v[0]);
    }
  if (workedOut.length)
    checks.forEach((c, i) => {
      if (c.kind === "number" && c.status !== "sourced") {
        const v = number(c);
        if (v !== null && workedOut.some((w) => arith.same(v[0], w))) checks[i] = derived(c, "derived:forward");
      }
    });
  const [worked, wrong, operands] = arith.read(text, mode);
  for (const bad of wrong) {
    const literal = arith.strip(text.slice(bad.start, bad.end));
    const message = arith.describe(bad, literal);
    const check = new ValueCheck(step, "text", literal, "number", "unsourced", null, "arithmetic", message);
    // every mention of a miscomputed result is that result
    const at = checks.flatMap((c, i) => (c.kind === "number" && str(c.value) === literal ? [i] : []));
    if (!at.length || at.some((i) => checks[i]!.how === "arithmetic")) checks.push(check);
    for (const i of at)
      if (checks[i]!.how !== "arithmetic") checks[i] = new ValueCheck(checks[i]!.step, "text", literal, "number", "unsourced", null, "arithmetic", message);
    findings.push(new Finding("arithmetic", "warn", step, message, "text"));
  }
  const left = checks.flatMap((c, i) => (c.kind === "number" && c.status !== "sourced" ? [i] : []));
  if (!left.length) return worked;
  const unsourced: number[] = [];
  for (const i of left) {
    const v = number(checks[i]!);
    if (v !== null) unsourced.push(v[0]);
  }
  const good = vouched(worked, unsourced);
  const results = resultsOf(text, good);
  const figs = extractNumbers(text).filter((f) => !f.isPercent);
  // the values found in a source as written, not worked out in the answer
  const found: number[] = [];
  for (const c of checks)
    if (c.kind === "number" && c.status === "sourced" && !(c.how ?? "").startsWith("derived") && c.source !== "text" && c.source !== "derived") {
      const v = number(c);
      if (v !== null) found.push(v[0]);
    }
  const stated = figs.map((f) => Math.abs(f.value)).filter((x) => found.some((y) => arith.same(x, y)));
  for (const i of left) {
    const c = checks[i]!;
    if (c.how === "arithmetic") continue;
    const v = number(c);
    if (v === null) continue;
    let ok = results.some((r) => arith.same(v[0], r));
    if (!ok) {
      // a value written as an operand of arithmetic must come from a source, not from other arithmetic
      const places = figs.filter((f) => arith.same(Math.abs(f.value), v[0]));
      const operand = places.some((f) => operands.some(([s, e]) => f.start < e && s < f.end));
      ok = !operand && arith.aggregate(v[0], v[1], stated);
    }
    if (ok) checks[i] = derived(c, "derived:worked");
  }
  return worked;
}

/**
 * The results none of whose operands is a value no source gives: the answer does not vouch for itself
 * ("Pay $300 + $113 = $413" with neither amount in a source).
 */
function vouched(worked: readonly arith.Worked[], unsourced: readonly number[]): arith.Worked[] {
  return worked.filter((w) => !w.operands.some((n) => [1, n.scale].some((k) => unsourced.some((u) => arith.same(Math.abs(n.value) * k, u)))));
}

const PERCENT_SIGN = /%|[Pp][Ee][Rr][Cc][Ee][Nn][Tt]/;

/** The figures `percentages` checks, in order. */
function percentFigures(figs: readonly Figure[], miscomputed: ReadonlySet<string>): Figure[] {
  return figs.filter((f) => f.isPercent && !miscomputed.has(f.literal) && PERCENT_SIGN.test(f.literal));
}

/** Add a check for each percentage `text` states (figured/percentages). */
function percentages(text: string, checks: ValueCheck[], sources: [string, string][], worked: readonly arith.Worked[], mode: arith.ArithmeticMode, step: number): void {
  const figs = extractNumbers(text);
  if (!figs.some((f) => f.isPercent)) return;
  const slack = mode === "lenient" ? arith.SLACK : 0;
  const where = pct.pool(sources);
  // the values the answer states that are sourced, and the results of its arithmetic none of whose operands
  // is unsourced, by the checks as they now stand
  const found: number[] = [];
  const unsourced: number[] = [];
  for (const c of checks) {
    const v = c.kind === "number" ? numberOf(c) : null;
    if (v !== null) (c.status === "sourced" ? found : unsourced).push(v[0]);
  }
  const stated = figs.filter((f) => !f.isPercent && found.some((x) => arith.same(Math.abs(f.value), x))).map((f) => f.value);
  const good = vouched(worked, unsourced);
  const miscomputed = new Set(checks.filter((c) => c.how === "arithmetic").map((c) => str(c.value)));
  const results = resultsOf(text, good);
  const first = checks.length;
  // "0.0473 or 4.73%" reads as a range of percentages: only a figure written as one is checked
  const mine = percentFigures(figs, miscomputed);
  for (const f of mine) {
    const p = Math.abs(f.value);
    const tol = pct.tolerance(p, f.unit || 1, slack);
    // a result the answer works out, here or at another mention ("= 0.1148 or 11.48%")
    if (good.some((w) => f.start < w.end && w.start < f.end) || results.some((r) => Math.abs(r - p) <= tol || Math.abs(100 * r - p) <= tol)) {
      checks.push(new ValueCheck(step, "text", f.literal, "percent", "sourced", "text", "derived:arithmetic"));
      continue;
    }
    const hit = pct.find(p, f.unit || 1, where, stated, slack);
    if (hit === null) checks.push(new ValueCheck(step, "text", f.literal, "percent", "unsourced"));
    else checks.push(new ValueCheck(step, "text", f.literal, "percent", "sourced", hit.source ?? "text", hit.how, hit.explanation));
  }
  // the sum, mean or difference of percentages the answer states and are found ("(73% + 62%) / 2 = 67.5%",
  // "50.9% to 40.0%, down 10.9 points")
  const credited = mine.filter((_, i) => checks[first + i]!.status === "sourced").map((f) => f.value);
  mine.forEach((f, i) => {
    const c = checks[first + i]!;
    if (c.status !== "sourced" && arith.aggregate(Math.abs(f.value), f.unit || 1, credited))
      checks[first + i] = new ValueCheck(c.step, "text", c.value, "percent", "sourced", "text", "derived:points");
  });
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

// a source as quoting reads it: lowercased, and its code points (null when it has no surrogate pairs, so a
// code point's index is its UTF-16 index); the last few sources, since a report quotes one source many times
type Quoted = { low: string; cps: string[] | null };
const QUOTED = new Map<string, Quoted>();

function quoted(raw: string): Quoted {
  let q = QUOTED.get(raw);
  if (q === undefined) {
    q = { low: asciiLower(raw), cps: /[\uD800-\uDFFF]/.test(raw) ? Array.from(raw) : null };
    if (QUOTED.size >= 8) QUOTED.delete(QUOTED.keys().next().value!);
    QUOTED.set(raw, q);
  }
  return q;
}

function quoteOf(raw: string, literal: string, kind: string, figure: number | null = null, figures: Map<string, Figure[]> = new Map()): Quote | null {
  if (!literal) return null;
  const { low, cps } = quoted(raw);
  const at16 = low.indexOf(asciiLower(literal));
  let span: [number, number] | null = at16 >= 0 ? [at16, at16 + literal.length] : null;
  if (span === null && kind === "time") {
    const times = extractTimes(literal);
    span = times.length ? timePosition(low, times[0]![1]) : null;
  } else if (span === null && kind === "date") {
    const keys = parseDates(literal);
    span = keys.size ? datePosition(raw, keys) : null;
  } else if (span === null && (kind === "number" || kind === "percent")) {
    if (figure === null) {
      const nums = extractNumbers(literal, 1);
      figure = nums.length ? Math.abs(nums[0]!.value) : null;
    }
    if (figure !== null) span = numberPosition(raw, figure, figures);
  }
  if (span === null) return null;
  const start = cps === null ? span[0] : codePoints(raw.slice(0, span[0]));
  const end = start + (cps === null ? span[1] - span[0] : codePoints(raw.slice(span[0], span[1])));
  const n = cps === null ? raw.length : cps.length;
  const a = Math.max(0, start - 40);
  const b = Math.min(n, end + 40);
  const text = (a ? "…" : "") + (cps === null ? raw.slice(a, b) : cps.slice(a, b).join("")).replace(/[ \t\n\r\f\v]+/g, " ").replace(/^ +| +$/g, "") + (b < n ? "…" : "");
  return { start, end, text };
}

// a year the answer states: 1800 to 2099, standing alone, not part of an amount, a decimal, a fraction, a time
// or an identifier
const YEAR = re(String.raw`(?<![A-Za-z0-9_.,$\u20ac\u00a3\u00a5/:#])(1[89][0-9]{2}|20[0-9]{2})(?![A-Za-z0-9_%]|[.,][0-9]|/[0-9])`);

/**
 * Add a check for each year `text` states that no other check holds (a date, an amount): found when a source
 * or the question writes it (`SourceStore.yearSource`). Format examples are skipped.
 */
function years(text: string, checks: ValueCheck[], store: SourceStore, step: number): void {
  const at = places(text, checks);
  for (const m of finditer(YEAR, text)) {
    const a = m.index;
    const b = a + m[1]!.length;
    if (at.some(([s, e]) => s < b && a < e) || isExample(text, a)) continue;
    const src = store.yearSource(Number(m[1]));
    if (src === null) checks.push(new ValueCheck(step, "text", m[1]!, "year", "unsourced"));
    else checks.push(new ValueCheck(step, "text", m[1]!, "year", "sourced", src.ref(), "exact"));
  }
}

/**
 * Mark the numbers found in a source that the answer contradicts: one it gives a year that a table puts under
 * another ("misbound"), and the second value of a change told the wrong way round ("direction").
 */
function contradictions(text: string, checks: ValueCheck[], given: [string, string][], step: number): void {
  const at = placed(text, checks);
  const nums: [number, number, string][] = [];
  const index = new Map<string, number>();
  const taken: [number, number][] = [];
  checks.forEach((c, i) => {
    const p = at[i];
    if (p === null || p === undefined) return;
    if (taken.some(([s, e]) => s < p[1] && p[0] < e)) return; // placed inside a value already read ("$89" within "$89 million")
    taken.push(p);
    if (c.kind === "number" && c.status === "sourced") {
      nums.push([p[0], p[1], shown(c)]);
      index.set(`${p[0]},${p[1]}`, i);
    }
  });
  for (const f of nums.length ? binding.misbound(text, nums, given) : []) {
    const i = index.get(`${f.start},${f.end}`)!;
    const c = checks[i]!;
    let why = `under ${f.cell.year} in its table, not ${f.year}`;
    if (f.same !== null) why += ` (${f.year}: ${fmt(f.same.value)})`;
    checks[i] = new ValueCheck(step, c.where, c.value, "number", "unsourced", f.cell.source, "misbound", why);
  }
  for (const d of binding.direction(text)) {
    let hit: number | null = null;
    for (const [k, i] of index) {
      const [s, e] = k.split(",").map(Number) as [number, number];
      if (s < d.end && d.start < e) {
        hit = i;
        break;
      }
    }
    if (hit !== null && checks[hit]!.how !== "misbound") {
      const c = checks[hit]!;
      checks[hit] = new ValueCheck(step, c.where, c.value, "number", "unsourced", c.source, "direction", d.words);
    }
  }
}

/** Where each check stands in `text`, as `citations()` places it: the n-th check of a value at its n-th mention. */
function placed(text: string, checks: readonly ValueCheck[]): ([number, number] | null)[] {
  const used = new Map<string, number>();
  const out: ([number, number] | null)[] = [];
  for (const c of checks) {
    const lit = shown(c);
    const n = used.get(lit) ?? 0;
    used.set(lit, n + 1);
    let at = -1;
    for (let k = 0; k <= n; k++) {
      at = lit ? text.indexOf(lit, at + 1) : -1;
      if (at < 0) break;
    }
    out.push(at >= 0 ? [at, at + lit.length] : null);
  }
  return out;
}

function places(text: string, checks: readonly ValueCheck[]): [number, number][] {
  return placed(text, checks).filter((p): p is [number, number] => p !== null);
}

/** The cell holding a contradicted number written in thousands, millions or billions ("104" for "$104 million"). */
function cellQuote(raw: string, literal: string, figures: Map<string, Figure[]>): Quote | null {
  const nums = extractNumbers(literal, 1);
  if (nums.length === 0) return null;
  const v = Math.abs(nums[0]!.value);
  for (const k of [1e3, 1e6, 1e9]) {
    const q = quoteOf(raw, literal, "number", v / k, figures);
    if (q !== null) return q;
  }
  return null;
}

function shown(c: ValueCheck): string {
  return str(c.value);
}
