/** What came back: every figure, whether it traced, and how. */

import type { Index, Match } from "./derive.ts";
import type { Figure } from "./extract.ts";
import type { Policy } from "./policy.ts";
import { Random, fixed } from "./py.ts";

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
  private cachedCoincidence: number | null = null;

  constructor(text: string, results: Result[], evidenceCells: number, index: Index | null = null, policy: Policy | null = null) {
    this.text = text;
    this.results = results;
    this.evidenceCells = evidenceCells;
    this.index = index;
    this.policy = policy;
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
      if (r.status === "grounded" && r.match) lines.push(`  ✓ ${lit} ${r.match.kind.padEnd(14)} ${r.match.explanation}`);
      else if (r.status === "ungrounded") lines.push(`  ✗ ${lit} no cell, sum, difference, or ratio within tolerance`);
      else lines.push(`  · ${lit} ignored (${r.reason})`);
    }
    return lines.join("\n");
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
