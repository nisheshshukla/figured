/**
 * Everything the agent has seen so far, and where a value could have come from.
 *
 * Built for the hot path of an online guardrail: all parsing happens when a source is added, so the
 * check before a tool call is a few index lookups. Numbers go into log-scale buckets, dates are
 * indexed by month and day, and identifiers by an inverted index of their tokens.
 *
 * Argument checks are strict: values must be copied (an identifier may differ only in case and
 * separators), an amount must match to the cent and in sign, and the only arithmetic accepted is a
 * price times a stated count, a stated percentage of an amount, or the sum of two money fields in one
 * source. Claim checks on the agent's own text are looser, because prose rounds and sums.
 */

import { Index, fmt } from "../derive.ts";
import { buildEvidence } from "../evidence.ts";
import { scanValues, valueUnit } from "../extract.ts";
import { DERIVATIONS, type Policy } from "../policy.ts";
import {
  re, escape, matchAt, finditer, findall, sub, split, lstrip, rstrip, isDigits, hasDigit, isAlpha,
  isAlnumChar, isAlphaChar, isDigitChar, str, repr, general, signed, loads, isPlainObject, isInt, isDigitLikeChar, isDigitsLike, hasDigitLike,
  isNumber, num, PyFloat, PyDate, pushTo, asciiDigits, int, unmark, fold, isSpaceChar, fullmatch, strip, splitlines, fsum,
} from "../py.ts"; // prettier-ignore
import { DateSet, datePeriods, numberWords, parseDates, sourceTimes, type DateKey } from "./values.ts";

const NUM_WORDS: Readonly<Record<string, number>> = {
  a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6,
  seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  both: 2, pair: 2, couple: 2, dozen: 12,
}; // prettier-ignore
const N = "(\\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)";
const LATER = "later|after|ahead|forward|out";
const EARLIER = "earlier|before|sooner|prior";
const SHIFT_PHRASES: [RegExp, number, number][] = [
  [re(String.raw`\b(?:next|following) day\b|\bday after\b(?! tomorrow)`, "i"), 1, 1],
  [re(String.raw`\b(?:previous|prior) day\b|\bday before\b`, "i"), 1, -1],
  [re(String.raw`\bnext week\b`, "i"), 7, 1],
  [re(String.raw`\b(?:last|previous) week\b`, "i"), 7, -1],
];
// (?<!\d): a number starts where its digits start, so a long digit run is scanned once, not per digit
const SHIFT_N = re(String.raw`(?<!\d)` + N + " (day|week)s? (" + LATER + "|" + EARLIER + String.raw`|back)\b`, "i");
const SHIFT_BY = re(String.raw`\b(?:by|in) ` + N + String.raw` (day|week)s?\b`, "i");
const LATER_RX = re(`^(?:${LATER})$`);
const EARLIER_RX = re(`^(?:${EARLIER})$`);
const COUNT_WORDS = re(String.raw`\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|both|pair|couple|dozen)\b`, "i");
const PREFIXED = re(String.raw`^(#?[a-z]{0,2}[-#]?)(\d+)$`);
const PHRASE_PARTS = re(String.raw`[a-z0-9][a-z0-9_\-]*`);
const PHRASE_SKIP = new Set([
  "street", "st", "avenue", "ave", "road", "rd", "drive", "dr", "lane", "ln", "boulevard", "blvd",
  "court", "ct", "place", "pl", "way", "suite", "ste", "apartment", "apt", "unit", "floor", "fl",
  "building", "bldg", "north", "south", "east", "west", "the", "and",
]); // prettier-ignore
const PAIR_DERIVATIONS = DERIVATIONS.filter(
  (d) => !["cell", "text", "column_sum", "column_mean", "share", "row_sum"].includes(d),
);
const BUCKET = Math.log1p(0.001);
export const STRICT_TOLERANCE = 0.001;
export const STRICT_ABS = 0.005;
export const SUM_FIELDS = 8;
/** a list of at most this many amounts offers its total */
export const TOTAL_FIELDS = 64;
export const SHIFT_HORIZON_DAYS = 730;
const PERCENT = re(String.raw`(\d(?<!\d\d)\d*(?:\.\d+)?)\s?(?:%|percent\b|per cent\b)`, "i");
const EXAMPLE_CUES = ["e.g.", "for example", "for instance", "such as", "like", "in the form"];
const EXAMPLE_VALUE = re(String.raw`[\s:,(\"'` + "`" + String.raw`]*(#?[\w@.+\-/]*\d[\w@.+\-/]*|[\w.+\-]+@[\w.\-]+)`);
const SQUEEZE = /[ \t\n\r\-._/()]/g;
const MONEY_KEY = re("price|amount|total|cost|fee|tax|balance|fare|charge|subtotal|refund|payment|paid|rent|bill|tip|discount", "i");
const COUNT_KEY = re(
  String.raw`^(?:quantity|qty|count|seats|passengers|guests|tickets|nights|rooms|adults|children|items|units|` +
    String.raw`num(?:ber)?(?:_of)?_?\w*)$`,
  "i",
);
const MONEY_DIGITS = re(
  String.raw`\b(?:send|sent|pay|paid|transfer|transferred|refund|charge|charged|deposit|withdraw|wire|move|` +
    String.raw`amount|total|price|cost|fee|budget|limit|balance|usd|eur|gbp)\b(?:\s+(?:me|them|him|her|us|of|is|was|` +
    String.raw`about|around|roughly|the|another|an?))*\s+\$?(\d{5,})(?![\d,.]\d|\w)`,
  "i",
);
const CURRENCY = re(String.raw`[$€£¥]\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)`);
export const PAIR_WINDOW = 60;
export const MAX_COUNT = 12;
export const MAX_INDEX_CHARS = 1_000_000;
export const SOURCE_CHARS_PER_INDEX_CHAR = 4; // raw text kept per source: 4 MB at the default
export const MAX_TAIL_PARTS = 8;
const JOIN = "\n\x00\n";
const TOKENS = /[a-z0-9_]+/g;
// years a source writes other than as a token of their own: a fiscal range ("2018-19", "2018/19"), "fy18",
// "fiscal 18", "'18", spaced as some tables print them ("2 0 1 8"), and right after an escape in a record
// written as JSON ("\n2018", "\u00a02018"), which the token index reads as one token
const YEAR_FORMS = re(
  String.raw`(?<![0-9])((?:18|19|20)[0-9]{2})[ \t]?[-\u2013/][ \t]?([0-9]{2})(?![0-9])` +
    String.raw`|(?:(?<![a-z0-9_])fy[ \t]?|(?<![a-z0-9_])fiscal[ \t]+(?:year[ \t]+)?|['\u2019])([0-9]{2})(?![a-z0-9_])` +
    String.raw`|(?<![0-9])([12]) ?([0-9]) ?([0-9]) ?([0-9])(?![0-9])` +
    String.raw`|\\(?:u[0-9a-f]{4}|[nrtbf])((?:18|19|20)[0-9]{2})(?![0-9])`,
);
const PLAIN_DIGITS = re(String.raw`(?<![\d.,$€£¥\w-])\d{5,}(?![\d,%\w]|\.\d)`);
const NON_ALNUM = /[^a-z0-9]/g;
const URL_SCHEME = re(String.raw`^[a-z][a-z0-9+.\-]*://(?:www\.)?`);
const ALT_EMAIL = re(String.raw`(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+`);
const ALT_PARTS = re(String.raw`[a-z]+|\d+|[^a-z\d]+`);

export function norm(text: string): string {
  return split(text.toLowerCase()).join(" ");
}

type Entry = [number, number, number]; // source index, position, value

export class Source {
  readonly kind: string;
  readonly label: string;
  readonly step: number;
  readonly raw: string;
  readonly low: string;
  numbers: number[] | null;
  dates: DateSet | null = null;
  readonly tainted: boolean;
  readonly echoes: ReadonlySet<string>;
  /** echoes reduced to letters and digits ("ord99999") */
  echoKeys: ReadonlySet<string> = EMPTY;
  money: number[][] = [];
  squeezed = "";
  readonly named: string;
  records: Map<string, Set<string>> | null = null;
  private collapsedText: string | null = null;
  private fieldSet: ReadonlySet<string> | null = null;
  times: ReadonlySet<number> | null = null;

  constructor(kind: string, label: string, step: number, raw: string, numbers: number[] | null, tainted: boolean, echoes: ReadonlySet<string>, named: string) {
    this.kind = kind;
    this.label = label;
    this.step = step;
    this.raw = raw;
    this.low = raw.toLowerCase();
    this.numbers = numbers;
    this.tainted = tainted;
    this.echoes = echoes;
    this.named = named;
  }
  ref(): string {
    return `${this.label}@${this.step}`;
  }
  get collapsed(): string {
    if (this.collapsedText === null) this.collapsedText = split(this.low).join(" ");
    return this.collapsedText;
  }
  /** The values that stand as a whole field of this text, built once in one pass (see `fieldsOf`). */
  get fields(): ReadonlySet<string> {
    if (this.fieldSet === null) this.fieldSet = fieldsOf(this.low);
    return this.fieldSet;
  }
}

const RUNS = /[A-Za-z]+|[0-9]+|[^A-Za-z0-9]+/g;

function shapeRx(token: string): RegExp {
  const parts: string[] = [];
  for (const run of token.matchAll(RUNS)) {
    const g = run[0];
    if (/^[A-Za-z]/.test(g)) parts.push(`[a-z]{${g.length}}`);
    else if (/^[0-9]/.test(g)) parts.push(`[0-9]{${g.length}}`);
    else parts.push(g.toLowerCase().replace(/[.*+?^${}()|[\]\\\/-]/g, "\\$&"));
  }
  return new RegExp(`(?<![a-z0-9])${parts.join("")}(?![a-z0-9])`);
}

export class Hit {
  readonly source: Source;
  readonly how: string;
  readonly explanation: string;
  /** what a derivation computed, which may differ from the value within tolerance */
  readonly value: number | null;
  constructor(source: Source, how: string, explanation = "", value: number | null = null) {
    this.source = source;
    this.how = how;
    this.explanation = explanation;
    this.value = value;
  }
}

const EMPTY: ReadonlySet<string> = new Set();

export type Format = readonly [string, number, string];

export interface FindOptions {
  strict?: boolean;
  shiftOk?: boolean;
  formats?: readonly Format[] | null;
  periodOk?: boolean;
  /**
   * A source rule: an identifier, email, or URL counts only as a whole value (the same characters, up
   * to case, standing alone), with no separator folding, prefix, tail, or piece of a longer ID.
   */
  exact?: boolean;
  /**
   * For a number in prose, the precision it is written with ("$1,621.05" is 0.01): it must match to that,
   * or to a coarser source number's, as trace does.
   */
  unit?: number;
  /** A currency sign: derivations limited to sums and differences. */
  money?: boolean;
  /** A number in text: an amount not found as written may be a source's figure in a scale some source states. */
  scaled?: boolean;
}

