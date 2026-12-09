/**
 * Everything the rows could legitimately produce, searched on demand rather than enumerated. Cells,
 * column sums, and adjacent-cell sums are indexed once. Differences, ratios, percentages, and percent
 * changes are found per figure by solving for the partner cell and bisecting for it.
 */

import { NUMBER_START, type Cell, type Evidence } from "./evidence.ts";
import type { Policy } from "./policy.ts";
import { cellNames, scanValuesAt, valueUnit } from "./extract.ts";
import { bisectLeft, bisectRight, general, fixed, intCommas } from "./py.ts";

export const RANK: Readonly<Record<string, number>> = {
  cell: 0,
  text: 0,
  column_sum: 1,
  column_mean: 1,
  share: 1,
  row_sum: 2,
  difference: 3,
  sum: 3,
  ratio: 4,
  percent: 4,
  percent_change: 5,
};

export class Candidate {
  readonly value: number;
  readonly kind: string;
  readonly explanation: string;
  constructor(value: number, kind: string, explanation: string) {
    this.value = value;
    this.kind = kind;
    this.explanation = explanation;
  }
  get rank(): number {
    return RANK[this.kind]!;
  }
}

export class Match {
  readonly candidate: Candidate;
  readonly error: number;
  constructor(candidate: Candidate, error: number) {
    this.candidate = candidate;
    this.error = error;
  }
  get kind(): string {
    return this.candidate.kind;
  }
  get explanation(): string {
    return this.candidate.explanation;
  }
  get value(): number {
    return this.candidate.value;
  }
}

export function fmt(v: number): string {
  if (Math.abs(v) >= 1e15) return general(v, 3);
  if (Number.isInteger(v)) return intCommas(v);
  if (Math.abs(v) >= 100) return fixed(v, 1, true);
  return general(v, 4, true);
}

type Scorer = (d: number) => number | null;
/** |value|, kind, value, result set, column, count; explained only on a match */
type Agg = [number, string, number, number, number, number];

function sortIndex(n: number, key: (i: number) => number): number[] {
  const idx = Array.from({ length: n }, (_, i) => i);
  return idx.sort((a, b) => key(a) - key(b));
}

/** Sorted views over the evidence plus on-demand derivation search. */
export class Index {
  readonly ev: Evidence;
  readonly policy: Policy;
  readonly allowed: ReadonlySet<string>;
  readonly setStart: number[] = [];
  readonly flatAbs: number[] = [];
  readonly cellKeys: number[];
  readonly cellOrder: number[];
  readonly aggKeys: number[];
  readonly aggItems: Agg[];
  private sharesBuilt: boolean;
  private textsBuilt: boolean;
  private textKeyList: number[] = [];
  /** |value|, value, result set, offset in the joined text */
  readonly textItems: [number, number, number, number][] = [];
  shareKeys: number[] = [];
  shareItems: [number, number, number, number][] = [];
  private rowSums: [number, number, number, number, number][] | null = null;
  private rowSumKeys: number[] = [];
  readonly pairVals: number[];
  readonly pairRefs: number[];
  readonly pairAbs: number[];
  readonly pairAbsRefs: number[];

  private cellNameSet: Set<string> | null = null;

  /** The words the table's text cells write beside a number (`cellNames` in extract.ts), read once. */
  cellNames(): Set<string> {
    return (this.cellNameSet ??= cellNames(this.ev.results.flatMap((rs) => rs.texts)));
  }

