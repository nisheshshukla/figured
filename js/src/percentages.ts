/**
 * Percentages an answer states, checked: `ground(answer, sources, { percentages: true })`. The same rules as
 * figured/percentages.py: a percentage is found when a source or the question writes it (with or without
 * "%"), when the answer's own arithmetic gives it, when it is the difference or mean of two percentages a
 * source writes, or when it is one number as a share of another, or the change from one to the other, for
 * two numbers that sit together in a source (one table row, one column, one sentence) or two values the
 * answer states that a source gives. Each to the digit written, or within 0.5% with "lenient" arithmetic.
 */

import { fmt } from "./derive.ts";
import { extractNumbers } from "./extract.ts";
import { finditer, re } from "./py.ts";

const PCT = re(String.raw`(?<![0-9.,])([0-9][0-9,]*(?:\.[0-9]+)?)[ \t]?(?:%|[Pp]er ?[Cc]ent(?![A-Za-z]))`);
/** a table row written as a JSON list of cells */
const ROW = re(String.raw`\[(?:[ \t]*"[^"\]]*"[ \t]*,?)+\]`);
const SENTENCE = re(String.raw`(?<=[.;])[ \t\n\r\f\v]+`);

/**
 * What a percentage may be found in: the percentages the sources write, the other numbers they write, and
 * groups of numbers that sit together, each with the reference of its source. The numbers and groups are
 * read on first use (`fill`).
 */
export class Pool {
  readonly percents: [number, string][] = [];
  readonly numbers: [number, string][] = [];
  readonly groups: [number[], string][] = [];
  filled = false;
  readonly sources: readonly [string, string][];

  constructor(sources: readonly [string, string][]) {
    this.sources = sources;
  }

  fill(): void {
    if (this.filled) return;
    this.filled = true;
    for (const [ref, raw] of this.sources) {
      const rows: (number | null)[][] = [];
      for (const m of finditer(ROW, raw)) {
        let cells: unknown;
        try {
          cells = JSON.parse(m[0]);
        } catch {
          continue;
        }
        if (!Array.isArray(cells)) continue;
        rows.push(
          cells.map((cell) => {
            const figs = extractNumbers(String(cell), 1);
            return figs.length && !figs[0]!.isPercent ? figs[0]!.value : null;
          }),
        );
      }
      for (const row of rows) this.groups.push([row.filter((v): v is number => v !== null), ref]);
      const width = rows.reduce((w, r) => Math.max(w, r.length), 0);
      for (let j = 0; j < width; j++) {
        const column: number[] = [];
        for (const r of rows) if (j < r.length && r[j] !== null) column.push(r[j]!);
        this.groups.push([column, ref]);
      }
      for (const sentence of sentences(raw)) {
        const nums = extractNumbers(sentence)
          .filter((f) => !f.isPercent)
          .map((f) => f.value);
        for (const v of nums) this.numbers.push([Math.abs(v), ref]);
        if (nums.length >= 2 && nums.length <= 12) this.groups.push([nums, ref]);
      }
    }
  }
}

/** re.split(SENTENCE, text) */
function sentences(text: string): string[] {
  const out: string[] = [];
  let last = 0;
  for (const m of finditer(SENTENCE, text)) {
    out.push(text.slice(last, m.index));
    last = m.index + m[0].length;
  }
  out.push(text.slice(last));
  return out;
}

/** Read `[reference, text]` sources. */
export function pool(sources: readonly [string, string][]): Pool {
  const out = new Pool(sources);
  for (const [ref, raw] of sources) for (const m of finditer(PCT, raw)) out.percents.push([Number(m[1]!.replace(/,/g, "")), ref]);
  return out;
}

/** How far a percentage written to `unit` may be from what it states. */
export function tolerance(p: number, unit: number, slack: number): number {
  return Math.max(unit / 2, slack * p) * 1.0001 + 1e-9;
}

/** How two numbers of `group` (signed) give the percentage `p`: as a share, or as a change. */
function ratio(p: number, tol: number, group: readonly number[]): string | null {
  for (let i = 0; i < group.length; i++)
    for (let j = 0; j < group.length; j++) {
      const a = group[i]!;
      const b = group[j]!;
      if (i === j || !b) continue;
      if (Math.abs(Math.abs((100 * a) / b) - p) <= tol) return `${fmt(a)} / ${fmt(b)}`;
      if (Math.abs(Math.abs((100 * (a - b)) / b) - p) <= tol) return `(${fmt(a)} - ${fmt(b)}) / ${fmt(b)}`;
    }
  return null;
}

export interface Found {
  /** "exact", "derived:points", "derived:ratio" */
  readonly how: string;
  /** a source's reference, or null for the answer's own values */
  readonly source: string | null;
  readonly explanation: string;
}

/**
 * Whether the percentage `p`, written to `unit`, is found: as a source writes it, from two percentages, as a
 * number a source writes without "%", or from two numbers that sit together (or two the answer states,
 * `stated`).
 */
export function find(p: number, unit: number, where: Pool, stated: readonly number[], slack: number): Found | null {
  const tol = tolerance(p, unit, slack);
  for (const [q, ref] of where.percents) if (Math.abs(q - p) <= tol) return { how: "exact", source: ref, explanation: "" };
  const pcts = where.percents;
  for (let i = 0; i < pcts.length; i++) {
    const [a, ref] = pcts[i]!;
    for (let j = i + 1; j < pcts.length; j++) {
      const b = pcts[j]![0];
      if (Math.abs(Math.abs(a - b) - p) <= tol) return { how: "derived:points", source: ref, explanation: `${fmt(a)}% - ${fmt(b)}%` };
      if (Math.abs((a + b) / 2 - p) <= tol) return { how: "derived:points", source: ref, explanation: `the mean of ${fmt(a)}% and ${fmt(b)}%` };
    }
  }
  where.fill();
  // written without "%": to the digit written
  for (const [q, ref] of where.numbers) if (Math.abs(q - p) <= (unit / 2) * 1.0001 + 1e-9) return { how: "exact", source: ref, explanation: "" };
  for (const [group, ref] of where.groups) {
    const how = ratio(p, tol, group);
    if (how !== null) return { how: "derived:ratio", source: ref, explanation: how };
  }
  const how = ratio(p, tol, stated);
  return how !== null ? { how: "derived:ratio", source: null, explanation: how } : null;
}