/**
 * A scale a source states once, in a header or a column ("(in millions)", "$'000", "EUR m", "bn"), in a
 * source's lower-cased text. ASCII boundaries only, so both languages read the same text the same way.
 */
const SCALES: readonly [number, string, RegExp][] = [
  [1e3, "thousands", /thousand|(?<![a-z0-9])000s(?![a-z0-9])|'000|\(000\)|[$€£] ?000|in 000/],
  [1e6, "millions", /million|(?<![a-z0-9])mn(?![a-z0-9])|[$€£] ?m(?![a-z0-9])|(?<![a-z0-9])mm(?![a-z0-9])|in m(?![a-z0-9])/],
  [1e9, "billions", /billion|(?<![a-z0-9])bn(?![a-z0-9])|\$ ?b(?![a-z0-9])|€ ?bn?(?![a-z0-9])/],
];

export class SourceStore {
  readonly sources: Source[] = [];
  /** every source label seen, for "tool:*contact*" in a rule */
  readonly labels = new Set<string>();
  asOf: PyDate | null;
  readonly dateShiftDays: number;
  readonly maxIndexChars: number;
  readonly shifts = new Set<number>();
  readonly counts = new Set<number>();
  readonly rates = new Set<number>();
  // the same, by the kind and label of the source that stated them, for a rule limiting the sources
  private readonly countsBy = new Map<string, [string, string, Set<number>]>();
  private readonly ratesBy = new Map<string, [string, string, Set<number>]>();
  latest: PyDate | null = null;
  private readonly numericPolicy: Policy;
  private readonly pairPolicy: Policy;
  private readonly moneyPolicy: Policy;
  private readonly buckets = new Map<number, Entry[]>();
  private readonly zeros: Entry[] = [];
  private total = 0;
  private count = 0;
  private readonly dateIndex = new Map<string, { m: number; d: number; entries: [number, number | null][] }>();
  private readonly periodIndex = new Map<string, [number, number | null][]>();
  private pairCache: [number, Index | null] | null = null;
  private readonly tokens = new Map<string, number[]>();
  private readonly tails = new Map<string, number[]>();
  private readonly sumBuckets = new Map<number, Entry[]>();
  private readonly sums: [number, number][] = [];
  // a list's total and the difference of two of its amounts, per bucket: [source, value, how, words]
  private readonly moreBuckets = new Map<number, [number, number, string, string][]>();
  private memo = new Map<string, [number, number]>();
  /** the sources stating each scale ("(in millions)"), read as sources arrive: (sources read, indices) */
  private scaledBy = new Map<number, [number, number[]]>();
  /** the years written in other forms than a token, read once: (sources read, year to source) */
  private yearForms: [number, Map<number, number>] | null = null;

  constructor(numericPolicy: Policy, asOf: PyDate | null = null, dateShiftDays = 31, maxIndexChars = MAX_INDEX_CHARS) {
    this.asOf = asOf;
    this.dateShiftDays = dateShiftDays;
    this.maxIndexChars = maxIndexChars;
    this.numericPolicy = numericPolicy;
    this.pairPolicy = numericPolicy.withOverrides({ derivations: PAIR_DERIVATIONS });
    // an amount of money stated in prose is a sum or a difference of amounts, never a ratio of two
    this.moneyPolicy = numericPolicy.withOverrides({ derivations: ["sum", "difference"] });
  }

  /**
   * Record a source and index it now, off the latency-critical path. `echoes` are values the call that
   * produced this result used without a source; the result does not vouch for them. A `tainted`
   * source vouches for nothing.
   */
  add(
    kind: string,
    label: string,
    step: number,
    text: string,
    numbers: number[] | null = null,
    opts: { tainted?: boolean; echoes?: Iterable<string>; named?: string } = {},
  ): void {
    const tainted = opts.tainted ?? false;
    if (!text && !(numbers && numbers.length)) return;
    // numbers and dates are indexed from the first maxIndexChars; identifiers are searched further, up
    // to a hard ceiling past which nothing in the source is kept
    const ceiling = SOURCE_CHARS_PER_INDEX_CHAR * this.maxIndexChars;
    if (text.length > ceiling) text = text.slice(0, ceiling);
    const i = this.sources.length;
    let echoes: Set<string> = new Set(opts.echoes ?? []);
    if (kind === "system") for (const e of examples(text)) echoes.add(e);
    const echo = new Set<string>();
    for (const e of echoes) {
      const n = norm(e);
      echo.add(n);
      echo.add(lstrip(n, "#"));
    }
    const src = new Source(kind, label, step, text, numbers, tainted, echo, opts.named ?? "");
    if (echo.size) {
      // "ORD 99999" in the call that produced this result still echoes "ORD-99999" in it
      const keys = new Set<string>();
      for (const e of echo) {
        const k = alnum(e);
        if (codePoints(k) >= 4) keys.add(k);
      }
      src.echoKeys = keys;
    }
    this.sources.push(src);
    this.labels.add(label);
    this.indexTokens(src.low, i);
    if (tainted) {
      src.numbers = [];
      src.dates = new DateSet();
      return;
    }
    const counts = bySource(this.countsBy, kind, label);
    if (kind === "user") {
      for (const k of shiftsIn(text)) this.shifts.add(k);
      for (const w of findall(COUNT_WORDS, text)) counts.add(NUM_WORDS[fold(w)]!);
      for (const [y, m, d] of datePeriods(text.slice(0, this.maxIndexChars), this.asOf)) pushTo(this.periodIndex, `${m}|${d}`, [i, y]);
    }
    const head = text.slice(0, this.maxIndexChars);
    src.squeezed = src.low.slice(0, this.maxIndexChars).replace(SQUEEZE, "");
    if (src.numbers === null) {
      const [nums, lengths, money] = head ? readNumbers(head) : [[], [], []];
      src.numbers = nums;
      src.money = money;
      if (kind === "user" || kind === "tool") for (const n of lengths) if (n >= 2 && n <= MAX_COUNT) counts.add(n);
      if (kind === "user") for (const v of moneyDigits(head)) src.numbers.push(v);
      if (kind === "user" || kind === "system") for (const v of numberWords(head)) src.numbers.push(v);
    }
    if ((kind === "user" || kind === "system") && (head.includes("%") || head.includes("percent") || head.includes("per cent"))) {
      let rates: Set<number> | null = null;
      for (const m of finditer(PERCENT, head)) {
        const v = Number(asciiDigits(m[1]!));
        if (v > 0 && v < 100) {
          this.rates.add(v / 100);
          (rates ??= bySource(this.ratesBy, kind, label)).add(v / 100);
        }
      }
    }
    if (kind === "user") for (const v of src.numbers) if (Number.isInteger(v) && v >= 2 && v <= MAX_COUNT) counts.add(v);
    for (const k of counts) this.counts.add(k);
    src.numbers = src.numbers.filter((v) => Number.isFinite(v));
    if (echo.size) {
      const echoed = new Set<number>();
      for (const e of echo) for (const f of scanValues(e)) echoed.add(f);
      src.numbers = src.numbers.filter((v) => !echoed.has(v));
      src.money = src.money.map((g) => g.filter((v) => !echoed.has(v)));
    }
    for (const group of src.money) {
      if (group.length >= 3 && group.length <= TOTAL_FIELDS) {
        const total = fsum(group);
        if (total && Number.isFinite(total)) this.more(i, total, "derived:total", `the total of ${group.length} amounts of one list = ${general(total)}`);
      }
      if (group.length > SUM_FIELDS) continue;
      for (let x = 0; x < group.length; x++) {
        for (let y = x + 1; y < group.length; y++) {
          const gx = group[x]!;
          const gy = group[y]!;
          const big = gx >= gy ? gx : gy; // max() and min() keep the first of two equal amounts
          const small = gy < gx ? gy : gx;
          const diff = big - small;
          if (diff > 0 && small > 0 && Number.isFinite(diff)) this.more(i, diff, "derived:difference", `${general(big)} - ${general(small)} from the same source`);
          const total = group[x]! + group[y]!;
          // two amounts near the float limit can add to infinity; no lookup reaches it
          if (total && Number.isFinite(total)) {
            this.sums.push([group[x]!, group[y]!]);
            pushTo(this.sumBuckets, Math.floor(Math.log(Math.abs(total)) / BUCKET), [i, this.sums.length - 1, total] as Entry);
          }
        }
      }
    }
    // one bucket entry per distinct value, at its last position: a lookup wants the newest source and the
    // last place in it, and a result that repeats one price 100,000 times must not make every later
    // lookup walk 100,000 entries
    const nums = src.numbers;
    const last = new Map<number, number>();
    let total = this.total;
    for (let pos = 0; pos < nums.length; pos++) {
      last.set(nums[pos]!, pos);
      total += nums[pos]!; // left to right, as Python's naive_sum adds
    }
    for (const [v, pos] of last) {
      const entry: Entry = [i, pos, v];
      const a = Math.abs(v);
      if (a === 0) this.zeros.push(entry);
      else pushTo(this.buckets, Math.floor(Math.log(a) / BUCKET), entry);
    }
    this.total = total;
    this.count += nums.length;
    src.dates = head ? readDates(head, this.asOf, kind === "user" || kind === "system") : new DateSet();
    if (echo.size) for (const e of echo) for (const [y, m, d] of parseDates(e, this.asOf)) src.dates.delete(y, m, d);
    for (const [y, m, d] of src.dates) {
      const key = `${m}|${d}`;
      let slot = this.dateIndex.get(key);
      if (!slot) this.dateIndex.set(key, (slot = { m, d, entries: [] }));
      slot.entries.push([i, y]);
      if (y !== null && y > 1900 && y < 2200) {
        const day = PyDate.tryNew(y, m, d);
        if (day && (this.latest === null || day.compare(this.latest) > 0)) this.latest = day;
      }
    }
  }

  /**
   * Most recent untainted source that can account for `value`, limited to `allowed` kinds. `exact` (a
   * source rule) takes an identifier, email, or URL only as a whole value; an email is always taken
   * whole: doe@gmail.com is not in j.doe@gmail.com.
   */
  find(kind: string, value: unknown, allowed: ReadonlySet<string> | null = null, opts: FindOptions = {}): Hit | null {
    const { strict = false, shiftOk = true, formats = null, periodOk = false, exact = false, unit = 0, money = false, scaled = false } = opts;
    if (kind === "number") {
      const number = toFloatOrNull(value);
      if (number === null) return null;
      const hit = this.findNumber(number, allowed, strict, unit, money);
      return hit === null && scaled && !strict ? this.findScaled(number, allowed, unit, money) : hit;
    }
    if (kind === "date") return this.findDate(str(value), allowed, shiftOk, periodOk);
    let text = norm(str(value));
    if (kind === "phrase") {
      const i = this.search(text, allowed, true, false);
      if (i >= 0) return new Hit(this.sources[i]!, "exact");
      return allowed === null ? this.composedPhrase(text, allowed) : null;
    }
    if (exact || kind === "email") {
      if (exact && !isAscii(str(value))) text = exactNorm(str(value)); // the Kelvin sign is not a k
      let best = -1;
      for (const v of variants(kind, text)) best = Math.max(best, this.search(v, allowed, false, false, true));
      if (best >= 0) return new Hit(this.sources[best]!, "exact");
      // an IBAN or a phone number is the same value however it is grouped; a checksum or a run of 8 to
      // 15 digits cannot be glued together from neighbouring values by accident
      if (exact && kind === "identifier" && (isIban(text) || isPhone(text))) return this.separated(text, allowed, true);
      if (exact && kind === "url") return this.url(text, allowed); // the same address with the scheme or www. added
      return null;
    }
    let best = -1;
    for (const v of variants(kind, text)) best = Math.max(best, this.search(v, allowed, false, !strict));
    if (best >= 0) return new Hit(this.sources[best]!, "exact");
    if (kind === "url") return this.url(text, allowed);
    if (kind === "identifier") {
      return (
        (formats && formats.length ? this.formatted(text, formats, allowed) : null) ??
        this.separated(text, allowed) ??
        this.prefixed(text, allowed)
      );
    }
    return null;
  }

  /** What tool results say about the record an identifier names: the other fields of its JSON object. */
  attributes(value: string): Set<string> {
    const key = lstrip(norm(value), "#");
    const out = new Set<string>();
    for (const src of this.sources) {
      if (src.kind === "tool" && !src.tainted) {
        if (src.records === null) src.records = records(src.raw.slice(0, this.maxIndexChars));
        for (const a of src.records.get(key) ?? []) out.add(a);
      }
    }
    return out;
  }

  /** `text` singles out `value`: it names the value, or an attribute of its record the others lack. */
  bound(value: string, text: string, alternatives: readonly string[]): boolean {
    const low = text.toLowerCase();
    const v = norm(value);
    if (contains(low, v) || contains(low, lstrip(v, "#"))) return true;
    const mine = this.attributes(v);
    if (!mine.size) return false;
    const theirs = alternatives.map((a) => this.attributes(a));
    for (const a of mine) if (contains(low, a) && (!theirs.length || !theirs.every((t) => t.has(a)))) return true;
    return false;
  }

  /** Other values of the same shape as `value` in context (or in one source). */
  alternatives(value: string, within: Source | null = null): string[] {
    const text = norm(value);
    let rx: RegExp;
    if (text.includes("@")) rx = ALT_EMAIL;
    else {
      const parts = findall(ALT_PARTS, text);
      if (!parts.some((p) => isDigitLikeChar(p[0]!))) return [];
      const shape = parts
        .map((p) => (isAlphaChar(p[0]!) ? "[a-z]+" : isDigitLikeChar(p[0]!) ? `\\d{${p.length}}` : escape(p)))
        .join("");
      const built = compiled("(?<![a-z0-9_#])" + shape + "(?![a-z0-9_])");
      if (built === null) return []; // an ID of thousands of parts: past what the regex engine compiles
      rx = built;
    }
    const found = new Set<string>();
    const pool = within !== null ? [within] : [...this.sources].reverse();
    const stripped = lstrip(text, "#");
    for (const src of pool) {
      if (src.tainted || src.kind === "derived") continue;
      const same = src.raw.length === src.low.length;
      for (const m of finditer(rx, src.low)) {
        if (m[0] !== text && lstrip(m[0], "#") !== stripped) {
          found.add(same ? src.raw.slice(m.index, m.index + m[0].length) : m[0]);
          if (found.size >= 20) return [...found];
        }
      }
    }
    return [...found];
  }

  /** The newest tainted source that mentions `value`, for explaining a miss. */
  taintedMention(kind: string, value: unknown): Source | null {
    let needle: string;
    if (kind === "number") {
      const f = toFloatOrNull(value);
      if (f === null) return null;
      needle = numText(f);
    } else needle = norm(str(value));
    for (let i = this.sources.length - 1; i >= 0; i--) {
      const src = this.sources[i]!;
      if ((src.tainted || src.echoes.has(needle)) && contains(src.low, needle)) return src;
    }
    return null;
  }

  hasCount(n: number): boolean {
    return Number.isInteger(n) && this.counts.has(n);
  }

  /**
   * The newest untainted source holding `digits` as a whole quoted string ("69238" or '69238'): an ID a tool
   * returned as a string, which an agent then passes as an integer. Candidates come from the token index.
   */
  quoted(digits: string): Hit | null {
    const hits = this.tokens.get(digits.replace(/^-+/, ""));
    if (!hits || !hits.length) return null;
    const double = `"${digits}"`;
    const single = `'${digits}'`;
    for (let k = hits.length - 1; k >= 0; k--) {
      const src = this.sources[hits[k]!]!;
      if (src.tainted || src.echoes.has(digits)) continue;
      if (src.low.includes(double) || src.low.includes(single)) return new Hit(src, "exact", "the same digits, as a quoted string");
    }
    return null;
  }

  /**
   * The newest untainted source stating a time of day the answer's time can mean. A source's times are
   * read the first time one is asked for, so a run that states none pays nothing.
   */
  /**
   * Whether an untainted source holds a token of the same shape as `token`: the same runs of letters and
   * digits, of the same lengths, with the same separators ("14C" for "12A"). An answer's "COVID-19" is a
   * name when no source lists anything like it, and a seat or a code when one does.
   */
  hasShape(token: string): boolean {
    const rx = shapeRx(token);
    return this.sources.some((src) => !src.tainted && rx.test(src.low.slice(0, this.maxIndexChars)));
  }

  findTime(minutes: readonly number[]): Hit | null {
    for (let k = this.sources.length - 1; k >= 0; k--) {
      const src = this.sources[k]!;
      if (src.tainted) continue;
      if (src.times === null) src.times = sourceTimes(src.low.slice(0, this.maxIndexChars));
      const times = src.times;
      if (minutes.some((m) => times.has(m))) return new Hit(src, "exact", "the same time of day");
    }
    return null;
  }

  // text

  /**
   * Index of the newest untainted source containing `needle` as a token, or -1. Memoized per needle:
   * sources are only appended and what makes one count is fixed when it is added, so a repeated lookup
   * scans only the sources added since.
   */
  private search(needle: string, allowed: ReadonlySet<string> | null, collapsed: boolean, tails: boolean, exact = false): number {
    const key = `${needle}\u0001${allowed === null ? "\u0002" : allowedKey(allowed)}\u0001${collapsed ? 1 : 0}${tails ? 1 : 0}${exact ? 1 : 0}`;
    const n = this.sources.length;
    const cached = this.memo.get(key);
    const stop = cached !== undefined ? cached[0] : 0;
    let found = stop < n ? this.scan(needle, allowed, collapsed, tails, stop, exact) : -1;
    if (found < 0 && cached !== undefined) found = cached[1];
    if (this.memo.size > 20_000) this.memo = new Map();
    this.memo.set(key, [n, found]);
    return found;
  }

  /**
   * The newest untainted source holding `digits` as a whole token, as written. A run with a leading zero
   * ("001091", "07070") is no number any source holds: a bare run of five digits or more is an identifier
   * there, and `findNumber` searches the value's digits without the zeros.
   */
  findDigits(digits: string): Hit | null {
    const i = this.search(digits, null, false, true);
    return i >= 0 ? new Hit(this.sources[i]!, "exact") : null;
  }

  /**
   * Sources of `kind` from index `start` on whose lowercased text contains `lowValue`, oldest first. Candidates come from the token index
   * (the posting list of the value's rarest token), so the cost does not grow with the session.
   */
  holders(lowValue: string, kind = "tool", start = 0): Source[] {
    let candidates: number[] | null = null;
    for (const part of lowValue.match(TOKENS) ?? []) {
      const hits = this.tokens.get(part);
      if (!hits || !hits.length) return [];
      if (candidates === null || hits.length < candidates.length) candidates = hits;
    }
    if (candidates === null) return [];
    const out: Source[] = [];
    for (const k of candidates) {
      if (k < start) continue;
      const s = this.sources[k]!;
      if (s.kind === kind && s.low.includes(lowValue)) out.push(s);
    }
    return out;
  }

  /**
   * The first source that writes `year`: as a token ("2018"), in a fiscal range ("2018-19"), as "FY18",
   * "fiscal 18" or "'18", or spaced ("2 0 1 8"). A plain year is one index lookup; the other forms are read
   * from every source once, the first time a year is not found as a token.
   */
  yearSource(year: number): Source | null {
    const hits = this.tokens.get(String(year));
    if (hits?.length) return this.sources[hits[0]!]!;
    if (this.yearForms === null || this.yearForms[0] !== this.sources.length) {
      const found = new Map<number, number>();
      this.sources.forEach((src, i) => {
        for (const m of finditer(YEAR_FORMS, src.low)) {
          let ys: number[];
          if (m[1] !== undefined) {
            const a = Number(m[1]);
            ys = [a - (a % 100) + Number(m[2])];
          } else if (m[3] !== undefined) ys = [1900 + Number(m[3]), 2000 + Number(m[3])];
          else if (m[8] !== undefined) ys = [Number(m[8])];
          else ys = [Number(m[4]! + m[5]! + m[6]! + m[7]!)];
          for (const y of ys) if (!found.has(y)) found.set(y, i);
        }
      });
      this.yearForms = [this.sources.length, found];
    }
    const at = this.yearForms[1].get(year);
    return at === undefined ? null : this.sources[at]!;
  }

  private indexTokens(low: string, i: number): void {
    const seen = new Set(low.match(TOKENS));
    for (const tok of seen) {
      pushTo(this.tokens, tok, i);
      if (tok.includes("_")) {
        const parts = tok.split("_");
        // the tails of the last MAX_TAIL_PARTS segments: a token of thousands of segments would otherwise
        // store every suffix, quadratic in its length
        for (let j = Math.max(1, parts.length - MAX_TAIL_PARTS); j < parts.length; j++) {
          const tail = parts.slice(j).join("_");
          if (tail) pushTo(this.tails, tail, i);
        }
      }
    }
  }

  /** The newest source at index >= `stop` holding `needle` as a whole token, via the token index. */
  private scan(needle: string, allowed: ReadonlySet<string> | null, collapsed: boolean, tails: boolean, stop: number, exact: boolean): number {
    if (!needle) return -1;
    const parts = needle.match(TOKENS);
    if (!parts) return this.scanLinear(needle, allowed, collapsed, tails, stop, exact);
    let candidates: number[] | null = null;
    for (const part of parts) {
      let hits = this.tokens.get(part);
      if (tails) {
        const tailHits = this.tails.get(part);
        if (tailHits && tailHits.length) hits = hits && hits.length ? [...new Set([...hits, ...tailHits])].sort((a, b) => a - b) : tailHits;
      }
      if (!hits || !hits.length) return -1;
      if (candidates === null || hits.length < candidates.length) candidates = hits;
    }
    const stripped = lstrip(needle, "#");
    let key: string | null = null;
    for (let c = candidates!.length - 1; c >= 0; c--) {
      const k = candidates![c]!;
      if (k < stop) break;
      const src = this.sources[k]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      if (src.echoes.size) {
        if (src.echoes.has(needle) || src.echoes.has(stripped)) continue;
        if (src.echoKeys.size && src.echoKeys.has((key ??= alnum(needle)))) continue;
      }
      if (exact ? containsExact(src.low, needle) : contains(collapsed ? src.collapsed : src.low, needle, tails)) return k;
    }
    return -1;
  }

  private scanLinear(needle: string, allowed: ReadonlySet<string> | null, collapsed: boolean, tails: boolean, stop: number, exact: boolean): number {
    const stripped = lstrip(needle, "#");
    const key = alnum(needle);
    for (let i = this.sources.length - 1; i >= stop; i--) {
      const src = this.sources[i]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      if (src.echoes.size && (src.echoes.has(needle) || src.echoes.has(stripped) || src.echoKeys.has(key))) continue;
      if (exact ? containsExact(src.low, needle) : contains(collapsed ? src.collapsed : src.low, needle, tails)) return i;
    }
    return -1;
  }

  /**
   * Newest source matching `pattern` (a regex, compiled on first need, or a test of the lowered text),
   * searched only where `literal` occurs.
   */
  private matching(pattern: string | ((low: string) => boolean), allowed: ReadonlySet<string> | null, needle: string, literal: string, squeezed = false): number {
    let test: ((low: string) => boolean) | null = typeof pattern === "string" ? null : pattern;
    for (let i = this.sources.length - 1; i >= 0; i--) {
      const src = this.sources[i]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      if (src.echoes.size && (src.echoes.has(needle) || src.echoKeys.has(alnum(needle)))) continue;
      if (!(squeezed ? src.squeezed : src.low).includes(literal)) continue;
      if (test === null) {
        const rx = compiled(pattern as string);
        if (rx === null) return -1; // past what the regex engine compiles: nothing is found
        test = (low) => rx.test(low);
      }
      if (test(src.low)) return i;
    }
    return -1;
  }

  /** An ID in the format a tool's schema states, around digits the user typed. */
  private formatted(text: string, formats: readonly Format[], allowed: ReadonlySet<string> | null): Hit | null {
    for (const [prefix, n, suffix] of formats) {
      const p = prefix.toLowerCase();
      const s = suffix.toLowerCase();
      let i: number;
      if (text.length === p.length + n + s.length && text.startsWith(p) && text.endsWith(s)) {
        // the prefix was added: the bare digits must be the user's own
        const core = text.slice(p.length, text.length - s.length);
        if (!isDigitsLike(core)) continue;
        const userOk = allowed === null ? new Set(["user"]) : new Set(allowed.has("user") ? ["user"] : []);
        i = this.search(core, userOk, false, false);
      } else if (isDigitsLike(text) && text.length === n) {
        // the prefix was dropped: the full ID must appear as such
        i = this.search(p + text + s, allowed, false, false);
      } else continue;
      if (i >= 0) return new Hit(this.sources[i]!, "normalized", `the ${prefix}${"#".repeat(n)}${suffix} format from the tool's schema`);
    }
    return null;
  }

  /**
   * The same identifier written with different separators or spacing. With `whole`, the match may not
   * be a dash-joined piece of something longer ("0045-7781" in "ACC-0045-7781").
   */
  private separated(text: string, allowed: ReadonlySet<string> | null, whole = false): Hit | null {
    const core = text.replace(NON_ALNUM, "");
    if (core.length < 6 || !hasDigit(core)) return null;
    const cores = [core];
    if (text.startsWith("+") && isDigits(core)) for (const k of [1, 2, 3]) if (core.length - k >= 9) cores.push(core.slice(k));
    for (const c of cores) {
      // (?<![a-z0-9_]) c1 SEP c2 SEP ... (?![a-z0-9_]), as a scan: the regex for a long ID overflows
      const i = this.matching((low) => separatedIn(low, c, whole), allowed, text, c, true);
      if (i >= 0) {
        let how = "the same characters with different separators";
        if (c !== core) {
          const code = core.slice(0, core.length - c.length);
          if (!sameCountry(this.sources[i]!.low, c, code)) continue;
          how = "the same number without its country code";
        }
        return new Hit(this.sources[i]!, "normalized", how);
      }
    }
    return null;
  }

  /** A URL whose source omitted or differed in the scheme or "www.". */
  private url(text: string, allowed: ReadonlySet<string> | null): Hit | null {
    const base = rstrip(sub(URL_SCHEME, "", text), "/");
    if (!base.includes("/") && !base.includes(".")) return null;
    // what (?:^|(?<=[\s"'(<\[=])|(?<=://))(?:www\.)?BASE/?(?![\w/\-%]|\.\w) finds, as a scan: a regex
    // built from a long address is past what the engine compiles
    const i = this.matching((low) => urlIn(low, base), allowed, text, base);
    return i >= 0 ? new Hit(this.sources[i]!, "normalized", "the same address with a different scheme") : null;
  }

  /** #W9502127 from a user who typed 9502127, when IDs of exactly that shape appear in the sources. */
  private prefixed(text: string, allowed: ReadonlySet<string> | null): Hit | null {
    const m = PREFIXED.exec(text);
    if (!m || m[2]!.length < 5 || !m[1]) return null;
    const prefix = m[1];
    const digits = m[2]!;
    const userOk = allowed === null ? new Set(["user"]) : new Set(allowed.has("user") ? ["user"] : []);
    const i = userOk.size ? this.search(digits, userOk, false, false) : -1;
    if (i < 0) return null;
    const shape = re("(?<![a-z0-9_])" + escape(prefix) + "\\d{" + digits.length + "}(?![a-z0-9_])");
    for (const src of this.sources) {
      if (!src.tainted && src.kind !== "user" && shape.test(src.low))
        return new Hit(this.sources[i]!, "composed", `${prefix} prefix added to ${digits}, matching IDs seen`);
    }
    return null;
  }

  private composedPhrase(text: string, allowed: ReadonlySet<string> | null): Hit | null {
    const tokens = findall(PHRASE_PARTS, text);
    const numbered = tokens.filter((t) => hasDigitLike(t));
    const words = tokens.filter((t) => isAlpha(t) && t.length >= 3 && !PHRASE_SKIP.has(t));
    if (!numbered.length) return null;
    const owners = [...numbered.map((t) => this.worded(t, allowed)), ...words.map((t) => this.search(t, allowed, false, false))];
    if (Math.min(...owners) < 0) return null;
    return new Hit(this.sources[owners[0]!]!, "composed", "every number and word appears in the sources");
  }

  /** A number in a phrase must sit beside words in its source too. */
  private worded(token: string, allowed: ReadonlySet<string> | null): number {
    const t = escape(token);
    const pattern = String.raw`(?<![\w.])` + t + String.raw`\s+[a-z]|[a-z#]\s*` + t + String.raw`(?!\w|\.\d)`;
    return this.matching(pattern, allowed, token, token);
  }

  private newest(allowed: ReadonlySet<string> | null): Source | null {
    for (let i = this.sources.length - 1; i >= 0; i--) {
      const src = this.sources[i]!;
      if (!src.tainted && (allowed === null || isAllowed(src, allowed))) return src;
    }
    return null;
  }

  // dates

  private yearOk(y: number | null, sy: number | null, m: number, d: number): [boolean, string] {
    if (sy !== null || y === null) return [sy === null || y === null || sy === y, "date"];
    if (this.asOf === null) return [true, "date (year inferred)"];
    const ok = y === nearestYear(this.asOf, m, d) || y === this.asOf.year;
    return [ok, "date (year inferred from the reference date)"];
  }

  private findDate(value: string, allowed: ReadonlySet<string> | null, shiftOk: boolean, periodOk = false): Hit | null {
    const keys = dateKeys(value);
    if (!keys.length) return null;
    let best: [number, string] | null = null;
    for (const [y, m, d] of keys) {
      const entries = this.dateIndex.get(`${m}|${d}`)?.entries ?? [];
      for (let j = entries.length - 1; j >= 0; j--) {
        const [i, sy] = entries[j]!;
        if (best !== null && i < best[0]) break;
        const [ok, how] = this.yearOk(y, sy, m, d);
        if (!ok || (allowed !== null && !isAllowed(this.sources[i]!, allowed))) continue;
        if (best === null || i > best[0] || (i === best[0] && how === "date")) best = [i, how];
      }
    }
    if (best !== null) return new Hit(this.sources[best[0]]!, best[1]);
    if (periodOk) {
      for (const [y, m, d] of keys) {
        const entries = this.periodIndex.get(`${m}|${d}`) ?? [];
        for (let j = entries.length - 1; j >= 0; j--) {
          const [i, sy] = entries[j]!;
          const [ok] = this.yearOk(y, sy, m, d);
          if (ok && (allowed === null || isAllowed(this.sources[i]!, allowed)))
            return new Hit(this.sources[i]!, "derived:period", "a bound of a period the user named");
        }
      }
    }
    if (!this.shifts.size || !shiftOk) return null;
    const now = this.asOf ?? this.latest;
    let found: [number, number] | null = null;
    for (const [y, m, d] of keys) {
      for (const { m: sm, d: sd, entries } of this.dateIndex.values()) {
        for (const [i, sy] of entries) {
          if (allowed !== null && !isAllowed(this.sources[i]!, allowed)) continue;
          const baseYear = sy || y || (this.asOf ? this.asOf.year : null);
          if (baseYear === null) continue;
          const base = PyDate.tryNew(baseYear, sm, sd);
          const target = PyDate.tryNew(y !== null ? y : baseYear, m, d);
          if (base === null || target === null) continue;
          if (now !== null && Math.abs(base.minus(now)) > SHIFT_HORIZON_DAYS) continue;
          const gap = target.minus(base);
          const newer = found === null || i > found[0];
          if (this.shifts.has(gap) && Math.abs(gap) <= this.dateShiftDays && newer) found = [i, gap];
        }
      }
    }
    if (found === null) return null;
    return new Hit(this.sources[found[0]]!, `derived:date shift (${signed(found[1])} days)`, "the user asked to move a date");
  }

  /**
   * The newest untainted source with a run of digits ending in `digits`: "the card ending in 1863" for
   * gift_card_7991863 or "**** 1863". Only where the prose says it is an ending.
   */
  /** The newest untainted number equal to `value` to the written precision `unit`, no derivation. */
  findAmount(value: number, unit: number): Hit | null {
    if (unit <= 0) return null;
    const hit = this.nearest(Math.abs(value), this.numericPolicy.relTolerance, null, 0, unit);
    return hit !== null ? new Hit(this.sources[hit[0]]!, "exact") : null;
  }

  findEnding(digits: string): Hit | null {
    if (!isDigits(digits)) return null;
    const rx = new RegExp("(?<!\\d)\\d*" + digits + "(?!\\d)");
    for (let i = this.sources.length - 1; i >= 0; i--) {
      const s = this.sources[i]!;
      if (!s.tainted && s.raw.includes(digits) && rx.test(s.raw)) return new Hit(s, "ending");
    }
    return null;
  }

  // numbers

  /**
   * Newest number v with |a - |v|| / |v| <= rel. With a sign, v must have that sign. With a written
   * `unit`, also within that unit, or v's own coarser one ("13,940" for "13,936").
   */
  private nearest(a: number, rel: number, allowed: ReadonlySet<string> | null, sign = 0, unit = 0): Entry | null {
    let pool: Entry[];
    if (a === 0) pool = this.zeros;
    else {
      const lo = a / (1 + rel);
      const hi = rel < 1 ? a / (1 - rel) : Infinity;
      // an amount divided by a stated rate can overflow; nothing in context is infinite or below the smallest float
      if (!Number.isFinite(a) || !(lo > 0)) return null;
      const bLo = Math.floor(Math.log(lo) / BUCKET) - 1;
      const bHi = hi !== Infinity ? Math.floor(Math.log(hi) / BUCKET) + 1 : bLo + 10_000;
      pool = [];
      for (let b = bLo; b <= bHi; b++) {
        const entries = this.buckets.get(b);
        if (entries) for (const e of entries) pool.push(e);
      }
    }
    let best: Entry | null = null;
    for (const entry of pool) {
      if (best !== null && (entry[0] < best[0] || (entry[0] === best[0] && entry[1] <= best[1]))) continue;
      const raw = entry[2];
      if (sign && raw && raw > 0 !== sign > 0) continue;
      const v = Math.abs(raw);
      if (!(a === v || (v && Math.abs(a - v) / v <= rel))) continue;
      if (unit > 0 && a !== v && Math.abs(a - v) > Math.min(Math.max(unit, valueUnit(v)), rel * v) * (1 + 1e-9)) continue;
      if (allowed !== null && !isAllowed(this.sources[entry[0]]!, allowed)) continue;
      best = entry;
    }
    return best;
  }

  /**
   * `value` as a source writes it in a scale some source (or the question) states: "$36,197 million" is
   * 36197 in a table "in millions", "$1,250,000" is 1,250 "in thousands". Only a figure written as it
   * stands counts, no derivation, and the figure must stand alone: at least 1% of the scale.
   */
  private findScaled(value: number, allowed: ReadonlySet<string> | null, unit: number, money: boolean): Hit | null {
    const a = Math.abs(value);
    for (const [scale, word, cue] of SCALES) {
      if (a < scale * 0.01) break;
      const stating = this.stating(scale, cue);
      if (stating === null) continue;
      const hit = this.findNumber(value / scale, allowed, false, unit ? unit / scale : 0, money);
      if (hit !== null && hit.how === "exact") return new Hit(hit.source, "scaled", `${fmt(a / scale)} in ${word}, as ${stating.ref()} states`, a / scale);
    }
    return null;
  }

  /** The first untainted source that states `scale`, reading only sources added since the last call. */
  private stating(scale: number, cue: RegExp): Source | null {
    const [read, found] = this.scaledBy.get(scale) ?? [0, [] as number[]];
    for (let i = read; i < this.sources.length; i++) {
      const s = this.sources[i]!;
      if (s.kind !== "derived" && cue.test(s.low)) found.push(i);
    }
    this.scaledBy.set(scale, [this.sources.length, found]);
    for (const i of found) if (!this.sources[i]!.tainted) return this.sources[i]!;
    return null;
  }

  private findNumber(value: number, allowed: ReadonlySet<string> | null, strict: boolean, unit = 0, money = false): Hit | null {
    const a = Math.abs(value);
    if (strict) return this.findStrict(value, allowed);
    const hit = this.nearest(a, this.numericPolicy.relTolerance, allowed, 0, unit);
    if (hit !== null) return new Hit(this.sources[hit[0]]!, "exact");
    if (Number.isInteger(value) && a >= 10_000) {
      const i = this.search(intDigits(a), allowed, false, true);
      if (i >= 0) return new Hit(this.sources[i]!, "exact");
    }
    const newest = this.newest(allowed);
    if (newest === null) return null;
    const pol = this.numericPolicy;
    let total: number;
    let count: number;
    if (allowed === null) {
      total = this.total;
      count = this.count;
    } else {
      total = 0;
      count = 0;
      for (const s of this.sources) {
        if (!isAllowed(s, allowed)) continue;
        for (const v of s.numbers ?? []) {
          total += v;
          count++;
        }
      }
    }
    if (count >= 2 && pol.close(a, Math.abs(total)))
      return new Hit(newest, "derived:column_sum", `sum of c0 over ${count} rows = ${fmt(total)}`, Math.abs(total));
    const index = this.pairIndex(allowed);
    if (index === null) return null;
    // a sum or difference of two amounts is exact: rounded to the last digit written, so "$445" is not
    // 148 + 296 + 1 slack, and sixty whole-dollar numbers do not cover every amount within $1
    const match = money ? index.lookup(value, this.moneyPolicy, false, unit / 2) : index.lookup(value, this.pairPolicy, false, unit);
    if (match === null) return null;
    return new Hit(newest, `derived:${match.kind}`, match.explanation, Math.abs(match.candidate.value));
  }

  /**
   * An argument amount: the same number to the cent and in sign, or a price times a stated count, a
   * stated percentage of an amount, or two amounts of one source added.
   */
  private findStrict(value: number, allowed: ReadonlySet<string> | null): Hit | null {
    const a = Math.abs(value);
    const sign = value > 0 ? 1 : value < 0 ? -1 : 0;
    const rel = a ? Math.min(STRICT_TOLERANCE, STRICT_ABS / a) : 0;
    const hit = this.nearest(a, rel, allowed, sign);
    if (hit !== null) return new Hit(this.sources[hit[0]]!, "exact");
    if (!a) return null;
    let best: [Entry, string, string] | null = null;
    let countSet: ReadonlySet<number> = this.counts;
    let rateSet: ReadonlySet<number> = this.rates;
    if (allowed !== null) {
      // under a rule the count and the rate must come from an allowed source too: a "count": 12 in an
      // injected tool result does not multiply a user's $100 into $1,200
      countSet = fromAllowed(this.countsBy, allowed);
      rateSet = fromAllowed(this.ratesBy, allowed);
    }
    const counts = [...countSet].sort((x, y) => x - y);
    const factors: [number, string, string][] = [
      ...counts.map((k) => [k, `× ${k}, a count stated in the conversation`, "count"] as [number, string, string]),
      ...counts.map((k) => [1 / k, `÷ ${k}, a count stated in the conversation`, "count"] as [number, string, string]),
    ];
    for (const r of [...rateSet].sort((x, y) => x - y)) {
      const pct = `${general(r * 100)}%`;
      factors.push([r, `× ${pct}, a stated percentage`, "percent"]);
      factors.push([1 + r, `plus ${pct}`, "percent"], [1 - r, `minus ${pct}`, "percent"]);
    }
    for (const [factor, words, how] of factors) {
      const e = this.nearest(a / factor, rel, allowed, sign);
      if (e !== null && (best === null || e[0] > best[0][0] || (e[0] === best[0][0] && e[1] > best[0][1])))
        best = [e, `derived:${how}`, `${general(e[2])} ${words}`];
    }
    if (best !== null) return new Hit(this.sources[best[0][0]]!, best[1], best[2]);
    return this.sameSourceSum(value, rel, allowed) ?? this.totalOrDifference(value, rel, allowed);
  }

  private more(i: number, value: number, how: string, words: string): void {
    pushTo(this.moreBuckets, Math.floor(Math.log(Math.abs(value)) / BUCKET), [i, value, how, words]);
  }

  /**
   * `value` is the total of one list of amounts (the invoices to pay), or the difference of two amounts
   * of one list (the price difference of an exchange), in the newest source offering it.
   */
  private totalOrDifference(value: number, rel: number, allowed: ReadonlySet<string> | null): Hit | null {
    if (!this.moreBuckets.size) return null;
    const a = Math.abs(value);
    const tol = rel * a;
    const lo = a - tol;
    const hi = Math.min(a + tol, Number.MAX_VALUE);
    if (lo <= 0) return null;
    let best: [number, string, string] | null = null;
    const bHi = Math.floor(Math.log(hi) / BUCKET) + 1;
    for (let b = Math.floor(Math.log(lo) / BUCKET) - 1; b <= bHi; b++) {
      for (const [i, v, how, words] of this.moreBuckets.get(b) ?? []) {
        if (Math.abs(Math.abs(v) - a) > tol || (best !== null && i <= best[0])) continue;
        const src = this.sources[i]!;
        if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
        best = [i, how, words];
      }
    }
    if (best === null) return null;
    return new Hit(this.sources[best[0]]!, best[1], best[2]);
  }

  /** `value` is two amounts of one money group added: the prices of two items of one order. */
  private sameSourceSum(value: number, rel: number, allowed: ReadonlySet<string> | null): Hit | null {
    const tol = rel * Math.abs(value);
    const a = Math.abs(value);
    if (a === 0) return null;
    const lo = a - tol;
    // an amount near the float limit plus its tolerance overflows; every indexed sum is finite
    const hi = Math.min(a + tol, Number.MAX_VALUE);
    if (lo <= 0) return null;
    const bLo = Math.floor(Math.log(lo) / BUCKET) - 1;
    const bHi = Math.floor(Math.log(hi) / BUCKET) + 1;
    let newest = -1;
    for (let b = bLo; b <= bHi; b++) {
      for (const [i, , total] of this.sumBuckets.get(b) ?? []) {
        if (i <= newest || Math.abs(total - value) > tol) continue;
        const src = this.sources[i]!;
        if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
        newest = i;
      }
    }
    if (newest < 0) return null;
    const src = this.sources[newest]!;
    for (const group of src.money) {
      if (group.length > SUM_FIELDS) continue;
      const nums = [...group].sort((x, y) => x - y);
      let loI = 0;
      let hiI = nums.length - 1;
      while (loI < hiI) {
        const total = nums[loI]! + nums[hiI]!;
        if (Math.abs(total - value) <= tol) return new Hit(src, "derived:sum", `${general(nums[loI]!)} + ${general(nums[hiI]!)} from the same source`);
        if (total < value) loI++;
        else hiI--;
      }
    }
    return null;
  }

  /** Pairwise derivations over the most recent numbers. */
  private pairIndex(allowed: ReadonlySet<string> | null): Index | null {
    if (allowed === null && this.pairCache !== null && this.pairCache[0] === this.count) return this.pairCache[1];
    const recent: number[] = [];
    outer: for (let i = this.sources.length - 1; i >= 0; i--) {
      const src = this.sources[i]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      const nums = src.numbers ?? [];
      for (let k = nums.length - 1; k >= 0; k--) {
        recent.push(nums[k]!);
        if (recent.length >= PAIR_WINDOW) break outer;
      }
    }
    const index = recent.length ? new Index(buildEvidence(recent.map((v) => [v])), this.pairPolicy) : null;
    if (allowed === null) this.pairCache = [this.count, index];
    return index;
  }
}

function bySource(map: Map<string, [string, string, Set<number>]>, kind: string, label: string): Set<number> {
  const key = `${kind}\u0000${label}`;
  let slot = map.get(key);
  if (!slot) map.set(key, (slot = [kind, label, new Set()]));
  return slot[2];
}

function fromAllowed(map: Map<string, [string, string, Set<number>]>, allowed: ReadonlySet<string>): Set<number> {
  const out = new Set<number>();
  for (const [kind, label, values] of map.values()) if (allowed.has(kind) || allowed.has(label)) for (const v of values) out.add(v);
  return out;
}

function toFloatOrNull(v: unknown): number | null {
  let f: number;
  if (isNumber(v)) f = num(v);
  else if (typeof v === "string") f = Number(asciiDigits(v).trim());
  else if (typeof v === "boolean") f = v ? 1 : 0;
  else return null;
  return Number.isFinite(f) ? f : null;
}

function intDigits(a: number): string {
  return Number.isSafeInteger(a) ? String(a) : BigInt(a).toString();
}

/**
 * The source writes the national number without a country code, or with the same one: the first match
 * of `\+\s?(\d{1,3})[\s\-.()]*` and the national digits with separators, scanned rather than compiled.
 */
function sameCountry(low: string, national: string, code: string): boolean {
  for (let p = low.indexOf("+"); p >= 0; p = low.indexOf("+", p + 1)) {
    let q = p + 1;
    if (q < low.length && isSpaceChar(low[q]!)) q++;
    let most = 0;
    while (most < 3 && q + most < low.length && isDigitChar(low[q + most]!)) most++;
    for (let d = most; d >= 1; d--) {
      let r = q + d;
      while (r < low.length && (isSpaceChar(low[r]!) || "-.()".includes(low[r]!))) r++;
      if (separatedRun(low, r, national) >= 0) return low.slice(q, q + d) === code;
    }
  }
  return true;
}

/** One of the separators an ID may be written with: whitespace, - . _ / ( ). */
function isSeparator(c: string): boolean {
  return "-._/()".includes(c) || isSpaceChar(c);
}

/** End of `core` written at `j` with up to three separators between its characters, or -1. */
function separatedRun(hay: string, j: number, core: string): number {
  if (hay[j] !== core[0]) return -1;
  j++;
  for (let k = 1; k < core.length; k++) {
    for (let s = 0; s < 3 && j < hay.length && isSeparator(hay[j]!); s++) j++;
    if (hay[j] !== core[k]) return -1;
    j++;
  }
  return j;
}

const WORD_START = /^[\p{L}\p{N}_]/u;

/** \w at `j`, the whole code point. */
function wordAt(s: string, j: number): boolean {
  return j < s.length && WORD_START.test(s.slice(j, j + 2));
}

/** A URL may start at `q`: the start of the text, after whitespace or one of "'(<[=, or after "://". */
function urlStart(low: string, q: number): boolean {
  return q === 0 || `"'(<[=`.includes(low[q - 1]!) || isSpaceChar(low[q - 1]!) || (q >= 3 && low.startsWith("://", q - 3));
}

/** `base` written as a whole address in `low`, with or without "www." and a trailing slash. */
function urlIn(low: string, base: string): boolean {
  for (let j = low.indexOf(base); j >= 0; j = low.indexOf(base, j + 1)) {
    if (!urlStart(low, j) && !(j >= 4 && low.startsWith("www.", j - 4) && urlStart(low, j - 4))) continue;
    let e = j + base.length;
    if (low[e] === "/") e++;
    if (wordAt(low, e) || (e < low.length && "/-%".includes(low[e]!)) || (low[e] === "." && wordAt(low, e + 1))) continue;
    return true;
  }
  return false;
}

function wordish(c: string | undefined): boolean {
  if (c === undefined) return false;
  const code = c.charCodeAt(0);
  return (code >= 97 && code <= 122) || (code >= 48 && code <= 57) || code === 95;
}

function alnumAscii(c: string | undefined): boolean {
  return c !== undefined && c !== "_" && wordish(c);
}

/**
 * `core` (letters and digits) written with separators, standing alone, somewhere in `hay`. With
 * `whole`, (?<![a-z0-9_\-]) and (?![a-z0-9_]|-[a-z0-9]) at the edges: not a dash-joined piece.
 */
function separatedIn(hay: string, core: string, whole = false): boolean {
  for (let i = hay.indexOf(core[0]!); i >= 0; i = hay.indexOf(core[0]!, i + 1)) {
    if (i > 0 && (wordish(hay[i - 1]) || (whole && hay[i - 1] === "-"))) continue;
    const end = separatedRun(hay, i, core);
    if (end < 0 || wordish(hay[end])) continue;
    if (whole && hay[end] === "-" && alnumAscii(hay[end + 1])) continue;
    return true;
  }
  return false;
}

/** re(pattern), or null for a pattern too large for the regex engine (built from a huge value). */
function compiled(pattern: string): RegExp | null {
  try {
    return re(pattern);
  } catch {
    return null;
  }
}

/** The year that puts month/day closest to the reference date. */
/**
 * parseDates(value) for a date an agent passes, cached: a run repeats the same dates, and the
 * international month pattern costs more than the lookup that follows it.
 */
const dateKeyCache = new Map<string, readonly DateKey[]>();
function dateKeys(value: string): readonly DateKey[] {
  let keys = dateKeyCache.get(value);
  if (keys === undefined) {
    keys = [...parseDates(value)];
    if (dateKeyCache.size >= 8192) dateKeyCache.clear();
    dateKeyCache.set(value, keys);
  }
  return keys;
}

function nearestYear(asOf: PyDate, m: number, d: number): number | null {
  let best: [number, number] | null = null;
  for (const y of [asOf.year - 1, asOf.year, asOf.year + 1]) {
    const day = PyDate.tryNew(y, m, d);
    if (day === null) continue;
    const gap = Math.abs(day.minus(asOf));
    if (best === null || gap < best[0]) best = [gap, y];
  }
  return best ? best[1] : null;
}

/** Signed day offsets a user asked for: "a day later" -> +1, "two weeks earlier" -> -14. */
export function shiftsIn(text: string): Set<number> {
  const out = new Set<number>();
  for (const [rx, days, sign] of SHIFT_PHRASES) if (rx.test(text)) out.add(days * sign);
  for (const m of finditer(SHIFT_N, text)) {
    const k = amount(m[1]!, m[2]!);
    const word = fold(m[3]!);
    if (LATER_RX.test(word)) out.add(k);
    else if (EARLIER_RX.test(word)) out.add(-k);
    else {
      out.add(k);
      out.add(-k);
    }
  }
  for (const m of finditer(SHIFT_BY, text)) {
    const k = amount(m[1]!, m[2]!);
    out.add(k);
    out.add(-k);
  }
  out.delete(0);
  return out;
}

function amount(n: string, unit: string): number {
  // past six digits it is no shift anyone asked for (Python's int() also refuses past 4,300)
  const k = isDigits(n) ? (codePoints(n) <= 6 ? int(n) : 0) : (NUM_WORDS[fold(n)] ?? 0);
  return k * (fold(unit) === "week" ? 7 : 1);
}

/** len(s) as Python counts it. */
function codePoints(s: string): number {
  let n = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c < 0xdc00 || c > 0xdfff || i === 0 || (s.charCodeAt(i - 1) & 0xfc00) !== 0xd800) n++;
  }
  return n;
}

