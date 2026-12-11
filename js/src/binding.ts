/**
 * Numbers bound to the wrong year, and changes told the wrong way round: the mirror of figured/binding.py.
 *
 * A number can be in a source and still be wrong: the answer says it is 2019's, and the table puts it under
 * 2018. `misbound` reads the tables a source holds (rows written as JSON lists, or a list of records), the
 * year each column heads, and the year the answer gives each number it found in one. `direction` reads
 * "increased from A to B" and "fell from A to B": the word must go the way the values go.
 *
 * Positions are UTF-16 offsets, as everywhere inside `ground`; patterns use ASCII classes only, and text is
 * lowered by ASCII only, so Python and TypeScript read it alike.
 */

import { extractNumbers } from "./extract.ts";
import { finditer, fullmatch, isNumber, loads, lstrip, matchAt, num, re, search, strip, unmark } from "./py.ts";

const SP = " \t\n\r\f\v";
// a table written as JSON rows inside a source's text: '[["", "2019", "2018"], ["Revenue", ...]]'
const JSON_TABLE = re(String.raw`\[\[.*?\]\](?=[ \t\n\r\f\v]*$|[ \t\n\r\f\v]*[^\], \t\n\r\f\v])`, "s");
const YEAR_CELL = re(String.raw`[ \t\n\r\f\v]*(?:fy[ \t\n\r\f\v]?|fiscal[ \t\n\r\f\v]+)?((?:19|20)[0-9][0-9])[ \t\n\r\f\v]*`);
const SPACED_YEAR = re(String.raw`[12](?: ?[0-9]){3}`);
const YEARISH = re(String.raw`(?:1 ?9|2 ?0) ?[0-9] ?[0-9]`); // what every year a cell can name holds
const BARE = re(String.raw`(?:19|20)[0-9][0-9]`);
// a label ending in a year ("Fiscal Year Ended December 31, 2019", "12/28/2013"); not a range ("2021-2022")
const TAIL_YEAR = re(String.raw`(?<![0-9\-–])((?:19|20)[0-9][0-9])[ \t\n\r\f\v]*$`);
const LABEL = re(String.raw`[A-Za-z/]`);
const AMOUNT_THEN_WORD = re(String.raw`[0-9][0-9,.]*[ \t\n\r\f\v]+[^ \t\n\r\f\v]`);
// `(?:19|20)(?<!...)`: the literal first, so the engine jumps between candidates
const YEARS = re(String.raw`((?:19|20)(?<![0-9]19)(?<![0-9]20)[0-9][0-9])(?![0-9])`);
// where a clause ends; a word among them ("while", "compared") only where a word starts, which `clauseMarks`
// checks: a look-behind first in the pattern would keep the engine from jumping between candidates
const CLAUSE_END = re(
  String.raw`[;\n]|\.[ \t\n\r\f\v]|,[ \t\n\r\f\v]+(?:while|whereas|but)(?![A-Za-z0-9_])` +
    String.raw`|(?:while|whereas|compared|versus|vs)(?![A-Za-z0-9_])`,
);
const WORD_CHAR = /[A-Za-z0-9_]/;

function clauseMarks(text: string): [number, number][] {
  const out: [number, number][] = [];
  for (const m of finditer(CLAUSE_END, text)) {
    const s = m.index;
    if ("wcv".includes(text[s]!) && s > 0 && WORD_CHAR.test(text[s - 1]!)) continue;
    out.push([s, s + m[0].length]);
  }
  return out;
}

const YEAR_BEFORE = re(String.raw`(?<![0-9])((?:19|20)[0-9][0-9])[ \t]*:[ \t]*\$?[ \t]*$`);
const YEAR_AFTER = re(String.raw`[ \t]*\([ \t]*((?:19|20)[0-9][0-9])[ \t]*\)`);
// "$314.7 million in 2016": a year right after the number, not one opening a list or range ("in 2016 and 2017")
const IN_YEAR = re(
  String.raw`(?:[ \t]+(?:million|billion|thousand)|[ \t]?%)?[ \t]+(?:in|for|during)[ \t]+` +
    String.raw`(?:fiscal[ \t]+(?:year[ \t]+)?)?((?:19|20)[0-9][0-9])` +
    String.raw`(?![0-9]|[ \t]*(?:[-–,&/]|and|to|through|or)[ \t]*(?:fiscal[ \t]+)?(?:19|20)[0-9][0-9])`,
);

