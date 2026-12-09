/**
 * One deterministic eval case, graded the way the Python package grades it (figured.evals).
 *
 * A case is a finished agent run (`messages`, optional `system` and `tools`), a bare array of
 * messages, an answer with the rows it was written from (`answer` or `output`, and `rows`), or an
 * answer with the sources it was written from (`sources`, optional `question`, `system`, `history`).
 * Its status is ok, warn, confirm, block (runs), ungrounded (answers against rows), unsourced (answers
 * against sources), or error: a case figured cannot read is never reported as clean. The `figured eval` command line, which reads files and aggregates, is in
 * the Python package; this module has no Node APIs, so it runs anywhere.
 */

import { trace, type TraceOptions } from "./core.ts";
import { checkRun, UnrecognizedMessage } from "./agents/index.ts";
import type { AgentPolicy, AgentPolicyOptions } from "./agents/monitor.ts";
import { ground } from "./ground.ts";
import { isPlainObject } from "./py.ts";

export type CaseStatus = "ok" | "warn" | "confirm" | "block" | "ungrounded" | "unsourced" | "error";

export interface CaseResultDict {
  id: string;
  kind: "run" | "trace" | "ground" | "unknown";
  status: CaseStatus;
  checked: number;
  traced: number;
  findings: Record<string, unknown>[];
  explanation: string;
}

export interface CaseResult extends CaseResultDict {
  readonly passed: boolean;
}

function result(d: Omit<CaseResultDict, "checked" | "traced" | "findings" | "explanation"> & Partial<CaseResultDict>): CaseResult {
  const full: CaseResultDict = { checked: 0, traced: 0, findings: [], explanation: "", ...d };
  return { ...full, passed: full.status === "ok" };
}

function isObject(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

function errorText(e: unknown): string {
  return e instanceof Error ? `${e.name}: ${e.message}` : String(e);
}

/** Check one case. Never throws on bad input: a case it cannot read gets status "error". */
export function evaluateCase(
  raw: unknown,
  policy?: AgentPolicy | AgentPolicyOptions | null,
  caseId = "",
  traceOptions: TraceOptions = {},
): CaseResult {
  // a transcript, or an OpenTelemetry trace export of a run
  const c = Array.isArray(raw) || (isPlainObject(raw) && Array.isArray(raw.resourceSpans)) ? { messages: raw } : raw;
  if (!isObject(c)) {
    const t = c === null ? "NoneType" : typeof c === "number" ? (Number.isInteger(c) ? "int" : "float") : typeof c === "string" ? "str" : typeof c;
    return result({ id: caseId, kind: "unknown", status: "error", explanation: `a case is an object or a list, not ${t}` });
  }
  const id = String(c.id ?? caseId);
  const answer = c.answer !== undefined ? c.answer : c.output;
  if (answer !== undefined && answer !== null && "rows" in c) {
    let report;
    try {
      report = trace(String(answer), c.rows, { ...traceOptions, ...(isObject(c.options) ? (c.options as TraceOptions) : {}) });
    } catch (e) {
      return result({ id, kind: "trace", status: "error", explanation: errorText(e) });
    }
    const checked = report.results.filter((r) => r.status !== "ignored").length;
    const bad = report.ungrounded;
    return result({
      id,
      kind: "trace",
      status: report.ok ? "ok" : "ungrounded",
      checked,
      traced: checked - bad.length,
      findings: bad.map((v) => ({ type: "ungrounded", severity: "warn", value: v })),
      explanation: report.explain(),
    });
  }
  if (answer !== undefined && answer !== null && "sources" in c) {
    let g;
    try {
      g = ground(String(answer), c.sources, {
        question: (c.question as string | string[] | null | undefined) ?? null,
        system: (c.system as string | null | undefined) ?? null,
        history: c.history === undefined || c.history === null ? [] : (c.history as string[]),
        policy: policy ?? null,
      });
    } catch (e) {
      return result({ id, kind: "ground", status: "error", explanation: errorText(e) });
    }
    const bad = g.unsourced;
    return result({
      id,
      kind: "ground",
      status: g.ok ? "ok" : "unsourced",
      checked: g.checks.length,
      traced: g.checks.length - bad.length,
      findings: bad.map((v) => ({ type: "unsourced", severity: "warn", value: v })),
      explanation: g.explain(),
    });
  }
  if ("messages" in c) {
    let run;
    try {
      run = checkRun(c.messages as Iterable<unknown>, policy, { system: (c.system as string) ?? null, tools: (c.tools as unknown[]) ?? null });
    } catch (e) {
      const why = e instanceof UnrecognizedMessage ? `unreadable transcript: ${e.message}` : errorText(e);
      return result({ id, kind: "run", status: "error", explanation: why });
    }
    const sev = new Set(run.findings.map((f) => f.severity));
    const status: CaseStatus = sev.has("block") ? "block" : sev.has("confirm") ? "confirm" : sev.size ? "warn" : "ok";
    return result({
      id,
      kind: "run",
      status,
      checked: run.checks.length,
      traced: run.checks.length - run.unsourced.length,
      findings: run.findings.map((f) => f.toDict() as unknown as Record<string, unknown>),
      explanation: run.explain(),
    });
  }
  return result({ id, kind: "unknown", status: "error", explanation: 'a case needs "messages", or "answer" and "rows" or "sources"' });
}

export interface GradingResult {
  pass: boolean;
  score: number;
  reason: string;
  componentResults: { pass: boolean; score: number; reason: string }[];
}

function findingText(f: Record<string, unknown>): string {
  return f.message ? String(f.message) : `${String(f.value)} not traced`;
}

/** A case result as promptfoo's GradingResult; byte for byte what figured.promptfoo.grading returns. */
export function grading(r: CaseResultDict, allow: readonly string[] = ["ok"]): GradingResult {
  const pass = allow.includes(r.status);
  const score = r.checked ? r.traced / r.checked : pass ? 1 : 0;
  let reason = r.status !== "error" ? `${r.status}: ${r.traced}/${r.checked} values traced` : `error: ${r.explanation}`;
  if (r.findings.length) reason += " · " + findingText(r.findings[0]!);
  return {
    pass,
    score: Math.round(score * 1e6) / 1e6,
    reason,
    componentResults: r.findings.map((f) => ({ pass: false, score: 0, reason: findingText(f) })),
  };
}
