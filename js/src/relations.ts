/**
 * `ground(extraction, sources, { consistency: true })`: relations among a structured answer's own numbers that the
 * document keeps. The same rules as figured/relations.py.
 *
 * A field can hold a number the document writes and still be wrong: a receipt line's price taken from the next
 * line, a subtotal copied into the total. Each value is sourced, so no check of values alone sees it. What does see
 * it is arithmetic the field names imply, when the document's own numbers keep it and the extraction's do not:
 * `items_sum` (a top-level list's line amounts sum to the subtotal or the total, less or plus its charges and
 * discount), `charges` (subtotal + tax + service - discount = total), `line` (quantity × unit price = line amount)
 * and `percent` (a list's percentages sum to 100). A failed relation is flagged only when one of its fields, changed
 * to a number the document prints after that field's label or on its record's row, makes it hold: a `relation`
 * check at that field's path, `inconsistent`. A failed relation the document does not vouch for, and a start date
 * after its end, are `relation_note` findings at severity "info".
 */

import { Finding, ValueCheck } from "./agents/monitor.ts";
import type { GroundReport } from "./ground.ts";
import { escape, finditer, fullmatch, head, isNumber, matchAt, num, re, search, str, strip } from "./py.ts";

// ------------------------------------------------------------------------------------------------- numbers
const THOUSANDS_DOT = re(String.raw`-?[0-9]{1,3}(?:\.[0-9]{3})+`); // "75.000": Indonesian thousands
const PLAIN = re(String.raw`-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|-?[0-9]+(?:\.[0-9]+)?`);
const FIG = re(String.raw`(?<![0-9])[0-9]{1,3}(?:[,.][0-9]{3})+(?:\.[0-9]{1,2})?(?![0-9])|(?<![0-9.,])[0-9]+(?:\.[0-9]+)?`);
const CENT = 0.005; // a number the document writes: to half a cent

/**
 * A field's value as a number: a JSON number, or a string of one ("24,000", "Rp 24.000", "$5.00"); one in
 * parentheses is negative, as an accountant writes it ("(12,700)", or "12,700)" with its first one lost).
 */
function numberOf(v: unknown): number | null {
  if (isNumber(v)) return num(v);
  if (typeof v === "string") {
    let s = strip(strip(v).replaceAll("Rp", "").replaceAll("$", ""));
    const sign = s.startsWith("(") || s.endsWith(")") ? -1 : 1;
    if (sign < 0) s = strip(s.slice(s.startsWith("(") ? 1 : 0, s.endsWith(")") ? -1 : undefined));
    if (fullmatch(THOUSANDS_DOT, s)) return sign * Number(s.replaceAll(".", ""));
    if (fullmatch(PLAIN, s)) return sign * Number(s.replaceAll(",", ""));
  }
  return null;
}

/** The numbers a line writes, with each as written; "75.000" is 75000, as on a receipt. */
function figures(line: string): [number, string][] {
  const out: [number, string][] = [];
  for (const m of finditer(FIG, line)) {
    const v = numberOf(m[0]);
    if (v !== null) out.push([v, m[0]]);
  }
  return out;
}

/** `a` is `b` read with its thousands separator taken for a decimal point, or the other way round. */
function sameFigure(a: number, b: number): boolean {
  return [1000, 0.001].some((f) => Math.abs(Math.abs(a) * f - Math.abs(b)) <= 0.011 * Math.max(1, f));
}

