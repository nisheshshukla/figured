/**
 * A promptfoo assertion. promptfoo loads assertions from files, so add a one-line file to your project:
 *
 *     // figured_assert.cjs
 *     module.exports = require("@nisheshshukla/figured/promptfoo").getAssert;
 *
 * and point the assertion at it:
 *
 *     assert:
 *       - type: javascript
 *         value: file://figured_assert.cjs
 *         config: { check: trace }        # optional: "trace" or "run"
 *
 * check "trace" (the default when the test has a `rows` var): every number in the output must trace to
 * `vars.rows` (an array or a JSON string; `config.rowsVar` names another var). check "run": the
 * transcript in `vars.messages` (`config.messagesVar`), or the output itself when it is a JSON
 * transcript, is replayed through checkRun; `config.policy` is passed to AgentPolicy. Only status "ok"
 * passes unless `config.allow` lists more, e.g. ["ok", "warn"]. Same results as figured.promptfoo.
 */

import { evaluateCase, grading, type GradingResult } from "./evals.ts";
import type { AgentPolicyOptions } from "./agents/monitor.ts";
import type { TraceOptions } from "./core.ts";

interface Context {
  vars?: Record<string, unknown>;
  config?: {
    check?: "trace" | "run";
    rowsVar?: string;
    messagesVar?: string;
    allow?: string[];
    options?: TraceOptions;
    policy?: AgentPolicyOptions;
  };
}

function parse(v: unknown): unknown {
  if (typeof v !== "string") return v;
  try {
    return JSON.parse(v);
  } catch {
    return v;
  }
}

export function getAssert(output: unknown, context?: Context | null): GradingResult {
  const cfg = context?.config ?? {};
  const vars = context?.vars ?? {};
  const rowsVar = cfg.rowsVar ?? "rows";
  const check = cfg.check ?? (rowsVar in vars ? "trace" : "run");
  const allow = cfg.allow?.length ? cfg.allow : ["ok"];
  if (check === "trace") {
    const c: Record<string, unknown> = { answer: typeof output === "string" ? output : JSON.stringify(output), rows: parse(vars[rowsVar] ?? []) };
    if (cfg.options) c.options = cfg.options;
    return grading(evaluateCase(c), allow);
  }
  const given = vars[cfg.messagesVar ?? "messages"];
  const messages = given !== undefined && given !== null ? parse(given) : parse(output);
  return grading(evaluateCase({ messages, system: vars.system ?? null }, cfg.policy ?? null), allow);
}

export default getAssert;