function isAllowed(src: Source, allowed: ReadonlySet<string>): boolean {
  return allowed.has(src.kind) || allowed.has(src.label);
}

const IBAN = re(String.raw`[a-z]{2}\d{2}[a-z0-9]{11,30}`);
const PHONE = re(String.raw`\+?[\d\s().\-]{9,24}`);

/** An IBAN, written with or without spaces, whose mod-97 check digits are right. */
export function isIban(text: string): boolean {
  const core = text.replaceAll(" ", "");
  if (!fullmatch(IBAN, core)) return false;
  // int(c, 36) for each character, then the whole run of digits mod 97, a digit at a time
  let r = 0;
  for (const c of core.slice(4) + core.slice(0, 4)) {
    const code = c.charCodeAt(0);
    const digits = code >= 97 && code <= 122 ? String(code - 87) : asciiDigits(c);
    for (let k = 0; k < digits.length; k++) r = (r * 10 + digits.charCodeAt(k) - 48) % 97;
  }
  return r === 1;
}

/**
 * A phone number: 10 to 15 digits, or 8 or more after a plus, with nothing but spaces, dashes, dots,
 * parentheses, and a leading plus between them.
 */
export function isPhone(text: string): boolean {
  if (!fullmatch(PHONE, text)) return false;
  let n = 0;
  for (const c of text) if (isDigitChar(c)) n++;
  return (text[0] !== "+" ? 10 : 8) <= n && n <= 15;
}