// -------------------------------------------------------------------------------------------- field names
const LINE_AMT: ReadonlySet<string> = new Set(["price", "amount", "sub_amount", "line_total", "extended_price", "ext_price", "item_total", "line_amount", "total", "total_price", "amount_due", "net_amount", "extended_amount"]);
const QTY: ReadonlySet<string> = new Set(["qty", "quantity", "cnt", "count", "units", "quantity_ordered", "number_of_units"]);
const UNIT: ReadonlySet<string> = new Set(["unit_price", "unitprice", "price_each", "unit_cost", "rate", "unit_rate"]);
const SUBTOTAL = re(String.raw`^(sub_?total(_price|_amount)?|subtotal)$`);
// the total is the first of these present: "total" before "amount_due"
const TOTAL_ORDER = ["total_price", "total", "grand_total", "total_amount", "invoice_total", "gross_amount", "total_due", "amount_due", "balance_due", "schedule_total", "total_paid"];
const TAX = re(String.raw`^(tax|tax_price|tax_amount|vat|gst|sales_tax|tax_total)$`);
const SERVICE = re(String.raw`^(service|service_price|service_charge|othersvc_price)$`);
const DISCOUNT = re(String.raw`^(discount|discount_price|discount_amount)$`);
const PERCENT = /percent|pct/;
const DATE_PAIRS: [string, string][] = [["start", "end"], ["from", "to"], ["begin", "end"], ["beginning", "ending"]];

type Rec = Record<string, unknown>;
/** [path, number, value as given, its record] */
type Part = [string, number, unknown, Rec | null];
interface Relation {
  rule: "charges" | "items_sum" | "line" | "percent";
  parts: Part[];
  /** a linear relation's alternatives: one coefficient per part (it holds when one sums to 0), and what it says */
  alts: [number[], string][];
  what: string;
  not: string;
}

function isPlain(x: unknown): x is Rec {
  if (typeof x !== "object" || x === null) return false;
  const proto = Object.getPrototypeOf(x) as unknown;
  return proto === Object.prototype || proto === null;
}

/** The numbers outside any list, by their key, with their paths (the first of a key kept). */
function scalars(o: unknown, p = "", out: Map<string, Part> = new Map()): Map<string, Part> {
  if (isPlain(o)) {
    for (const [k, v] of Object.entries(o)) {
      const q = p ? `${p}.${k}` : k;
      if (isPlain(v)) scalars(v, q, out);
      else if (!Array.isArray(v)) {
        const x = numberOf(v);
        if (x !== null && !out.has(k)) out.set(k, [q, x, v, null]);
      }
    }
  }
  return out;
}

/** Each list of records (a non-empty list of objects only), with its path. */
function lists(o: unknown, p = ""): [string, Rec[]][] {
  const out: [string, Rec[]][] = [];
  if (isPlain(o)) for (const [k, v] of Object.entries(o)) out.push(...lists(v, p ? `${p}.${k}` : k));
  else if (Array.isArray(o)) {
    if (o.length && o.every(isPlain)) out.push([p, o as Rec[]]);
    o.forEach((v, i) => out.push(...lists(v, `${p}[${i}]`)));
  }
  return out;
}

function keyOf(path: string): string {
  return path.slice(path.lastIndexOf(".") + 1);
}