export interface Cell {
  value: number;
  /** the year its column heads */
  year: number;
  /** the years the table's columns head */
  heads: ReadonlySet<number>;
  table: number;
  row: number;
  /** the reference of the source holding the table */
  source: string;
  /** the row's label (its cells without a digit), as `words` */
  words: ReadonlySet<string>;
}

function lower(s: string): string {
  return s.replace(/[A-Z]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 32));
}

const WORDS = re(String.raw`[a-z]{4,}`);
// words of a row label too common to tie an answer to the row
const COMMON = new Set([
  "total", "totals", "other", "less", "plus", "from", "with", "that", "this", "year", "years", "ended",
  "ending", "fiscal", "period", "note", "notes", "millions", "thousands", "billions", "dollars",
  "amount", "amounts", "balance", "including", "excluding",
]); // prettier-ignore

/** Words of four letters or more, cut to five (a crude stem), without the most common. */
function words(s: string): Set<string> {
  const out = new Set<string>();
  for (const m of finditer(WORDS, lower(s))) if (!COMMON.has(m[0])) out.add(m[0].slice(0, 5));
  return out;
}

function shares(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  for (const w of a) if (b.has(w)) return true;
  return false;
}

// a cell that is one plain amount ("$ 1,063", "( 924 )", "-5", "12.5"): read without `extractNumbers`, which
// gives it the same value
const PLAIN = re(
  String.raw`[ \t]*(?:\$[ \t]*)?\(?[ \t]*-?[ \t]*` +
    String.raw`(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]{0,14}|0)(?:\.[0-9]+)?[ \t]*\)?[ \t]*`,
);
const NOT_DIGITS = /[^0-9.]/g;

/** The value of a number as the answer writes it. */
function valueOf(literal: string): number | null {
  if (fullmatch(PLAIN, literal)) return Number(literal.replace(NOT_DIGITS, ""));
  const figs = extractNumbers(literal, 1);
  return figs.length ? Math.abs(figs[0]!.value) : null;
}

function numbers(cell: unknown): number[] {
  if (typeof cell === "boolean") return [];
  if (isNumber(cell)) return [Math.abs(num(cell))];
  if (typeof cell !== "string") return [];
  if (fullmatch(PLAIN, cell)) return [Number(cell.replace(NOT_DIGITS, ""))];
  return extractNumbers(cell, 2).map((f) => Math.abs(f.value));
}

const LETTER = re(String.raw`[A-Za-z]`);
const DIGIT = re(String.raw`[0-9]`);

/** A cell that is a number alone ("$ 250658812", 12.5), not a label holding one ("2008 v 2007"). */
function amount(cell: unknown): boolean {
  if (typeof cell === "string") return !LETTER.test(cell) && numbers(cell).length > 0;
  return numbers(cell).length > 0;
}

function codePoints(s: string): number {
  let n = 0;
  for (const _ of s) n++;
  return n;
}

/**
 * The year a table cell names, if it is a header year: 2019, "2019", "FY 2019", "2 0 1 9", "Fiscal Year
 * Ended December 31, 2019".
 */
export function yearOf(cell: unknown): number | null {
  if (typeof cell === "boolean") return null;
  if (isNumber(cell)) {
    const v = num(cell);
    return Number.isInteger(v) && v >= 1900 && v <= 2100 ? v : null;
  }
  if (typeof cell !== "string" || !YEARISH.test(cell)) return null;
  if (fullmatch(BARE, cell)) return Number(cell);
  let s = strip(cell, SP);
  if (fullmatch(SPACED_YEAR, s)) s = s.replaceAll(" ", "");
  let m = fullmatch(YEAR_CELL, lower(s));
  if (m) return Number(m[1]);
  m = search(TAIL_YEAR, s);
  if (m && codePoints(cell) < 40 && LABEL.test(s.slice(0, -4)) && !AMOUNT_THEN_WORD.test(s.slice(0, -4))) return Number(m[1]);
  return null;
}

