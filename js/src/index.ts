/**
 * figured: show your work.
 *
 * Verify that every number in an LLM-generated answer traces to the rows it was derived from. For
 * agent tool calls, import from "@nisheshshukla/figured/agents".
 *
 *     import { trace } from "@nisheshshukla/figured";
 *     trace("California has 39.3 million people.", [{ state: "CA", pop: 39346023 }]).ok; // true
 */

export { trace, type TraceOptions } from "./core.ts";
export { ground, GroundReport, type GroundOptions, type GroundReportDict, type GroundValueDict } from "./ground.ts";
export type { SupportQuote, SupportSentence } from "./support.ts";
export { blame, type Blame, type BlameVerdict, type Utilization, type UtilizedSentence, type UtilizedValue } from "./blame.ts";
export { buildEvidence, Cell, Evidence, ResultSet } from "./evidence.ts";
export { extractNumbers, scanValues, Figure } from "./extract.ts";
export { DERIVATIONS, LENIENT, STRICT, Policy, type PolicyOptions, type Derivation } from "./policy.ts";
export { Report, Result, type ReportDict, type ResultDict, type Status } from "./report.ts";
export { Match, Candidate, fmt } from "./derive.ts";
/** The audit log is also in "@nisheshshukla/figured/agents"; writing it to a file is "@nisheshshukla/figured/node". */
export { AuditLog, type AuditEntry, type AuditLogOptions, type AuditSink, type AuditWriter } from "./agents/audit.ts";

export const VERSION = "0.2.0";
/** The shared conformance vector set this build passes; the Python package reports the same number. */
export const VECTORS_VERSION = 1;
