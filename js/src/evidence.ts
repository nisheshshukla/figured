/**
 * Normalize whatever the caller has (rows of objects, rows of arrays, a {columns, rows} mapping) into
 * numeric cells. Storage is columnar and flat: one list of values across all result sets, with
 * offsets. Cell objects are created only for the cells that end up in an explanation.
 */

import { re, strip, toFloat, PyFloat, bisectRight, isPlainObject, decodeBytes, isBytes } from "./py.ts";

const NUMERIC_STRING = re(String.raw`^[-+]?[$€£¥₹]?\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s?%)?$`);
/** A text cell can hold a number only where a digit is not glued to a letter ("row12" holds none). */
export const NUMBER_START = re(String.raw`(?<![\w.])[-−$€£¥₹]?\d`);
const MONEY_CHARS = /[,$€£¥₹]/g;

export class Cell {
  readonly value: number;
  readonly column: string;
  readonly row: number;
  readonly result: number;
  readonly label: string;
  constructor(value: number, column: string, row: number, result: number, label: string) {
    this.value = value;
    this.column = column;
    this.row = row;
    this.result = result;
    this.label = label;
  }
  ref(): string {
    return `${this.column}[${this.label}]`;
  }
}

export class ResultSet {
  readonly columns: string[];
  readonly index: number;
  values: number[] = [];
  colOf: number[] = [];
  rowStart: number[] = [];
  labels: string[] = [];
  colTotals: number[] = [];
  colCounts: number[] = [];
  /** Every non-empty text cell that is not a number, in order. */
  texts: string[] = [];
  /** Kept to say where a text cell is, when one is matched. */
  rawRows: unknown[][] | null = null;
  headers: string[] | null = null;
  private cellsOfTexts: [number, number, string][] | null = null;
  constructor(columns: string[], index: number) {
    this.columns = columns;
    this.index = index;
  }
  /** Row, column and text of each of `texts`, worked out when a number in one is matched. A column header has row -1. */
  get textCells(): [number, number, string][] {
    if (this.cellsOfTexts === null) {
      const out: [number, number, string][] = [];
      (this.rawRows ?? []).forEach((raw, r) => {
        for (let ci = 0; ci < raw.length; ci++) {
          const v = raw[ci];
          if (typeof v !== "string") continue;
          const s = strip(v);
          if (s && !NUMERIC_STRING.test(s)) out.push([r, ci, s]);
        }
      });
      (this.headers ?? []).forEach((h, ci) => {
        const s = headerText(h);
        if (s) out.push([-1, ci, s]);
      });
      this.cellsOfTexts = out;
    }
    return this.cellsOfTexts;
  }
  rowOf(k: number): number {
    return bisectRight(this.rowStart, k) - 1;
  }
  cell(k: number): Cell {
    const r = this.rowOf(k);
    return new Cell(this.values[k]!, this.columns[this.colOf[k]!]!, r, this.index, this.labels[r]!);
  }
  get rows(): Cell[][] {
    const out: Cell[][] = [];
    for (let r = 0; r < this.labels.length; r++) {
      const row: Cell[] = [];
      for (let k = this.rowStart[r]!; k < this.rowStart[r + 1]!; k++) row.push(this.cell(k));
      out.push(row);
    }
    return out;
  }
}

export class Evidence {
  results: ResultSet[] = [];
  get cells(): Cell[] {
    return this.results.flatMap((rs) => rs.values.map((_, k) => rs.cell(k)));
  }
  get size(): number {
    return this.results.reduce((n, rs) => n + rs.values.length, 0);
  }
  get empty(): boolean {
    return this.size === 0 && !this.results.some((rs) => rs.texts.some((s) => NUMBER_START.test(s)));
  }
}

/**
 * Accept one result set (`rows`) and/or several (`results`) in any common shape. `textCells` also keeps
 * the numbers written inside text cells ("100 m hurdles", "3 / 111"), apart from the numeric cells: they
 * can be matched directly but never feed a sum, mean or ratio.
 */
export function buildEvidence(
  rows?: unknown,
  results?: Iterable<unknown> | null,
  parseStrings = true,
  textCells = false,
  keepRows = false,
): Evidence {
  const sets: unknown[] = [];
  if (rows !== undefined && rows !== null) sets.push(rows);
  if (results !== undefined && results !== null) sets.push(...results);
  const ev = new Evidence();
  sets.forEach((obj, i) => {
    const [columns, rawRows] = toTable(obj);
    const rs = resultSet(columns, rawRows, i, parseStrings, textCells && parseStrings);
    if (keepRows && rs.rawRows === null) rs.rawRows = rawRows;
    ev.results.push(rs);
  });
  return ev;
}

function isScalar(v: unknown): boolean {
  return (
    typeof v === "string" ||
    typeof v === "number" ||
    typeof v === "boolean" ||
    typeof v === "bigint" ||
    v instanceof PyFloat ||
    isBytes(v)
  );
}

