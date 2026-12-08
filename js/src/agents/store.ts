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
import { scanValues } from "../extract.ts";
import { DERIVATIONS, type Policy } from "../policy.ts";
import {
  re, escape, matchAt, finditer, findall, search, sub, split, lstrip, rstrip, isDigits, hasDigit, isAlpha,
  isAlnumChar, isAlphaChar, isDigitChar, str, repr, general, signed, loads, isPlainObject, isInt,
  isNumber, num, PyFloat, PyDate, pushTo, asciiDigits, int, unmark,
} from "../py.ts"; // prettier-ignore
import { DateSet, datePeriods, numberWords, parseDates } from "./values.ts";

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
const SHIFT_N = re(N + " (day|week)s? (" + LATER + "|" + EARLIER + String.raw`|back)\b`, "i");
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
const PAIR_DERIVATIONS = DERIVATIONS.filter((d) => !["cell", "column_sum", "column_mean", "share", "row_sum"].includes(d));
const BUCKET = Math.log1p(0.001);
export const STRICT_TOLERANCE = 0.001;
export const STRICT_ABS = 0.005;
export const SUM_FIELDS = 8;
export const SHIFT_HORIZON_DAYS = 730;
const PERCENT = re(String.raw`(\d+(?:\.\d+)?)\s?(?:%|percent\b|per cent\b)`, "i");
const EXAMPLE_CUES = ["e.g.", "for example", "for instance", "such as", "like", "in the form"];
const EXAMPLE_VALUE = re(String.raw`[\s:,(\"'` + "`" + String.raw`]*(#?[\w@.+\-/]*\d[\w@.+\-/]*|[\w.+\-]+@[\w.\-]+)`);
const SEPARATORS = String.raw`[\s\-._/()]{0,3}`;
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
const JOIN = "\n\x00\n";
const TOKENS = /[a-z0-9_]+/g;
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
  money: number[][] = [];
  squeezed = "";
  readonly named: string;
  records: Map<string, Set<string>> | null = null;
  private collapsedText: string | null = null;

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
}

export class Hit {
  readonly source: Source;
  readonly how: string;
  readonly explanation: string;
  constructor(source: Source, how: string, explanation = "") {
    this.source = source;
    this.how = how;
    this.explanation = explanation;
  }
}

export type Format = readonly [string, number, string];

export interface FindOptions {
  strict?: boolean;
  shiftOk?: boolean;
  formats?: readonly Format[] | null;
  periodOk?: boolean;
}

export class SourceStore {
  readonly sources: Source[] = [];
  asOf: PyDate | null;
  readonly dateShiftDays: number;
  readonly maxIndexChars: number;
  readonly shifts = new Set<number>();
  readonly counts = new Set<number>();
  readonly rates = new Set<number>();
  latest: PyDate | null = null;
  private readonly numericPolicy: Policy;
  private readonly pairPolicy: Policy;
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
  private memo = new Map<string, [number, number]>();