function isRows(t: unknown): t is unknown[][] {
  return Array.isArray(t) && t.length > 0 && t.every((r) => Array.isArray(r));
}

function isPlain(r: unknown): r is Record<string, unknown> {
  return typeof r === "object" && r !== null && !Array.isArray(r);
}

// tables as document parsers write them: runs of markdown pipe rows, and HTML <table> markup. ASCII classes and
// an entity table of their own, so that both languages read a cell alike
const MD_START = re(String.raw`(?:^|\n)[ \t]*\|`);
const MD_ROW = re(String.raw`[ \t]*\|([^\n]*)\|[ \t]*`);
const MD_RULE = re(String.raw`:?-{3,}:?`);
const HTML_TABLE = re(String.raw`<table\b.*?</table>`, "si");
const HTML_ROW = re(String.raw`<tr\b[^>]*>(.*?)</tr>`, "si");
const HTML_CELL = re(String.raw`<t[dh]\b[^>]*>(.*?)</t[dh]>`, "si");
const TAG = /<[^>]+>/g;
const ENTITY = /&(?:#([0-9]{1,7})|#[xX]([0-9A-Fa-f]{1,6})|(amp|lt|gt|quot|apos|nbsp));/g;
const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0" };
const RUNS = /[ \t\n\r\f\v\u00a0]+/g;

function entity(m: string, dec: string | undefined, hex: string | undefined, name: string | undefined): string {
  if (name) return ENTITIES[name]!;
  const cp = dec ? parseInt(dec, 10) : parseInt(hex!, 16);
  return cp > 0 && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff) ? String.fromCodePoint(cp) : m;
}

/** Runs of two rows or more of `| a | b |` lines; rows of dashes (the header rule) are skipped. */
function markdown(raw: string): unknown[][][] {
  const out: unknown[][][] = [];
  let rows: unknown[][] = [];
  for (const line of [...raw.split("\n"), ""]) {
    const m = fullmatch(MD_ROW, line);
    if (m) {
      const cells = m[1]!.split("|").map((c) => strip(c, SP));
      if (!cells.every((c) => !c || fullmatch(MD_RULE, c))) rows.push(cells);
      continue;
    }
    if (rows.length >= 2) out.push(rows);
    rows = [];
  }
  return out;
}

function trimSpaces(s: string): string {
  let a = 0;
  let b = s.length;
  while (a < b && s[a] === " ") a++;
  while (b > a && s[b - 1] === " ") b--;
  return s.slice(a, b);
}

/** Each `<table>`'s `<tr>` rows of `<td>` and `<th>` cells, tags dropped, entities read, space collapsed. */
function html(raw: string): unknown[][][] {
  const out: unknown[][][] = [];
  for (const t of finditer(HTML_TABLE, raw)) {
    const rows: unknown[][] = [];
    for (const tr of finditer(HTML_ROW, t[0])) {
      const cells = [...finditer(HTML_CELL, tr[1]!)].map((c) => trimSpaces(c[1]!.replace(TAG, " ").replace(ENTITY, entity).replace(RUNS, " ")));
      if (cells.some((c) => c)) rows.push(cells);
    }
    if (rows.length >= 2) out.push(rows);
  }
  return out;
}

// a long source's tables are read once, for every field and answer checked against it (the last 64)
const ROWS = new Map<string, unknown[][][]>();

/** The tables in a source's text, each a list of rows (read, never changed). */
function rowsOf(raw: string): unknown[][][] {
  if (raw.length <= 2000) return readRows(raw);
  const hit = ROWS.get(raw);
  if (hit !== undefined) {
    ROWS.delete(raw);
    ROWS.set(raw, hit);
    return hit;
  }
  const got = readRows(raw);
  if (ROWS.size >= 64) ROWS.delete(ROWS.keys().next().value!);
  ROWS.set(raw, got);
  return got;
}