/** The relations the field names imply. */
function relationsOf(answer: unknown): Relation[] {
  const out: Relation[] = [];
  const sc = scalars(answer);
  const find = (rx: RegExp): Part | null => {
    const got = [...sc].filter(([k]) => search(rx, k) !== null).map(([, v]) => v);
    return got.length === 1 ? got[0]! : null;
  };
  const sub = find(SUBTOTAL);
  const totKey = TOTAL_ORDER.find((k) => sc.has(k));
  const tot = totKey === undefined ? null : sc.get(totKey)!;
  const tax = find(TAX);
  const svc = find(SERVICE);
  let disc = find(DISCOUNT);
  if (disc !== null) disc = [disc[0], Math.abs(disc[1]), disc[2], null];
  const extras = [tax, svc].filter((x): x is Part => x !== null);
  if (sub !== null && tot !== null && extras.length) {
    const parts = [sub, ...extras, ...(disc ? [disc] : []), tot];
    const co = [...Array<number>(1 + extras.length).fill(1), ...(disc ? [-1] : []), -1];
    const lhs = [sub, ...extras].map((x) => keyOf(x[0])).join(" + ") + (disc ? ` - ${keyOf(disc[0])}` : "");
    const what = `${lhs} = ${keyOf(tot[0])}`;
    out.push({ rule: "charges", parts, alts: [[co, what]], what, not: `${lhs} is not ${keyOf(tot[0])}` });
  }
  for (const [lp, items] of lists(answer)) {
    // a top-level list, not a line's sub-items
    if ((sub || tot) && !lp.includes("[") && !lp.includes(".")) out.push(...itemsSum(lp, items, sub, tot, tax, svc, disc));
    items.forEach((r, i) => {
      const first = (ok: (k: string) => boolean): [string, number] | null => {
        for (const k of Object.keys(r)) {
          if (!ok(k)) continue;
          const x = numberOf(r[k]);
          if (x !== null) return [k, x];
        }
        return null;
      };
      const q = first((k) => QTY.has(k));
      const u = first((k) => UNIT.has(k));
      const a = first((k) => LINE_AMT.has(k) && !UNIT.has(k));
      if (q && u && a && q[1]) {
        out.push({
          rule: "line",
          parts: [q, u, a].map(([k, x]): Part => [`${lp}[${i}].${k}`, x, r[k], r]),
          alts: [],
          what: `${q[0]} × ${u[0]} = ${a[0]}`,
          not: `${lp}[${i}]: ${q[0]} × ${u[0]} is not ${a[0]}`,
        });
      }
    });
    const seen: string[] = [];
    for (const r of items) for (const k of Object.keys(r)) if (PERCENT.test(k) && !seen.includes(k)) seen.push(k);
    for (const k of seen) {
      const vals = items.map((r) => numberOf(r[k]));
      if (items.length >= 3 && vals.every((v) => v !== null)) {
        out.push({ rule: "percent", parts: items.map((r, i): Part => [`${lp}[${i}].${k}`, vals[i]!, r[k], r]), alts: [], what: "", not: `the ${items.length} ${k} values of ${lp} do not sum to 100` });
      }
    }
  }
  return out;
}

/** `items_sum` for a top-level list: its line amounts, in the field most of its records give a number. */
function itemsSum(lp: string, items: Rec[], sub: Part | null, tot: Part | null, tax: Part | null, svc: Part | null, disc: Part | null): Relation[] {
  const count = new Map<string, number>();
  for (const r of items) for (const k of Object.keys(r)) if (LINE_AMT.has(k) && numberOf(r[k]) !== null) count.set(k, (count.get(k) ?? 0) + 1);
  if (!count.size) return [];
  let k = "";
  let best = -1;
  for (const [x, c] of count) {
    if (c > best || (c === best && x > k)) {
      k = x;
      best = c;
    }
  }
  const vals = items.map((r) => numberOf(r[k]));
  if (items.length < 2 || vals.some((v) => v === null) || items.some((r) => Object.values(r).some((x) => Array.isArray(x)))) return [];
  const parts: Part[] = items.map((r, i) => [`${lp}[${i}].${k}`, vals[i]!, r[k], r]);
  const n = parts.length;
  const idx = new Map<string, number>();
  for (const [name, x] of [["sub", sub], ["tax", tax], ["svc", svc], ["disc", disc], ["tot", tot]] as const) {
    if (x !== null) {
      idx.set(name, parts.length);
      parts.push(x);
    }
  }
  const names = new Map([...idx].map(([name, i]) => [name, keyOf(parts[i]![0])]));
  const charges = ["tax", "svc"].filter((x) => idx.has(x)).map((x) => names.get(x)).join(" and ");
  const alts: [number[], string][] = [];
  const alt = (to: string, c: Record<string, number>): void => {
    if (!Object.keys(c).every((name) => idx.has(name))) return;
    const v = [...Array<number>(n).fill(1), ...Array<number>(parts.length - n).fill(0)];
    for (const [name, cf] of Object.entries(c)) v[idx.get(name)!] = cf;
    alts.push([v, to]);
  };
  alt(names.get("sub") ?? "", { sub: -1 });
  alt(`${names.get("sub")} less ${names.get("disc")}`, { sub: -1, disc: 1 });
  alt(names.get("tot") ?? "", { tot: -1 });
  if (charges) {
    const on: Record<string, number> = {};
    for (const x of ["tax", "svc"]) if (idx.has(x)) on[x] = 1;
    alt(`${names.get("tot")} less ${charges}`, { tot: -1, ...on });
    if (disc) alt(`${names.get("tot")} less ${charges}, plus ${names.get("disc")}`, { tot: -1, disc: -1, ...on });
  }
  const lead = `the ${n} ${k} values of ${lp}`;
  return [{ rule: "items_sum", parts, alts: alts.map(([co, to]) => [co, `${lead} sum to ${to}`]), what: "", not: `${lead} do not sum to ${names.get(idx.has("sub") ? "sub" : "tot")}` }];
}