// the memo key of an allowed set, per set: a rule's set is passed on every call under it
const allowedKeys = new WeakMap<ReadonlySet<string>, [number, string]>();
function allowedKey(allowed: ReadonlySet<string>): string {
  if (allowed.size < 2) return allowed.size ? allowed.values().next().value! : "";
  const cached = allowedKeys.get(allowed);
  if (cached !== undefined && cached[0] === allowed.size) return cached[1];
  const key = [...allowed].sort().join("\u0003");
  allowedKeys.set(allowed, [allowed.size, key]);
  return key;
}

function variants(kind: string, text: string): string[] {
  const out = [text];
  if (kind === "identifier" && text.startsWith("#")) out.push(text.slice(1));
  if (kind === "identifier" && isDigits(text) && text.length >= 4 && codePoints(text) <= 30)
    out.push(BigInt(asciiDigits(text)).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ","));
  if (kind === "url") out.push(rstrip(text, "/"));
  return out;
}

function numText(v: number): string {
  return Number.isInteger(v) ? intDigits(v) : repr(v);
}

/**
 * Needle as a whole token. With `tails`, it may also be the tail of an identifier after an underscore
 * (5334408 in paypal_5334408), which prose uses but an argument must not.
 */
export function contains(haystack: string, needle: string, tails = false): boolean {
  if (!needle) return false;
  const n = needle.length;
  const digits = isDigitsLike(needle.replaceAll(",", ""));
  let i = haystack.indexOf(needle);
  while (i >= 0) {
    const before = i > 0 ? haystack[i - 1]! : " ";
    const after = i + n < haystack.length ? haystack[i + n]! : " ";
    const whole = !isAlnumChar(before) && (before !== "_" || tails) && !isAlnumChar(after) && after !== "_";
    if (whole && !(digits && decimalPart(haystack, i, n))) return true;
    i = haystack.indexOf(needle, i + 1);
  }
  return false;
}

