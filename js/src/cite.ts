/**
 * Citation markers in an answer, and whether the sources they name hold what they cite (`ground(..., { cited:
 * true })`, `GroundReport.attribution()`). The mirror of figured/cite.py.
 *
 * Markers are `[n]`, `[n, m]`, `[n-m]`, `[Doc n]`, `[Source n]`, `[Passage n]`, `[Ref n]`, `(Source n)` and
 * `[^n]`, 1-based: `[1]` names the first source. A marker at the head of a sentence, with nothing but other
 * markers and punctuation before it, belongs to the sentence before. Each sentence that cites is `supported`,
 * `misattributed` (another source holds it: `instead` names it), `unsourced` (no source holds it), `weak` (the
 * sources together hold it, no one of them does; not flagged) or `dangling` (it cites a source that is not
 * there). Its values must stand in a cited source, its quotations too, and the cited sources must hold `TAU` of
 * its content words; another source holding all its values and `DELTA` more of its words is named instead.
 *
 * Patterns are ASCII and positions count code points, so Python and TypeScript read alike.
 */

import * as quoting from "./quotes.ts";
import { finditer, re, strip } from "./py.ts";
import { sentenceBounds, stems, support as supportRows, type SupportQuote } from "./support.ts";

// a marker names sources 1 to 999 ("[2019]" is a year, not a marker)
const MARK = re(
  String.raw`\[(?:(?:doc(?:ument)?|source|passage|ref)[ \t]*)?([0-9]{1,3}(?:[ \t]*[,;\-–][ \t]*[0-9]{1,3})*)\]` +
    String.raw`|\((?:doc(?:ument)?|source|passage)[ \t]*([0-9]{1,3}(?:[ \t]*[,;][ \t]*[0-9]{1,3})*)\)` +
    String.raw`|\[\^([0-9]{1,3})\]`,
  "i",
);
const PART = /[ \t]*[,;][ \t]*/;
const RANGE = /^([0-9]+)[ \t]*[-–][ \t]*([0-9]+)$/;
const DIGITS = /^[0-9]+$/;
const HEAD = " \t\n\r\f\v.,;:[]0123456789^"; // what may stand before a marker at the head of a sentence
const BEFORE_MARK = /[ \t\n\r\f\v]+([.,;:!?])/g;
const WS = " \t\n\r\f\v";

/** the share of a sentence's content words its cited sources must hold */
export const TAU = 0.4;
/** how many more of them another source must hold to be named instead */
export const DELTA = 0.3;
/** true: a sentence that states values is decided on them alone; false: on words and values both */
export const SPLIT: boolean = false;
/** flag a held sentence too when another source holds all its values and DELTA more of its words */
export const RELATIVE: boolean = true;
export const FLAGGED: ReadonlySet<string> = new Set(["misattributed", "unsourced", "dangling"]);

export type Verdict = "supported" | "misattributed" | "unsourced" | "weak" | "dangling" | "uncited";

export interface AttributionValue {
  value: string;
  start: number;
  end: number;
  /** every source that holds it, not only the first */
  sources: string[];
}

export interface Attribution {
  start: number;
  end: number;
  /** the sentence without its markers */
  text: string;
  /** the labels of the sources it cites ("[7]" for one that is not there) */
  cites: string[];
  values: AttributionValue[];
  /** the source sentence that holds most of its words, as `support()` finds it */
  source?: string;
  quote?: SupportQuote;
  verdict: Verdict;
  /** for a misattributed sentence, the source that holds it */
  instead?: string;
}

type Mark = [number, number, number[]];

/** The numbers a marker names: "1, 3-5" is 1, 3, 4, 5 (a range of more than 20 is its two ends). */
function numbers(spec: string): number[] {
  const out: number[] = [];
  for (const part of spec.split(PART)) {
    const m = RANGE.exec(part);
    if (m) {
      const a = Number(m[1]);
      const b = Number(m[2]);
      if (b - a >= 0 && b - a <= 20) for (let k = a; k <= b; k++) out.push(k);
      else out.push(a, b);
    } else if (DIGITS.test(part)) out.push(Number(part));
  }
  return out;
}