  constructor(ev: Evidence, policy: Policy) {
    this.ev = ev;
    this.policy = policy;
    const allowed = policy.derivations;
    this.allowed = allowed;
    const sets = ev.results;
    const flatAbs = this.flatAbs;
    for (const rs of sets) {
      this.setStart.push(flatAbs.length);
      for (const v of rs.values) flatAbs.push(Math.abs(v));
    }
    if (allowed.has("cell") && flatAbs.length) {
      const order = sortIndex(flatAbs.length, (i) => flatAbs[i]!);
      this.cellKeys = order.map((i) => flatAbs[i]!);
      this.cellOrder = order;
    } else {
      this.cellKeys = [];
      this.cellOrder = [];
    }
    this.textsBuilt = !allowed.has("text") || !sets.some((rs) => rs.texts.length > 0);
    const agg: Agg[] = [];
    if (allowed.has("column_sum")) agg.push(...this.columnSums());
    if (allowed.has("column_mean")) agg.push(...this.columnMeans());
    agg.sort((a, b) => a[0] - b[0]);
    this.aggKeys = agg.map((a) => a[0]);
    this.aggItems = agg;
    this.sharesBuilt = !allowed.has("share");

    let pairIdx: number[] = [];
    sets.forEach((rs, s) => {
      const base = this.setStart[s]!;
      const limit = rs.rowStart[Math.min(policy.maxRows, rs.rowStart.length - 1)]!;
      for (let g = base; g < base + limit; g++) pairIdx.push(g);
    });
    pairIdx = pairIdx.slice(0, policy.maxCells);
    const signedOf = new Map(pairIdx.map((g) => [g, this.signed(g)]));
    pairIdx.sort((a, b) => signedOf.get(a)! - signedOf.get(b)!);
    this.pairVals = pairIdx.map((g) => signedOf.get(g)!);
    this.pairRefs = pairIdx;
    const byAbs = [...pairIdx].sort((a, b) => flatAbs[a]! - flatAbs[b]!);
    this.pairAbs = byAbs.map((g) => flatAbs[g]!);
    this.pairAbsRefs = byAbs;
  }

  private signed(g: number): number {
    const s = bisectRight(this.setStart, g) - 1;
    return this.ev.results[s]!.values[g - this.setStart[s]!]!;
  }

  cell(g: number): Cell {
    const s = bisectRight(this.setStart, g) - 1;
    return this.ev.results[s]!.cell(g - this.setStart[s]!);
  }

  /**
   * The best candidate for `value`. With a written `unit` (the figure's precision), the tolerance is that
   * unit, or a cell's coarser one, capped at relTolerance; `hedged` lifts the cap.
   */
  lookup(
    value: number,
    policy: Policy,
    isPercent = false,
    unit = 0,
    hedged = false,
    rowSums: boolean | (() => boolean) = true,
  ): Match | null {
    const v = Math.abs(value);
    const rel = policy.relTolerance;
    const absolute = policy.absTolerance;
    // no written precision, or one coarser than relTolerance everywhere in the window: the tolerance is
    // relTolerance either way
    if (unit <= 0 || (!hedged && unit >= v * rel * 1.02)) {
      const tol = Math.max(v * rel, absolute);
      const score: Scorer = (d) => {
        if (!policy.close(v, d)) return null;
        return d ? Math.abs(v - d) / d : Math.abs(v - d);
      };
      return this.search(v - tol, v + tol, score, isPercent, null, rowSums);
    }
    const slack = 1 + 1e-9;
    const byFigure: Scorer = (d) => {
      const t = hedged ? Math.max(unit, d * rel) : Math.min(unit, d * rel);
      const err = Math.abs(v - d);
      if (err > Math.max(t, absolute) * slack) return null;
      return d ? err / d : err;
    };
    // min(max(unit, cell unit), cap): the cell's own unit is read only when the figure's misses
    const byCell: Scorer = (d) => {
      const err = Math.abs(v - d);
      const cap = d * rel;
      if (err > Math.max(Math.min(unit, cap), absolute) * slack) {
        const u = valueUnit(d);
        if (u <= unit || err > Math.max(Math.min(u, cap), absolute) * slack) return null;
      }
      return d ? err / d : err;
    };
    const tol = Math.max(v * rel * 1.02, absolute, hedged ? unit : 0);
    return this.search(v - tol, v + tol, byFigure, isPercent, hedged ? byFigure : byCell, rowSums);
  }

