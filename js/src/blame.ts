/**
 * Which retrieved chunks an answer used, and whether a fault is retrieval's or generation's. The mirror of
 * figured/blame.py.
 *
 * `GroundReport.utilization()` reads the answer against each chunk alone: the values that chunk sources
 * (`ground` with that chunk as the only source), and the share of the answer's words it holds, with its own
 * sentences ranked by the same. It is a report, computed on request, never part of `ok`.
 *
 * `blame(question, chunks, answer, reference)` says where a wrong answer went wrong:
 *
 * - `retrieval`: a value of the reference answer that no chunk (nor the question) holds;
 * - `generation`: a value of the answer that no chunk holds, a value of the reference that the chunks hold and
 *   the answer does not state, or an answer number that misstates a reference figure a chunk writes;
 * - `ok`: with a reference, every value of it is held and stated, and every value of the answer is held;
 * - `unknown`: nothing to decide on. Without a reference, the verdict is `generation` or `unknown`, never `ok`.
 *
 * A value is held by a chunk as `ground` holds it. The answer states a reference value only when it writes the
 * same value: numbers compared by value however written ("$1.5 million" is 1,500,000; sign aside), dates by
 * day, times by minute, other values by their letters and digits. There is no rounding tolerance there.
 *
 * Positions count code points, as in Python.
 */

import { AgentPolicy, type AgentPolicyOptions } from "./agents/monitor.ts";
import { extractTimes, parseDates, type DateKey } from "./agents/values.ts";
import { extractNumbers, type Figure } from "./extract.ts";
import { ground, type Citation, type GroundOptions, type GroundReport, type Quote } from "./ground.ts";
import { bounds, contentStems, cp, label, MIN_WORDS, trim } from "./support.ts";

export interface UtilizedValue {
  value: string;
  kind: string;
  /** where the value stands in the answer */
  start?: number;
  end?: number;
  /** where this chunk writes it, when it does as written */
  quote?: Quote;
}

export interface UtilizedSentence {
  start: number;
  end: number;
  text: string;
  /** the values whose quote starts in this sentence */
  values: string[];
  /** the largest share of one answer sentence's content words this sentence holds, 0 to 1 */
  words: number;
}

export interface Utilization {
  /** the chunk's label */
  source: string;
  /** the answer values the report sources that this chunk holds alone, in the answer's order */
  values: UtilizedValue[];
  /** the largest share of one answer sentence's content words this chunk holds, 0 to 1 */
  words: number;
  /** its sentences that hold a value or an answer word, ranked by values, then words, then place */
  sentences: UtilizedSentence[];
}

export type BlameVerdict = "retrieval" | "generation" | "ok" | "unknown";

export interface Blame {
  verdict: BlameVerdict;
  /** the answer's values that no chunk or the question holds (`ground`'s unsourced) */
  answer_unsourced: string[];
  /** with a reference: its values no chunk or the question holds */
  reference_unretrieved?: string[];
  /** with a reference: its values the chunks hold that the answer does not state, compared exactly */
  reference_omitted?: string[];
  /** with a reference: the answer's numbers that misstate a reference figure a chunk writes */
  answer_misstated?: string[];
  /** with a reference: the share of its values held (null when it states none) */
  retrieval_recall?: number | null;
}

/** The content stems of each answer sentence of MIN_WORDS or more; the whole answer's when none is. */
function answerRows(answer: string): string[][] {
  const rows: string[][] = [];
  for (const [s, e] of bounds(answer)) {
    const w = contentStems(answer, s, e);
    if (w.length >= MIN_WORDS) rows.push(w);
  }
  if (rows.length === 0) {
    const whole = contentStems(answer);
    if (whole.length) rows.push(whole);
  }
  return rows;
}

/** The largest share of one row's stems that `bag` holds; 0 with no row. */
function share(rows: readonly string[][], bag: ReadonlySet<string>): number {
  let best = 0;
  for (const row of rows) {
    let k = 0;
    for (const w of row) if (bag.has(w)) k++;
    if (k / row.length > best) best = k / row.length;
  }
  return best;
}

/**
 * `GroundReport.utilization()`: each source of `report`, in order (the question is not one), with the answer
 * values it holds alone, the largest share of one answer sentence's content words it holds, and its sentences
 * that hold a value or an answer word, ranked by the same. A structured answer has no sentences: RangeError.
 */
