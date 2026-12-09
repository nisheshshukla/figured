/** The one function: trace(text, rows) -> Report. */

import { bindRows, saysTotal } from "./bind.ts";
import { Index } from "./derive.ts";
import { buildEvidence, type Evidence } from "./evidence.ts";
import { cellNames, dated, extractNumbers, hedged, named, type Figure } from "./extract.ts";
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
  if (pol.ignoreNames && pol.derivations.has("text")) checked = names(body, checked, ev);
  if (pol.bind === "rows") checked = bindRows(body, checked, ev);
  return new Report(body, checked, ev.size, index, pol, check);
}

/**
 * An ungrounded figure that is part of a name is ignored, unless the table's text cells name things of
 * the same kind with numbers: then a wrong one is a wrong claim about the table.
 */
function names(text: string, checked: Result[], ev: Evidence): Result[] {
  let words: Set<string> | null = null;
  let out = checked;
  checked.forEach((r, i) => {
    // named() reads only plain integers of two to four digits; most figures fail that at once
    if (r.status !== "ungrounded" || !/^[0-9]{2,4}$/.test(r.figure.literal)) return;
    const w = named(text, r.figure);
    if (w.length === 0) return;
    words ??= cellNames(ev.results.flatMap((rs) => rs.texts));
    if (!w.some((x) => words!.has(x))) {
      if (out === checked) out = checked.slice();
      out[i] = new Result(r.figure, "ignored", null, "name");
    }
  });
  return out;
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
    const unit = fig.unit;
    match = index.lookup(fig.value, pol, fig.isPercent, unit, unit > 0 && hedged(text, fig), sums);
  } else match = index.lookup(fig.value, pol, fig.isPercent, 0, false, sums);
  if (match === null && fig.isRange) match = index.lookupRange(...fig.bounds, pol, fig.isPercent, sums);
  if (match !== null) return new Result(fig, "grounded", match);
  if (fig.isPercent && pol.unmatchedPercent === "pass")
    return new Result(fig, "ignored", null, "unmatched percent allowed by policy");
  return new Result(fig, "ungrounded");
}

function isYear(fig: Figure, pol: Policy, text = ""): boolean {
  if (!(pol.ignoreYears && fig.looksLikeYear)) return false;
  const [lo, hi] = pol.yearRange;
  return (lo <= fig.value && fig.value <= hi) || (1000 <= fig.value && fig.value < lo && dated(text, fig));
}