/** The tables in a source's text, each a list of rows: JSON rows or records, markdown, HTML. */
function readRows(raw: string): unknown[][][] {
  const out: unknown[][][] = [];
  if (raw.includes("[[")) {
    for (const m of finditer(JSON_TABLE, raw)) {
      let t: unknown;
      try {
        t = loads(m[0]);
      } catch {
        continue;
      }
      if (isRows(t)) out.push(t);
    }
  }
  if (lstrip(raw, SP).startsWith("[{")) {
    let t: unknown = null;
    try {
      t = loads(raw, { keyOrder: true });
    } catch {
      t = null;
    }
    if (Array.isArray(t) && t.length > 0 && t.every(isPlain)) {
      const keys: string[] = [];
      const seen = new Set<string>();
      for (const r of t) {
        for (const k of Object.keys(r)) {
          if (!seen.has(k)) {
            seen.add(k);
            keys.push(k);
          }
        }
      }
      out.push([keys.map(unmark), ...t.map((r) => keys.map((k) => (Object.hasOwn(r, k) ? r[k] : null)))]);
    }
  }
  if (raw.includes("|") && search(MD_START, raw)) out.push(...markdown(raw));
  if (raw.includes("<")) out.push(...html(raw));
  return out;
}

export interface Table {
  /** the reference of the source holding it */
  source: string;
  /** its place among the tables of all sources, from 1 */
  number: number;
  rows: unknown[][];
  /** the year each year column heads */
  columns: Map<number, number>;
  heads: ReadonlySet<number>;
}

/**
 * The tables in `[reference, text]` sources with year columns. A table counts when its header rows give two
 * years or more: among the first four rows, those with two year cells or more after the first and no amount
 * there (FinQA prints a dash as "2014", so a row of dashes is no header).
 */
export function tables(sources: readonly [string, string][]): Table[] {
  const out: Table[] = [];
  let t = 0;
  for (const [ref, raw] of sources) {
    for (const rows of rowsOf(raw)) {
      t++;
      const col = new Map<number, number>();
      for (const r of rows.slice(0, 4)) {
        const ys = r.map((c, j) => [j, yearOf(c)] as const);
        if (ys.filter(([j, y]) => j > 0 && y !== null).length < 2) continue;
        if (ys.some(([j, y]) => j > 0 && y === null && amount(r[j]))) continue;
        for (const [j, y] of ys) if (y !== null && !col.has(j)) col.set(j, y);
      }
      const heads = new Set(col.values());
      if (heads.size >= 2) out.push({ source: ref, number: t, rows, columns: col, heads });
    }
  }
  return out;
}

/**
 * Every number in a year column of `found`; with `said`, only in rows whose label shares one of those words
 * (`words`); with `wanted`, only in rows where one of those numbers is `near` a cell.
 */
export function cells(found: readonly Table[], said: ReadonlySet<string> | null = null, wanted: readonly number[] | null = null): Cell[] {
  const out: Cell[] = [];
  for (const tb of found) {
    tb.rows.forEach((r, i) => {
      const vals: [number, number][] = [];
      for (const [j, y] of tb.columns) {
        if (j < r.length && yearOf(r[j]) === null) for (const v of numbers(r[j])) vals.push([y, v]);
      }
      if (wanted !== null && !vals.some(([, v]) => wanted.some((w) => near(v, w)))) return;
      const label = words(r.filter((c): c is string => typeof c === "string" && !DIGIT.test(c)).join(" "));
      if (said !== null && !shares(label, said)) return;
      for (const [y, v] of vals) out.push({ value: v, year: y, heads: tb.heads, table: tb.number, row: i, source: tb.source, words: label });
    });
  }
  return out;
}

/** `v` is the cell's value, or the cell in thousands, millions or billions. */
export function near(cell: number, v: number): boolean {
  const tol = 1e-9 * Math.max(1.0, v);
  return Math.abs(cell - v) <= tol || Math.abs(cell * 1e3 - v) <= tol || Math.abs(cell * 1e6 - v) <= tol || Math.abs(cell * 1e9 - v) <= tol;
}