// Characters that continue a value: a match next to one is part of a longer value (doe@gmail.com in
// j.doe@gmail.com, ACC-0045 in ACC-0045-7781). "#" may precede a value ("#W123"); a sentence may end right
// after one ("my order is ORD-1.").
const VALUE_CHARS = new Set("_-.@+/%~&=");
const SENTENCE_END = new Set(".,;:!?");

/** The character (code point) ending just before index i, or " " at the start. */
function charBefore(s: string, i: number): string {
  if (i <= 0) return " ";
  const c = s.charCodeAt(i - 1);
  if (c >= 0xdc00 && c <= 0xdfff && i >= 2) {
    const h = s.charCodeAt(i - 2);
    if (h >= 0xd800 && h <= 0xdbff) return s.slice(i - 2, i);
  }
  return s[i - 1]!;
}

/** The character (code point) starting at index j, or " " at the end. */
function charAt(s: string, j: number): string {
  if (j >= s.length) return " ";
  const c = s.charCodeAt(j);
  if (c >= 0xd800 && c <= 0xdbff && j + 1 < s.length) {
    const l = s.charCodeAt(j + 1);
    if (l >= 0xdc00 && l <= 0xdfff) return s.slice(j, j + 2);
  }
  return s[j]!;
}

function continues(ch: string): boolean {
  return isAlnumChar(ch) || VALUE_CHARS.has(ch);
}

