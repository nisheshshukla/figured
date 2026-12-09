/** Find the numbers in a piece of text, with their positions and meaning. */

import { re, matchAt, search, isDigits, lstrip, strip, split, toFloat } from "./py.ts";

export const SCALES: Readonly<Record<string, number>> = {
  thousand: 1e3,
  k: 1e3,
  million: 1e6,
  mn: 1e6,
  m: 1e6,
  mm: 1e6,
  billion: 1e9,
  bn: 1e9,
  b: 1e9,
  trillion: 1e12,
  tn: 1e12,
  t: 1e12,
};
export const PERCENT_WORDS: ReadonlySet<string> = new Set(["%", "percent", "pct", "percentage points", "pp"]);
/**
 * Lowercase letters that are a scale only after a currency sign: "$4m" is four million, "100 m" is a
 * distance, "155 mm" a calibre, "4 t" a weight. Capitals ("50M units", "2B") always scale.
 */
export const CURRENCY_ONLY_SCALES: ReadonlySet<string> = new Set(["m", "mm", "b", "t"]);
/**
 * What comes before a four-digit number that makes it a date: a month (with a day), or a word that
 * introduces one. Lets "July 4, 1861" and "born 1889" count as years below `yearRange`.
 */
const DATED = re(
  String.raw`(?:\b(?:january|february|march|april|may|june|july|august|september|october|november|december` +
    String.raw`|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?)?,?` +
    String.raw`|\b(?:in|born|died|since|until|from))\s+$`,
  "i",
);

/** A month (with a day), or "in", "born", "since", "from" or "until", comes right before the figure. */
export function dated(text: string, fig: Figure): boolean {
  return DATED.test(text.slice(Math.max(0, fig.start - 24), fig.start));
}

// the Python pattern is written with re.VERBOSE; this is the same pattern without the layout
const NUMBER = re(
  String.raw`(?<![\w.])` +
    String.raw`(?P<sign>[-−]\s?)?` +
    String.raw`(?P<currency>[$€£¥])?` +
    String.raw`(?P<body>\d+(?:\.\d+)?[eE][+-]?\d{1,3}(?![0-9a-fA-F])|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)` +
    String.raw`(?!\d)` +
    String.raw`(?!(?:st|nd|rd|th)\b)` +
    String.raw`(?:\s?(?P<pct>%)|\s?(?P<word>percentage points|percent|pct|pp|thousand|million|billion|trillion|mn|mm|bn|tn|k|m|b|t)\b(?![-'][A-Za-z]))?` +
    String.raw`(?:(?=(?:ml|mg|kg|km|cm|mm|gb|mb|kb|tb|oz|lbs?|ft|hrs?|mins?|secs?|ms|[glmhsx])\b)|(?![A-Za-z_]))`,
  "i",
);
const START = re(String.raw`(?:[-−]\s?)?[$€£¥]?\d`);
const RANGE_JOIN = re(String.raw`^\s*(?:to|and|or|-|–|—)\s*$`, "i");
const BETWEEN = re(String.raw`\bbetween\s*$`, "i");
const TRAILING_WORD = re("[a-z]+$", "i");

/** Two figures form a range when joined by "to", a dash, or "or"; "and" only after "between". */
function joined(text: string, aStart: number, aEnd: number, bStart: number): boolean {
  const join = text.slice(aEnd, bStart);
  if (!RANGE_JOIN.test(join)) return false;
  return strip(join).toLowerCase() !== "and" || BETWEEN.test(text.slice(Math.max(0, aStart - 12), aStart));
}

/** One number found in the text. */
export class Figure {
  readonly literal: string;
  readonly value: number;
  readonly start: number;
  readonly end: number;
  readonly isPercent: boolean;
  readonly isCurrency: boolean;
  readonly hasScale: boolean;
  readonly rangePartner: number | null;

  constructor(
    literal: string,
    value: number,
    start: number,
    end: number,
    isPercent = false,
    isCurrency = false,
    hasScale = false,
    rangePartner: number | null = null,
  ) {
    this.literal = literal;
    this.value = value;
    this.start = start;
    this.end = end;
    this.isPercent = isPercent;
    this.isCurrency = isCurrency;
    this.hasScale = hasScale;
    this.rangePartner = rangePartner;
  }

  get isRange(): boolean {
    return this.rangePartner !== null;
  }

  get bounds(): [number, number] {
    const other = this.rangePartner !== null ? this.rangePartner : this.value;
    const a = Math.abs(this.value);
    const b = Math.abs(other);
    return a <= b ? [a, b] : [b, a];
  }

  get looksLikeYear(): boolean {
    const body = strip(lstrip(this.literal, "-−$€£¥ "));
    return isDigits(body) && body.length === 4 && !this.isPercent && !this.hasScale;
  }
}

function matchNumber(text: string, start: RegExpExecArray): RegExpExecArray | null {
  const at = start.index;
  const end = at + start[0].length;
  return matchAt(NUMBER, text, at) ?? (end - 1 > at ? matchAt(NUMBER, text, end - 1) : null);
}