export function utilization(report: GroundReport): Utilization[] {
  if (report.fields.length) throw new RangeError("utilization() reads a text answer, not a structured extraction");
  const answer = report.answer;
  const rows = answerRows(answer);
  const sourced = report.citations().filter((c) => c.status === "sourced");
  const out: Utilization[] = [];
  const plain = new Map<string, boolean>();
  for (const [ref, raw] of report.given) {
    if (!ref.startsWith("tool:")) continue; // the question
    const name = label(ref);
    const alone = new Map<string, Citation>();
    if (sourced.length) {
      for (const c of ground(answer, new Map([[name, raw]])).citations())
        if (c.status === "sourced" && c.source === name) alone.set(`${c.start ?? -1}\u0000${c.value}`, c);
    }
    const values: UtilizedValue[] = [];
    for (const c of sourced) {
      const held = alone.get(`${c.start ?? -1}\u0000${c.value}`);
      if (held === undefined) continue;
      const item: UtilizedValue = { value: c.value, kind: c.kind };
      if (c.start !== undefined) {
        item.start = c.start;
        item.end = c.end!;
      }
      if (held.quote !== undefined) item.quote = held.quote;
      values.push(item);
    }
    const sentences: UtilizedSentence[] = [];
    const whole = new Set<string>();
    for (const [us, ue] of bounds(raw)) {
      const [s16, e16] = trim(raw, us, ue);
      if (s16 >= e16) continue;
      const bag = new Set(contentStems(raw, s16, e16));
      for (const w of bag) whole.add(w);
      const s = cp(raw, s16, plain);
      const e = cp(raw, e16, plain);
      const inside = values.filter((v) => v.quote !== undefined && s <= v.quote.start && v.quote.start < e).map((v) => v.value);
      const words = share(rows, bag);
      if (inside.length || words > 0) sentences.push({ start: s, end: e, text: raw.slice(s16, e16), values: inside, words });
    }
    sentences.sort((a, b) => b.values.length - a.values.length || b.words - a.words || a.start - b.start);
    out.push({ source: name, values, words: share(rows, whole), sentences });
  }
  return out;
}

// ------------------------------------------------------------------------------------------------- blame
type Key = ["n", number, boolean] | ["d", DateKey[]] | ["t", number[]] | ["s", string];

/**
 * What a checked value is, for comparing a reference's with an answer's: its size and whether a percent for a
 * number, percentage or year; its days for a date; its minutes for a time; else its ASCII letters and digits.
 */
function keyOf(value: string, kind: string): Key {
  if (kind === "number" || kind === "percent" || kind === "year") {
    const figs = extractNumbers(value, 1);
    if (figs.length) return ["n", Math.abs(figs[0]!.value), figs[0]!.isPercent || kind === "percent"];
  } else if (kind === "date") {
    const days = [...parseDates(value)];
    if (days.length) return ["d", days];
  } else if (kind === "time") {
    const times = extractTimes(value, 1);
    if (times.length) return ["t", times[0]![1]];
  }
  return ["s", value.replace(/[A-Z]/g, (c) => c.toLowerCase()).replace(/[^a-z0-9]+/g, "")];
}

/** The same value, however written: numbers equal but for float noise, a day or a time in common, or the same letters and digits. */
function same(a: Key, b: Key): boolean {
  if (a[0] === "n" && b[0] === "n") return a[2] === b[2] && Math.abs(a[1] - b[1]) <= 1e-9 * Math.max(1, Math.abs(b[1]));
  if (a[0] === "d" && b[0] === "d")
    return a[1].some((p) => b[1].some((q) => p[1] === q[1] && p[2] === q[2] && (p[0] === null || q[0] === null || p[0] === q[0])));
  if (a[0] === "t" && b[0] === "t") return a[1].some((m) => b[1].includes(m));
  if (a[0] === "s" && b[0] === "s") return a[1] !== "" && a[1] === b[1];
  return false;
}

/** `v` is one of the sorted numbers `written`, but for float noise. */
function writes(written: readonly number[], v: number): boolean {
  const tol = 1e-9 * Math.max(1, v);
  let lo = 0;
  let hi = written.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (written[mid]! < v - tol) lo = mid + 1;
    else hi = mid;
  }
  return lo < written.length && written[lo]! <= v + tol;
}