/** Each marker in `text`: where it stands (UTF-16 offsets), and the 1-based numbers it names. */
export function markers(text: string): Mark[] {
  const out: Mark[] = [];
  for (const m of finditer(MARK, text)) out.push([m.index, m.index + m[0].length, numbers(m[1] ?? m[2] ?? m[3]!)]);
  return out;
}

/** `text` with each marker written over in spaces: what the value checks read, so "[2]" is never a number. */
export function blanked(text: string, marks: readonly Mark[]): string {
  let out = "";
  let last = 0;
  for (const [s, e] of marks) {
    out += text.slice(last, s) + " ".repeat(e - s);
    last = e;
  }
  return out + text.slice(last);
}

interface Row {
  start: number;
  end: number;
  text: string;
  cites: number[];
}

/** The sentences of `text` that hold a word once their markers are taken out, with the 0-based sources named. */
export function sentences(text: string, marks: readonly Mark[]): Row[] {
  const read = blanked(text, marks);
  const bounds = sentenceBounds(read);
  const cites: number[][] = bounds.map(() => []);
  let k = 0;
  for (const [s, , ns] of marks) {
    while (k + 1 < bounds.length && bounds[k + 1]![0] <= s) k++;
    // nothing but markers and punctuation before it in its sentence: it cites for the one before
    const at = k > 0 && !strip(read.slice(bounds[k]![0], s), HEAD) ? k - 1 : k;
    for (const n of ns) cites[at]!.push(n - 1);
  }
  const out: Row[] = [];
  bounds.forEach(([s, e], i) => {
    let t = "";
    let last = s;
    for (const [ms, me] of marks) {
      if (s <= ms && ms < e) {
        t += text.slice(last, ms);
        last = me;
      }
    }
    t += text.slice(last, e);
    t = strip(t.replace(BEFORE_MARK, "$1"), WS);
    if (t) out.push({ start: s, end: e, text: t, cites: [...new Set(cites[i])].sort((x, y) => x - y) });
  });
  return out;
}

function cover(words: readonly string[], bag: ReadonlySet<string>): number {
  if (!words.length) return 1;
  let n = 0;
  for (const w of words) if (bag.has(w)) n++;
  return n / words.length;
}

function union(sets: Iterable<ReadonlySet<string>>): Set<string> {
  const out = new Set<string>();
  for (const s of sets) for (const w of s) out.add(w);
  return out;
}

const some = (set: ReadonlySet<number>, cs: ReadonlySet<number>): boolean => [...set].some((j) => cs.has(j));

/**
 * A cited sentence's verdict, and the source to name instead (-1 if none). `words` are its content stems, `bags`
 * each source's, `values` the sources holding each value it states, `quoted` those holding each quotation in it.
 */
export function verdict(words: readonly string[], cited: readonly number[], bags: readonly ReadonlySet<string>[], values: readonly ReadonlySet<number>[], quoted: readonly ReadonlySet<number>[]): [Verdict, number] {
  const n = bags.length;
  if (cited.some((c) => c < 0 || c >= n)) return ["dangling", -1];
  const cs = new Set(cited);
  if (quoted.length && !quoted.every((q) => some(q, cs)) && quoted.every((q) => q.size > 0)) {
    const alt = [...quoted[0]!].filter((j) => quoted.every((q) => q.has(j)) && !cs.has(j)).sort((a, b) => a - b);
    if (alt.length) return ["misattributed", alt[0]!];
  }
  const qok = quoted.every((q) => some(q, cs));
  const vok = values.every((v) => some(v, cs));
  const byValues = SPLIT && values.length > 0;
  const cov = cover(words, union([...cs].map((c) => bags[c]!)));
  const held = byValues || cov >= TAU;
  if (held && vok && qok && !RELATIVE) return ["supported", -1];
  let best = -1;
  let bj = -1;
  for (let j = 0; j < n; j++) {
    if (cs.has(j) || !values.every((v) => v.has(j)) || !quoted.every((q) => q.has(j))) continue;
    const cj = cover(words, bags[j]!);
    if (cj > best) {
      best = cj;
      bj = j;
    }
  }
  if (bj >= 0) {
    if (byValues && !(vok && qok)) return ["misattributed", bj];
    if (!byValues && best >= TAU && (best >= cov + DELTA || !vok || !qok)) return ["misattributed", bj];
  }
  if (held && vok && qok) return ["supported", -1];
  if (!values.every((v) => v.size > 0) || !quoted.every((q) => q.size > 0)) return ["unsourced", -1];
  if (!byValues && cover(words, union(bags)) < TAU) return ["unsourced", -1];
  return ["weak", -1];
}

