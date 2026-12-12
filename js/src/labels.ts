/**
 * A structured answer's fields against the labels a document prints: the mirror of figured/labels.py.
 *
 * A field's label is its name as a document would print it: split from snake_case or camelCase ("sub_total"
 * and "subTotal" both read as "subtotal"), its trailing type word dropped while another word stays
 * ("total_price" reads as "total", "invoice_number" as "invoice" with an optional "No." or "Number" after it).
 * It is found where it is the whole label of one line, followed on that line by a value of the field's type (an
 * amount, a number, a date or text, by the name), and printed so exactly once. `ground` reads it twice:
 *
 * - `omissions(answer, docs)` (`ground(..., { omissions: true })`): a null or blank field outside any list
 *   whose label the document prints with a value ("TOTAL 31,500" while `total` is null); and a list record's
 *   null field whose neighbours write theirs on their rows, while its own row writes a number none of its
 *   fields holds;
 * - `misbound(answer, texts)` (on by default): a field outside any list whose own label's line writes another
 *   value, while its value stands on another field's label line (`total` holding the number printed after
 *   "SUB_TOTAL").
 *
 * Positions are UTF-16 offsets inside, as everywhere inside `ground`; label patterns ignore ASCII case only,
 * and text is lowered by ASCII only, so Python and TypeScript read it alike.
 */

import { finditer, fullmatch, head as prefix, lstrip, matchAt, re, rstrip, strip } from "./py.ts";

const lower = (s: string): string => s.replace(/[A-Z]/g, (c) => c.toLowerCase());
const CAMEL = /(?<=[a-z0-9])(?=[A-Z])/g;
const NOT_WORD = /[^a-z0-9]+/;
const NOT_WORD_G = /[^a-z0-9]+/g;
const LETTERS = /^[a-z]+$/;

// a field's type, by the last of its words that names one; failing that, an amount when a word heads one
const TYPES: readonly (readonly [string, ReadonlySet<string>])[] = [
  ["amount", new Set(["price", "amount", "amt", "value", "total", "cost", "fee", "fees", "balance", "due", "paid"])],
  ["number", new Set(["cnt", "count", "qty", "quantity", "num", "number", "no", "units", "rate"])],
  ["date", new Set(["date", "dt"])],
];
const AMOUNT_HEADS: ReadonlySet<string> = new Set(["total", "subtotal", "tax", "service", "discount", "change", "cash", "balance", "due", "price"]);
// type words a label does without ("total_price" is printed "Total"), while another word stays
const DROPPABLE: ReadonlySet<string> = new Set(["price", "amt", "value", "num", "number", "no", "cnt", "count", "date", "dt", "amount"]);

type Name = readonly [words: readonly string[], label: readonly string[], kind: string, tword: string];
const NAMES = new Map<string, Name>();

/** A field name's words, its label's words, its type and the type word a label may print after it. */
function nameOf(key: string): Name {
  const hit = NAMES.get(key);
  if (hit !== undefined) return hit;
  const ws: string[] = [];
  for (const w of lower(key.replace(CAMEL, "_")).split(NOT_WORD)) {
    if (!w) continue;
    if (w === "total" && ws.length && ws[ws.length - 1] === "sub") ws[ws.length - 1] = "subtotal"; // "sub_total" is one word
    else ws.push(w);
  }
  const lab = ws.filter((w) => LETTERS.test(w) && w !== "box");
  while (lab.length > 1 && DROPPABLE.has(lab[lab.length - 1]!)) lab.pop();
  let kind = "";
  for (let i = ws.length - 1; i >= 0 && !kind; i--) for (const [t, s] of TYPES) if (!kind && s.has(ws[i]!)) kind = t;
  if (!kind) kind = ws.some((w) => AMOUNT_HEADS.has(w)) ? "amount" : "text";
  const last = ws.length ? ws[ws.length - 1]! : "";
  const out: Name = [ws, lab, kind, last && !lab.includes(last) ? last : ""];
  if (NAMES.size >= 4096) NAMES.clear();
  NAMES.set(key, out);
  return out;
}

/** A pattern for `word`, ASCII case ignored. */
function ci(word: string): string {
  let out = "";
  for (const c of word) out += c >= "a" && c <= "z" ? `[${c}${c.toUpperCase()}]` : c.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");
  return out;
}