  lookupRange(lo: number, hi: number, policy: Policy, isPercent = false, rowSums: boolean | (() => boolean) = true): Match | null {
    const loT = Math.min(lo * (1 - policy.relTolerance), lo - policy.absTolerance);
    const hiT = Math.max(hi * (1 + policy.relTolerance), hi + policy.absTolerance);
    const score: Scorer = (d) => {
      if (d < loT || d > hiT) return null;
      return lo <= d && d <= hi ? 0 : Math.min(Math.abs(d - lo), Math.abs(d - hi)) / Math.max(d, 1e-12);
    };
    return this.search(loT, hiT, score, isPercent, null, rowSums);
  }

  /** Candidates in order; `cellScore`, when given, scores cells and text numbers (which carry a written precision). */
  private search(
    lo: number,
    hi: number,
    score: Scorer,
    isPercent: boolean,
    cellScore: Scorer | null = null,
    rowSums: boolean | (() => boolean) = true,
  ): Match | null {
    const allowed = this.allowed;
    const direct = cellScore ?? score;
    let m: Match | null;
    if (this.cellKeys.length && (m = bestSorted(this.cellKeys, lo, hi, direct, (i) => this.cellCandidate(i))))
      return m;
    if (!this.textsBuilt) this.textKeys();
    if (this.textKeyList.length && (m = bestSorted(this.textKeyList, lo, hi, direct, (i) => this.textCandidate(i))))
      return m;
    if (this.aggKeys.length && (m = bestSorted(this.aggKeys, lo, hi, score, (i) => this.aggCandidate(i))))
      return m;
    if (isPercent && this.shareIndex().length) {
      m = bestSorted(this.shareKeys, lo, hi, score, (i) => this.shareCandidate(i));
      if (m) return m;
    }
    if (rowSums !== false && allowed.has("row_sum") && this.rowSumIndex().length) {
      m = bestSorted(this.rowSumKeys, lo, hi, score, (i) => this.rowCandidate(i));
      if (m && (rowSums === true || rowSums())) return m;
    }
    if (!this.pairVals.length) return null;
    if (allowed.has("difference") && (m = this.differences(lo, hi, score))) return m;
    if (allowed.has("sum") && !isPercent && (m = this.sums(lo, hi, score))) return m;
    const kind = isPercent ? "percent" : "ratio";
    if (allowed.has(kind) && (m = this.ratios(lo, hi, kind, score))) return m;
    if (allowed.has("percent_change") && isPercent && (m = this.percentChanges(lo, hi, score))) return m;
    return null;
  }

  private cellCandidate(i: number): Candidate {
    const c = this.cell(this.cellOrder[i]!);
    return new Candidate(c.value, "cell", `${c.ref()} = ${fmt(c.value)}`);
  }

  /**
   * The numbers written inside text cells, sorted by size. Built on the first figure that no numeric
   * cell matches, in one pass over all text cells joined, so answers whose numbers all sit in numeric
   * cells never pay for it.
   */
  textKeys(): number[] {
    if (!this.textsBuilt) {
      this.textsBuilt = true;
      const items = this.textItems;
      this.ev.results.forEach((rs, si) => {
        const joined = rs.texts.join("\x00");
        if (!NUMBER_START.test(joined)) return;
        const [values, at] = scanValuesAt(joined);
        values.forEach((v, j) => items.push([Math.abs(v), v, si, at[j]!]));
      });
      items.sort((a, b) => a[0] - b[0]);
      this.textKeyList = items.map((t) => t[0]);
    }
    return this.textKeyList;
  }

  private textCandidate(i: number): Candidate {
    const [, value, si, offset] = this.textItems[i]!;
    const rs = this.ev.results[si]!;
    const starts: number[] = [];
    let pos = 0;
    for (const s of rs.texts) {
      starts.push(pos);
      pos += s.length + 1;
    }
    const [row, col, cell] = rs.textCells[bisectRight(starts, offset) - 1]!;
    const where = row < 0 ? "column header" : `${rs.columns[col]}[${rs.labels[row]}]`;
    return new Candidate(value, "text", `${where} reads "${cell.slice(0, 40)}"`);
  }

