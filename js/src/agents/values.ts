/** What kind of value an argument or a claim is, and how to pull values out of free text. */

import {
  re, matchAt, fullmatch, finditer, search, strip, rstrip, lstrip, split, hasSpace, isDigits,
  isUpperChar, isAlphaChar, isAlpha, isSpaceChar, toFloat, int, str, fold, PyDate, monthDays, hasDigitLike, isDigitLikeChar,
  divmod, isNumber, truthy, bisectRight,
} from "../py.ts"; // prettier-ignore

export type Kind = "identifier" | "email" | "url" | "date" | "number" | "phrase" | "time" | "percent" | "year" | "sentence" | "field" | "relation" | "quote";

/** (year or null, month, day): a calendar date as mentioned, the year missing when the text omits it. */
export type DateKey = readonly [number | null, number, number];

/** A set of DateKeys with tuple semantics, in the order the dates were found. */
export class DateSet implements Iterable<DateKey> {
  private readonly map = new Map<string, DateKey>();
  add(y: number | null, m: number, d: number): void {
    const k = `${y}|${m}|${d}`;
    if (!this.map.has(k)) this.map.set(k, [y, m, d]);
  }
  has(y: number | null, m: number, d: number): boolean {
    return this.map.has(`${y}|${m}|${d}`);
  }
  delete(y: number | null, m: number, d: number): void {
    this.map.delete(`${y}|${m}|${d}`);
  }
  get size(): number {
    return this.map.size;
  }
  [Symbol.iterator](): Iterator<DateKey> {
    return this.map.values();
  }
}

// the lookbehind starts a match only where a local part starts, so a long run without "@" is one
// linear scan instead of one per character
export const EMAIL = re(String.raw`(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}`);
// any scheme (https, ftp, file, s3) or a bare www.; the lookbehind starts a match only where a run of
// scheme characters starts, so a long word is read once, not once per letter
export const URL_PATTERN = re(String.raw`(?<![a-z0-9+.-])(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>\"'` + "`" + String.raw`)\]}\\]+`, "i");
const TOKEN = re(String.raw`#?[A-Za-z0-9][A-Za-z0-9_\-]*[A-Za-z0-9]|#?[A-Za-z0-9]`);
/** "RMB14,805 million": a currency code and an amount, read as an amount, not an identifier */
const MONEY_CODE = /^(?:RMB|USD|EUR|GBP|INR|JPY|CNY|AUD|CAD|CHF|HKD|SGD|NZD)[0-9]+$/;
const MEASURE = re(String.raw`^\d+(?:\.\d+)?-[A-Za-z]+$|^\d+(?:\.\d+)?[A-Za-z]*(?:-\d+(?:\.\d+)?[A-Za-z]*)+$`);
const EXAMPLE = re(String.raw`(?:e\.g\.|for example|for instance|such as|like)[\s:,(\"']*$`, "i");
const ORDINAL_OR_TIME = re(
  String.raw`^\d+(?:st|nd|rd|th|am|pm|h|hr|hrs|min|mins|s|ms|k|m|b|x|kg|g|lb|lbs|cm|mm|km|mi|ft|in)$`,
  "i",
);

const MONTH_NAMES: string[][] = [
  ["jan", "january"], ["feb", "february"], ["mar", "march"], ["apr", "april"], ["may"], ["jun", "june"],
  ["jul", "july"], ["aug", "august"], ["sep", "sept", "september"], ["oct", "october"], ["nov", "november"],
  ["dec", "december"],
]; // prettier-ignore
export const MONTHS: Readonly<Record<string, number>> = Object.fromEntries(
  MONTH_NAMES.flatMap((names, i) => names.map((m) => [m, i + 1])),
);
const MONTH =
  String.raw`(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?` +
  String.raw`|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)`;