function bisectLeft(xs: readonly number[], x: number): number {
  let lo = 0;
  let hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid]! < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

const SENTENCE_END = re(String.raw`[;\n]|\.[ \t\n\r\f\v]`);

/** Where the clauses and sentences of a text end, and where its years stand, found once. */
export class Bounds {
  readonly n: number;
  readonly sentences: [number, number][] = [];
  readonly found: [number, number][] = [];
  readonly years: number[] = [];
  readonly text: string;
  private clauseList: [number, number][] | null = null;

  constructor(text: string) {
    this.text = text;
    this.n = text.length;
    for (const m of finditer(SENTENCE_END, text)) this.sentences.push([m.index, m.index + m[0].length]);
    for (const m of finditer(YEARS, text)) {
      this.found.push([m.index, Number(m[1])]);
      this.years.push(m.index);
    }
  }

  get clauses(): [number, number][] {
    this.clauseList ??= clauseMarks(this.text); // read only when a number's clause is needed
    return this.clauseList;
  }

  anyYear(s: number, e: number): boolean {
    const i = bisectLeft(this.years, s);
    return i < this.years.length && this.years[i]! + 4 <= e;
  }

  /** The years written in `s:e`: [place, year]. */
  yearsIn(s: number, e: number): [number, number][] {
    const out: [number, number][] = [];
    for (let i = bisectLeft(this.years, s); i < this.found.length && this.found[i]![0] + 4 <= e; i++) out.push(this.found[i]!);
    return out;
  }

  /** From the end of the last mark before `a` to the start of the first at or after `b`. */
  around(marks: readonly [number, number][], a: number, b: number): [number, number] {
    let s = 0;
    let e = this.n;
    for (const [ms, me] of marks) {
      if (me <= a) s = me;
      if (ms >= b) {
        e = ms;
        break;
      }
    }
    return [s, e];
  }
}

// a year that opens a range or list, so is not the year of what follows: "2017-2019:", "2018 and 2019:"
const LISTED = re(String.raw`(?:19|20)[0-9][0-9][ \t]*(?:[-–,&]|and|to|through)[ \t]*$`);
const OPERATORS = "-+*/=−×";
// a bound, not a value: "less than $140 million", "greater than $1.4 million", "above 5%"
const BOUND = re(
  String.raw`(?<![A-Za-z0-9_])(?:(?:less|more|greater|fewer|higher|lower|larger|smaller)[ \t]+than` +
    String.raw`|above|below|over|under|exceed[a-z]*|at[ \t]+(?:least|most))[ \t]*\$?[ \t]*$`,
);
const OPERATOR_AFTER = re(String.raw`[ \t]*\)?[ \t]*[-+*/=−×][ \t]*\(?\$?[ \t]*[0-9](?![0-9]{3}[ \t]*:)`);

/** The number at `a:b` is a term of arithmetic written out: "(36800 - 34400)", "= $33 million". */
export function operand(text: string, a: number, b: number): boolean {
  const first = text.slice(a, a + 1);
  if (first === "-" || first === "−") {
    // "(36800 - 34400)" found as "- 34400"
    if (text.slice(a + 1, a + 2) === " ") return true; // a minus, not a sign: "- $3,155,228"
    let j = a - 1;
    while (j >= Math.max(0, a - 2) && " \t".includes(text[j]!)) j--;
    if (j >= Math.max(0, a - 3) && "0123456789)%".includes(text[j]!)) return true;
  }
  // an operator just before: "+ $5", "= (5", read back from `a` over at most six characters
  const lo = Math.max(0, a - 6);
  let j = a - 1;
  while (j >= lo && " \t".includes(text[j]!)) j--;
  if (j >= lo && text[j] === "$") j--;
  if (j >= lo && text[j] === "(") j--;
  while (j >= lo && " \t".includes(text[j]!)) j--;
  if (j >= lo && OPERATORS.includes(text[j]!) && (j === 0 || (j - 1 >= lo && " \t()".includes(text[j - 1]!)))) return true;
  return matchAt(OPERATOR_AFTER, text, b) !== null;
}

