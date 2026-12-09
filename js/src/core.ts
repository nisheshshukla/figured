/** The one function: trace(text, rows) -> Report. */

import { bindRows, saysTotal } from "./bind.ts";
import { Index } from "./derive.ts";
import { buildEvidence } from "./evidence.ts";
import { counted, dated, extractNumbers, hedged, named, rounding, type Figure } from "./extract.ts";
import { Policy, type PolicyOptions } from "./policy.ts";
import { decodeBytes, isBytes, str } from "./py.ts";
import { Report, Result } from "./report.ts";

export interface TraceOptions extends PolicyOptions {
  /** Several result sets, for answers written from more than one query. */
  results?: Iterable<unknown>;
  /** A base policy; the other options override it. */
  policy?: Policy;
}

/**
 * Check that every substantive number in `text` traces to `rows`: directly, or as a column sum,
 * mean, share of a total, or row sum (pairwise arithmetic with `derivations: "all"`).
 *
 * `rows` is one result set: an array of objects, an array of arrays, or a {columns, rows} object.
 */
export function trace(text: unknown, rows?: unknown, options: TraceOptions = {}): Report {
  const { results, policy, ...overrides } = options;
  const pol = (policy ?? new Policy()).withOverrides(overrides);
  const body = typeof text === "string" ? text : isBytes(text) ? decodeBytes(text) : text == null ? "" : str(text);
  const ev = buildEvidence(rows, results, pol.parseStrings, pol.derivations.has("text"), pol.bind === "rows");
  const figures = extractNumbers(body);
  if (ev.empty) return new Report(body, figures.map((f) => withoutEvidence(f, pol, body)), 0);
  const index = new Index(ev, pol);
  let checked = figures.map((f) => check(f, index, pol, body));
  if (pol.bind === "rows") checked = bindRows(body, checked, ev);
  return new Report(body, checked, ev.size, index, pol, check);
}

function withoutEvidence(fig: Figure, pol: Policy, text = ""): Result {
  if (isYear(fig, pol, text)) return new Result(fig, "ignored", null, "year");
  if (fig.isPercent) return new Result(fig, "ignored", null, "percent without evidence");
  if (Math.abs(fig.value) > pol.flagWithoutEvidenceAbove) return new Result(fig, "ungrounded", null, "no evidence");
  return new Result(fig, "ignored", null, "small");
}

function check(fig: Figure, index: Index, pol: Policy, text = ""): Result {
  if (isYear(fig, pol, text)) return new Result(fig, "ignored", null, "year");
  if (!(fig.isPercent || fig.isCurrency) && Math.abs(fig.value) <= pol.ignoreBelow)
    return new Result(fig, "ignored", null, "small");
  // a sum across one row is a candidate only where the answer says it is a total; read only when the
  // search gets that far
  const sums = (): boolean => saysTotal(text, fig.start, fig.end);
  let match: ReturnType<Index["lookup"]>;
  if (pol.precision === "written") {
    let unit = fig.unit;
    let hedge = unit > 0 && hedged(text, fig);
    if (fig.hasScale && !hedge && unit > 2 * Math.abs(fig.value) * pol.relTolerance) {
      // a scaled figure ("1.2M", "16 thousand", "₹48L") is rounded the way CLDR's compact formats round, to
      // two significant digits: it may be off by half that digit's place value, where that is wider than
      // relTolerance
      const r = rounding(fig.value, unit);
      if (r > Math.abs(fig.value) * pol.relTolerance) [unit, hedge] = [r, true];
    }
    match = index.lookup(fig.value, pol, fig.isPercent, unit, hedge, sums);
  } else match = index.lookup(fig.value, pol, fig.isPercent, 0, false, sums);
  if (match === null && fig.isRange) match = index.lookupRange(...fig.bounds, pol, fig.isPercent, sums);
  if (match !== null) return new Result(fig, "grounded", match);
  // a figure that is part of a name ("U-371", "800 metre freestyle") is not a claim, unless the table's
  // text cells name things of the same kind with numbers: then a wrong one is a wrong claim about it
  if (/^[0-9]{2,4}$/.test(fig.literal) && pol.ignoreNames && pol.derivations.has("text")) {
    const words = named(text, fig);
    if (words.length > 0) {
      const cells = index.cellNames();
      if (!words.some((w) => cells.has(w))) return new Result(fig, "ignored", null, "name");
    }
  }
  if (fig.isPercent && pol.unmatchedPercent === "pass")
    return new Result(fig, "ignored", null, "unmatched percent allowed by policy");
  return new Result(fig, "ungrounded");
}

function isYear(fig: Figure, pol: Policy, text = ""): boolean {
  if (!(pol.ignoreYears && fig.looksLikeYear)) return false;
  const [lo, hi] = pol.yearRange;
  if (dated(text, fig)) return 1000 <= fig.value && fig.value <= hi; // "in 1994", "since 1989"
  return lo <= fig.value && fig.value <= hi && !counted(text, fig);
}