// -------------------------------------------------------------------------------------------- the checks
function total(co: readonly number[], vals: readonly number[]): number {
  let t = 0;
  for (let i = 0; i < co.length; i++) t += co[i]! * vals[i]!;
  return t;
}

function tolOf(vals: readonly number[]): number {
  let big = 0;
  for (const v of vals) big = Math.max(big, Math.abs(v));
  return Math.max(0.011, 0.0005 * big);
}

function close(a: number, b: number): boolean {
  return Math.abs(a - b) <= Math.max(0.011, 0.0005 * Math.max(Math.abs(a), Math.abs(b)));
}

/**
 * Whether the relation holds; not `strict`, charges hold within 1%, or with a total below the sum and no discount
 * field (a discount the extraction did not name).
 */
function holds(rel: Relation, vals: readonly number[], strict: boolean): boolean {
  if (rel.rule === "line") return close(vals[0]! * vals[1]!, vals[2]!);
  if (rel.rule === "percent") {
    let s = 0;
    for (const v of vals) s += v;
    return !(90 < s && s < 110 && Math.abs(s - 100) > 1.5);
  }
  const t = tolOf(vals);
  if (rel.alts.some(([co]) => Math.abs(total(co, vals)) <= t)) return true;
  if (rel.rule === "charges" && !strict) {
    const co = rel.alts[0]![0];
    const last = vals[vals.length - 1]!;
    const want = -total(co.slice(0, -1), vals.slice(0, -1));
    return Math.abs(want - last) <= 0.01 * Math.abs(last) || (last < want && !co.slice(0, -1).some((c) => c < 0));
  }
  return false;
}

function writes(doc: readonly number[], y: number): boolean {
  const want = Math.abs(y) - CENT;
  let lo = 0;
  let hi = doc.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (doc[mid]! < want) lo = mid + 1;
    else hi = mid;
  }
  return lo < doc.length && doc[lo]! <= Math.abs(y) + CENT;
}

/**
 * Each [part, value, what then holds] where changing that one part to a number the document writes (not the same
 * figure with its separator read the other way) makes the relation hold.
 */
function repairs(rel: Relation, vals: readonly number[], doc: readonly number[]): [number, number, string][] {
  const out: [number, number, string][] = [];
  if (rel.rule === "line") {
    const [q, u, a] = vals as [number, number, number];
    const tries: [number, number | null][] = [
      [0, u ? a / u : null],
      [1, q ? a / q : null],
      [2, q * u],
    ];
    for (const [k, y] of tries) if (y !== null && Math.abs(y - vals[k]!) > 1e-9 && writes(doc, y) && !sameFigure(y, vals[k]!)) out.push([k, y, rel.what]);
    return out;
  }
  for (const [co, what] of rel.alts) {
    const t = total(co, vals);
    co.forEach((c, k) => {
      if (!c) return;
      const y = vals[k]! - t / c;
      if (Math.abs(y - vals[k]!) > 1e-9 && writes(doc, y) && !sameFigure(y, vals[k]!)) out.push([k, y, what]);
    });
  }
  return out;
}