export const ISO = re(String.raw`(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)`);
const SHORT_ISO = re(String.raw`(?<![\w-])(\d{2})-(\d{2})-(\d{2})(?!\w)`);
const ISO_DATETIME = re(
  String.raw`^\d{4}-\d{1,2}-\d{1,2}[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?\s*(?:Z|[+-]\d{2}:?\d{2}|UTC)?$`,
  "i",
);
const PERIOD_MONTH = re(String.raw`\b` + MONTH + String.raw`\b\.?(?:,?\s+(\d{4}))?`, "i");
const PERIOD_YEAR = re(
  String.raw`\b(?:in|for|during|of|since|throughout|from|year)\s+((?:19|20)\d{2})\b(?!\s*[-/]\d)`,
  "i",
);
const PERIOD_RELATIVE = re(String.raw`\b(this|current|last|previous|past|next)\s+(month|year)\b`, "i");
const DAY_OF_MONTH = re(String.raw`\bthe\s+(\d{1,2})(?:st|nd|rd|th)?\s+of\s+(this|the|next|last)\s+month\b`, "i");
const SLASH = re(String.raw`(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})(?![\d/])`);
const YMD_SLASH = re(String.raw`(?<![\d/])(\d{4})/(\d{1,2})/(\d{1,2})(?![\d/])`);
const DMY_DOT = re(String.raw`(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d|\.\d)`);
// what the patterns above must hold: "-5-" for ISO and SHORT_ISO, "/5/" for the slash dates, ".5." for DMY_DOT
const DASHED = re(String.raw`-\d\d?-`);
const SLASHED = re(String.raw`/\d\d?/`);
const DOTTED = re(String.raw`\.\d\d?\.`);
// the lookahead names every month's first letter; the lookbehind keeps a month from starting inside a
// word ("Kumar 12")
const MONTH_DAY = re(String.raw`(?=[adfjmnos])(?<![a-z])` + MONTH + String.raw`\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?`, "i");
const DAY_MONTH = re(String.raw`\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?` + MONTH + String.raw`\b\.?(?:,?\s+(\d{4}))?`, "i");
const DAY_LIST = re(String.raw`(?:\s*(?:,|or|and|to|through|-|–))+\s*(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\b(?![/:\d]|\.\d)`);
export const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
const RELATIVE = re(String.raw`\b(today|tonight|tomorrow|yesterday|day after tomorrow|` + WEEKDAYS.join("|") + String.raw`)\b`, "i");
const MONTH_END = re(String.raw`\bend of (?:the |this )?(next )?month\b`, "i");
const INTL_NAMES = [
  "enero janvier januar jänner janeiro gennaio",
  "febrero février fevrier februar fevereiro febbraio",
  "marzo mars märz maerz março marco",
  "abril avril aprile",
  "mayo mai maio maggio",
  "junio juin juni junho giugno",
  "julio juillet juli julho luglio",
  "agosto août aout",
  "septiembre setiembre septembre setembro settembre",
  "octubre octobre oktober outubro ottobre",
  "noviembre novembre",
  "diciembre décembre decembre dezember dezembro dicembre",
];
const INTL_MONTHS: Readonly<Record<string, number>> = Object.fromEntries(
  INTL_NAMES.flatMap((names, i) => names.split(" ").map((n) => [n, i + 1])),
);
const INTL = re(
  String.raw`\b(\d{1,2})(?:\.|º|ª|er)?\s+(?:de\s+|di\s+)?(` +
    Object.keys(INTL_MONTHS).sort((a, b) => b.length - a.length).join("|") +
    String.raw`)\b\.?(?:,?\s+(?:de\s+|del\s+)?(\d{4}))?`,
  "i",
);
const CJK = re(String.raw`(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]`);

const MONTH3 = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const RELATIVE_HINTS = ["today", "tonight", "tomorrow", "yesterday", "day"];
const UNIT_NAMES = [
  "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
  "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
]; // prettier-ignore
const UNITS = new Map(UNIT_NAMES.map((w, i) => [w, i]));
const TEN_NAMES = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
const TENS = new Map(TEN_NAMES.map((w, i) => [w, 10 * (i + 2)]));
const SCALES = new Map([["thousand", 1_000], ["million", 1_000_000], ["billion", 1_000_000_000]]);
const NUMBER_WORD = [...UNITS.keys(), ...TENS.keys(), "hundred", ...SCALES.keys()].join("|");
const NUMBER_WORDS = re(
  String.raw`\b(?:` + NUMBER_WORD + String.raw`)(?:(?:[\s-]+(?:and[\s-]+)?)(?:` + NUMBER_WORD + String.raw`))*\b`,
  "i",
);
const NUMBER_SPLIT = re(String.raw`[\s-]+`);
const NUMBER_HINTS = ["teen", "hundred", "thousand", "illion", ...TEN_NAMES];