  private aggCandidate(i: number): Candidate {
    const [a, kind, v, si, c, n] = this.aggItems[i]!;
    const name = this.ev.results[si]!.columns[c];
    const what = kind === "column_sum" ? "sum" : "mean";
    return new Candidate(a, kind, `${what} of ${name} over ${n} rows = ${fmt(v)}`);
  }

  private rowCandidate(i: number): Candidate {
    const [, rsIndex, r, a, b] = this.rowSums![i]!;
    const rs = this.ev.results[rsIndex]!;
    const s = rs.rowStart[r]!;
    let signed = 0;
    for (let k = s + a; k <= s + b; k++) signed += rs.values[k]!;
    const head = rs.columns[rs.colOf[s + a]!];
    const tail = rs.columns[rs.colOf[s + b]!];
    return new Candidate(signed, "row_sum", `${head}..${tail}[${rs.labels[r]}] summed = ${fmt(signed)}`);
  }

  private shareCandidate(i: number): Candidate {
    const [pct, rsIndex, k, r] = this.shareItems[i]!;
    const rs = this.ev.results[rsIndex]!;
    const col = rs.columns[rs.colOf[k]!];
    return new Candidate(pct, "share", `${col}[${rs.labels[r]}] ÷ sum of ${col} = ${fmt(pct)}%`);
  }

  private columnMeans(): Agg[] {
    const out: Agg[] = [];
    this.ev.results.forEach((rs, si) => {
      rs.colTotals.forEach((total, c) => {
        const n = rs.colCounts[c]!;
        if (n >= 2) {
          const mean = total / n;
          out.push([Math.abs(mean), "column_mean", mean, si, c, n]);
        }
      });
    });
    return out;
  }

  private columnSums(): Agg[] {
    const out: Agg[] = [];
    this.ev.results.forEach((rs, si) => {
      rs.colTotals.forEach((total, c) => {
        const n = rs.colCounts[c]!;
        if (n >= 2) out.push([Math.abs(total), "column_sum", total, si, c, n]);
      });
    });
    return out;
  }

  /** Each cell of the first maxRows rows as a percentage of its column total over all rows. */
  shareIndex(): number[] {
    if (!this.sharesBuilt) {
      const out: [number, number, number, number][] = [];
      for (const rs of this.ev.results) {
        const { values, rowStart, colOf } = rs;
        const rows = Math.min(this.policy.maxRows, rowStart.length - 1);
        for (let r = 0; r < rows; r++) {
          for (let k = rowStart[r]!; k < rowStart[r + 1]!; k++) {
            const c = colOf[k]!;
            const total = rs.colTotals[c]!;
            const n = rs.colCounts[c]!;
            if (n >= 2 && total) out.push([Math.abs((values[k]! / total) * 100), rs.index, k, r]);
          }
        }
      }
      out.sort((a, b) => a[0] - b[0]);
      this.shareItems = out;
      this.shareKeys = out.map((t) => t[0]);
      this.sharesBuilt = true;
    }
    return this.shareKeys;
  }

  /** Adjacent-cell sums (2 to 6 cells) over the first maxRows rows, formatted only on a match. */
  private rowSumIndex(): [number, number, number, number, number][] {
    if (this.rowSums === null) {
      const out: [number, number, number, number, number][] = [];
      for (const rs of this.ev.results) {
        const { values, rowStart } = rs;
        const rows = Math.min(this.policy.maxRows, rowStart.length - 1);
        for (let r = 0; r < rows; r++) {
          const s = rowStart[r]!;
          const n = rowStart[r + 1]! - s;
          for (let i = 0; i < n - 1; i++) {
            let total = values[s + i]!;
            for (let j = i + 1; j < Math.min(n, i + 6); j++) {
              total += values[s + j]!;
              out.push([Math.abs(total), rs.index, r, i, j]);
            }
          }
        }
      }
      out.sort((a, b) => a[0] - b[0]);
      this.rowSums = out;
      this.rowSumKeys = out.map((t) => t[0]);
    }
    return this.rowSums;
  }