// ------------------------------------------------- a number on its field's label line or its record's row
const CAMEL = /(?<=[a-z0-9])(?=[A-Z])/g;
const TYPE_WORDS: [string, ReadonlySet<string>][] = [
  ["amount", new Set(["price", "amount", "amt", "value", "total", "cost", "fee", "fees", "balance", "due", "paid"])],
  ["number", new Set(["cnt", "count", "qty", "quantity", "num", "number", "no", "units", "rate"])],
  ["date", new Set(["date", "dt"])],
];
const AMOUNT_HEADS: ReadonlySet<string> = new Set(["total", "subtotal", "tax", "service", "discount", "change", "cash", "balance", "due", "price"]);
const DROPPABLE: ReadonlySet<string> = new Set(["price", "amt", "value", "num", "number", "no", "cnt", "count", "date", "dt", "amount"]);
const AMOUNT = re(String.raw`[ \t]*(?:(?:rp|idr|usd|rm|s\$|us\$|eur|gbp)\.?[ \t]*|[$€£¥])?[ \t]*\(?-?[$]?[0-9][0-9.,]*\)?(?![0-9.,]*[ \t]*%)`, "i");
const DATE = re(
  String.raw`[ \t]*(?:[0-9]{1,4}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ \t]+[0-9]{1,2}|[0-9]{1,2}[ \t\-]+` +
    String.raw`(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))`,
  "i",
);
const NUMBER = re(String.raw`[ \t]*[0-9][0-9.,]*`);
const SECTION = String.raw`(?:(?:section|article)?[ \t]*[0-9]+(?:\.[0-9]+)*\.?[ \t]+|\([a-z0-9]{1,3}\)[ \t]+|[a-z]\.[ \t]+)?`;
const NEXT_LABEL = re(String.raw`[ \t]+[A-Za-z][A-Za-z_ ]{1,24}[ \t]*:`);
const PLACEHOLDER = re(String.raw`[ \t]*(?:[\-–—_*]|n/?a\b|none\b|nil\b)`, "i");
const TWO = /[A-Za-z0-9]{2}/;
const DIGIT = /[0-9]/;
const ENDS_COLON = re(String.raw`:\s*$`);
const ALPHA = /^[a-z]+$/;

/** A key's words ("subTotal", "sub_total" and "subtotal" all read as "subtotal"). */
function words(name: string): string[] {
  const out: string[] = [];
  for (const w of name.replace(CAMEL, "_").toLowerCase().split(/[^a-z0-9]+/)) {
    if (!w) continue;
    if (w === "total" && out.length && out[out.length - 1] === "sub") out[out.length - 1] = "subtotal";
    else out.push(w);
  }
  return out;
}

function kindOf(ws: readonly string[]): string {
  for (let i = ws.length - 1; i >= 0; i--) for (const [t, s] of TYPE_WORDS) if (s.has(ws[i]!)) return t;
  return ws.some((w) => AMOUNT_HEADS.has(w)) ? "amount" : "text";
}

const LABELS = new Map<string, RegExp>(); // (the last 1024)

/**
 * A field's label at the start of a line (after a section number) or after white space inside one, its words
 * joined by nothing, a space, a hyphen, an underscore or a dot, the dropped type word optional.
 */
function labelRe(label: readonly string[], tword: string): RegExp {
  const key = `${label.join(" ")}|${tword}`;
  let rx = LABELS.get(key);
  if (rx === undefined) {
    const body = label.map((w) => (w === "subtotal" ? String.raw`sub[ \t\-._]?total` : escape(w))).join(String.raw`[ \t\-_.]*`);
    const alt = ["number", "no", "num"].includes(tword) ? String.raw`(?:numbers?|nos?\.?|num|#)` : `${escape(tword)}s?`;
    const opt = tword ? String.raw`(?:[ \t\-_.]*` + alt + ")?" : "";
    rx = re(String.raw`(?:^[ \t]*` + SECTION + String.raw`|(?<=[ \t]))` + body + opt + String.raw`[ \t]*(?P<sep>[:.=]|-[ \t])?[ \t]*(?P<rest>.*)$`, "i");
    if (LABELS.size >= 1024) LABELS.delete(LABELS.keys().next().value!);
    LABELS.set(key, rx);
  }
  return rx;
}

function points(s: string): number {
  let n = 0;
  for (const _ of s) n++;
  return n;
}

/**
 * What follows a field's label on the one line that prints it with a value of the field's type (and the next line,
 * when the label ends its line with ":"); null when no line, or more than one, does.
 */