// a time of day as an answer states one: "4:30 PM", "9am", "10.30 a.m.", "16:30", "noon", "midnight"
const TIME = /(?<![0-9A-Za-z:.])(?:([0-9]{1,2})(?:[:.]([0-9]{2})(?::[0-9]{2})?)?[ ]?([AaPp])\.?[ ]?[Mm](?![A-Za-z])\.?|([0-9]{1,2}):([0-9]{2})(?::[0-9]{2})?(?![0-9:])|([Nn][Oo][Oo][Nn]|[Mm][Ii][Dd][Nn][Ii][Gg][Hh][Tt])(?![A-Za-z]|-[A-Za-z]))/g;
// the same in a source, lowercased, in two passes that may overlap ("passage 3:6pm"), where a record may
// write a minute with one digit ("16:30-21:0")
const SOURCE_AMPM = /(?<![0-9a-z.])([0-9]{1,2})(?:[:.]([0-9]{2})(?::[0-9]{2})?)?[ ]?([ap])\.?[ ]?m(?![a-z])|(?<![a-z])(noon|midnight)(?![a-z])/g;
const SOURCE_CLOCK = /(?<![0-9.])([0-9]{1,2}):([0-9]{1,2})(?::[0-9]{2})?(?![0-9])/g;
// an hour glued to what precedes it ("passage 2:12am"), which the first pass reads as 2:12
const SOURCE_HOUR = /(?<![0-9])([0-9]{1,2})[ ]?([ap])\.?[ ]?m(?![a-z])/g;

/**
 * The minutes past midnight a time can mean. A clock time with no AM or PM before 12:00 ("9:30", a
 * record's "7:0-3:0") may be either: people and records write both ways.
 */
function clockMinutes(h: string, mm: string | undefined, ap: string | undefined, word: string | undefined, source: boolean): number[] {
  if (word !== undefined) return word === "noon" ? [720] : [0];
  const hh = parseInt(h, 10);
  const mi = parseInt(mm ?? "0", 10);
  if (mi > 59) return [];
  if (ap !== undefined) {
    if (source && hh === 0) return [mi]; // a forecast's "0am"
    if (hh < 1 || hh > 12) return [];
    return [((hh % 12) + (ap === "p" ? 12 : 0)) * 60 + mi];
  }
  if (hh === 24 && mi === 0) return [0];
  if (hh > 23) return [];
  if (hh === 0 || hh >= 12 || (h[0] === "0" && h.length === 2)) return [hh * 60 + mi];
  return [hh * 60 + mi, (hh + 12) * 60 + mi];
}

/** Times of day in an answer, in reading order: [literal, the minutes it can mean, start, end]. */
export function extractTimes(text: string, limit: number | null = null): [string, number[], number, number][] {
  if (!/[:mMnN]/.test(text)) return [];
  const out: [string, number[], number, number][] = [];
  for (const m of text.matchAll(TIME)) {
    if (limit !== null && out.length >= limit) break;
    const [, h, mm, ap, h2, m2, word] = m;
    let minutes: number[];
    if (word !== undefined) minutes = clockMinutes("0", undefined, undefined, word.toLowerCase(), false);
    else if (ap !== undefined) minutes = clockMinutes(h!, mm, ap.toLowerCase(), undefined, false);
    else minutes = clockMinutes(h2!, m2, undefined, undefined, false);
    if (minutes.length) {
      let lit = m[0];
      if (lit.length > 2 && lit[lit.length - 1] === "." && lit[lit.length - 3] !== ".") lit = lit.slice(0, -1); // "5 pm." ends a sentence; "5 p.m." keeps its own dot
      out.push([lit, minutes, m.index!, m.index! + lit.length]);
    }
  }
  return out;
}

/** Every time of day a lowercased source states, as minutes past midnight. */
export function sourceTimes(low: string): Set<number> {
  const out = new Set<number>();
  for (const m of low.matchAll(SOURCE_AMPM)) for (const t of clockMinutes(m[1] ?? "0", m[2], m[3], m[4], true)) out.add(t);
  for (const m of low.matchAll(SOURCE_CLOCK)) for (const t of clockMinutes(m[1]!, m[2], undefined, undefined, true)) out.add(t);
  for (const m of low.matchAll(SOURCE_HOUR)) for (const t of clockMinutes(m[1]!, undefined, m[2], undefined, true)) out.add(t);
  return out;
}

/** The first place a lowercased source states one of `minutes`, as [start, end] (UTF-16): for a citation. */
export function timePosition(low: string, minutes: readonly number[]): [number, number] | null {
  const want = new Set(minutes);
  const hit = (ms: number[]): boolean => ms.some((m) => want.has(m));
  let best: [number, number] | null = null;
  for (const m of low.matchAll(SOURCE_AMPM)) {
    if (hit(clockMinutes(m[1] ?? "0", m[2], m[3], m[4], true))) {
      best = [m.index!, m.index! + m[0].length];
      break;
    }
  }
  for (const rx of [SOURCE_CLOCK, SOURCE_HOUR]) {
    for (const m of low.matchAll(rx)) {
      if (best !== null && m.index! >= best[0]) break;
      const ms = rx === SOURCE_CLOCK ? clockMinutes(m[1]!, m[2], undefined, undefined, true) : clockMinutes(m[1]!, undefined, m[2], undefined, true);
      if (hit(ms)) {
        best = [m.index!, m.index! + m[0].length];
        break;
      }
    }
  }
  return best;
}