  /** Pairs with |a − b| in [lo, hi]. Both windows slide right as b grows, so two pointers suffice. */
  private differences(lo: number, hi: number, score: Scorer): Match | null {
    const vals = this.pairVals;
    const n = vals.length;
    let best: [number, number, number] | null = null;
    let s1 = 0, e1 = 0, s2 = 0, e2 = 0; // prettier-ignore
    for (let j = 0; j < n; j++) {
      const b = vals[j]!;
      let aLo = b + lo;
      let aHi = b + hi;
      while (s1 < n && vals[s1]! < aLo) s1++;
      while (e1 < n && vals[e1]! <= aHi) e1++;
      for (let i = s1; i < e1; i++) {
        if (i !== j) {
          const err = score(vals[i]! - b);
          if (err !== null && (best === null || err < best[0])) best = [err, i, j];
        }
      }
      aLo = b - hi;
      aHi = b - lo;
      while (s2 < n && vals[s2]! < aLo) s2++;
      while (e2 < n && vals[e2]! <= aHi) e2++;
      for (let i = s2; i < e2; i++) {
        if (i !== j) {
          const err = score(b - vals[i]!);
          if (err !== null && (best === null || err < best[0])) best = [err, i, j];
        }
      }
    }
    if (best === null) return null;
    const [, i, j] = best;
    const ca = this.cell(this.pairRefs[i]!);
    const cb = this.cell(this.pairRefs[j]!);
    const d = ca.value - cb.value;
    return new Match(
      new Candidate(d, "difference", `${ca.ref()} − ${cb.ref()} = ${fmt(ca.value)} − ${fmt(cb.value)} = ${fmt(d)}`),
      best[0],
    );
  }

  /** Pairs with a + b in [lo, hi]. As b grows the window for a slides left: two pointers. */
  private sums(lo: number, hi: number, score: Scorer): Match | null {
    const vals = this.pairVals;
    const n = vals.length;
    let best: [number, number, number] | null = null;
    let s = n;
    let e = n;
    for (let j = 0; j < n; j++) {
      const b = vals[j]!;
      const aLo = lo - b;
      const aHi = hi - b;
      while (e > 0 && vals[e - 1]! > aHi) e--;
      while (s > 0 && vals[s - 1]! >= aLo) s--;
      for (let i = Math.max(s, j + 1); i < e; i++) {
        const err = score(Math.abs(vals[i]! + b));
        if (err !== null && (best === null || err < best[0])) best = [err, i, j];
      }
    }
    if (best === null) return null;
    const [, i, j] = best;
    const ca = this.cell(this.pairRefs[i]!);
    const cb = this.cell(this.pairRefs[j]!);
    const total = ca.value + cb.value;
    return new Match(
      new Candidate(total, "sum", `${ca.ref()} + ${cb.ref()} = ${fmt(ca.value)} + ${fmt(cb.value)} = ${fmt(total)}`),
      best[0],
    );
  }