// a section number before a label ("10.3", "(e)", "Section 4", "b.")
const SECTION = String.raw`(?:(?:${ci("section")}|${ci("article")})?[ \t]*[0-9]+(?:\.[0-9]+)*\.?[ \t]+|\([a-zA-Z0-9]{1,3}\)[ \t]+|[a-zA-Z]\.[ \t]+)?`;
const NUMBER_WORD = String.raw`(?:${ci("number")}[sS]?|${ci("no")}[sS]?\.?|${ci("num")}|#)`;
const PATTERNS = new Map<string, RegExp>();

/**
 * A line's label: at the line's start after a section number, or inside it after white space; its words joined
 * by nothing, a space, a hyphen, an underscore or a dot ("Sub-Total", "SUB_TOTAL"), and the type word after
 * them or not ("Invoice No."); then a separator and the rest of the line.
 */
function labelRe(label: readonly string[], tword: string): RegExp {
  const key = `${label.join(" ")}|${tword}`;
  let rx = PATTERNS.get(key);
  if (rx !== undefined) return rx;
  let body = label.map((w) => (w === "subtotal" ? String.raw`[sS][uU][bB][ \t\-._]?` + ci("total") : ci(w))).join(String.raw`[ \t\-_.]*`);
  if (tword) body += String.raw`(?:[ \t\-_.]*${tword === "number" || tword === "no" || tword === "num" ? NUMBER_WORD : ci(tword) + "[sS]?"})?`;
  rx = re(String.raw`(?:^[ \t]*${SECTION}|(?<=[ \t]))(?P<label>${body})[ \t]*(?P<sep>[:.=]|-[ \t])?[ \t]*(?P<rest>.*)$`);
  if (PATTERNS.size >= 4096) PATTERNS.clear();
  PATTERNS.set(key, rx);
  return rx;
}

const AMOUNT = re(String.raw`^[ \t]*(?:(?:rp|idr|usd|rm|s\$|us\$|eur|gbp)\.?[ \t]*|[$€£¥])?[ \t]*\(?-?[$]?[0-9][0-9.,]*\)?(?![0-9.,]*[ \t]*%)`, "i");
const DATE = re(
  String.raw`^[ \t]*(?:[0-9]{1,4}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ \t]+[0-9]{1,2}|[0-9]{1,2}[ \t\-]+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))`,
  "i",
);
const NUMBER = /^[ \t]*[0-9][0-9.,]*/;
const TEXT = /[A-Za-z0-9]{2}/;
const DIGIT = /[0-9]/;
const NEXT_LABEL = /[ \t]+[A-Za-z][A-Za-z_ ]{1,24}[ \t]*:/; // "... TOTAL : 9.50 Due Date: ..."
const PLACEHOLDER = re(String.raw`[ \t]*(?:[\-–—_*]|n/?a\b|none\b|nil\b)`, "i"); // "—", "N/A": no value
const WORDS = /[A-Za-z]+/g;
const ENDS_LABEL = /:[ \t\n\r\f\v]*$/;
const SPACE = /[ \t\n\r\f\v]+/g;
const QUOTE = 80; // characters of a label line an explanation quotes

/** A source as labels are read in it: its lines, where each starts, and its text ASCII lowercased. */
export class Doc {
  readonly raw: string;
  readonly lines: string[];
  readonly low: string;
  readonly starts: number[];
  /** whether `raw` has a surrogate pair, so that a UTF-16 offset is not a code point's */
  readonly wide: boolean;
  private readonly found = new Map<string, number | null>(); // a string's one line, when it is written exactly once
  constructor(raw: string) {
    this.raw = raw;
    this.lines = raw.split("\n");
    this.low = lower(raw);
    const starts = [0];
    for (let k = 0; k < this.lines.length - 1; k++) starts.push(starts[k]! + this.lines[k]!.length + 1);
    this.starts = starts;
    this.wide = /[\uD800-\uDFFF]/.test(raw);
  }

  /** The line `s` (lowercased) stands on, when the text writes it exactly once. */
  once(s: string): number | null {
    const hit = this.found.get(s);
    if (hit !== undefined) return hit;
    const at = this.low.indexOf(s);
    const row = at >= 0 && this.low.indexOf(s, at + 1) < 0 ? lineAt(this.starts, at) : null;
    this.found.set(s, row);
    return row;
  }

  /** A UTF-16 offset as a code point's. */
  point(at: number): number {
    if (!this.wide) return at;
    let n = 0;
    for (const _ of this.raw.slice(0, at)) n++;
    return n;
  }
}

// the last 64 sources read
const DOCS = new Map<string, Doc>();