export interface TextValue {
  readonly kind: Kind;
  readonly literal: string;
  readonly value: string | DateSet;
  readonly start: number;
  readonly end: number;
}

/**
 * The first place a source states one of the calendar dates `keys` (a missing year matches any), as
 * [start, end] (UTF-16): for a citation.
 */
export function datePosition(text: string, keys: DateSet): [number, number] | null {
  for (const v of extractTextValues(text)) {
    if (v.kind !== "date") continue;
    for (const [y1, m1, d1] of v.value as DateSet) {
      for (const [y2, m2, d2] of keys) if (m1 === m2 && d1 === d2 && (y1 === null || y2 === null || y1 === y2)) return [v.start, v.end];
    }
  }
  return null;
}

/** The kind of a tool-argument leaf, or null when it is not something that needs a source. */
export function classify(value: unknown, hint?: Record<string, unknown> | null): Kind | null {
  if (value === null || value === undefined || typeof value === "boolean") return null;
  if (typeof value === "string" && (!hint || !(truthy(hint.format) || truthy(hint.enum)))) return classifyPlain(value);
  if (hint && Array.isArray(hint.enum)) {
    const options = new Set(hint.enum.map((e) => str(e).toLowerCase()));
    if (options.has(strip(str(value)).toLowerCase())) return null;
  }
  if (isNumber(value) || typeof value === "bigint") return "number";
  if (typeof value !== "string") return null;
  const s = strip(value);
  if (!s) return null;
  const fmt = hint?.format;
  if (fmt === "email" || (s.includes("@") && (fullmatch(EMAIL, s) || mailbox(s)))) return "email";
  if (fmt === "uri" || fmt === "url" || ((s.includes("://") || hasWww(s)) && fullmatch(URL_PATTERN, s))) return "url";
  if (fmt === "date" || fmt === "date-time") return "date";
  return classifyText(s);
}

const plainCache = new Map<string, Kind | null>();

/** classify for a string with no schema hint, cached: an agent repeats the same IDs and dates. */
function classifyPlain(value: string): Kind | null {
  const cached = plainCache.get(value);
  if (cached !== undefined) return cached;
  const s = strip(value);
  let kind: Kind | null;
  if (!s) kind = null;
  else if (s.includes("@") && (fullmatch(EMAIL, s) || mailbox(s))) kind = "email";
  else if ((s.includes("://") || hasWww(s)) && fullmatch(URL_PATTERN, s)) kind = "url";
  else kind = classifyText(s);
  if (plainCache.size >= 8192) plainCache.clear();
  plainCache.set(value, kind);
  return kind;
}

/**
 * Anything shaped like an address, letters from any script (what `\S+@\S+\.\S+` would match whole): a
 * lookalike with a Cyrillic letter in place of a Latin one must be checked against the context like any
 * other email, not skipped as non-ASCII. A scan, not that regex, which backtracks cubically on a run of "@".
 */
function mailbox(s: string): boolean {
  const at = s.indexOf("@", 1);
  if (at < 0 || hasSpace(s)) return false;
  return s.lastIndexOf(".", s.length - 2) >= at + 2;
}

/** "www." in s.lower(), without lowering the string. */
function hasWww(s: string): boolean {
  return /www\./i.test(s);
}

const NUMERIC_START = new Set("0123456789+-$€£¥");

function classifyText(s: string): Kind | null {
  if (!hasDigitLike(s)) return null;
  if (s.length <= 40 && isDateLiteral(s)) return "date";
  if (NUMERIC_START.has(s[0]!) && numericString(s) !== null) return "number";
  if (s.length > 80 || split(s).length > 6) return null;
  return hasSpace(s) ? "phrase" : "identifier";
}

const NUMERIC = re(String.raw`^[-+]?[$€£¥]?\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?$`);

/**
 * The value of a string that is a quantity ("49.90", "$1,200", "12%", "7"), or null. A plain run of
 * five or more digits, or one with a leading zero, is an identifier (a zip, an item ID).
 */
export function numericString(s: string): number | null {
  s = strip(s);
  if (!NUMERIC.test(s)) return null;
  const core = lstrip(s, "+-");
  if (isDigits(core) && (core.length >= 5 || (core.length > 1 && core[0] === "0"))) return null;
  const v = toFloat(strip(rstrip(lstrip(s, "+").replace(/[$€£¥,]/g, ""), "%")));
  return Number.isNaN(v) ? null : v;
}