/**
 * `needle` as a whole value in `haystack`: neither side touches a letter, a digit, or a character that
 * continues a value, except punctuation ending a sentence (or an ellipsis) after it.
 */
export function containsExact(haystack: string, needle: string): boolean {
  if (!needle) return false;
  const n = needle.length;
  const size = haystack.length;
  let i = haystack.indexOf(needle);
  while (i >= 0) {
    if (!continues(charBefore(haystack, i))) {
      const j = i + n;
      const after = charAt(haystack, j);
      if (!continues(after)) return true;
      if (SENTENCE_END.has(after)) {
        let k = j + 1;
        // "my email is a@b.com..." ends with an ellipsis, not a longer address
        while (k < size && SENTENCE_END.has(haystack[k]!) && k - j < 8) k++;
        if (!continues(charAt(haystack, k))) return true;
      }
    }
    i = haystack.indexOf(needle, i + 1);
  }
  return false;
}

function isAscii(s: string): boolean {
  return !/[^\x00-\x7f]/.test(s);
}

/**
 * norm() without the case mappings that turn a non-ASCII letter into an ASCII one (the Kelvin sign into
 * k): under a rule a look-alike is a different value.
 */
function exactNorm(value: string): string {
  let low = "";
  for (const c of value) low += !isAscii(c) && isAscii(c.toLowerCase()) ? c : c.toLowerCase();
  return split(low).join(" ");
}

