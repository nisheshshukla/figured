/**
 * Checks for agent runs: values an agent acts on should appear in, or follow from, what it saw.
 *
 * Every identifier, email, URL, date, and amount an agent passes to a tool, or states in its answer, is
 * looked for in what the user said, the system prompt, and earlier tool results, including simple
 * arithmetic over those. `RunMonitor` checks each tool call before it executes (an online guardrail);
 * `checkRun` replays a finished transcript (an offline or trace-level eval).
 */

import { readEvents, type OnUnknown } from "./formats.ts";
import { AgentPolicy, RunMonitor, RunReport, type AgentPolicyOptions } from "./monitor.ts";
import { str } from "../py.ts";

export interface CheckRunOptions {
  system?: string | null;
  tools?: readonly unknown[] | null;
  /** What to do with a message of an unknown shape: throw (the default), warn, or skip it. */
  onUnknown?: OnUnknown;
}

/**
 * Replay a finished run through a RunMonitor.
 *
 * Reads OpenAI (Chat Completions and Responses), Anthropic, Gemini, Bedrock Converse, and LangChain
 * message shapes. A message it cannot read throws UnrecognizedMessage unless `onUnknown` is "warn" or
 * "ignore", so an unreadable transcript is never reported as clean.
 */
export function checkRun(
  messages: Iterable<unknown>,
  policy?: AgentPolicy | AgentPolicyOptions | null,
  options: CheckRunOptions | null = {},
): RunReport {
  options ??= {};
  const monitor = new RunMonitor(policy, { tools: options.tools ?? null });
  if (options.system) monitor.system(options.system);
  // argument strings keep integer-like keys in their written order, as beforeCall reads a string
  for (const [kind, ev] of readEvents(messages, null, options.onUnknown ?? "raise", true)) {
    if (kind === "system") monitor.system(ev.text);
    else if (kind === "user") monitor.user(ev.text);
    else if (kind === "assistant") monitor.assistant(ev.text);
    else if (kind === "call") monitor.beforeCall(str(ev.name), ev.args, ev.id ?? null);
    else if (kind === "result") monitor.toolResult(str(ev.name), ev.output, ev.id ?? null);
  }
  return monitor.report();
}

export { events, text as contentText, UnrecognizedMessage, type Event, type EventKind, type OnUnknown } from "./formats.ts";
export {
  AgentPolicy, Decision, Finding, RunMonitor, RunReport, Sink, ValueCheck, sinks,
  type Action, type AgentPolicyOptions, type DecisionDict, type FindingDict, type FindingType, type Kinds, type Question, type QuestionItem,
  type MonitorOptions, type RunReportDict, type Severity, type SinkDict, type SinkStatus, type ValueCheckDict,
} from "./monitor.ts"; // prettier-ignore
export { EVALUATION, evaluation, isOtlp, messagesFromOtlp, type OtelEvent } from "./otel.ts";
export { egress } from "./shell.ts";
export {
  AuditLog, redactValue,
  type AuditEntry, type AuditLogOptions, type AuditSink, type AuditWriter, type RecordOptions,
} from "./audit.ts"; // prettier-ignore