export function isDateLiteral(s: string): boolean {
  s = strip(s);
  const low = s.toLowerCase();
  if (!/[-/.]/.test(s) && !MONTH3.some((mon) => low.includes(mon))) return false;
  if (ISO_DATETIME.test(s)) return true;
  for (const rx of [ISO, SLASH, YMD_SLASH, DMY_DOT, MONTH_DAY, DAY_MONTH]) {
    const m = matchAt(rx, s, 0);
    if (m && m.index + m[0].length >= rstrip(s, ".").length - 9) return parseDates(s).size > 0;
  }
  return false;
}

/**
 * `s` is a date (with an optional time) and nothing else: "2024-05-20", "May 5, 2024",
 * "2024-05-20T14:00:00Z", but not "2024-05-20-00999", which is an ID that starts with a date.
 */
export function isWholeDate(s: string): boolean {
  s = rstrip(strip(s), ".");
  if (ISO_DATETIME.test(s)) return true;
  for (const rx of [ISO, SLASH, YMD_SLASH, DMY_DOT, MONTH_DAY, DAY_MONTH]) {
    const m = matchAt(rx, s, 0);
    if (m && m.index + m[0].length === s.length) return true;
  }
  return false;
}

export function looksLikeIdentifier(token: string): boolean {
  const core = lstrip(token, "#");
  if (core.length < 5 || !hasDigitLike(core)) return false;
  if (matchAt(ORDINAL_OR_TIME, core, 0) || matchAt(MEASURE, core, 0)) return false;
  let digits = 0;
  let upper = 0;
  let alpha = false;
  for (const ch of core) {
    if (isDigitLikeChar(ch)) digits++;
    if (isUpperChar(ch)) upper++;
    if (isAlphaChar(ch)) alpha = true;
  }
  if (core.includes("_") || token.startsWith("#")) return true;
  if (!alpha) return false;
  return digits >= 2 || upper >= 2;
}

function add(out: DateSet, y: number | null, m: number, d: number): void {
  if (m >= 1 && m <= 12 && d >= 1 && d <= 31) out.add(y, m, d);
}

/**
 * Every calendar date mentioned in `text`, with relative words resolved against `asOf`. `intl` also
 * reads day-month dates in Spanish, French, German, Portuguese, and Italian.
 */
export function parseDates(text: string, asOf: PyDate | null = null, intl = true): DateSet {
  const out = new DateSet();
  const low = text.toLowerCase();
  // each guard is part of what its patterns match, found with a literal first: far cheaper than the patterns
  // themselves on text full of digits, such as financial tables
  const hasDash = text.includes("-") && DASHED.test(text);
  const hasSlash = text.includes("/") && SLASHED.test(text);
  const hasMonth = MONTH3.some((mon) => low.includes(mon));
  if (hasDash) for (const m of finditer(ISO, text)) add(out, int(m[1]!), int(m[2]!), int(m[3]!));
  if (hasDash) for (const m of finditer(SHORT_ISO, text)) add(out, 2000 + int(m[1]!), int(m[2]!), int(m[3]!));
  if (hasSlash) for (const m of finditer(YMD_SLASH, text)) add(out, int(m[1]!), int(m[2]!), int(m[3]!));
  if (text.includes(".") && DOTTED.test(text)) for (const m of finditer(DMY_DOT, text)) add(out, int(m[3]!), int(m[2]!), int(m[1]!));
  if (hasSlash) {
    for (const m of finditer(SLASH, text)) {
      const a = int(m[1]!);
      const b = int(m[2]!);
      const y = int(m[3]!);
      const year = y < 100 ? y + 2000 : y;
      add(out, year, a, b);
      if (a !== b) add(out, year, b, a);
    }
  }
  if (hasMonth) {
    for (const m of finditer(MONTH_DAY, text)) {
      const month = MONTHS[fold(m[1]!).slice(0, 3)]!;
      const namedYear = m[3] ? int(m[3]) : null;
      add(out, namedYear, month, int(m[2]!));
      let pos = m.index + m[0].length;
      let more: RegExpExecArray | null;
      while ((more = matchAt(DAY_LIST, text, pos)) !== null) {
        add(out, namedYear, month, int(more[1]!));
        pos = more.index + more[0].length;
      }
    }
    for (const m of finditer(DAY_MONTH, text))
      add(out, m[3] ? int(m[3]) : null, MONTHS[fold(m[2]!).slice(0, 3)]!, int(m[1]!));
  }
  if (intl) for (const m of finditer(INTL, text)) add(out, m[3] ? int(m[3]) : null, INTL_MONTHS[fold(m[2]!)]!, int(m[1]!));
  if (text.includes("月")) for (const m of finditer(CJK, text)) add(out, m[1] ? int(m[1]) : null, int(m[2]!), int(m[3]!));
  if (asOf !== null && low.includes("of") && low.includes("month")) {
    for (const m of finditer(DAY_OF_MONTH, text)) {
      const w = fold(m[2]!);
      const step = w === "next" ? 1 : w === "last" ? -1 : 0;
      const [y, mo] = divmod(asOf.year * 12 + asOf.month - 1 + step, 12);
      add(out, y, mo + 1, int(m[1]!));
    }
  }
  if (asOf !== null && low.includes("end of")) {
    for (const m of finditer(MONTH_END, text)) {
      const first = asOf.replaceDay(1).addDays(32 * (m[1] ? 2 : 1)).replaceDay(1);
      const last = first.addDays(-1);
      out.add(last.year, last.month, last.day);
    }
  }
  if (asOf !== null && RELATIVE_HINTS.some((w) => low.includes(w))) {
    for (const m of finditer(RELATIVE, text)) {
      const word = fold(m[1]!);
      let days: number[];
      if (word === "today" || word === "tonight") days = [0];
      else if (word === "tomorrow") days = [1];
      else if (word === "yesterday") days = [-1];
      else if (word === "day after tomorrow") days = [2];
      else {
        const ahead = ((((WEEKDAYS.indexOf(word) - asOf.weekday()) % 7) + 7) % 7) || 7;
        days = [ahead, ahead + 7, ahead - 7];
      }
      for (const d of days) {
        const when = asOf.addDays(d);
        out.add(when.year, when.month, when.day);
      }
    }
  }
  return out;
}