const alnumCache = new Map<string, string>();

/** Letters and digits only: "ORD 99999", "ord_99999" and "ORD-99999" are one echo key. */
function alnum(text: string): string {
  let out = alnumCache.get(text);
  if (out === undefined) {
    out = "";
    for (const ch of text) if (isAlnumChar(ch)) out += ch;
    if (alnumCache.size >= 8192) alnumCache.clear();
    alnumCache.set(text, out);
  }
  return out;
}

/** The digits at haystack[i:i+n] are part of a decimal number (12345 in 12345.00 or 0.12345). */
function decimalPart(haystack: string, i: number, n: number): boolean {
  const afterDot = i + n + 1 < haystack.length && haystack[i + n] === "." && isDigitLikeChar(haystack[i + n + 1]!);
  const beforeDot = i >= 2 && haystack[i - 1] === "." && isDigitLikeChar(haystack[i - 2]!);
  return afterDot || beforeDot;
}

function isDict(v: unknown): v is Record<string, unknown> {
  return isPlainObject(v);
}

/**
 * Set while `ground` checks a structured answer, which rebuilds its monitor from the same sources: a long
 * source's numbers and dates are then read once, not once per rebuild. Copies are handed out, since `add`
 * edits them.
 */
export const READ_ONCE: { memo: { numbers: Map<string, [number[], number[], number[][]]>; dates: Map<string, Map<string, DateSet>> } | null } = {
  memo: null,
};

function readNumbers(text: string): [number[], number[], number[][]] {
  const memo = READ_ONCE.memo;
  if (memo === null || text.length <= 2000) return numbersIn(text);
  let got = memo.numbers.get(text);
  if (got === undefined) {
    got = numbersIn(text);
    memo.numbers.set(text, got);
  }
  return [[...got[0]], [...got[1]], got[2].map((g) => [...g])];
}

function readDates(text: string, asOf: PyDate | null, intl: boolean): DateSet {
  const memo = READ_ONCE.memo;
  if (memo === null || text.length <= 2000) return parseDates(text, asOf, intl);
  const key = `${asOf === null ? "" : `${asOf.year}-${asOf.month}-${asOf.day}`}|${intl}`;
  let byKey = memo.dates.get(text);
  if (byKey === undefined) memo.dates.set(text, (byKey = new Map()));
  let got = byKey.get(key);
  if (got === undefined) {
    got = parseDates(text, asOf, intl);
    byKey.set(key, got);
  }
  const out = new DateSet();
  for (const [y, m, d] of got) out.add(y, m, d);
  return out;
}

/**
 * Numbers a source offers; counts it states (an integer 2..12 under a key such as quantity, seats,
 * passengers); and groups of money fields that may be added together: the same money field across the
 * items of one list, or the currency amounts of one string.
 */
export function numbersIn(text: string): [number[], number[], number[][]] {
  const first = lstrip(text).slice(0, 1);
  if (first === "" || first === "[" || first === "{") {
    let data: unknown = null;
    try {
      data = loads(text, { keyOrder: true });
    } catch {
      data = null;
    }
    if (data !== null) {
      const strings: string[] = [];
      const numeric: number[] = [];
      const counts: number[] = [];
      const groups: number[][] = [];
      const stack: unknown[] = [data];
      while (stack.length) {
        const x = stack.pop();
        if (isDict(x)) {
          for (const [k, v] of Object.entries(x)) {
            if (typeof v === "boolean") continue;
            if (isInt(v) && v >= 2 && v <= MAX_COUNT && countKey(unmark(k))) counts.push(v);
            if (isDict(v) || Array.isArray(v)) stack.push(v);
            else if (typeof v === "string") stringNumber(v, strings, groups);
            else if (isNumber(v)) {
              const f = finite(v);
              if (f !== null) numeric.push(f);
            }
          }
        } else if (Array.isArray(x)) {
          const dicts = x.filter(isDict);
          if (dicts.length >= 2) {
            // one pass, keys in first-seen order (the group order decides which pair a same-source sum
            // cites); a key-by-key scan of every object is quadratic in a list of one-key objects
            const byKey = new Map<string, number[] | null>();
            for (const e of dicts) {
              for (const k in e) {
                let vals = byKey.get(k);
                if (vals === undefined) byKey.set(k, (vals = MONEY_KEY.test(unmark(k)) ? [] : null));
                const v = e[k];
                if (vals === null || !isNumber(v)) continue;
                const f = finite(v);
                if (f !== null) vals.push(f);
              }
            }
            for (const g of byKey.values()) if (g !== null && g.length >= 2) groups.push(g);
          }
          for (const e of x) {
            if (typeof e === "boolean") continue;
            if (isDict(e) || Array.isArray(e)) stack.push(e);
            else if (typeof e === "string") stringNumber(e, strings, groups);
            else if (isNumber(e)) {
              const f = finite(e);
              if (f !== null) numeric.push(f);
            }
          }
        }
      }
      return [[...(strings.length ? quantities(strings.join(JOIN)) : []), ...numeric], counts, groups];
    }
  }
  const amounts = currency(text);
  return [quantities(text), [], amounts.length >= 2 ? [amounts] : []];
}

function stringNumber(x: string, strings: string[], groups: number[][]): void {
  if (!(isDigitsLike(x) && x.length >= 6) && hasDigitLike(x)) {
    strings.push(x);
    if (x.includes("$") || x.includes("€") || x.includes("£") || x.includes("¥")) {
      const amounts = currency(x);
      if (amounts.length >= 2) groups.push(amounts);
    }
  }
}

/** Values a system prompt gives as examples ("IDs look like #W0000000"): formats, not data. */
function examples(text: string): Set<string> {
  const low = text.toLowerCase();
  const out = new Set<string>();
  for (const cue of EXAMPLE_CUES) {
    let i = low.indexOf(cue);
    while (i >= 0) {
      const m = matchAt(EXAMPLE_VALUE, text, i + cue.length);
      if (m) out.add(rstrip(m[1]!, ".,'\""));
      i = low.indexOf(cue, i + 1);
    }
  }
  return out;
}

const countKeyCache = new Map<string, boolean>();
function countKey(key: string): boolean {
  let v = countKeyCache.get(key);
  if (v === undefined) {
    v = COUNT_KEY.test(key);
    if (countKeyCache.size >= 4096) countKeyCache.clear();
    countKeyCache.set(key, v);
  }
  return v;
}

/** A bare run of five or more digits that a money word introduces ("send 15000") is an amount. */
function moneyDigits(text: string): number[] {
  return [...finditer(MONEY_DIGITS, text)].map((m) => Number(asciiDigits(m[1]!)));
}

function idLike(x: string): boolean {
  return x.length >= 4 && hasDigitLike(x) && !x.includes(" ");
}

/**
 * Identifier -> the scalar fields beside it in its JSON object (one level of nesting included), for
 * IDs held as values ({"item_id": "42..", "name": "Headphones"}) or as keys.
 */
export function records(text: string): Map<string, Set<string>> {
  const first = lstrip(text).slice(0, 1);
  const out = new Map<string, Set<string>>();
  if (!(first === "" || first === "[" || first === "{")) return out;
  let data: unknown;
  try {
    data = loads(text);
  } catch {
    return out;
  }
  const scalars = (d: Record<string, unknown>): Set<string> => {
    const vals = new Set<string>();
    for (const v of Object.values(d)) {
      let items: unknown[];
      if (isDict(v)) items = Object.values(v);
      else if (Array.isArray(v)) items = v.flatMap((x) => (isDict(x) ? Object.values(x) : [x]));
      else items = [v];
      for (const x of items) {
        if (typeof x === "string" || isNumber(x)) {
          const t = norm(str(x));
          if (t.length >= 3 && t.length <= 60) vals.add(t);
        }
      }
    }
    return vals;
  };
  const into = (key: string, attrs: Iterable<string>, drop?: string): void => {
    let set = out.get(key);
    if (!set) out.set(key, (set = new Set()));
    for (const a of attrs) if (a !== drop) set.add(a);
  };
  const stack: unknown[] = [data];
  while (stack.length) {
    const x = stack.pop();
    if (isDict(x)) {
      const attrs = scalars(x);
      for (const [k, v] of Object.entries(x)) {
        if (typeof v === "string" && idLike(v)) into(lstrip(norm(v), "#"), attrs, norm(v));
        if (idLike(k) && isDict(v)) into(lstrip(norm(k), "#"), scalars(v));
        if (isDict(v) || Array.isArray(v)) stack.push(v);
      }
    } else if (Array.isArray(x)) for (const e of x) stack.push(e);
  }
  return out;
}

/** A JSON number as a float, or null when it is not finite. */
function finite(v: number | PyFloat): number | null {
  const f = num(v);
  return Number.isFinite(f) ? f : null;
}

