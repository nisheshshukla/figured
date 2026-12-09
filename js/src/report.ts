/** What came back: every figure, whether it traced, and how. */

import type { Index, Match } from "./derive.ts";
import { Figure, extractNumbers } from "./extract.ts";
import type { Policy } from "./policy.ts";
import { evaluation, type OtelEvent } from "./agents/otel.ts";
import { Random, fixed } from "./py.ts";

/** How trace() checks one figure; core.ts sets it, so the report can check wrong versions of a figure. */
export type FigureCheck = (fig: Figure, index: Index, pol: Policy, text: string) => Result;

export type Status = "grounded" | "ungrounded" | "ignored";

export interface ResultDict {
  literal: string;
  value: number;
  span: [number, number];
  status: Status;
  match?: { kind: string; value: number; error: number; explanation: string };
  reason?: string;
}

export interface ReportDict {
  ok: boolean;
  checked: number;
  ungrounded: string[];
  evidence_cells: number;
  coincidence: number | null;
  figures: ResultDict[];
}

export class Result {
  readonly figure: Figure;
  readonly status: Status;
  readonly match: Match | null;
  readonly reason: string;
  constructor(figure: Figure, status: Status, match: Match | null = null, reason = "") {
    this.figure = figure;
    this.status = status;
    this.match = match;
    this.reason = reason;
  }
  get literal(): string {
    return this.figure.literal;
  }
  toDict(): ResultDict {
    const d: ResultDict = {
      literal: this.figure.literal,
      value: this.figure.value,
      span: [this.figure.start, this.figure.end],
      status: this.status,
    };
    if (this.match) {
      d.match = {
        kind: this.match.kind,
        value: this.match.value,
        error: this.match.error,
        explanation: this.match.explanation,
      };
    }
    if (this.reason) d.reason = this.reason;
    return d;
  }
  toJSON(): ResultDict {
    return this.toDict();
  }
}

export class Report {
  readonly text: string;
  readonly results: Result[];
  readonly evidenceCells: number;
  private readonly index: Index | null;
  private readonly policy: Policy | null;
  private readonly checkFigure: FigureCheck | null;
  private cachedCoincidence: number | null = null;
  private cachedChances: (number | null)[] | null = null;

  constructor(
    text: string,
    results: Result[],
    evidenceCells: number,
    index: Index | null = null,
    policy: Policy | null = null,
    checkFigure: FigureCheck | null = null,
  ) {
    this.text = text;
    this.results = results;
    this.evidenceCells = evidenceCells;
    this.index = index;
    this.policy = policy;
    this.checkFigure = checkFigure;
  }

  /**
   * How much one green tick means: the share of wrong versions of a grounded figure that this table and
   * policy would also call grounded. The wrong versions are the mistakes trace is meant to catch: every
   * swap of two adjacent digits, and the figure 1% to 10% higher and lower, written to the same
   * precision. 0.02 means a typo or a few percent off would almost surely be flagged; 0.6 means the tick
   * says little, because the table holds many nearby values or sums. A correct number from the wrong
   * cell always passes, and is not counted. With a result (or its position in `results`), that figure's
   * chance, null unless it is grounded; with nothing, the largest over the grounded figures: the weakest
   * tick in the answer. Computed on request.
   */
  chance(result?: Result | number): number | null {
    const chances = this.chances();
    if (result === undefined) {
      const known = chances.filter((c): c is number => c !== null);
      return known.length ? Math.max(...known) : null;
    }
    if (typeof result === "number") return chances[result] ?? null;
    const at = this.results.indexOf(result);
    return at >= 0 ? chances[at]! : null;
  }

  /** `chance` for every result, in order: null for one that is not grounded. */
  chances(): (number | null)[] {
    if (this.cachedChances === null) this.cachedChances = this.results.map((r) => (r.status === "grounded" ? this.chanceOf(r) : null));
    return this.cachedChances;
  }

  private chanceOf(r: Result): number | null {
    if (this.index === null || this.checkFigure === null) return null;
    const fig = r.figure;
    const text = this.text;
    const m = CORE.exec(fig.literal);
    if (m === null) return null;
    const core = m[0];
    const shares: number[] = [];
    for (const family of wrongVersions(core)) {
      let escaped = 0;
      let n = 0;
      for (const wrong of family) {
        const literal = fig.literal.slice(0, m.index) + wrong + fig.literal.slice(m.index + core.length);
        // read again in its sentence, so ranges, hedges and years behave as in trace()
        const w0 = Math.max(0, fig.start - WINDOW);
        const window = text.slice(w0, fig.start) + literal + text.slice(fig.end, fig.end + WINDOW);
        const found = extractNumbers(window).find((g) => g.start === fig.start - w0);
        if (found === undefined) continue;
        const g = new Figure(
          found.literal,
          found.value,
          fig.start,
          fig.start + found.literal.length,
          found.isPercent,
          found.isCurrency,
          found.hasScale,
          found.rangePartner,
          found.unit,
        );
        n++;
        if (this.checkFigure(g, this.index, this.policy!, text).status !== "ungrounded") escaped++;
      }
      if (n) shares.push(escaped / n);
    }
    return shares.length ? shares.reduce((a, b) => a + b, 0) / shares.length : null;
  }