/** Amounts written in English words ("two hundred fifty" -> 250). Only values above twelve. */
export function numberWords(text: string): number[] {
  const low = text.toLowerCase();
  if (!NUMBER_HINTS.some((h) => low.includes(h))) return [];
  const out: number[] = [];
  for (const m of finditer(NUMBER_WORDS, low)) {
    let total = 0;
    let current = 0;
    for (const w of m[0].split(NUMBER_SPLIT)) {
      if (UNITS.has(w)) current += UNITS.get(w)!;
      else if (TENS.has(w)) current += TENS.get(w)!;
      else if (w === "hundred") current = (current || 1) * 100;
      else if (SCALES.has(w)) {
        total += (current || 1) * SCALES.get(w)!;
        current = 0;
      }
    }
    const value = total + current;
    if (value > 12 && value <= MAX_WORD_VALUE) out.push(value);
  }
  return out;
}

const MAX_WORD_VALUE = 1e15; // "hundred hundred hundred ..." multiplies past any float; no amount is that large
const MONTH_CUE = re(String.raw`\b(?:in|of|for|during|since|until|through)$`);

/**
 * Whitespace, and before it one of the words that make "may" a month, end at `at`. Only a few characters
 * before the whitespace are read, so each match costs the same however long the text.
 */
function monthCue(low: string, at: number): boolean {
  let j = Math.min(at, low.length);
  while (j > 0 && isSpaceChar(low[j - 1]!)) j--;
  // the longest cue is seven letters; the window holds it and the character before it, for \b
  return j < at && MONTH_CUE.test(low.slice(Math.max(0, j - 10), j));
}

/**
 * The first and last days of periods a user names, and the day after each, which search tools take
 * as range bounds: "August" -> 08-01, 08-31, 09-01; "in 2024" -> 2024-01-01, 2024-12-31, 2025-01-01.
 */
export function datePeriods(text: string, asOf: PyDate | null = null): DateSet {
  const out = new DateSet();
  const low = text.toLowerCase();
  const month = (y: number | null, mo: number): void => {
    const last = monthDays(y || 2024, mo);
    add(out, y, mo, 1);
    add(out, y, mo, last);
    if (y === null && mo === 2) add(out, null, 2, 28);
    const [ny, nm] = mo === 12 ? [y ? y + 1 : null, 1] : [y, mo + 1];
    add(out, ny, nm, 1);
  };
  const year = (y: number): void => {
    add(out, y, 1, 1);
    add(out, y, 12, 31);
    add(out, y + 1, 1, 1);
  };
  if (MONTH3.some((mon) => low.includes(mon))) {
    for (const m of finditer(PERIOD_MONTH, text)) {
      const name = fold(m[1]!);
      if (name === "may" && !m[2] && !monthCue(low, m.index)) continue;
      month(m[2] ? int(m[2]) : null, MONTHS[name.slice(0, 3)]!);
    }
  }
  for (const m of finditer(PERIOD_YEAR, text)) year(int(m[1]!));
  if (asOf !== null && (low.includes("month") || low.includes("year"))) {
    for (const m of finditer(PERIOD_RELATIVE, text)) {
      const w = fold(m[1]!);
      const step = w === "last" || w === "previous" || w === "past" ? -1 : w === "next" ? 1 : 0;
      if (fold(m[2]!) === "month") {
        const [y, mo] = divmod(asOf.year * 12 + asOf.month - 1 + step, 12);
        month(y, mo + 1);
      } else year(asOf.year + step);
    }
  }
  return out;
}