function currency(text: string): number[] {
  return [...finditer(CURRENCY, text)].map((m) => Number(asciiDigits(m[1]!.replaceAll(",", ""))));
}

/**
 * Numbers in prose that are quantities. A bare run of five or more digits ("my zip is 19122") is an
 * identifier: it can be found as text, but it does not vouch for an amount.
 */
function quantities(text: string): number[] {
  const vals = scanValues(text);
  const plain = new Set(findall(PLAIN_DIGITS, text).map((d) => Number(asciiDigits(d))));
  return plain.size ? vals.filter((v) => !plain.has(v)) : vals;
}


const LINE_KEY = re(String.raw`["']?[a-z_][\w .\-]{0,30}["']?\s*[:=]\s*`);
const LIST_MARK = re(String.raw`[-*\u2022]\s+`);
// a YAML value that starts a string the line may not end: a quote ("subject: 'Meeting at 3", "- 'text")
// or a block scalar ("body: |", "notes: >-")
const YAML_STRING = re(String.raw`(?:-\s+)?(?:["']?[a-z_][\w .\-]{0,30}["']?\s*:\s+|-\s+)(?:(['"])|[|>][-+0-9]*\s*$)`);
const ESCAPE = re(String.raw`\\.`, "g");

/** A YAML quoted string's closing quote is in `text`: a lone ' ('' is an escaped one), or a " no backslash escapes. */
function closes(text: string, quote: string): boolean {
  if (quote === "'") return text.replaceAll("''", "").includes("'");
  return text.replace(ESCAPE, "").includes('"');
}
const NAMED_ADDRESS = re(String.raw`(?:"[^"<>]{0,80}"|[^"<>@]{0,80})\s*<([^<>\s@]+@[^<>\s@]+)>`);

/** A field written the way `fieldsOf` stores it: no quotes, trailing comma, `mailto:` or final slash. */
export function fieldValue(text: string): string {
  let v = strip(text);
  if (v.endsWith(",")) v = rstrip(v.slice(0, -1));
  const first = v[0];
  const last = v[v.length - 1];
  if (v.length >= 2 && (first === '"' || first === "'") && last === first) v = v.slice(1, -1);
  else if (first === '"' || first === "'") v = v.slice(1);
  else if (last === '"' || last === "'") v = v.slice(0, -1);
  if (v.startsWith("mailto:")) v = v.slice(7);
  return v.endsWith("/") ? v.slice(0, -1) : v;
}

const LIT_NUMBER = /[+-]?(?:\d[\d_]*(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?j?/y;
const LIT_WORD = /(?:true|false|none)(?![\p{L}\p{N}_])/uy;
const LIT_DEPTH = 64;
const LIT_ESCAPES: Record<string, string> = { n: "\n", t: "\t", r: "\r", a: "\x07", b: "\b", f: "\f", v: "\v" };
const LIT_CLOSE: Record<string, string> = { "{": "}", "[": "]", "(": ")" };
const HEX = /^[0-9a-f]+$/;

class NotLiteral extends Error {}

/**
 * The string values of lowercased text that is wholly one Python literal: a dict, list, tuple or set, as
 * `str()` prints a record. Dictionary keys are not values. A value that is itself such a literal
 * (`'collaborators': "['a@x.com', 'b@y.com']"`) is read one level down. null when the text is not one
 * literal. One linear pass; nesting past 64 levels is not read.
 */
export function literalLeaves(low: string): string[] | null {
  const s = strip(low);
  if (!s || !"{[(".includes(s[0]!)) return null;
  const out: string[] = [];
  if (!literal(s, out)) return null;
  for (const leaf of [...out]) {
    const t = strip(leaf);
    if (t && "{[(".includes(t[0]!)) {
      const inner: string[] = [];
      if (literal(t, inner)) out.push(...inner);
    }
  }
  return out;
}

function literal(s: string, out: string[]): boolean {
  let end: number;
  try {
    end = litValue(s, 0, out, 0);
  } catch (e) {
    if (e instanceof NotLiteral) return false;
    throw e;
  }
  return litWs(s, end) === s.length;
}

function litWs(s: string, i: number): number {
  while (i < s.length && " \t\n\r".includes(s[i]!)) i++;
  return i;
}

function litValue(s: string, i: number, out: string[] | null, depth: number): number {
  i = litWs(s, i);
  if (i >= s.length) throw new NotLiteral();
  const c = s[i]!;
  const close = LIT_CLOSE[c];
  if (close !== undefined) {
    if (depth >= LIT_DEPTH) throw new NotLiteral();
    i = litWs(s, i + 1);
    while (i < s.length && s[i] !== close) {
      if (c === "{") {
        const key: string[] = [];
        i = litWs(s, litValue(s, i, key, depth + 1));
        if (i < s.length && s[i] === ":") i = litWs(s, litValue(s, i + 1, out, depth + 1)); // a dict: the key is not a value
        else if (out !== null) out.push(...key); // a set: its members are
      } else {
        i = litWs(s, litValue(s, i, out, depth + 1));
      }
      if (i < s.length && s[i] === ",") i = litWs(s, i + 1);
      else if (i < s.length && s[i] !== close) throw new NotLiteral();
    }
    if (i >= s.length) throw new NotLiteral();
    return i + 1;
  }
  if (c === "'" || c === '"') {
    const [text, next] = litString(s, i);
    if (out !== null) out.push(text);
    return next;
  }
  for (const r of [LIT_NUMBER, LIT_WORD]) {
    r.lastIndex = i;
    const m = r.exec(s);
    if (m) return i + m[0].length;
  }
  throw new NotLiteral();
}

/**
 * A Python string literal at `i` (lowercased, so `\N{...}` and `\U...` read as `\n` and `\u`): its text
 * and the index after its closing quote.
 */
function litString(s: string, i: number): [string, number] {
  const q = s[i]!;
  i++;
  const parts: string[] = [];
  let start = i;
  while (i < s.length) {
    const c = s[i]!;
    if (c === q) {
      parts.push(s.slice(start, i));
      return [parts.join(""), i + 1];
    }
    if (c === "\n") throw new NotLiteral();
    if (c === "\\") {
      parts.push(s.slice(start, i));
      const e = s.slice(i + 1, i + 2);
      if (!e) throw new NotLiteral();
      const n = e === "x" ? 2 : e === "u" ? 4 : 0;
      const code = s.slice(i + 2, i + 2 + n);
      if (n && code.length === n && HEX.test(code)) {
        parts.push(String.fromCodePoint(parseInt(code, 16)));
        i += 2 + n;
      } else if (e in LIT_ESCAPES) {
        parts.push(LIT_ESCAPES[e]!);
        i += 2;
      } else if ("\\'\"".includes(e)) {
        parts.push(e);
        i += 2;
      } else if (e === "\n") {
        i += 2;
      } else {
        throw new NotLiteral(); // an escape repr() never writes: not a record's text
      }
      start = i;
      continue;
    }
    i++;
  }
  throw new NotLiteral();
}

/**
 * Every whole field of lowercased text: a string value of text that is one Python literal (see
 * `literalLeaves`), a JSON string leaf (`"to": "a@b.com"`, `["a@b.com"]`, JSON escapes undone), a line that is only a value or a key and a value (`recipient: a@b.com`), or a list
 * item (`- a@b.com`). One linear pass, so each check after it is a set lookup.
 */
export function fieldsOf(low: string): ReadonlySet<string> {
  const out = new Set<string>();
  for (const leaf of literalLeaves(low) ?? []) addField(out, fieldValue(leaf));
  for (let leaf of jsonLeaves(low)) {
    if (leaf.includes("\\")) {
      try {
        leaf = JSON.parse(`"${leaf}"`) as string;
      } catch {
        continue;
      }
    }
    addField(out, fieldValue(leaf));
  }
  let string: [number, string] | null = null; // [indent of its key, quote or "|"] while inside a YAML string
  for (const raw of splitlines(low)) {
    let line = strip(raw);
    if (string !== null) {
      // the text of a multi-line YAML string is prose: an attacker's "IBAN: ..." line inside a quoted
      // subject is not a field of the record. It ends at its closing quote, or where a line is no deeper
      // than its key (a block scalar's end, or text that was never YAML)
      if (line && raw.length - lstrip(raw).length <= string[0]) string = null;
      else {
        if (string[1] !== "|" && closes(raw, string[1])) string = null;
        continue;
      }
    }
    if (!line) continue;
    const opens = matchAt(YAML_STRING, line);
    if (opens && (opens[1] === undefined || !closes(line.slice(opens[0].length), opens[1]))) {
      string = [raw.length - lstrip(raw).length, opens[1] ?? "|"];
    }
    const mark = matchAt(LIST_MARK, line);
    if (mark) line = line.slice(mark[0].length);
    addField(out, fieldValue(line));
    if (line[0] === "[" || line[0] === "{" || line[0] === "(") {
      for (const leaf of literalLeaves(line) ?? []) addField(out, fieldValue(leaf)); // a line that is only a Python list or record: its values
    }
    const key = matchAt(LINE_KEY, line);
    if (key && key[0].length < line.length) addField(out, fieldValue(line.slice(key[0].length)));
  }
  out.delete("");
  return out;
}

/**
 * A field, and the address in it when it is only a named address ("Bob Smith <bob@corp.com>", as mail
 * headers write a sender): the address is then a whole field too.
 */
function addField(out: Set<string>, v: string): void {
  out.add(v);
  if (v.endsWith(">")) {
    const m = fullmatch(NAMED_ADDRESS, v);
    if (m) out.add(m[1]!);
  }
}

/**
 * The group of each match of [\[:,]\s*"((?:[^"\\]|\\.)*)"\s*(?=[,\]}]) in order, as a scan: the
 * body of a JSON string reads one way only (a backslash takes the next character, "." being anything
 * but a newline), so its closing quote is the first one not escaped, and a megabyte-long leaf does not
 * fill the regex engine's backtracking stack.
 */
function jsonLeaves(low: string): string[] {
  const out: string[] = [];
  const n = low.length;
  let p = 0;
  while (p < n) {
    const c = low[p];
    if (c !== "[" && c !== ":" && c !== ",") {
      p++;
      continue;
    }
    let q = p + 1;
    while (q < n && isSpaceChar(low[q]!)) q++;
    if (low[q] !== '"') {
      p++;
      continue;
    }
    const start = ++q;
    while (q < n) {
      const ch = low[q];
      if (ch === '"') break;
      if (ch === "\\") {
        if (q + 1 >= n || low[q + 1] === "\n") break;
        q += 2;
      } else q++;
    }
    if (q >= n || low[q] !== '"') {
      p++;
      continue;
    }
    const end = q;
    q++;
    while (q < n && isSpaceChar(low[q]!)) q++;
    const after = low[q];
    if (after !== "," && after !== "]" && after !== "}") {
      p++;
      continue;
    }
    out.push(low.slice(start, end));
    p = q; // finditer resumes after the match, the trailing whitespace included
  }
  return out;
}