/**
 * Every number-like token in reading order: thousands separators, decimals, scientific notation,
 * currency symbols, scale words, percent markers, and ranges such as "40 to 50 million". With a
 * `limit`, only the first `limit` of them.
 */
export function extractNumbers(text: string, limit: number | null = null): Figure[] {
  const out: Figure[] = [];
  let pos = 0;
  let start: RegExpExecArray | null;
  while ((start = search(START, text, pos)) !== null) {
    if (limit !== null && out.length >= limit) break;
    const m = matchNumber(text, start);
    if (m === null) {
      pos = start.index + start[0].length;
      continue;
    }
    const g = m.groups!;
    pos = m.index + m[0].length;
    let value = toFloat(g.body!.replaceAll(",", ""));
    if (!Number.isFinite(value)) continue;
    let word = (g.word ?? "").toLowerCase();
    let end = pos;
    let literal: string;
    if (g.word !== undefined && CURRENCY_ONLY_SCALES.has(g.word) && !g.currency) {
      word = "";
      end = bodyEnd(m);
      literal = strip(text.slice(m.index, end));
    } else literal = strip(m[0]);
    const pct = Boolean(g.pct) || PERCENT_WORDS.has(word);
    const scale = SCALES[word];
    if (scale) value *= scale;
    if (g.sign) value = -value;
    out.push(new Figure(literal, value, m.index, end, pct, Boolean(g.currency), scale !== undefined));
  }
  return applyRanges(text, out);
}

function bodyEnd(m: RegExpExecArray): number {
  const g = m.groups!;
  return m.index + (g.sign?.length ?? 0) + (g.currency?.length ?? 0) + g.body!.length;
}

/** The values extractNumbers would return, without building Figure objects. For hot paths. */
export function scanValues(text: string): number[] {
  return scanValuesAt(text)[0];
}

/** scanValues and where each value starts in the text. */
export function scanValuesAt(text: string): [number[], number[]] {
  const vals: number[] = [];
  const spans: [number, number, number | null, boolean][] = [];
  let pos = 0;
  let start: RegExpExecArray | null;
  while ((start = search(START, text, pos)) !== null) {
    const m = matchNumber(text, start);
    if (m === null) {
      pos = start.index + start[0].length;
      continue;
    }
    pos = m.index + m[0].length;
    let end = pos;
    const g = m.groups!;
    const body = g.body!;
    let word: string | undefined = g.word;
    if (word !== undefined && CURRENCY_ONLY_SCALES.has(word) && !g.currency) {
      word = undefined;
      end = bodyEnd(m);
    }
    let v = toFloat(body.includes(",") ? body.replaceAll(",", "") : body);
    if (!Number.isFinite(v)) continue;
    let scale: number | null = null;
    let isPct: boolean;
    if (word) {
      const w = word.toLowerCase();
      isPct = PERCENT_WORDS.has(w);
      scale = SCALES[w] ?? null;
      if (scale) v *= scale;
    } else isPct = g.pct !== undefined;
    if (g.sign) v = -v;
    vals.push(v);
    spans.push([m.index, end, scale, isPct]);
  }
  for (let i = 0; i < spans.length - 1; i++) {
    const [aStart, aEnd, aScale, aPct] = spans[i]!;
    const [bStart, , bScale] = spans[i + 1]!;
    if (bScale && !aScale && !aPct && joined(text, aStart, aEnd, bStart)) vals[i]! *= bScale;
  }
  return [vals, spans.map((sp) => sp[0])];
}

function applyRanges(text: string, figures: Figure[]): Figure[] {
  if (figures.length < 2) return figures;
  const fixed = [...figures];
  for (let i = 0; i < fixed.length - 1; i++) {
    let a = fixed[i]!;
    const b = fixed[i + 1]!;
    if (!joined(text, a.start, a.end, b.start)) continue;
    if (b.hasScale && !a.hasScale && !a.isPercent) {
      a = new Figure(a.literal, a.value * scaleOf(b), a.start, a.end, false, a.isCurrency, true);
    } else if (b.isPercent && !a.isPercent && !a.hasScale) {
      a = new Figure(a.literal, a.value, a.start, a.end, true, a.isCurrency, false);
    }
    if (a.isPercent === b.isPercent && a.looksLikeYear === b.looksLikeYear && !a.looksLikeYear) {
      fixed[i] = new Figure(a.literal, a.value, a.start, a.end, a.isPercent, a.isCurrency, a.hasScale, b.value);
      fixed[i + 1] = new Figure(b.literal, b.value, b.start, b.end, b.isPercent, b.isCurrency, b.hasScale, a.value);
    } else fixed[i] = a;
  }
  return fixed;
}

function scaleOf(fig: Figure): number {
  let word: string;
  if (fig.literal.includes(" ")) word = split(fig.literal).at(-1)!.toLowerCase();
  else {
    const m = TRAILING_WORD.exec(fig.literal);
    word = m ? m[0].toLowerCase() : "";
  }
  return SCALES[word] ?? 1;
}
