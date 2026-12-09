/** Find the numbers in a piece of text, with their positions and meaning. */

import { re, matchAt, search, finditer, isDigits, lstrip, strip, split, toFloat } from "./py.ts";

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
/** A word such as "about", "nearly" or "over" comes right before the figure. */
export function hedged(text: string, fig: Figure): boolean {
  if (text !== hedgeText) {
    hedgeText = text;
    hedgeEnds = new Set([...finditer(HEDGE, text)].map((m) => m.index + m[0].length));
  }
  return hedgeEnds.has(fig.start);
}
// Where each hedge in the last text checked ends: one scan per text, however many figures it has.
let hedgeText: string | null = null;
let hedgeEnds = new Set<number>();

/** The place value of the last significant digit of a table value: 13940 is 10, 4.82 is 0.01. */
export function valueUnit(d: number): number {
  const a = Math.abs(d);
  if (!(a >= 1e-4 && a < 1e15)) return 0; // shortest float text is plain decimal in this range
  if (a === Math.trunc(a)) {
    let n = a;
    let u = 1;
    while (n % 10 === 0) {
      n /= 10;
      u *= 10;
    }
    return u;
  }
  const r = String(a);
  if (r.includes("e") || !r.includes(".")) return 0;
  return 10 ** -r.split(".")[1]!.length;
}

export function dated(text: string, fig: Figure): boolean {
  return DATED.test(text.slice(Math.max(0, fig.start - 24), fig.start));
}

// the Python pattern is written with re.VERBOSE; this is the same pattern without the layout
const NUMBER = re(
  String.raw`(?<![\w.])` +
    String.raw`(?P<sign>[-−]\s?)?` +
    String.raw`(?P<currency>[$€£¥])?` +
    String.raw`(?P<body>\d+(?:\.\d+)?[eE][+-]?\d{1,3}(?![0-9a-fA-F])|\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<=[$€£¥])\d{1,3}(?:[\u0020\u00a0\u202f]\d{3})+\.\d{2}(?!\d)|\d+(?:\.\d+)?)` +
    String.raw`(?!\d)` +
    String.raw`(?!(?:st|nd|rd|th)\b)` +
    String.raw`(?:\s?(?P<pct>%)|\s?(?P<word>percentage points|percent|pct|pp|thousand|million|billion|trillion|mn|mm|bn|tn|k|m|b|t)\b(?![-'][A-Za-z]))?` +
    String.raw`(?:(?=(?:ml|mg|kg|km|cm|mm|gb|mb|kb|tb|oz|lbs?|ft|hrs?|mins?|secs?|ms|[glmhsx])\b)|(?![A-Za-z_]))`,
  "i",
);
const START = re(String.raw`(?:[-−]\s?)?[$€£¥]?\d`);
const RANGE_JOIN = re(String.raw`^\s*(?:to|and|or|-|–|—)\s*[$€£¥]?$`, "i");
// Words before a figure that say it is approximate: its written precision then applies even where it is
// looser than `relTolerance` ("about $5M" for 4.82M). A figure is hedged when one of these, with the
// spaces after it, ends exactly where the figure (with its sign and currency) starts.
const HEDGE = re(
  String.raw`\b(?:about|around|approximately|nearly|almost|roughly|some|over|under|more than|less than` +
    String.raw`|up to|at least|close to)\s+|~\s*`,
  "i",
);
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
  /**
   * The place value of the last digit written, in the figure's own units: "4.82M" is 10,000, "1,200" is
   * 100 (trailing zeros of an integer are rounding), "48.7%" is 0.1; 0 when unknown.
   */
  readonly unit: number;

  constructor(
    literal: string,
    value: number,
    start: number,
    end: number,
    isPercent = false,
    isCurrency = false,
    hasScale = false,
    rangePartner: number | null = null,
    unit = 0,
  ) {
    this.literal = literal;
    this.value = value;
    this.start = start;
    this.end = end;
    this.isPercent = isPercent;
    this.isCurrency = isCurrency;
    this.hasScale = hasScale;
    this.rangePartner = rangePartner;
    this.unit = unit;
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

  /** Four digits, no decimals, scale or percent, from 1000 ("0999" is not a year). */
  get looksLikeYear(): boolean {
    const v = Math.abs(this.value);
    if (!(v >= 1000 && v <= 9999) || this.isPercent || this.hasScale) return false;
    const body = strip(lstrip(this.literal, "-−$€£¥ "));
    return isDigits(body) && body.length === 4;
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
    const body = g.body!.replace(SEPARATORS, "");
    let value = toFloat(body);
    if (!Number.isFinite(value)) continue;
    let word = (g.word ?? "").toLowerCase();
    let end = pos;
    let literal: string;
    if (g.word !== undefined && ((CURRENCY_ONLY_SCALES.has(g.word) && !g.currency) || (g.currency && perPerson(g.word)))) {
      word = "";
      end = bodyEnd(m);
      literal = strip(text.slice(m.index, end));
    } else literal = strip(m[0]);
    const pct = Boolean(g.pct) || PERCENT_WORDS.has(word);
    const scale = SCALES[word];
    let unit = writtenUnit(body);
    if (scale) {
      value *= scale;
      unit *= scale;
    }
    if (g.sign) value = -value;
    out.push(new Figure(literal, value, m.index, end, pct, Boolean(g.currency), scale !== undefined, null, unit));
  }
  return applyRanges(text, out);
}

/** thousands separators: commas, and spaces in an amount with cents ("$2 459.74") */
const SEPARATORS = /[,\u0020\u00a0\u202f]/g;

/** "pp" after an amount of money is per person ("$262 pp"), not percentage points. */
function perPerson(word: string): boolean {
  return word.toLowerCase() === "pp";
}

/** The place value of the last digit of a number as written, without separators: "4.82" is 0.01, "1200" is 100, "1e5" is unknown (0). */
export function writtenUnit(body: string): number {
  if (body.includes("e") || body.includes("E")) return 0;
  const dot = body.indexOf(".");
  if (dot >= 0) return 1 / 10 ** (body.length - dot - 1);
  const zeros = body.length - body.replace(/0+$/, "").length;
  return zeros < body.length ? 10 ** zeros : 1;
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
    if (word !== undefined && ((CURRENCY_ONLY_SCALES.has(word) && !g.currency) || (g.currency && perPerson(word)))) {
      word = undefined;
      end = bodyEnd(m);
    }
    let v = toFloat(body.length > 4 ? body.replace(SEPARATORS, "") : body);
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
    // "777-8", "15-10", "15,788 to 7,520 votes", "48.5% to 44.9%": a name, a score or two results; a
    // range is written from low to high
    if (Math.abs(b.value) < Math.abs(a.value)) continue;
    if (b.hasScale && !a.hasScale && !a.isPercent) {
      const scale = scaleOf(b);
      a = new Figure(a.literal, a.value * scale, a.start, a.end, false, a.isCurrency, true, null, a.unit * scale);
    } else if (b.isPercent && !a.isPercent && !a.hasScale) {
      a = new Figure(a.literal, a.value, a.start, a.end, true, a.isCurrency, false, null, a.unit);
    }
    if (a.isPercent === b.isPercent && a.looksLikeYear === b.looksLikeYear && !a.looksLikeYear) {
      fixed[i] = new Figure(a.literal, a.value, a.start, a.end, a.isPercent, a.isCurrency, a.hasScale, b.value, a.unit);
      fixed[i + 1] = new Figure(b.literal, b.value, b.start, b.end, b.isPercent, b.isCurrency, b.hasScale, a.value, b.unit);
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