function codePointsBefore(text: string, i: number, plain: boolean): number {
  if (plain) return i;
  let n = 0;
  for (const _ of text.slice(0, i)) n++;
  return n;
}

/** A citation as `GroundReport.citations()` gives it: what `attribution` reads of it. */
interface Cited {
  value: string;
  kind: string;
  status: string;
  start?: number;
  end?: number;
  source?: string;
}

/**
 * Each sentence of `answer` with what it cites and its verdict, as `attribution()` gives it. `read` is the
 * answer with its markers blanked, `labels` and `raws` each source's label and text, `citations` the report's,
 * `holding(j)` the "start value" keys source j alone sources, and `tools` the sources as `support()` reads them.
 */
export function attribution(answer: string, read: string, marks: readonly Mark[], labels: readonly string[], raws: readonly string[], citations: readonly Cited[], holding: (j: number) => Set<string>, tools: readonly (readonly [string, string])[]): Attribution[] {
  const n = raws.length;
  const rows = sentences(answer, marks);
  const citing = rows.some((r) => r.cites.length > 0);
  const bags = citing ? raws.map((r) => new Set(stems(r))) : [];
  const flats = citing ? raws.map((r) => quoting.flatSource(r)) : [];
  const plain = !/[\uD800-\uDFFF]/.test(answer);
  const held = new Map<number, Set<string>>();
  const out: Attribution[] = [];
  for (const row of rows) {
    const s = codePointsBefore(answer, row.start, plain);
    const e = codePointsBefore(answer, row.end, plain);
    const vals: [Cited, number[]][] = [];
    for (const c of citations) {
      if (c.kind === "quote" || c.start === undefined || c.start < s || c.start >= e) continue;
      if (c.status === "sourced" && ["question", "system", "answer", "derived"].includes(c.source ?? "")) continue; // what the user said, or the answer's own arithmetic
      const holders: number[] = [];
      if (c.status === "sourced") {
        for (let j = 0; j < n; j++) {
          let h = held.get(j);
          if (h === undefined) held.set(j, (h = holding(j)));
          if (h.has(`${c.start}\u0000${c.value}`)) holders.push(j);
        }
      }
      vals.push([c, holders]);
    }
    const item: Attribution = {
      start: s,
      end: e,
      text: row.text,
      cites: row.cites.map((c) => (c >= 0 && c < n ? labels[c]! : `[${c + 1}]`)),
      values: vals.map(([c, hs]) => ({ value: c.value, start: c.start!, end: c.end!, sources: hs.map((j) => labels[j]!) })),
      verdict: "uncited",
    };
    const best = supportRows(row.text, tools, { minWords: 1 });
    if (best.length && best[0]!.quote) {
      item.source = best[0]!.source!;
      item.quote = best[0]!.quote;
    }
    if (row.cites.length) {
      const quoted = quoting.quotations(read.slice(row.start, row.end)).map(([, , parts]) => {
        const hs = new Set<number>();
        for (let j = 0; j < n; j++) if (quoting.held(parts, flats[j]!) !== null) hs.add(j);
        return hs;
      });
      const [v, j] = verdict(stems(row.text), row.cites, bags, vals.map(([, hs]) => new Set(hs)), quoted);
      item.verdict = v;
      if (j >= 0) item.instead = labels[j]!;
    }
    out.push(item);
  }
  return out;
}

/** The finding's message for a flagged row. */
export function why(row: Attribution, n: number): string {
  const cited = row.cites.join(", ");
  if (row.verdict === "dangling") return `"${row.text}": cites ${cited}, but there are ${n} sources`;
  if (row.verdict === "misattributed") return `"${row.text}": cites ${cited}, which does not hold it; ${row.instead} does`;
  return `"${row.text}": cites ${cited}; no source holds it`;
}