export function doc(raw: string): Doc {
  const hit = DOCS.get(raw);
  if (hit !== undefined) {
    DOCS.delete(raw);
    DOCS.set(raw, hit);
    return hit;
  }
  const got = new Doc(raw);
  if (DOCS.size >= 64) DOCS.delete(DOCS.keys().next().value!);
  DOCS.set(raw, got);
  return got;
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

export interface Label {
  /** the label's line */
  line: number;
  /** the label as printed ("SUB_TOTAL") */
  label: string;
  /** what follows it on its line, up to the next label (or the next line, after a bare "Label:") */
  value: string;
  /** where the label starts in the text (its line's section number with it), as a UTF-16 offset */
  start: number;
  /** where its value ends */
  end: number;
}

const NONE: ReadonlySet<string> = new Set();

/**
 * The one line of `d` whose label is `key`'s, followed by a value of its type. A label inside a line needs ":"
 * after it; a hit right after the first word of another field's label (`others`) is that field's ("Due Date"
 * is not `date`); a label printed twice is no label.
 */
export function find(d: Doc, key: string, others: ReadonlySet<string> = NONE): Label | null {
  const [, lab, kind, tword] = nameOf(key);
  if (!lab.length) return null;
  const pat = labelRe(lab, tword);
  const needle = lab[0] === "subtotal" ? "sub" : lab[0]!; // every match holds it: lines without it are skipped
  const { low, starts, lines } = d;
  let hit: Label | null = null;
  let at = low.indexOf(needle);
  while (at >= 0) {
    const i = lineAt(starts, at);
    at = i + 1 < starts.length ? low.indexOf(needle, starts[i + 1]!) : -1;
    const line = lines[i]!;
    const m = pat.exec(line);
    if (m === null) continue;
    const full = m.groups!.rest!;
    let rest = full;
    const sep = m.groups!.sep;
    const head = line.slice(0, m.index);
    const before = head.match(WORDS);
    if (before && others.has(lower(before[before.length - 1]!))) continue;
    let start = line.length - lstrip(line).length;
    if (m.index > 0 && strip(head)) {
      if (sep !== ":") continue; // a label inside a line must be followed by ":"
      const cut = NEXT_LABEL.exec(rest);
      if (cut) rest = rest.slice(0, cut.index);
      start = m.index;
    }
    let nxt = false;
    if (!strip(rest) && i + 1 < lines.length && sep && kind !== "text") {
      if (prefix(lines[i + 1]!, 40).includes(":")) continue; // the next line is another label ("Agency:" then "Product:"): a blank form
      rest = lines[i + 1]!;
      nxt = true;
    }
    if (matchAt(PLACEHOLDER, rest) || !typed(kind, rest, lab, sep)) continue;
    if (hit !== null) return null; // a label printed twice (a heading and a column): not plain
    const restAt = m.index + m[0].length - full.length;
    const end = nxt ? starts[i + 1]! + rstrip(rest).length : starts[i]! + restAt + rstrip(rest).length;
    hit = { line: i, label: m.groups!.label!, value: rest, start: starts[i]! + start, end };
  }
  return hit;
}

function codePoints(s: string): number {
  let n = 0;
  for (const _ of s) n++;
  return n;
}

/**
 * `rest` starts with a value of the field's type: an amount ending the line or followed by little ("TOTAL
 * 31,500", "Total: $5.00 USD"), a number, a date, or text after ":" (or after a label of two words).
 */
function typed(kind: string, rest: string, lab: readonly string[], sep: string | undefined): boolean {
  if (kind === "amount") return matchAt(AMOUNT, rest) !== null && DIGIT.test(prefix(rest, 24)) && codePoints(strip(rest)) <= 30;
  if (kind === "number") return NUMBER.test(rest) && codePoints(strip(rest)) <= 20;
  if (kind === "date") return matchAt(DATE, rest) !== null;
  return sep !== undefined && (lab.length >= 2 || sep === ":") && TEXT.test(rest);
}

/** The text between `start` and `end` (UTF-16 offsets), its white space runs one space, cut at `QUOTE` characters. */
export function quote(d: Doc, start: number, end: number): string {
  const text = d.raw.slice(start, end).replace(SPACE, " ").replace(/^ +| +$/g, "");
  return codePoints(text) <= QUOTE ? text : prefix(text, QUOTE) + "…";
}

// ---------------------------------------------------------------------------------------------- numbers
const FIG = /(?<![0-9])[0-9]{1,3}(?:[,.][0-9]{3})+(?:\.[0-9]{1,2})?(?![0-9])|(?<![0-9.,])[0-9]+(?:\.[0-9]+)?/;
const DOT_THOUSANDS = /-?[0-9]{1,3}(?:\.[0-9]{3})+/; // "75.000": Indonesian thousands
const PLAIN = /-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|-?[0-9]+(?:\.[0-9]+)?/;
const DIGITS = /[0-9]+/g;

/** A field's value as a number: a JSON number, or a string that is one ("75.000", "Rp 12,500", "$5"). */
function numval(v: unknown): number | null {
  if (typeof v === "number") return v;
  if (typeof v === "string") {
    const s = strip(strip(v).replaceAll("Rp", "").replaceAll("$", ""));
    if (fullmatch(DOT_THOUSANDS, s)) return Number(s.replaceAll(".", ""));
    if (fullmatch(PLAIN, s)) return Number(s.replaceAll(",", ""));
  }
  return null;
}

function lineNumbers(line: string): number[] {
  const out: number[] = [];
  for (const m of finditer(FIG, line)) {
    const x = numval(m[0]);
    if (x !== null) out.push(x);
  }
  return out;
}

// -------------------------------------------------------------------------------------------- omissions
export interface Omission {
  path: string;
  /** null, or the blank string */
  value: string | null;
  /** "label" or "sibling" */
  how: string;
  /** the index of the source in `docs` */
  source: number;
  /** the label (or the record's row) in that source, as UTF-16 offsets */
  start: number;
  end: number;
}

function isPlain(x: unknown): x is Record<string, unknown> {
  if (typeof x !== "object" || x === null) return false;
  const proto = Object.getPrototypeOf(x) as unknown;
  return proto === Object.prototype || proto === null;
}

/**
 * The null or blank fields of `answer` that a source plainly writes a value for, in the answer's order: a field
 * outside any list by its label (`find`); a list record's field by its neighbours (`sibling`). The first source
 * that writes one is named.
 */
export function omissions(answer: unknown, docs: readonly Doc[]): Omission[] {
  const out: Omission[] = [];
  for (const [path, value, parent, key, lst, j] of blanks(answer)) {
    for (const [k, d] of docs.entries()) {
      if (lst === null) {
        const hit = find(d, key, firsts(parent, key));
        if (hit !== null) {
          out.push({ path, value, how: "label", source: k, start: hit.start, end: hit.end });
          break;
        }
      } else {
        const row = sibling(lst, j, key, d);
        if (row !== null) {
          const line = d.lines[row]!;
          const start = d.starts[row]! + line.length - lstrip(line).length;
          out.push({ path, value, how: "sibling", source: k, start, end: d.starts[row]! + rstrip(line).length });
          break;
        }
      }
    }
  }
  return out;
}

type Blank = [path: string, value: string | null, parent: Record<string, unknown>, key: string, list: readonly unknown[] | null, index: number];

/**
 * (path, value, parent, key, list, index) for each null or blank field of a JSON value; `list` and `index` are
 * the list and place of a record the field is directly in, else null and -1.
 */
function blanks(x: unknown, path = "", lst: readonly unknown[] | null = null, j = -1): Blank[] {
  const out: Blank[] = [];
  if (isPlain(x)) {
    for (const [k, v] of Object.entries(x)) {
      const p = path ? `${path}.${k}` : k;
      if (v === null || v === undefined || (typeof v === "string" && !strip(v, " \t\n\r\f\v"))) out.push([p, typeof v === "string" ? v : null, x, k, lst, j]);
      else if (isPlain(v) || Array.isArray(v)) out.push(...blanks(v, p));
    }
  } else if (Array.isArray(x)) {
    x.forEach((v, i) => {
      if (isPlain(v) || Array.isArray(v)) out.push(...blanks(v, `${path}[${i}]`, isPlain(v) ? x : null, i));
    });
  }
  return out;
}

/** The first word of the labels of `key`'s sibling fields, but for words of its own name. */
function firsts(parent: Record<string, unknown>, key: string): Set<string> {
  const own = nameOf(key)[0];
  const out = new Set<string>();
  for (const k of Object.keys(parent)) {
    if (k === key) continue;
    const lab = nameOf(k)[1];
    if (lab.length && !own.includes(lab[0]!)) out.add(lab[0]!);
  }
  return out;
}

/** A record's row: the one line its strings of 4 characters or more, each written once in the document, share. */
function rowOf(rec: Record<string, unknown>, d: Doc): number | null {
  const rows = new Set<number>();
  for (const v of Object.values(rec)) {
    if (typeof v !== "string" || v.includes("\n")) continue;
    const s = strip(v);
    if (codePoints(s) < 4) continue;
    const row = d.once(lower(s));
    if (row !== null) rows.add(row);
  }
  return rows.size === 1 ? rows.values().next().value! : null;
}

function field(r: unknown, key: string): unknown {
  return isPlain(r) && Object.hasOwn(r, key) ? r[key] : undefined;
}

/**
 * The row of `lst[j]`, whose `key` is empty, when at least 3 of the 12 records around it hold a number in
 * `key`, 2/3 of those with a row write it there, and its own row writes a number of 10 or more that none of its
 * fields holds.
 */
function sibling(lst: readonly unknown[], j: number, key: string, d: Doc): number | null {
  const near = [...lst.slice(Math.max(0, j - 6), j), ...lst.slice(j + 1, j + 7)];
  const have: [Record<string, unknown>, number][] = [];
  for (const r of near) {
    const x = numval(field(r, key));
    if (x !== null) have.push([r as Record<string, unknown>, x]);
  }
  if (have.length < 3 || have.length < 0.6 * near.length) return null;
  let onRow = 0;
  let rowed = 0;
  for (const [r, x] of have) {
    const row = rowOf(r, d);
    if (row === null) continue;
    rowed++;
    if (lineNumbers(d.lines[row]!).some((y) => Math.abs(y - x) < 1e-9)) onRow++;
  }
  if (rowed < 3 || onRow < (2 / 3) * rowed) return null;
  const rec = lst[j] as Record<string, unknown>;
  const row = rowOf(rec, d);
  if (row === null) return null;
  const held = new Set<number>();
  for (const v of Object.values(rec)) {
    const x = numval(v);
    if (x !== null) held.add(x);
  }
  for (const v of Object.values(rec)) if (typeof v === "string") for (const t of v.match(DIGITS) ?? []) held.add(Number(t));
  return lineNumbers(d.lines[row]!).some((x) => !held.has(x) && x >= 10) ? row : null;
}

// --------------------------------------------------------------------------------------------- misbound
type Scalar = [path: string, key: string, value: number | string];

/** (path, key, value) for each number and non-blank string of a JSON value outside any list. */
function scalars(x: unknown, path = ""): Scalar[] {
  const out: Scalar[] = [];
  if (isPlain(x)) {
    for (const [k, v] of Object.entries(x)) {
      const p = path ? `${path}.${k}` : k;
      if (isPlain(v)) out.push(...scalars(v, p));
      else if (typeof v === "number" || (typeof v === "string" && strip(v))) out.push([p, k, v]);
    }
  }
  return out;
}

function flat(s: string): string {
  return lower(s).replace(NOT_WORD_G, "");
}

/** `text` writes `v`: a number among its figures, or a string's letters and digits in its own. */
function on(v: number | string, text: string): boolean {
  if (typeof v === "number") return lineNumbers(text).some((y) => Math.abs(Math.abs(y) - Math.abs(v)) <= 0.011);
  const f = flat(v);
  return f !== "" && flat(text).includes(f);
}

/**
 * For each field outside any list whose own label's line writes another value, while its value stands on the
 * label line of another field of the answer: [its value, the other label, its own label], the labels as
 * printed. The first source that shows it is read.
 */
export function misbound(answer: unknown, texts: readonly string[]): Map<string, [number | string, string, string]> {
  const out = new Map<string, [number | string, string, string]>();
  const sc = scalars(answer);
  if (sc.length < 2) return out;
  const keys = [...new Set(sc.map(([, k]) => k))];
  const firstOf = new Map<string, Set<string>>();
  for (const k of keys) {
    const own = nameOf(k)[0];
    const s = new Set<string>();
    for (const o of keys) {
      if (o === k) continue;
      const lab = nameOf(o)[1];
      if (lab.length && !own.includes(lab[0]!)) s.add(lab[0]!);
    }
    firstOf.set(k, s);
  }
  for (const raw of texts) {
    const d = doc(raw);
    const labels = new Map<string, Label>();
    const values = new Map<string, string>();
    for (const k of keys) {
      const h = find(d, k, firstOf.get(k)!);
      if (h === null) continue;
      labels.set(k, h);
      values.set(k, ENDS_LABEL.test(h.value) && h.line + 1 < d.lines.length ? h.value + " " + d.lines[h.line + 1]! : h.value);
    }
    if (values.size < 2) continue;
    const hits = sc.filter(([, k]) => values.has(k));
    for (const [p, k, v] of sc) {
      if (out.has(p) || !values.has(k) || on(v, values.get(k)!)) continue;
      const other = hits.find(([q, o]) => q !== p && values.get(o) !== values.get(k) && on(v, values.get(o)!));
      if (other !== undefined) out.set(p, [v, labels.get(other[1])!.label, labels.get(k)!.label]);
    }
  }
  return out;
}