  /** A percent figure is searched as a ÷ b × 100, a plain figure as a ÷ b. */
  private ratios(lo: number, hi: number, kind: string, score: Scorer): Match | null {
    const scale = kind === "percent" ? 100 : 1;
    const vals = this.pairAbs;
    const n = vals.length;
    let best: [number, number, number] | null = null;
    let rLo = lo / scale;
    const rHi = hi / scale;
    if (rHi <= 0) return null;
    rLo = Math.max(rLo, 1e-300);
    let s1 = 0, e1 = 0, s2 = 0, e2 = 0; // prettier-ignore
    for (let j = 0; j < n; j++) {
      const b = vals[j]!;
      if (b === 0) continue;
      let aLo = b * rLo;
      let aHi = b * rHi;
      while (s1 < n && vals[s1]! < aLo) s1++;
      while (e1 < n && vals[e1]! <= aHi) e1++;
      for (let i = s1; i < e1; i++) {
        if (i !== j) {
          const err = score((vals[i]! / b) * scale);
          if (err !== null && (best === null || err < best[0])) best = [err, i, j];
        }
      }
      aLo = b / rHi;
      aHi = b / rLo;
      while (s2 < n && vals[s2]! < aLo) s2++;
      while (e2 < n && vals[e2]! <= aHi) e2++;
      for (let i = s2; i < e2; i++) {
        if (i !== j && vals[i]) {
          const err = score((b / vals[i]!) * scale);
          if (err !== null && (best === null || err < best[0])) best = [err, j, i];
        }
      }
    }
    if (best === null) return null;
    const [err, numI, denI] = best;
    const ca = this.cell(this.pairAbsRefs[numI]!);
    const cb = this.cell(this.pairAbsRefs[denI]!);
    const value = Math.abs(ca.value / cb.value) * scale;
    const text = `${ca.ref()} ÷ ${cb.ref()} = ${fmt(value)}` + (scale === 100 ? "%" : "");
    return new Match(new Candidate(value, kind, text), err);
  }

  /** (a − b) ÷ b × 100 in ±[lo, hi]. Positive b slides monotonically; negatives fall back to bisect. */
  private percentChanges(lo: number, hi: number, score: Scorer): Match | null {
    const vals = this.pairVals;
    const n = vals.length;
    const fLo = lo / 100;
    const fHi = hi / 100;
    let best: [number, number, number] | null = null;
    let s1 = 0, e1 = 0, s2 = 0, e2 = 0; // prettier-ignore
    for (let j = 0; j < n; j++) {
      const b = vals[j]!;
      if (b === 0) continue;
      let r1: [number, number];
      let r2: [number, number];
      if (b > 0) {
        let aLo = b * (1 + fLo);
        let aHi = b * (1 + fHi);
        while (s1 < n && vals[s1]! < aLo) s1++;
        while (e1 < n && vals[e1]! <= aHi) e1++;
        r1 = [s1, e1];
        aLo = b * (1 - fHi);
        aHi = b * (1 - fLo);
        while (s2 < n && vals[s2]! < aLo) s2++;
        while (e2 < n && vals[e2]! <= aHi) e2++;
        r2 = [s2, e2];
      } else {
        const w1 = [b * (1 + fLo), b * (1 + fHi)].sort((x, y) => x - y);
        const w2 = [b * (1 - fHi), b * (1 - fLo)].sort((x, y) => x - y);
        r1 = [bisectLeft(vals, w1[0]!), bisectRight(vals, w1[1]!)];
        r2 = [bisectLeft(vals, w2[0]!), bisectRight(vals, w2[1]!)];
      }
      for (const [from, to] of [r1, r2]) {
        for (let i = from; i < to; i++) {
          if (i !== j) {
            const err = score(Math.abs(((vals[i]! - b) / b) * 100));
            if (err !== null && (best === null || err < best[0])) best = [err, i, j];
          }
        }
      }
    }
    if (best === null) return null;
    const [, i, j] = best;
    const ca = this.cell(this.pairRefs[i]!);
    const cb = this.cell(this.pairRefs[j]!);
    const pc = ((ca.value - cb.value) / cb.value) * 100;
    return new Match(
      new Candidate(pc, "percent_change", `(${ca.ref()} − ${cb.ref()}) ÷ ${cb.ref()} = ${fmt(pc)}%`),
      best[0],
    );
  }
}

function bestSorted(
  keys: number[],
  lo: number,
  hi: number,
  score: Scorer,
  make: (i: number) => Candidate,
): Match | null {
  let best: [number, number] | null = null;
  const end = bisectRight(keys, hi);
  for (let i = bisectLeft(keys, lo); i < end; i++) {
    const err = score(keys[i]!);
    if (err !== null && (best === null || err < best[0])) best = [err, i];
  }
  return best ? new Match(make(best[1]), best[0]) : null;
}