function labelValue(key: string, lines: readonly string[]): string | null {
  const ws = words(key);
  let lab = ws.filter((w) => ALPHA.test(w) && w !== "box");
  while (lab.length > 1 && DROPPABLE.has(lab[lab.length - 1]!)) lab = lab.slice(0, -1);
  if (!lab.length) return null;
  const t = kindOf(ws);
  const last = ws[ws.length - 1]!;
  const pat = labelRe(lab, lab.includes(last) ? "" : last);
  const hits: [number, string][] = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]!;
    const m = search(pat, line);
    if (!m) continue;
    let rest = m.groups!.rest!;
    const sep = m.groups!.sep;
    if (m.index > 0 && strip(line.slice(0, m.index))) {
      if (sep !== ":") continue; // a label inside a line must be followed by ":"
      const cut = search(NEXT_LABEL, rest);
      if (cut) rest = rest.slice(0, cut.index);
    }
    if (!strip(rest) && i + 1 < lines.length && sep && t !== "text") {
      if (head(lines[i + 1]!, 40).includes(":")) continue; // the next line is another label: a blank form
      rest = lines[i + 1]!;
    }
    if (matchAt(PLACEHOLDER, rest)) continue;
    let ok: boolean;
    if (t === "amount") ok = matchAt(AMOUNT, rest) !== null && DIGIT.test(head(rest, 24)) && points(strip(rest)) <= 30;
    else if (t === "number") ok = matchAt(NUMBER, rest) !== null && points(strip(rest)) <= 20;
    else if (t === "date") ok = matchAt(DATE, rest) !== null;
    else ok = TWO.test(rest) && (lab.length >= 2 || sep === ":") && sep !== undefined;
    if (ok) hits.push([i, rest]);
  }
  if (hits.length !== 1) return null;
  const [i, rest] = hits[0]!;
  return i + 1 < lines.length && search(ENDS_COLON, rest) ? `${rest} ${lines[i + 1]}` : rest;
}

const asciiLower = (s: string): string => s.replace(/[A-Z]/g, (c) => c.toLowerCase());

/** The sources' text as `placed` reads it: its lines, its numbers, and each label's value, read once. */
class Doc {
  readonly lines: string[];
  readonly low: string;
  readonly starts: number[] = [0];
  readonly numbers: number[];
  private readonly labels = new Map<string, string | null>();
  constructor(text: string) {
    this.lines = text.split("\n");
    this.low = asciiLower(text);
    for (const line of this.lines.slice(0, -1)) this.starts.push(this.starts[this.starts.length - 1]! + line.length + 1);
    const all = new Set<number>();
    for (const line of this.lines) for (const [v] of figures(line)) all.add(Math.abs(v));
    this.numbers = [...all].sort((a, b) => a - b);
  }

  labelValue(key: string): string | null {
    if (!this.labels.has(key)) this.labels.set(key, labelValue(key, this.lines));
    return this.labels.get(key)!;
  }

  /**
   * A record's row: the one line its strings of four characters or more, each written once, stand on. Field
   * `skip`, the one being placed, has no say: a wrong value would put the record on its own line.
   */
  row(rec: Rec, skip: string): string | null {
    const rows = new Set<number>();
    for (const [k, v] of Object.entries(rec)) {
      if (k === skip || typeof v !== "string" || points(strip(v)) < 4 || v.includes("\n")) continue;
      const s = asciiLower(strip(v));
      const at = this.low.indexOf(s);
      if (at >= 0 && this.low.indexOf(s, at + 1) < 0) {
        let lo = 0;
        let hi = this.starts.length;
        while (lo < hi) {
          const mid = (lo + hi) >> 1;
          if (at < this.starts[mid]!) hi = mid;
          else lo = mid + 1;
        }
        rows.add(lo - 1);
      }
    }
    return rows.size === 1 ? this.lines[[...rows][0]!]! : null;
  }
}

/**
 * Does the number `y` stand where the document writes this field's value: after the field's label (a field outside
 * a list) or on its record's row (a field of a list's record)? The number as written there, or null.
 */
function placed(part: Part, y: number, doc: Doc): string | null {
  const [path, , , rec] = part;
  const line = rec === null ? doc.labelValue(keyOf(path)) : doc.row(rec, keyOf(path));
  if (line === null) return null;
  for (const [x, lit] of figures(line)) if (Math.abs(Math.abs(x) - Math.abs(y)) <= 0.011) return lit;
  return null;
}