/**
 * The year the answer gives the number at `a:b`; `values` are the places of the numbers it found: a year
 * written just before it with a colon ("2019: $2.41"), unless that year ends a range or a list; a year in
 * parentheses just after it ("$2.41 (2019)"), or after "in", "for", "during" ("$2.41 in 2019"); years
 * listed in a sentence and as many values after them, or with "respectively", in order; otherwise the one
 * year its clause names.
 */
export function namedYear(text: string, a: number, b: number, values: readonly [number, number][], bounds: Bounds | null = null): number | null {
  const bd = bounds ?? new Bounds(text);
  let [s, e] = bd.around(bd.sentences, a, b);
  if (!bd.anyYear(s, e)) return null; // every way of giving a number a year names one in its sentence
  const before = text.slice(Math.max(0, a - 40), a);
  const m = before.includes(":") ? search(YEAR_BEFORE, before) : null;
  if (m) return search(LISTED, before.slice(0, m.index)) ? null : Number(m[1]);
  let after = matchAt(YEAR_AFTER, text, b);
  if (after && after.index + after[0].length - b <= 30) return Number(after[1]);
  after = matchAt(IN_YEAR, lower(text.slice(b, b + 100))); // its matches and look-ahead run under 100 characters
  if (after && after[0].length <= 30) return Number(after[1]);
  const found = bd.yearsIn(s, e);
  if (found.length >= 2) {
    const mine = values.filter(([x, y]) => s <= x && y <= e);
    const i = mine.findIndex(([x, y]) => x === a && y === b);
    if (i >= 0) {
      const listed = mine.length === found.length && found[found.length - 1]![0] + 4 <= mine[0]![0];
      if (listed || lower(text.slice(s, e)).includes("respectively")) {
        return mine.length === found.length ? found[i]![1] : null;
      }
    }
  }
  [s, e] = bd.around(bd.clauses, a, b);
  const years = new Set(bd.yearsIn(s, e).map(([, y]) => y));
  return years.size === 1 ? [...years][0]! : null;
}

// the base of a return ("$100 invested on January 3, 2015"): under the first year, never that year's figure
const BASES = new Set([100.0, 1000.0, 10000.0, 100000.0]);

export interface Misbound {
  /** the number's place in the answer */
  start: number;
  end: number;
  /** the year the answer gives it */
  year: number;
  /** the cell holding it, under another year */
  cell: Cell;
  /** the cell of the same row under `year`, if there is one */
  same: Cell | null;
}

/**
 * Numbers the answer gives a year that a table holding them puts under another year. `nums` are the places
 * and literals of the numbers found in a source, in the answer's order. A number that is a term of
 * arithmetic written out, or a bound ("less than $140 million"), is not read. The year the answer gives it
 * must head a column of the table, no cell under that year in any row may hold it, and the label of the row holding
 * it must share a word with the answer.
 */
// a word that sets one side of a sentence against the other: "$5 million in 2019, compared with 2018"
const COMPARES = re(String.raw`(?<![A-Za-z])(?:compared|from|prior|previous|preceding|than|versus|vs|over)(?![A-Za-z])`, "i");

// "from" opening a figure, or a date soon after ("from $9.2 million", "from the year ended 2016"), not a
// noun's ("income from sales")
const FROM_FIGURE = re(
  String.raw`[ \t]+(?:[-\u2212(]?[ \t]?[$\u20ac\u00a3]?[ \t]?[0-9]` + String.raw`|[^.;\n]{0,25}?(?<![0-9])(?:19|20)[0-9][0-9](?![0-9]))`,
);
const OPENS_AMOUNT = re(String.raw`[ \t]+[-\u2212(]?[ \t]?[$\u20ac\u00a3]?[ \t]?(?!(?:19|20)[0-9][0-9](?![0-9]))[0-9]`);
const SIDE_END = re(String.raw`,[ \t\n\r\f\v]`);