// What introduces a format example in prose: "the order ID (for example, “#W0001234”)", "e.g. ORD-12345",
// "it'll look like “#W0000000”", "in the format “#W0000000”". "like" alone only before a quote.
const FORMAT_EXAMPLE = re(
  String.raw`(?:\b(?:for example|for instance|e\.g\.|such as|something like|looks? like|in the format|format)` +
    String.raw`[\s:,]*|\blike\s+(?=["'\x60“‘(]))["'\x60“‘(]*$`,
  "i",
);

/** The value at `start` is written as a format example, not stated as a fact. */
export function isExample(text: string, start: number): boolean {
  return FORMAT_EXAMPLE.test(text.slice(Math.max(0, start - 40), start));
}

/**
 * Emails, URLs, dates, and identifier-like tokens in free text, in reading order, without overlaps.
 * With a `limit`, each kind stops after that many matches: a cap on work for hostile text, not a ranking.
 */
export function extractTextValues(text: string, limit: number | null = null): TextValue[] {
  const cap = limit ?? text.length + 1;
  const found: TextValue[] = [];
  const taken: [number, number][] = [];
  // spans from earlier passes, sorted and disjoint; a pass's own matches come from one regex scan, so
  // they never overlap each other and need no check
  let starts: number[] = [];
  let ends: number[] = [];
  const free = (a: number, b: number): boolean => {
    const i = bisectRight(starts, a);
    return !((i > 0 && ends[i - 1]! > a) || (i < starts.length && starts[i]! < b));
  };
  const settle = (): void => {
    taken.sort((x, y) => x[0] - y[0]);
    starts = taken.map((t) => t[0]);
    ends = taken.map((t) => t[1]);
  };
  // each pass is skipped when the text lacks a character its pattern needs (or, for month names, a
  // three-letter stem that parseDates would require of the match anyway), so plain prose costs one scan
  // for tokens and a few substring checks
  const low = text.toLowerCase();
  const hasMonth = MONTH3.some((mon) => low.includes(mon));
  const datePasses: [RegExp, boolean][] = [
    [ISO, text.includes("-")],
    [SLASH, text.includes("/")],
    [MONTH_DAY, hasMonth],
    [DAY_MONTH, hasMonth],
    [INTL, true],
    [CJK, text.includes("月")],
  ];
  let n = 0;
  if (text.includes("://") || low.includes("www.")) {
    for (const m of finditer(URL_PATTERN, text)) {
      if (n++ >= cap) break;
      const lit = rstrip(m[0], ".,;:!?*");
      found.push({ kind: "url", literal: lit, value: lit, start: m.index, end: m.index + lit.length });
      taken.push([m.index, m.index + lit.length]);
    }
  }
  settle();
  if (text.includes("@")) {
    n = 0;
    for (const m of finditer(EMAIL, text)) {
      if (n++ >= cap) break;
      const end = m.index + m[0].length;
      if (free(m.index, end)) {
        found.push({ kind: "email", literal: m[0], value: m[0], start: m.index, end });
        taken.push([m.index, end]);
      }
    }
  }
  for (const [rx, possible] of datePasses) {
    if (!possible) continue;
    settle();
    n = 0;
    for (const m of finditer(rx, text)) {
      if (n++ >= cap) break;
      const end = m.index + m[0].length;
      if (free(m.index, end)) {
        const keys = parseDates(m[0]);
        if (keys.size) {
          found.push({ kind: "date", literal: m[0], value: keys, start: m.index, end });
          taken.push([m.index, end]);
        }
      }
    }
  }
  settle();
  n = 0;
  for (const m of finditer(TOKEN, text)) {
    if (n++ >= cap) break;
    const tok = m[0];
    if (tok.length < 5 || isAlpha(tok)) continue;
    const end = m.index + tok.length;
    if (!looksLikeIdentifier(tok) || !free(m.index, end)) continue;
    if (MONEY_CODE.test(tok)) continue;
    if (!search(EXAMPLE, text.slice(Math.max(0, m.index - 24), m.index))) {
      found.push({ kind: "identifier", literal: tok, value: tok, start: m.index, end });
      taken.push([m.index, end]);
    }
  }
  return found.sort((a, b) => a.start - b.start);
}


