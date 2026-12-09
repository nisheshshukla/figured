/** Tunable rules for what counts as grounded. */

export const DERIVATIONS = [
  "cell", "text", "column_sum", "column_mean", "share", "row_sum",
  "difference", "sum", "ratio", "percent", "percent_change",
] as const; // prettier-ignore
export type Derivation = (typeof DERIVATIONS)[number];
export const DEFAULT_DERIVATIONS: readonly Derivation[] = ["cell", "text", "column_sum", "column_mean", "share", "row_sum"];
export const PAIRWISE: readonly Derivation[] = ["difference", "sum", "ratio", "percent", "percent_change"];

export interface PolicyOptions {
  /** Relative error allowed between a figure and a candidate (0.015 is 1.5%). */
  relTolerance?: number;
  /** Absolute error allowed in addition to the relative one. */
  absTolerance?: number;
  /**
   * "written" (the default) matches a figure to the precision it is written with: "4.82M" must be within
   * 10,000 of the source, "13,936" within 1, never looser than relTolerance. A source cell written more
   * coarsely ("13,940") lends its own precision. After "about", "nearly", "over" and the like, the
   * figure's precision applies even when looser. "relative" uses relTolerance alone, as before 0.6.
   */
  precision?: "written" | "relative";
  /** Plain figures at or below this are not checked; currency and percent figures always are. */
  ignoreBelow?: number;
  /**
   * Treat bare four-digit integers within yearRange as years and skip them, and earlier ones (from 1000)
   * when a month or "in", "born", "since", "from", "until" comes before.
   */
  ignoreYears?: boolean;
  yearRange?: readonly [number, number];
  /**
   * A figure nothing grounds that is part of a name is skipped, not flagged: a designation ("U-371",
   * "Flight 940", "Bf 109"), an event's distance ("800 metre freestyle"), a year before 1900 naming an
   * event ("the 1874 German federal election"), or a side of a dimension ("720×576"). Only plain integers
   * of two to four digits, and not when the table's text cells name things of the same kind with
   * numbers; a figure that grounds is never affected. Needs the "text" derivation, which reads those cells.
   */
  ignoreNames?: boolean;
  /** "flag" treats a percentage that matches nothing like any other figure; "pass" lets it through. */
  unmatchedPercent?: "pass" | "flag";
  /** How many rows and flat cells feed the pairwise derivations. */
  maxRows?: number;
  maxCells?: number;
  /**
   * Which candidate kinds are generated. The default includes "text": numbers written inside text cells
   * ("100 m hurdles"), matched directly, never summed. "all" adds the pairwise arithmetic; read
   * coincidence() first.
   */
  derivations?: Iterable<string> | "all";
  /** Coerce numeric strings in the rows ("39,346,023", "$1,200", "12%"). */
  parseStrings?: boolean;
  /** With no rows at all, figures above this are flagged. */
  flagWithoutEvidenceAbove?: number;
  /**
   * "rows" also reports a figure that matches one cell but sits in a clause naming another row and none
   * holding that value: ungrounded, reason "misbound: <row>". Off ("none") by default, because it adds
   * false alarms: on FeTaQA's development split it catches 30% of numbers moved to another row's cell,
   * for 2.8 points more answers flagged.
   */
  bind?: "none" | "rows";
}

const FIELDS = [
  "relTolerance", "absTolerance", "precision", "ignoreBelow", "ignoreYears", "yearRange", "ignoreNames",
  "unmatchedPercent", "maxRows", "maxCells", "derivations", "parseStrings", "flagWithoutEvidenceAbove", "bind",
] as const; // prettier-ignore

/** How strictly to match, what to ignore, and which derivations to allow. Immutable. */
export class Policy {
  readonly relTolerance: number = 0.015;
  readonly absTolerance: number = 0;
  readonly precision: "written" | "relative" = "written";
  readonly ignoreBelow: number = 100;
  readonly ignoreYears: boolean = true;
  readonly yearRange: readonly [number, number] = [1900, 2100];
  readonly ignoreNames: boolean = true;
  readonly unmatchedPercent: "pass" | "flag" = "flag";
  readonly maxRows: number = 12;
  readonly maxCells: number = 40;
  readonly derivations: ReadonlySet<string> = new Set(DEFAULT_DERIVATIONS);
  readonly parseStrings: boolean = true;
  readonly flagWithoutEvidenceAbove: number = 1000;
  readonly bind: "none" | "rows" = "none";

  constructor(options: PolicyOptions = {}) {
    const unknown = Object.keys(options).filter((k) => !(FIELDS as readonly string[]).includes(k));
    if (unknown.length) throw new TypeError(`unknown policy option(s): ${unknown.sort().join(", ")}`);
    for (const [k, v] of Object.entries(options)) {
      if (v === undefined) continue;
      if (k === "derivations") {
        (this as { derivations: ReadonlySet<string> }).derivations = new Set(
          v === "all" ? DERIVATIONS : (v as Iterable<string>),
        );
      } else (this as Record<string, unknown>)[k] = v;
    }
    Object.freeze(this);
  }

  withOverrides(overrides: PolicyOptions = {}): Policy {
    if (!Object.keys(overrides).length) return this;
    const current: Record<string, unknown> = {};
    for (const k of FIELDS) current[k] = this[k];
    return new Policy({ ...(current as PolicyOptions), ...overrides });
  }

  close(a: number, b: number): boolean {
    if (a === b) return true;
    if (Math.abs(a - b) <= this.absTolerance) return true;
    if (b === 0) return Math.abs(a) <= this.absTolerance;
    return Math.abs(a - b) / Math.abs(b) <= this.relTolerance;
  }
}

export const STRICT = new Policy({ relTolerance: 0.005, unmatchedPercent: "flag", ignoreBelow: 10 });
export const LENIENT = new Policy({ relTolerance: 0.05, unmatchedPercent: "pass", precision: "relative" });