/** The year is written against the number itself: by a colon before it, in parentheses or after "in" just
 * after it, or by "respectively". */
function cued(text: string, a: number, b: number, bounds: Bounds): boolean {
  const before = text.slice(Math.max(0, a - 40), a);
  if (before.includes(":") && search(YEAR_BEFORE, before)) return true;
  let m = matchAt(YEAR_AFTER, text, b);
  if (m && m.index + m[0].length - b <= 30) return true;
  m = matchAt(IN_YEAR, lower(text.slice(b, b + 100)));
  if (m && m[0].length <= 30) return true;
  const [s, e] = bounds.around(bounds.sentences, a, b);
  return lower(text.slice(s, e)).includes("respectively");
}

/** In a sentence that compares, every writing of the number's year stands on the other side of a comparing
 * word ("$5 million in the third quarter, compared with $4 million in 2018"), and no cue ties the two. */
function across(text: string, a: number, b: number, year: number, bounds: Bounds): boolean {
  const [s, e] = bounds.around(bounds.sentences, a, b);
  const marks: [number, number][] = [];
  for (const m of finditer(COMPARES, text.slice(0, e), s)) {
    const end = m.index + m[0].length;
    if (m[0].toLowerCase() !== "from" || matchAt(FROM_FIGURE, text, end)) marks.push([m.index, end]);
  }
  if (marks.length === 0) return false;
  const ys = bounds.yearsIn(s, e).filter(([, y]) => y === year).map(([p]) => p);
  if (ys.length === 0 || !ys.every((p) => marks.some((m) => sides(text, a, b, p, m)))) return false;
  return !cued(text, a, b, bounds);
}

/** The comparing word at `m` stands between the number at `a:b` and the year at `p`. When it opens an
 * amount, a comma closes its side: "less than 600, specifically 610" sets nothing against 610. */
function sides(text: string, a: number, b: number, p: number, m: [number, number]): boolean {
  if (!(Math.min(a, p) < m[0] && m[0] < Math.max(b, p))) return false;
  return !(matchAt(OPENS_AMOUNT, text, m[1]) && search(SIDE_END, text.slice(0, Math.max(a, p)), m[1]));
}

export function misbound(text: string, nums: readonly [number, number, string][], sources: readonly [string, string][]): Misbound[] {
  const found = tables(sources);
  if (found.length === 0) return [];
  const places = nums.map(([a, b]) => [a, b] as [number, number]);
  const bounds = new Bounds(text);
  const named: [number, number, number, number][] = [];
  for (const [a, b, lit] of nums) {
    const year = namedYear(text, a, b, places, bounds);
    if (year === null || operand(text, a, b) || search(BOUND, lower(text.slice(Math.max(0, a - 20), a)))) continue;
    const v = valueOf(lit);
    if (v !== null && !BASES.has(v)) named.push([a, b, v, year]);
  }
  if (named.length === 0) return [];
  // read only when some number is given a year, and only rows holding one of those numbers
  const table = cells(
    found,
    null,
    named.map(([, , v]) => v),
  );
  if (table.length === 0) return [];
  const said = words(text);
  const out: Misbound[] = [];
  for (const [a, b, v, year] of named) {
    let hits = table.filter((c) => near(c.value, v));
    // under its year in some row: an ending balance is the next year's beginning
    if (hits.length === 0 || hits.some((c) => c.year === year)) continue;
    hits = hits.filter((c) => c.heads.has(year) && shares(c.words, said));
    if (hits.length === 0 || across(text, a, b, year, bounds)) continue;
    const c = hits[0]!;
    const same = table.find((d) => d.table === c.table && d.row === c.row && d.year === year) ?? null;
    out.push({ start: a, end: b, year, cell: c, same });
  }
  return out;
}

// -------------------------------------------------------------------------------------------- direction

const WORD = "[a-z]*";
const UP =
  `(?:increas${WORD}|rose|risen|rise[sn]?|grew|grow(?:n|s|th)?|gain${WORD}|climb${WORD}` +
  `|jump${WORD}|(?<![-A-Za-z0-9_])up(?![A-Za-z0-9_])|higher|improv${WORD})`;