  /**
   * How much a green result means: the fraction of random figures, drawn between the smallest and
   * largest cell, that this table and policy would also call grounded. 0.02 means a made-up figure has
   * a 2% chance of passing; 0.9 means the check is not telling you anything. Null without evidence.
   */
  coincidence(draws = 200, seed = 7): number | null {
    if (this.index === null || this.cachedCoincidence !== null) return this.cachedCoincidence;
    const values = this.index.flatAbs.filter((v) => v);
    // only text cells hold numbers ("155 mm"): draw between those instead
    if (values.length < 2) values.push(...this.index.textKeys().filter((v) => v));
    if (values.length < 2) {
      this.cachedCoincidence = 0;
      return 0;
    }
    let lo = values[0]!;
    let hi = values[0]!;
    for (const v of values) {
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    const rng = new Random(seed);
    let hits = 0;
    for (let i = 0; i < draws; i++) if (this.index.lookup(rng.uniform(lo, hi), this.policy!) !== null) hits++;
    this.cachedCoincidence = hits / draws;
    return this.cachedCoincidence;
  }

  get ok(): boolean {
    return this.ungrounded.length === 0;
  }
  get grounded(): Result[] {
    return this.results.filter((r) => r.status === "grounded");
  }
  get ungrounded(): string[] {
    return this.results.filter((r) => r.status === "ungrounded").map((r) => r.figure.literal);
  }
  get ignored(): Result[] {
    return this.results.filter((r) => r.status === "ignored");
  }
  get checked(): number {
    return this.results.filter((r) => r.status !== "ignored").length;
  }

  caveat(limit = 4): string {
    if (this.ok) return "";
    const bad = this.ungrounded;
    const more = bad.length - limit;
    const tail = more > 0 ? ` and ${more} more` : "";
    return `Note: these figures could not be traced to the data: ${bad.slice(0, limit).join(", ")}${tail}. Treat them as approximate.`;
  }

  explain(): string {
    const head = this.ok ? "OK" : "UNGROUNDED";
    const lines = [`${head} · ${this.checked} checked · ${this.ungrounded.length} untraceable`];
    const rate = this.coincidence();
    if (rate !== null) lines[0] += ` · coincidence ${fixed(rate * 100, 0)}%`;
    for (const r of this.results) {
      const lit = r.literal.padEnd(16);
      if (r.status === "grounded" && r.match) {
        const line = `  ✓ ${lit} ${r.match.kind.padEnd(14)} ${r.match.explanation}`;
        const c = this.chance(r);
        lines.push(c === null ? line : `${line} · chance ${fixed(c * 100, 0)}%`);
      }
      else if (r.status === "ungrounded" && r.reason.startsWith("misbound")) lines.push(`  ✗ ${lit} ${r.reason}`);
      else if (r.status === "ungrounded") lines.push(`  ✗ ${lit} no cell, sum, difference, or ratio within tolerance`);
      else lines.push(`  · ${lit} ignored (${r.reason})`);
    }
    return lines.join("\n");
  }

  /**
   * The answer as one OpenTelemetry `gen_ai.evaluation.result` event: name "figured.trace", score the
   * share of checked figures traced, label ok or ungrounded, and `figured.chance`, the weakest tick's
   * chance, when a figure is grounded.
   */
  toOtelEvents(): OtelEvent[] {
    const n = this.checked;
    const bad = this.ungrounded.length;
    const why = this.caveat() || `${n - bad} of ${n} figures traced to the data`;
    return [evaluation("figured.trace", n ? (n - bad) / n : 1, this.ok ? "ok" : "ungrounded", why, { "figured.chance": this.chance() })];
  }

  toDict(): ReportDict {
    return {
      ok: this.ok,
      checked: this.checked,
      ungrounded: this.ungrounded,
      evidence_cells: this.evidenceCells,
      coincidence: this.coincidence(),
      figures: this.results.map((r) => r.toDict()),
    };
  }
  toJSON(): ReportDict {
    return this.toDict();
  }
}

const CORE = /[0-9](?:[0-9,]*[0-9])?(?:\.[0-9]+)?/;
const WINDOW = 80;

/** `value` written as `core` is: the same decimals, thousands separators if it has them. */
function like(core: string, value: number): string {
  const dot = core.indexOf(".");
  return fixed(value, dot < 0 ? 0 : core.length - dot - 1, core.includes(","));
}

/**
 * The digits of a figure written wrongly, in two families weighted alike: each swap of two adjacent
 * different digits, and the value 1% to 10% higher and lower at the same precision.
 */
function wrongVersions(core: string): [string[], string[]] {
  const chars = [...core];
  const swaps: string[] = [];
  for (let i = 0; i < chars.length - 1; i++) {
    const a = chars[i]!;
    const b = chars[i + 1]!;
    if (a !== b && DIGITS.includes(a) && DIGITS.includes(b)) {
      const swapped = [...chars];
      swapped[i] = b;
      swapped[i + 1] = a;
      swaps.push(swapped.join(""));
    }
  }
  const value = Number(core.replaceAll(",", ""));
  const offsets: string[] = [];
  for (let k = 1; k <= 10; k++) {
    for (const sign of [1, -1]) {
      const x = like(core, value * (1 + (sign * k) / 100));
      if (x !== core) offsets.push(x);
    }
  }
  return [swaps, offsets];
}

const DIGITS = "0123456789";