/**
 * The answer's numbers that misstate a reference value the chunks write: not a year, not a reference value,
 * written in no chunk, written at least as precisely as a reference number that a chunk writes, and within
 * `ground`'s number tolerance of it ("$2,907,007" for "$2,907,000").
 */
function misstated(report: GroundReport, figures: readonly Figure[], rCites: readonly Citation[], rKeys: readonly Key[], policy: AgentPolicy | AgentPolicyOptions | null | undefined): string[] {
  const refs: [number, boolean, number][] = []; // size, percent, written unit
  let written: number[] | null = null;
  for (let i = 0; i < rCites.length; i++) {
    const c = rCites[i]!;
    const k = rKeys[i]!;
    if (k[0] !== "n" || c.status !== "sourced" || c.kind === "year") continue;
    const f = extractNumbers(c.value, 1)[0]!;
    if (written === null) {
      written = [];
      for (const [ref, raw] of report.sources) if (ref.startsWith("tool:")) for (const g of extractNumbers(raw)) written.push(Math.abs(g.value));
      written.sort((a, b) => a - b);
    }
    if (writes(written, k[1])) refs.push([k[1], k[2], f.unit]);
  }
  if (!refs.length || written === null) return [];
  const rel = policy?.relTolerance ?? new AgentPolicy().relTolerance;
  const out: string[] = [];
  for (const f of figures) {
    const v = Math.abs(f.value);
    if (f.looksLikeYear || !f.unit || writes(written, v)) continue;
    const mine: Key = ["n", v, f.isPercent];
    if (rKeys.some((k) => k[0] === "n" && same(mine, k))) continue;
    for (const [size, percent, unit] of refs) {
      if (percent === f.isPercent && Math.abs(v - size) <= rel * size && (!unit || f.unit <= unit * (1 + 1e-9))) {
        out.push(f.literal);
        break;
      }
    }
  }
  return out;
}

/**
 * Whether a wrong answer is retrieval's fault or generation's, from the values it and a reference state.
 * `chunks` are the retrieved sources, as `ground` takes them; `opts` go to `ground` (`percentages`, `policy`,
 * ...). The verdict is `retrieval` when a reference value is unretrieved, else `generation` when an answer value
 * is unsourced or misstated or a reference value omitted, else `ok` when the reference states a value, else
 * `unknown`. Without a reference it is `generation` or `unknown`: a report, not a verdict on words.
 */
export function blame(
  question: string | readonly string[] | null | undefined,
  chunks: unknown,
  answer: string,
  reference: string | null = null,
  opts: Omit<GroundOptions, "question"> = {},
): Blame {
  const aRep = ground(answer, chunks, { ...opts, question });
  const aCites = aRep.citations();
  const out: Blame = { verdict: "unknown", answer_unsourced: aCites.filter((c) => c.status !== "sourced").map((c) => c.value) };
  if (reference === null || reference === undefined) {
    if (out.answer_unsourced.length) out.verdict = "generation";
    return out;
  }
  const rCites = ground(reference, chunks, { ...opts, question }).citations();
  // what the answer states: its checked values, and every number it writes (a percentage `ground` left unchecked
  // is still stated)
  const figures = extractNumbers(answer);
  const stated: Key[] = aCites.map((c) => keyOf(c.value, c.kind));
  for (const f of figures) stated.push(["n", Math.abs(f.value), f.isPercent]);
  const rKeys = rCites.map((c) => keyOf(c.value, c.kind));
  const unretrieved = rCites.filter((c) => c.status !== "sourced").map((c) => c.value);
  const omitted = rCites.filter((c, i) => c.status === "sourced" && !stated.some((s) => same(rKeys[i]!, s))).map((c) => c.value);
  out.reference_unretrieved = unretrieved;
  out.reference_omitted = omitted;
  out.answer_misstated = misstated(aRep, figures, rCites, rKeys, opts.policy);
  out.retrieval_recall = rCites.length ? (rCites.length - unretrieved.length) / rCites.length : null;
  if (unretrieved.length) out.verdict = "retrieval";
  else if (out.answer_unsourced.length || omitted.length || out.answer_misstated.length) out.verdict = "generation";
  else if (rCites.length) out.verdict = "ok";
  return out;
}