// ------------------------------------------------------------------------------------------------- dates
const DATE_ISO = /^([0-9]{4})-([0-9]{2})-([0-9]{2})/;
const DATE_US = re(String.raw`^([0-9]{1,2})/([0-9]{1,2})/([0-9]{2,4})$`);

function dateOf(v: unknown): [number, number, number] | null {
  if (typeof v !== "string") return null;
  const s = strip(v);
  let m = DATE_ISO.exec(s);
  if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
  m = search(DATE_US, s);
  if (m) {
    const y = Number(m[3]);
    return [y < 100 ? y + 2000 : y, Number(m[1]), Number(m[2])];
  }
  return null;
}

function later(a: readonly number[], b: readonly number[]): boolean {
  for (let i = 0; i < 3; i++) if (a[i] !== b[i]) return a[i]! > b[i]!;
  return false;
}

/** A start after its end, in each object: "flight_from 03/02/2020 is after flight_to 02/01/2020". */
function lateDates(o: unknown, p = ""): string[] {
  const out: string[] = [];
  if (isPlain(o)) {
    for (const [k, v] of Object.entries(o)) if (isPlain(v) || Array.isArray(v)) out.push(...lateDates(v, p ? `${p}.${k}` : k));
    for (const [a, b] of DATE_PAIRS) {
      for (const k of Object.keys(o)) {
        const ws = words(k);
        if (!ws.includes(a)) continue;
        const k2 = ws.map((w) => (w === a ? b : w)).join("_");
        const other = Object.keys(o).find((x) => words(x).join("_") === k2);
        if (other === undefined) continue;
        const d1 = dateOf(o[k]);
        const d2 = dateOf(o[other]);
        if (d1 && d2 && later(d1, d2)) {
          const q = p ? `${p}.` : "";
          out.push(`${q}${k} ${strip(o[k] as string)} is after ${q}${other} ${strip(o[other] as string)}`);
        }
      }
    }
  } else if (Array.isArray(o)) o.forEach((v, i) => out.push(...lateDates(v, `${p}[${i}]`)));
  return out;
}

// ---------------------------------------------------------------------------------------------- the report
/**
 * consistency: add to `rep` a `relation` check, `inconsistent`, for each field the document's numbers repair, and
 * a `relation_note` finding for each failed relation they do not.
 */
export function check(answer: unknown, rep: GroundReport): void {
  const text = rep.given
    .filter(([ref]) => !ref.startsWith("user"))
    .map(([, raw]) => raw)
    .join("\n");
  const checks = rep.checks as ValueCheck[];
  const paths = rep.paths as string[];
  const findings = rep.findings as Finding[];
  let doc: Doc | null = null;
  const at = new Map<string, number>();
  paths.forEach((p, i) => {
    if (!at.has(p)) at.set(p, i);
  });
  const flagged = new Set<string>();
  const notes: string[] = [];
  for (const rel of relationsOf(answer)) {
    const vals = rel.parts.map((x) => x[1]);
    if (holds(rel, vals, true)) continue;
    doc ??= new Doc(text);
    let fixed = false;
    for (const [k, y, what] of repairs(rel, vals, doc.numbers)) {
      const part = rel.parts[k]!;
      const [path, , v] = part;
      const lit = placed(part, y, doc);
      if (lit === null) continue;
      fixed = true;
      if (flagged.has(path)) continue;
      flagged.add(path);
      const shown = typeof v === "string" ? v : isNumber(v) ? String(num(v)) : str(v);
      const why = `${path} is ${shown}, but the document prints ${lit} for it, and with ${lit} ${what}`;
      const step = at.has(path) ? checks[at.get(path)!]!.step : 0;
      checks.push(new ValueCheck(step, "text", shown, "relation", "inconsistent", null, rel.rule, why));
      paths.push(path);
      findings.push(new Finding("inconsistent", "warn", step, why, "text"));
    }
    if (!fixed && !holds(rel, vals, false)) notes.push(`${rel.not}, and the document does not show which field is wrong`);
  }
  notes.push(...lateDates(answer));
  for (const why of notes) findings.push(new Finding("relation_note", "info", 0, why, "text"));
}