function toTable(obj: unknown): [string[], unknown[][]] {
  if (obj === null || obj === undefined) return [[], []];
  if (isPlainObject(obj) && "rows" in obj) {
    const cols = Array.isArray(obj.columns) ? obj.columns.map((c) => String(c)) : [];
    const raw = Array.isArray(obj.rows) ? obj.rows : [...((obj.rows as Iterable<unknown>) ?? [])];
    return [cols, raw.map((r) => (isPlainObject(r) ? dictRow(r, cols) : asRow(r)))];
  }
  let rows: unknown[];
  if (Array.isArray(obj)) rows = obj;
  else if (typeof obj === "object" && Symbol.iterator in obj) rows = [...(obj as Iterable<unknown>)];
  else if (isPlainObject(obj)) rows = Object.keys(obj);
  else rows = [obj];
  if (!rows.length) return [[], []];
  const first = rows[0];
  if (isPlainObject(first)) {
    const keys: string[] = Object.keys(first);
    const seen = new Set(keys);
    for (const r of rows) {
      if (!isPlainObject(r)) continue;
      const rk = Object.keys(r);
      if (rk.length !== keys.length || rk.some((k) => !seen.has(k))) {
        for (const k of rk) {
          if (!seen.has(k)) {
            seen.add(k);
            keys.push(k);
          }
        }
      }
    }
    return [keys, rows.map((r) => (isPlainObject(r) ? keys.map((c) => r[c]) : []))];
  }
  if (isScalar(first)) return [[], rows.map((r) => [r])];
  return [[], rows.map(asRow)];
}

function asRow(r: unknown): unknown[] {
  if (Array.isArray(r)) return r;
  if (r !== null && typeof r === "object" && Symbol.iterator in r) return [...(r as Iterable<unknown>)];
  return [];
}

function dictRow(r: Record<string, unknown>, cols: string[]): unknown[] {
  return cols.length ? cols.map((c) => r[c]) : Object.values(r);
}

/** A column header that is not itself a number but has one in it ("777-8", "222 BC"), or "". */
function headerText(h: string): string {
  const s = strip(h);
  return s && NUMBER_START.test(s) && !NUMERIC_STRING.test(s) ? s : "";
}

function resultSet(
  columns: string[],
  rawRows: unknown[][],
  index: number,
  parseStrings: boolean,
  textCells = false,
): ResultSet {
  const width = rawRows.reduce((w, r) => Math.max(w, r.length), 0);
  const headers = columns;
  if (columns.length < width) {
    columns = [...columns];
    for (let i = columns.length; i < width; i++) columns.push(`c${i}`);
  }
  const rs = new ResultSet(columns, index);
  const { values, colOf, rowStart, labels } = rs;
  const totals = new Array<number>(width).fill(0);
  const counts = new Array<number>(width).fill(0);
  for (const raw of rawRows) {
    rowStart.push(values.length);
    let label = "";
    for (let ci = 0; ci < raw.length; ci++) {
      let v = raw[ci];
      if (typeof v === "number") {
        if (!Number.isFinite(v)) continue;
      } else if (typeof v === "string") {
        const s = strip(v);
        if (NUMERIC_STRING.test(s)) {
          if (!parseStrings) continue;
          const n = parseNumericString(s);
          if (n === null) continue;
          v = n;
        } else {
          if (s) {
            if (!label) label = s.slice(0, 40);
            if (textCells) rs.texts.push(s);
          }
          continue;
        }
      } else {
        const n = toNumber(v, parseStrings);
        if (n === null) continue;
        v = n;
      }
      values.push(v as number);
      colOf.push(ci);
      totals[ci]! += v as number;
      counts[ci]! += 1;
    }
    labels.push(label || `row ${labels.length}`);
  }
  rowStart.push(values.length);
  rs.colTotals = totals;
  rs.colCounts = counts;
  if (textCells) {
    rs.rawRows = rawRows;
    rs.headers = headers;
    if (NUMBER_START.test(headers.join("\x00"))) {
      for (const h of headers) {
        const s = headerText(h);
        if (s) rs.texts.push(s);
      }
    }
  }
  return rs;
}

function parseNumericString(s: string): number | null {
  const n = toFloat(s.replace(/%+$/, "").replace(MONEY_CHARS, ""));
  return Number.isNaN(n) ? null : n;
}

export function toNumber(v: unknown, parseStrings = true): number | null {
  if (v === null || v === undefined || typeof v === "boolean") return null;
  if (v instanceof PyFloat) v = v.value;
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "bigint") {
    const f = Number(v);
    return Number.isFinite(f) ? f : null;
  }
  if (isBytes(v)) v = decodeBytes(v);
  if (typeof v === "string") {
    const s = strip(v);
    return parseStrings && NUMERIC_STRING.test(s) ? parseNumericString(s) : null;
  }
  return null;
}
