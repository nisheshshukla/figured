/**
 * Assertions for test runners (node:test, Vitest, Jest): they throw an Error with figured's
 * explanation when the check fails. Same statuses as figured.testing in Python.
 *
 *     import { assertGrounded, assertRunOk } from "@nisheshshukla/figured/testing";
 *     assertGrounded(answer, rows);
 *     assertRunOk(transcript, null, { allow: ["ok", "warn"] });
 */

import { evaluateCase, type CaseResult } from "./evals.ts";
import type { AgentPolicy, AgentPolicyOptions } from "./agents/monitor.ts";
import type { TraceOptions } from "./core.ts";

export class FiguredAssertionError extends Error {
  override name = "AssertionError";
  readonly result: CaseResult;
  constructor(message: string, result: CaseResult) {
    super(message);
    this.result = result;
  }
}

function check(r: CaseResult, allow: readonly string[]): CaseResult {
  if (!allow.includes(r.status)) throw new FiguredAssertionError(`figured: ${r.status} (allowed: ${allow.join(", ")})\n${r.explanation}`, r);
  return r;
}

/** Every number in `answer` traces to `rows`. */
export function assertGrounded(answer: string, rows: unknown, options: TraceOptions = {}): CaseResult {
  return check(evaluateCase({ answer, rows, options }), ["ok"]);
}

/** The transcript's status is one of `allow` (default: no findings at all). */
export function assertRunOk(
  messages: unknown[],
  policy?: AgentPolicy | AgentPolicyOptions | null,
  opts: { allow?: readonly string[]; system?: string | null; tools?: unknown[] | null } = {},
): CaseResult {
  return check(evaluateCase({ messages, system: opts.system ?? null, tools: opts.tools ?? null }, policy), opts.allow ?? ["ok"]);
}
