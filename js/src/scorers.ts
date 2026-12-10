/**
 * figured as a scorer in the eval tools teams already use: one deterministic score per output, with no
 * model call, so it never flakes and costs nothing per case. Same results as figured.scorers in Python.
 *
 *     import { score } from "@nisheshshukla/figured/scorers";
 *     score("Order ORD-88231 ships March 14.", { sources: [{ order_id: "ORD-88213" }] });
 *     // { name: "figured", score: 0.5, passed: false, status: "unsourced", checked: 2, ... }
 *
 * `score` checks an output against `rows` (every number must trace to them, as `trace`) or `sources`
 * (every identifier, email, URL, date, time and amount must be in them or the question, as `ground`). The
 * score is the share of values found; `passed` is true only when every value was.
 *
 * - Braintrust: `braintrust()` is a scorer, `Eval(..., { scores: [braintrust()] })`; rows or sources come
 *   from the case's `metadata` (or `input`, when it is an object), under "rows" or "sources".
 * - LangSmith: `langsmith()` is an evaluator, `evaluate(target, { evaluators: [langsmith()] })`; rows or
 *   sources come from the example's inputs, then its outputs, then the run's inputs.
 * - Langfuse, or anything that stores a number and a comment: `score(...)` gives both.
 */

import { evaluateCase } from "./evals.ts";
import { str } from "./py.ts";

export interface ScoreOptions {
  rows?: unknown;
  sources?: unknown;
  question?: unknown;
  system?: string | null;
  name?: string;
}

export interface Score {
  name: string;
  score: number;
  passed: boolean;
  status: string;
  checked: number;
  traced: number;
  missing: string[];
  reason: string;
}

const round6 = (x: number): number => Math.round(x * 1e6) / 1e6;

/** One output checked against `rows` or `sources`: name, score (the share of values found), passed, status, checked, traced, the values not found, and a one-line reason. */
export function score(output: unknown, opts: ScoreOptions = {}): Score {
  const name = opts.name ?? "figured";
  const c: Record<string, unknown> = { answer: output === null || output === undefined ? "" : str(output) };
  const hasRows = opts.rows !== null && opts.rows !== undefined;
  if (hasRows) c.rows = opts.rows;
  else {
    c.sources = opts.sources ?? [];
    if (opts.question !== null && opts.question !== undefined) c.question = opts.question;
    if (opts.system !== null && opts.system !== undefined) c.system = opts.system;
  }
  const r = evaluateCase(c);
  const missing = r.findings.filter((f) => f.value !== null && f.value !== undefined).map((f) => String(f.value));
  const value = r.checked ? r.traced / r.checked : r.passed ? 1 : 0;
  let reason: string;
  if (r.status === "error") reason = `error: ${r.explanation}`;
  else if (missing.length) {
    reason = `${r.traced} of ${r.checked} values found; not in the ${hasRows ? "rows" : "sources"}: ` + missing.slice(0, 5).join(", ");
    if (missing.length > 5) reason += ` and ${missing.length - 5} more`;
  } else if (r.checked) reason = `${r.traced} of ${r.checked} values found`;
  else reason = "no values to check";
  return { name, score: round6(value), passed: r.passed, status: r.status, checked: r.checked, traced: r.traced, missing, reason };
}

function pick(key: string, places: readonly unknown[]): unknown {
  for (const p of places) {
    if (typeof p === "object" && p !== null && !Array.isArray(p)) {
      const v = (p as Record<string, unknown>)[key];
      if (v !== null && v !== undefined) return v;
    }
  }
  return undefined;
}

function from(places: readonly unknown[], output: unknown, rowsKey: string, sourcesKey: string, name: string): Score {
  return score(output, { rows: pick(rowsKey, places), sources: pick(sourcesKey, places), question: pick("question", places), name });
}

/** A Braintrust scorer: called with the case's { input, output, expected, metadata }, it returns { name, score, metadata }. */
export function braintrust(rowsKey = "rows", sourcesKey = "sources", name = "figured") {
  const scorer = (args: { input?: unknown; output?: unknown; expected?: unknown; metadata?: unknown }) => {
    const s = from([args.metadata, args.input], args.output, rowsKey, sourcesKey, name);
    return { name, score: s.score, metadata: { passed: s.passed, status: s.status, checked: s.checked, traced: s.traced, missing: s.missing, reason: s.reason } };
  };
  Object.defineProperty(scorer, "name", { value: name });
  return scorer;
}

/**
 * A LangSmith evaluator: called with (run, example), it returns { key, score, comment }. The output is the
 * run's "output" (or "answer"), or the run's outputs as a whole when it is a string.
 */
export function langsmith(rowsKey = "rows", sourcesKey = "sources", name = "figured") {
  const evaluator = (run: { outputs?: unknown; inputs?: unknown }, example?: { inputs?: unknown; outputs?: unknown }) => {
    const outputs = run.outputs ?? {};
    const o = outputs as Record<string, unknown>;
    const output = typeof outputs === "object" && outputs !== null && !Array.isArray(outputs) ? ("output" in o ? o.output : o.answer) : outputs;
    const s = from([example?.inputs, example?.outputs, run.inputs], output, rowsKey, sourcesKey, name);
    return { key: name, score: s.score, comment: s.reason };
  };
  Object.defineProperty(evaluator, "name", { value: name });
  return evaluator;
}