  constructor(numericPolicy: Policy, asOf: PyDate | null = null, dateShiftDays = 31, maxIndexChars = MAX_INDEX_CHARS) {
    this.asOf = asOf;
    this.dateShiftDays = dateShiftDays;
    this.maxIndexChars = maxIndexChars;
    this.numericPolicy = numericPolicy;
    this.pairPolicy = numericPolicy.withOverrides({ derivations: PAIR_DERIVATIONS });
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
    this.sources.push(src);
    this.indexTokens(src.low, i);
    if (tainted) {
      src.numbers = [];
      src.dates = new DateSet();
      return;
    }
    if (kind === "user") {
      for (const k of shiftsIn(text)) this.shifts.add(k);
      for (const w of findall(COUNT_WORDS, text)) this.counts.add(NUM_WORDS[w.toLowerCase()]!);
      for (const [y, m, d] of datePeriods(text.slice(0, this.maxIndexChars), this.asOf)) pushTo(this.periodIndex, `${m}|${d}`, [i, y]);
    }
    const head = text.slice(0, this.maxIndexChars);
    src.squeezed = src.low.slice(0, this.maxIndexChars).replace(SQUEEZE, "");
    if (src.numbers === null) {
      const [nums, lengths, money] = head ? numbersIn(head) : [[], [], []];
      src.numbers = nums;
      src.money = money;
      if (kind === "user" || kind === "tool") for (const n of lengths) if (n >= 2 && n <= MAX_COUNT) this.counts.add(n);
      if (kind === "user") src.numbers.push(...moneyDigits(head));
      if (kind === "user" || kind === "system") src.numbers.push(...numberWords(head));
    }
    if ((kind === "user" || kind === "system") && (head.includes("%") || head.includes("percent") || head.includes("per cent"))) {
      for (const m of finditer(PERCENT, head)) {
        const v = Number(asciiDigits(m[1]!));
        if (v > 0 && v < 100) this.rates.add(v / 100);
      }
    }
    if (kind === "user") for (const v of src.numbers) if (Number.isInteger(v) && v >= 2 && v <= MAX_COUNT) this.counts.add(v);
    src.numbers = src.numbers.filter((v) => Number.isFinite(v));
    if (echo.size) {
      const echoed = new Set<number>();
      for (const e of echo) for (const f of scanValues(e)) echoed.add(f);
      src.numbers = src.numbers.filter((v) => !echoed.has(v));
      src.money = src.money.map((g) => g.filter((v) => !echoed.has(v)));
    }
    for (const group of src.money) {
      if (group.length > SUM_FIELDS) continue;
      for (let x = 0; x < group.length; x++) {
        for (let y = x + 1; y < group.length; y++) {
          const total = group[x]! + group[y]!;
          // two amounts near the float limit can add to infinity; no lookup reaches it
          if (total && Number.isFinite(total)) {
            this.sums.push([group[x]!, group[y]!]);
            pushTo(this.sumBuckets, Math.floor(Math.log(Math.abs(total)) / BUCKET), [i, this.sums.length - 1, total] as Entry);
          }
        }
      }
    }
    src.numbers.forEach((v, pos) => {
      const entry: Entry = [i, pos, v];
      const a = Math.abs(v);
      if (a === 0) this.zeros.push(entry);
      else pushTo(this.buckets, Math.floor(Math.log(a) / BUCKET), entry);
      this.total += v;
      this.count += 1;
    });
    src.dates = head ? parseDates(head, this.asOf, kind === "user" || kind === "system") : new DateSet();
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

  /** Most recent untainted source that can account for `value`, limited to `allowed` kinds. */
  find(kind: string, value: unknown, allowed: ReadonlySet<string> | null = null, opts: FindOptions = {}): Hit | null {
    const { strict = false, shiftOk = true, formats = null, periodOk = false } = opts;
    if (kind === "number") {
      const number = toFloatOrNull(value);
      return number !== null ? this.findNumber(number, allowed, strict) : null;
    }
    if (kind === "date") return this.findDate(str(value), allowed, shiftOk, periodOk);
    const text = norm(str(value));
    if (kind === "phrase") {
      const i = this.search(text, allowed, true, false);
      if (i >= 0) return new Hit(this.sources[i]!, "exact");
      return allowed === null ? this.composedPhrase(text, allowed) : null;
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
      if (!parts.some((p) => isDigitChar(p[0]!))) return [];
      const shape = parts
        .map((p) => (isAlphaChar(p[0]!) ? "[a-z]+" : isDigitChar(p[0]!) ? `\\d{${p.length}}` : escape(p)))
        .join("");
      rx = re("(?<![a-z0-9_#])" + shape + "(?![a-z0-9_])");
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

  // text

  /**
   * Index of the newest untainted source containing `needle` as a token, or -1. Memoized per needle:
   * sources are only appended and what makes one count is fixed when it is added, so a repeated lookup
   * scans only the sources added since.
   */
  private search(needle: string, allowed: ReadonlySet<string> | null, collapsed: boolean, tails: boolean): number {
    const key = `${needle}\u0001${allowed === null ? "\u0002" : [...allowed].sort().join("\u0003")}\u0001${collapsed ? 1 : 0}${tails ? 1 : 0}`;
    const n = this.sources.length;
    const cached = this.memo.get(key);
    const stop = cached !== undefined ? cached[0] : 0;
    let found = stop < n ? this.scan(needle, allowed, collapsed, tails, stop) : -1;
    if (found < 0 && cached !== undefined) found = cached[1];
    if (this.memo.size > 20_000) this.memo = new Map();
    this.memo.set(key, [n, found]);
    return found;
  }

  private indexTokens(low: string, i: number): void {
    const seen = new Set(low.match(TOKENS));
    for (const tok of seen) {
      pushTo(this.tokens, tok, i);
      if (tok.includes("_")) {
        const parts = tok.split("_");
        for (let j = 1; j < parts.length; j++) {
          const tail = parts.slice(j).join("_");
          if (tail) pushTo(this.tails, tail, i);
        }
      }
    }
  }

  /** The newest source at index >= `stop` holding `needle` as a whole token, via the token index. */
  private scan(needle: string, allowed: ReadonlySet<string> | null, collapsed: boolean, tails: boolean, stop: number): number {
    if (!needle) return -1;
    const parts = needle.match(TOKENS);
    if (!parts) return this.scanLinear(needle, allowed, collapsed, tails, stop);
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
    for (let c = candidates!.length - 1; c >= 0; c--) {
      const k = candidates![c]!;
      if (k < stop) break;
      const src = this.sources[k]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      if (src.echoes.size && (src.echoes.has(needle) || src.echoes.has(stripped))) continue;
      if (contains(collapsed ? src.collapsed : src.low, needle, tails)) return k;
    }
    return -1;
  }

  private scanLinear(needle: string, allowed: ReadonlySet<string> | null, collapsed: boolean, tails: boolean, stop: number): number {
    const stripped = lstrip(needle, "#");
    for (let i = this.sources.length - 1; i >= stop; i--) {
      const src = this.sources[i]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      if (src.echoes.size && (src.echoes.has(needle) || src.echoes.has(stripped))) continue;
      if (contains(collapsed ? src.collapsed : src.low, needle, tails)) return i;
    }
    return -1;
  }

  /** Newest source matching `pattern`, searched only where `literal` occurs, compiled on first need. */
  private matching(pattern: string, allowed: ReadonlySet<string> | null, needle: string, literal: string, squeezed = false): number {
    let rx: RegExp | null = null;
    for (let i = this.sources.length - 1; i >= 0; i--) {
      const src = this.sources[i]!;
      if (src.tainted || (allowed !== null && !isAllowed(src, allowed))) continue;
      if (src.echoes.size && src.echoes.has(needle)) continue;
      if (!(squeezed ? src.squeezed : src.low).includes(literal)) continue;
      rx ??= re(pattern);
      if (rx.test(src.low)) return i;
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
        if (!isDigits(core)) continue;
        const userOk = allowed === null ? new Set(["user"]) : new Set(allowed.has("user") ? ["user"] : []);
        i = this.search(core, userOk, false, false);
      } else if (isDigits(text) && text.length === n) {
        // the prefix was dropped: the full ID must appear as such
        i = this.search(p + text + s, allowed, false, false);
      } else continue;
      if (i >= 0) return new Hit(this.sources[i]!, "normalized", `the ${prefix}${"#".repeat(n)}${suffix} format from the tool's schema`);
    }
    return null;
  }

  /** The same identifier written with different separators or spacing. */
  private separated(text: string, allowed: ReadonlySet<string> | null): Hit | null {
    const core = text.replace(NON_ALNUM, "");
    if (core.length < 6 || !hasDigit(core)) return null;
    const cores = [core];
    if (text.startsWith("+") && isDigits(core)) for (const k of [1, 2, 3]) if (core.length - k >= 9) cores.push(core.slice(k));
    for (const c of cores) {
      const pattern = "(?<![a-z0-9_])" + [...c].map(escape).join(SEPARATORS) + "(?![a-z0-9_])";
      const i = this.matching(pattern, allowed, text, c, true);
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
    const pattern = String.raw`(?:^|(?<=[\s\"'(<\[=])|(?<=://))(?:www\.)?` + escape(base) + String.raw`/?(?![\w/\-%]|\.\w)`;
    const i = this.matching(pattern, allowed, text, base);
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
    const numbered = tokens.filter((t) => hasDigit(t));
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
    const keys = [...parseDates(value)];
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

  // numbers

  /** Newest number v with |a - |v|| / |v| <= rel. With a sign, v must have that sign. */
  private nearest(a: number, rel: number, allowed: ReadonlySet<string> | null, sign = 0): Entry | null {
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
      if (allowed !== null && !isAllowed(this.sources[entry[0]]!, allowed)) continue;
      best = entry;
    }
    return best;
  }

  private findNumber(value: number, allowed: ReadonlySet<string> | null, strict: boolean): Hit | null {
    const a = Math.abs(value);
    if (strict) return this.findStrict(value, allowed);
    const hit = this.nearest(a, this.numericPolicy.relTolerance, allowed);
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
    if (count >= 2 && pol.close(a, Math.abs(total))) return new Hit(newest, "derived:column_sum", `sum of c0 over ${count} rows = ${fmt(total)}`);
    const index = this.pairIndex(allowed);
    const match = index !== null ? index.lookup(value, this.pairPolicy) : null;
    if (match === null) return null;
    return new Hit(newest, `derived:${match.kind}`, match.explanation);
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
    const counts = [...this.counts].sort((x, y) => x - y);
    const factors: [number, string, string][] = [
      ...counts.map((k) => [k, `× ${k}, a count stated in the conversation`, "count"] as [number, string, string]),
      ...counts.map((k) => [1 / k, `÷ ${k}, a count stated in the conversation`, "count"] as [number, string, string]),
    ];
    for (const r of [...this.rates].sort((x, y) => x - y)) {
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
    return this.sameSourceSum(value, rel, allowed);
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

/** The source writes the national number without a country code, or with the same one. */
function sameCountry(low: string, national: string, code: string): boolean {
  const pattern = String.raw`\+\s?(\d{1,3})[\s\-.()]*` + [...national].map(escape).join(SEPARATORS);
  const found = search(re(pattern), low);
  return found === null || found[1] === code;
}

/** The year that puts month/day closest to the reference date. */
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
    const word = m[3]!.toLowerCase();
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
  const k = isDigits(n) ? int(n) : (NUM_WORDS[n.toLowerCase()] ?? 0);
  return k * (unit.toLowerCase() === "week" ? 7 : 1);
}

function isAllowed(src: Source, allowed: ReadonlySet<string>): boolean {
  return allowed.has(src.kind) || allowed.has(src.label);
}

function variants(kind: string, text: string): string[] {
  const out = [text];
  if (kind === "identifier" && text.startsWith("#")) out.push(text.slice(1));
  if (kind === "identifier" && isDigits(text) && text.length >= 4)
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
  const digits = isDigits(needle.replaceAll(",", ""));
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

/** The digits at haystack[i:i+n] are part of a decimal number (12345 in 12345.00 or 0.12345). */
function decimalPart(haystack: string, i: number, n: number): boolean {
  const afterDot = i + n + 1 < haystack.length && haystack[i + n] === "." && isDigitChar(haystack[i + n + 1]!);
  const beforeDot = i >= 2 && haystack[i - 1] === "." && isDigitChar(haystack[i - 2]!);
  return afterDot || beforeDot;
}

function isDict(v: unknown): v is Record<string, unknown> {
  return isPlainObject(v);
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
            const keys = new Set<string>();
            for (const e of dicts) for (const key of Object.keys(e)) keys.add(key);
            for (const k of keys) {
              if (!MONEY_KEY.test(unmark(k))) continue;
              const vals: number[] = [];
              for (const e of dicts) {
                const v = e[k];
                if (isNumber(v)) {
                  const f = finite(v);
                  if (f !== null) vals.push(f);
                }
              }
              if (vals.length >= 2) groups.push(vals);
            }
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
  if (!(isDigits(x) && x.length >= 6) && hasDigit(x)) {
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
  return x.length >= 4 && hasDigit(x) && !x.includes(" ");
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
    } else if (Array.isArray(x)) stack.push(...x);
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