const DOWN =
  `(?:decreas${WORD}|fell|fall(?:en|s)?|declin${WORD}|dropp?${WORD}|lower` +
  `|(?<![-A-Za-z0-9_])down(?![A-Za-z0-9_])|reduc${WORD}|shrank|shrunk|contract${WORD})`;
const DIR = re(String.raw`(?<![A-Za-z0-9_])(?:(?P<up>` + UP + ")|(?P<down>" + DOWN + "))");
const AMOUNT = String.raw`[-−(]?[ \t]?[$€£]?[ \t]?\(?[0-9][0-9,]*(?:\.[0-9]+)?\)?(?:[ \t]?(?:%|million|billion|thousand))?`;
const FROM_TO = re(
  String.raw`from(?<![A-Za-z0-9_]from)[ \t\n\r\f\v]+(?P<a>` + AMOUNT + ")" +
    String.raw`(?:[ \t\n\r\f\v]+(?:in|at|as of|for)[ \t\n\r\f\v]+[^,;.]{1,30}?)?[ \t\n\r\f\v]+to[ \t\n\r\f\v]+` +
    "(?P<b>" + AMOUNT + ")",
  "d",
); // prettier-ignore
const BARE_YEAR = re(String.raw`[ \t\n\r\f\v]*(?:19|20)[0-9][0-9][ \t\n\r\f\v]*`);
const RANGE = re(String.raw`(?<![A-Za-z0-9_])(?:rang[a-z]*|between|vary[a-z]*|varies)[ \t\n\r\f\v]*$`);

function signed(lit: string): number | null {
  const s = strip(lit, SP);
  const neg = s.startsWith("-") || s.startsWith("−") || (lit.includes("(") && lit.includes(")"));
  const figs = extractNumbers(lit.replaceAll("(", "").replaceAll(")", "").replaceAll("−", "-"));
  if (figs.length === 0) return null;
  const v = Math.abs(figs[0]!.value);
  return neg ? -v : v;
}

export interface Contradiction {
  /** the place of the second value, B */
  start: number;
  end: number;
  /** "decreased from 9.166 to 18.668" */
  words: string;
}

/**
 * Changes written with a direction word that goes the other way from the values: "decreased from $9.166
 * million in 2018 to $18.668 million in 2019". Years named as the values, negative amounts and ranges are
 * skipped.
 */
export function direction(text: string): Contradiction[] {
  const low = lower(text);
  if (!low.includes("from")) return [];
  const out: Contradiction[] = [];
  let marks: [number, number][] | null = null;
  for (const m of finditer(FROM_TO, low)) {
    const ga = m.groups!["a"]!;
    const gb = m.groups!["b"]!;
    const a = signed(ga);
    const b = signed(gb);
    if (a === null || b === null || a === b) continue;
    if (fullmatch(BARE_YEAR, ga) || fullmatch(BARE_YEAR, gb)) continue; // "from 2018 to 2019" names the years
    if (a < 0 || b < 0) continue; // "$(3,343) to $(2,085)": whether a smaller cost "decreased" is the reader's call
    if (search(RANGE, low.slice(Math.max(0, m.index - 20), m.index))) continue; // "ranging from 3 to 10 years"
    marks ??= clauseMarks(low);
    let s = 0;
    for (const [, me] of marks) if (me <= m.index && me > s) s = me;
    const ds = [...finditer(DIR, low.slice(0, m.index), s)];
    if (ds.length === 0) continue;
    const d = ds[ds.length - 1]!;
    if ((d.groups!["up"] !== undefined) !== b > a) {
      const [sa, ea] = m.indices!.groups!["a"]!;
      const [sb, eb] = m.indices!.groups!["b"]!;
      const said = text.slice(d.index, d.index + d[0].length);
      out.push({ start: sb, end: eb, words: `${said} from ${text.slice(sa, ea)} to ${text.slice(sb, eb)}` });
    }
  }
  return out;
}