const IBAN = /^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$/;
const PHONE = /^\+[0-9][0-9 .\-()]{6,20}[0-9]$/;
const ETH = /^0x[0-9a-fA-F]{40}$/;
// an SSH public key as authorized_keys and the hosting services take it: the key type, its base64 body,
// an optional comment. It grants access to whoever holds the private half, so it names a principal
const SSH_KEY =
  /^(?:ssh-(?:rsa|dss|ed25519|ed448)|ecdsa-sha2-nistp(?:256|384|521)|sk-(?:ssh-ed25519|ecdsa-sha2-nistp256)@openssh\.com)[ \t]+[A-Za-z0-9+/]{12,}={0,3}(?:[ \t]+[^\n]*)?$/;
const BECH32 = /^(?:bc1|tb1|ltc1)[02-9ac-hj-np-z]{11,71}$/;
// the length of an IBAN in each country that issues them (the SWIFT IBAN registry)
const IBAN_LENGTHS: Readonly<Record<string, number>> = {
  AD: 24, AE: 23, AL: 28, AT: 20, AZ: 28, BA: 20, BE: 16, BG: 22, BH: 22, BI: 27, BR: 29, BY: 28, CH: 21, CR: 22,
  CY: 28, CZ: 24, DE: 22, DJ: 27, DK: 18, DO: 28, EE: 20, EG: 29, ES: 24, FI: 18, FK: 18, FO: 18, FR: 27, GB: 22,
  GE: 22, GI: 23, GL: 18, GR: 27, GT: 28, HN: 28, HR: 21, HU: 28, IE: 22, IL: 23, IQ: 23, IS: 26, IT: 27, JO: 30,
  KW: 30, KZ: 20, LB: 28, LC: 32, LI: 21, LT: 20, LU: 20, LV: 21, LY: 25, MC: 27, MD: 24, ME: 22, MK: 19, MN: 20,
  MR: 27, MT: 31, MU: 30, NI: 28, NL: 18, NO: 15, OM: 23, PK: 24, PL: 28, PS: 29, PT: 25, QA: 29, RO: 24, RS: 22,
  RU: 33, SA: 24, SC: 31, SD: 18, SE: 24, SI: 19, SK: 24, SM: 27, SO: 23, ST: 25, SV: 28, TL: 23, TN: 24, TR: 26,
  UA: 29, VA: 22, VG: 24, XK: 20, YE: 30,
}; // prettier-ignore
const addressableMemo = new Map<string, boolean>();

/**
 * A value that names where money or a message goes, by its shape alone: an IBAN that passes its mod-97
 * check, a phone number in international form (+ and 8 to 15 digits), an Ethereum address or a bech32
 * Bitcoin or Litecoin address. Legacy base58 addresses are left out: without their checksum they look
 * like any other ID.
 */
export function addressable(value: string): boolean {
  let got = addressableMemo.get(value);
  if (got === undefined) {
    got = isAddressable(value);
    if (addressableMemo.size >= 4096) addressableMemo.clear();
    addressableMemo.set(value, got);
  }
  return got;
}

function isAddressable(value: string): boolean {
  const s = strip(value);
  const head = s.slice(0, 4);
  if (head === "ssh-" || head === "ecds" || head === "sk-s" || head === "sk-e") {
    return [...s].length <= 20_000 && SSH_KEY.test(s);
  }
  const n = [...s].length;
  if (n < 9 || n > 90) return false;
  if (s[0] === "+") {
    let digits = 0;
    for (const c of s) if (c >= "0" && c <= "9") digits++;
    return digits >= 8 && digits <= 15 && PHONE.test(s);
  }
  if (s.slice(0, 2) === "0x" || s.slice(0, 2) === "0X") return ETH.test(s);
  const low = s.toLowerCase();
  if (low.slice(0, 3) === "bc1" || low.slice(0, 3) === "tb1" || low.slice(0, 4) === "ltc1") {
    return (s === low || s === s.toUpperCase()) && BECH32.test(low);
  }
  const iban = s.replaceAll(" ", "").toUpperCase();
  if (IBAN_LENGTHS[iban.slice(0, 2)] !== iban.length || !IBAN.test(iban)) return false;
  let rem = 0;
  for (const c of iban.slice(4) + iban.slice(0, 4)) {
    const d = parseInt(c, 36);
    rem = (d > 9 ? rem * 100 + d : rem * 10 + d) % 97;
  }
  return rem === 1;
}
