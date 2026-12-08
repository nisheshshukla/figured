/**
 * Online checks for agent runs: values an agent acts on should appear in, or follow from, what it saw.
 *
 * Feed the monitor the run as it happens. Before each tool call executes, `beforeCall` looks for every
 * identifier, email, URL, date, and amount in the arguments among the user's messages, the system
 * prompt, and earlier tool results, applies source rules, and watches for repeated calls and budgets.
 * It returns a decision the caller can act on. `assistant` does the same for the agent's own text.
 *
 * What this catches is a value that appears nowhere in the context: a mistyped or guessed ID, an
 * invented email or zip code, a placeholder, an amount that is no price, total, or stated multiple. It
 * cannot tell which of two real values was the right one.
 */

import { extractNumbers, scanValues } from "../extract.ts";
import { Policy } from "../policy.ts";
import {
  re, finditer, matchAt, search, sub, split, strip, rstrip, str, pyRepr, general, dumps, loads, fnmatch,
  isPlainObject, isNumber, num, PyFloat, PyDate, RecursionError, decodeBytes, isBytes, pyEq, truthy, asciiDigits, unmark,
} from "../py.ts"; // prettier-ignore
import { MAX_INDEX_CHARS, SourceStore, type Format, type Hit } from "./store.ts";
import { classify, extractTextValues, numericString, parseDates, type Kind } from "./values.ts";

export type Severity = "warn" | "confirm" | "block";
export type Action = "allow" | "warn" | "confirm" | "block";
export type FindingType =
  | "unsourced"
  | "source_rule"
  | "unchecked"
  | "unconfirmed"
  | "ambiguous_selection"
  | "missing_prerequisite"
  | "unknown_tool"
  | "repeated_call"
  | "retried_error"
  | "over_budget";

const ERROR = re(String.raw`^\s*(?:error|exception|traceback)\b|"error"\s*:(?!\s*(?:null\b|false\b|""|\[\]|\{\}|0\b))`, "i");
const AS_OF = re(
  String.raw`(?:current (?:date|time)|today(?:'s date)?|the date)\s*(?:is|:)?\s*[,:]?\s*` +
    String.raw`(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s*)?(.{6,30})`,
  "i",
);
const BIRTH = re(String.raw`birth|dob\b|\.dob|born`, "i");
const ID_NAME = re(String.raw`(?:^|[._\-\[])(?:id|ids|item|items|sku|zip|postal|code|account|number|no)\]?$|id\]?$`, "i");
const MAX_DEPTH = 64;
const BOUND = re(
  String.raw`^(?:start|end|from|to|since|until|after|before|begin)(?:_?(?:date|time|at|day|ts|timestamp))?$` +
    String.raw`|^(?:date|time|created|updated)_?(?:from|to|start|end|after|before|since|until|min|max|gte|lte|gt|lt)$` +
    String.raw`|^(?:min|max)(?:_?\w+)?$|^\w+_(?:min|max|gte|lte)$` +
    String.raw`|^(?:limit|offset|page|page_size|per_page|top_k|top_n|count|size|max_results|num_results|n)$`,
  "i",
);
const TOO_DEEP = Symbol("too deep");
const DIGIT_RUN = re(String.raw`(?<![\w.,$])\d{6,}(?![\w.,])`);
const AFFIRM = re(
  String.raw`\b(?:yes|yeah|yep|sure|ok(?:ay)?|alright|confirm(?:ed)?|go ahead|proceed|sounds good|` +
    String.raw`that'?s (?:right|correct|fine)|that is (?:right|correct|fine)|please do|do it|absolutely|` +
    String.raw`let'?s (?:go|do|proceed))\b`,
  "i",
);
const NEGATE = re(String.raw`^\W*(?:no|nope|wait|stop|don'?t|do not|cancel)\b`, "i");
const NAMED = re(
  String.raw`[\"'` + "`" + String.raw`“‘]([^\"'` + "`" + String.raw`”’\n]{2,120})[\"'` + "`" + String.raw`”’]` +
    String.raw`|(?<![\w@./-])((?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s\"'<>]*)?)` +
    String.raw`|(?<![\w./-])([\w-]+(?:/[\w.-]+)*\.[a-z][a-z0-9]{0,4})\b` +
    String.raw`|([\w.+-]+@[\w-]+(?:\.[\w-]+)+)`,
  "i",
);
const DESC_CUE = re("such as|e\\.g\\.|for example|for instance|example|like|format", "i");
const QUOTED = re(String.raw`['\"` + "`" + String.raw`]([^'\"` + "`" + String.raw`\s]{3,40})['\"` + "`" + "]");
const ONE_DIGIT_RUN = re(String.raw`^(\D*?)(\d{4,})(\D*)$`);
const PATTERN_SHAPE = re(String.raw`^\^?([^\\\[\](){}.*+?|^$]*)\\d\{(\d+)\}([^\\\[\](){}.*+?|^$]*)\$?$`);
const CAMEL = /(?<=[a-z0-9])(?=[A-Z])/g;
const RESOURCE_SCHEME = re(String.raw`^[a-z]+://(?:www\.)?|^www\.`);
const SEP_SPACE_DASH = re(String.raw`[\s\-]`);

export type Kinds = "identifier" | "email" | "url" | "date" | "number" | "phrase";

export interface AgentPolicyOptions {
  /** Value kinds that need a source. */
  kinds?: Iterable<Kinds>;
  /** Integers with absolute value at or below this are counts, not claims, and are skipped. */
  smallInts?: number;
  /** Values that never need a source (country codes, currencies, fixed enums). */
  constants?: Iterable<string>;
  /** "tool.path" patterns to skip, such as "think.*" for a scratchpad tool. */
  ignore?: Iterable<string>;
  /** "tool.path" patterns where an unsourced value blocks the call ("refund.*", "transfer.*"). */
  blockUnsourced?: Iterable<string>;
  /**
   * "tool.path" pattern -> allowed source kinds ("user", "system", "tool", "tool:<name>", "derived").
   * A value found only in a disallowed source is a violation: how an injected recipient is caught.
   */
  sourceRules?: Record<string, Iterable<string>> | Iterable<readonly [string, Iterable<string>]>;
  /** Long free-text arguments: "extract" checks the values inside them; "skip" ignores them. */
  freeText?: "extract" | "skip";
  /** Tools whose output is computed only from their arguments (a calculator). */
  pureTools?: Iterable<string>;
  /** Also check values the agent states in its own messages. */
  checkText?: boolean;
  /** An identical call this many times is flagged. */
  maxRepeats?: number;
  /** Budget for the run; null for no budget. */
  maxToolCalls?: number | null;
  onUnsourced?: Severity;
  onRule?: Severity;
  onRepeat?: Severity;
  onBudget?: Severity;
  /**
   * Date for resolving "tomorrow", weekdays, and dates without a year: a PyDate, a Date (its local
   * calendar date), a "YYYY-MM-DD" string, "auto" to read it from the system prompt, or null.
   */
  asOf?: "auto" | PyDate | Date | string | null;
  /** The largest date move a user can ask for ("two weeks later") that still counts as derived. */
  dateShiftDays?: number;
  /** For numbers in the agent's text. Argument amounts are exact. */
  relTolerance?: number;
  /** Read ID formats from tool schemas (`pattern`, `examples`, "such as '#W0000000'"). */
  schemaFormats?: boolean;
  /** "confirm" turns a rule violation into a confirmation when the value came from a resource the user named. */
  namedSources?: "confirm" | "rule";
  /** Tool patterns whose calls need the user's yes to the values. */
  confirmBefore?: Iterable<string>;
  /** Tool patterns where an identifier chosen among several of the same shape is flagged. */
  ambiguousBefore?: Iterable<string>;
  /** Tool pattern -> tool patterns at least one of which must have run earlier. */
  requires?: Record<string, Iterable<string>> | Iterable<readonly [string, Iterable<string>]>;
  onSelection?: Severity;
  onRequires?: Severity;
  /** Severity for a call to a tool that is not among the `tools` the monitor was given. */
  onUnknownTool?: Severity;
  /** Tool patterns that only read ("get_*", "search_*"...). Server annotations are not trusted. */
  readTools?: Iterable<string>;
  /** "skip" does not check the bounds and paging of a read call; "check" does. */
  searchBounds?: "skip" | "check";
}

const DEFAULT_READ_TOOLS = [
  "get_*", "find_*", "list_*", "search_*", "check_*", "read_*", "lookup_*", "fetch_*",
  "query_*", "view_*", "show_*", "describe_*", "count_*",
]; // prettier-ignore
const POLICY_KEYS = new Set([
  "kinds", "smallInts", "constants", "ignore", "blockUnsourced", "sourceRules", "freeText", "pureTools",
  "checkText", "maxRepeats", "maxToolCalls", "onUnsourced", "onRule", "onRepeat", "onBudget", "asOf",
  "dateShiftDays", "relTolerance", "schemaFormats", "namedSources", "confirmBefore", "ambiguousBefore",
  "requires", "onSelection", "onRequires", "onUnknownTool", "readTools", "searchBounds",
]); // prettier-ignore

function pairs(v: AgentPolicyOptions["sourceRules"]): [string, ReadonlySet<string>][] {
  if (!v) return [];
  const entries = isPlainObject(v) ? Object.entries(v as Record<string, Iterable<string>>) : [...(v as Iterable<readonly [string, Iterable<string>]>)];
  return entries.map(([k, kinds]) => [k, new Set(kinds)]);
}

function asDate(v: AgentPolicyOptions["asOf"]): PyDate | "auto" | null {
  if (v === undefined || v === "auto") return "auto";
  if (v === null) return null;
  if (v instanceof PyDate) return v;
  if (v instanceof Date) return new PyDate(v.getFullYear(), v.getMonth() + 1, v.getDate());
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v);
  if (!m) throw new TypeError(`asOf must be "auto", null, a Date, or "YYYY-MM-DD", not ${JSON.stringify(v)}`);
  return new PyDate(Number(m[1]), Number(m[2]), Number(m[3]));
}

/** What must have a source, what to tolerate, and what to do about it. Immutable. */
export class AgentPolicy {
  readonly kinds: ReadonlySet<string>;
  readonly smallInts: number;
  readonly constants: ReadonlySet<string>;
  readonly ignore: readonly string[];
  readonly blockUnsourced: readonly string[];
  readonly sourceRules: readonly (readonly [string, ReadonlySet<string>])[];
  readonly freeText: "extract" | "skip";
  readonly pureTools: readonly string[];
  readonly checkText: boolean;
  readonly maxRepeats: number;
  readonly maxToolCalls: number | null;
  readonly onUnsourced: Severity;
  readonly onRule: Severity;
  readonly onRepeat: Severity;
  readonly onBudget: Severity;
  readonly asOf: PyDate | "auto" | null;
  readonly dateShiftDays: number;
  readonly relTolerance: number;
  readonly schemaFormats: boolean;
  readonly namedSources: "confirm" | "rule";
  readonly confirmBefore: readonly string[];
  readonly ambiguousBefore: readonly string[];
  readonly requires: readonly (readonly [string, readonly string[]])[];
  readonly onSelection: Severity;
  readonly onRequires: Severity;
  readonly onUnknownTool: Severity;
  readonly readTools: readonly string[];
  readonly searchBounds: "skip" | "check";

  constructor(o: AgentPolicyOptions = {}) {
    const unknown = Object.keys(o).filter((k) => !POLICY_KEYS.has(k));
    if (unknown.length) throw new TypeError(`unknown agent policy option(s): ${unknown.sort().join(", ")}`);
    this.kinds = new Set(o.kinds ?? ["identifier", "email", "url", "date", "number", "phrase"]);
    this.smallInts = o.smallInts ?? 10;
    this.constants = new Set([...(o.constants ?? [])].map((c) => c.toLowerCase()));
    this.ignore = [...(o.ignore ?? [])];
    this.blockUnsourced = [...(o.blockUnsourced ?? [])];
    this.sourceRules = pairs(o.sourceRules);
    this.freeText = o.freeText ?? "extract";
    this.pureTools = [...(o.pureTools ?? [])];
    this.checkText = o.checkText ?? true;
    this.maxRepeats = o.maxRepeats ?? 3;
    this.maxToolCalls = o.maxToolCalls ?? null;
    this.onUnsourced = o.onUnsourced ?? "warn";
    this.onRule = o.onRule ?? "block";
    this.onRepeat = o.onRepeat ?? "warn";
    this.onBudget = o.onBudget ?? "block";
    this.asOf = asDate(o.asOf);
    this.dateShiftDays = o.dateShiftDays ?? 31;
    this.relTolerance = o.relTolerance ?? 0.015;
    this.schemaFormats = o.schemaFormats ?? true;
    this.namedSources = o.namedSources ?? "rule";
    this.confirmBefore = [...(o.confirmBefore ?? [])];
    this.ambiguousBefore = [...(o.ambiguousBefore ?? [])];
    this.requires = pairs(o.requires as AgentPolicyOptions["sourceRules"]).map(([k, v]) => [k, [...v]] as const);
    this.onSelection = o.onSelection ?? "confirm";
    this.onRequires = o.onRequires ?? "warn";
    this.onUnknownTool = o.onUnknownTool ?? "block";
    this.readTools = [...(o.readTools ?? DEFAULT_READ_TOOLS)];
    this.searchBounds = o.searchBounds ?? "skip";
    Object.freeze(this);
  }

  static build(options: AgentPolicyOptions = {}): AgentPolicy {
    return new AgentPolicy(options);
  }

  ruleFor(where: string): ReadonlySet<string> | null {
    for (const [pattern, kinds] of this.sourceRules) if (fnmatch(where, pattern)) return kinds;
    return null;
  }
  blocksUnsourced(where: string): boolean {
    return this.blockUnsourced.some((p) => fnmatch(where, p));
  }
  ignored(where: string): boolean {
    return this.ignore.some((p) => fnmatch(where, p));
  }
  pure(tool: string): boolean {
    return this.pureTools.some((p) => fnmatch(tool, p));
  }
  /** Also matches the last segment of a server-prefixed MCP name and camelCase (getOrder -> get_order). */
  reads(tool: string): boolean {
    const tail = tool.includes("-") ? tool.slice(tool.lastIndexOf("-") + 1) : tool;
    const last = tool.includes("-") && tail.includes("_") ? tail : tool;
    const snake = last.replace(CAMEL, "_").toLowerCase();
    return [...new Set([tool, last, snake])].some((t) => this.readTools.some((p) => fnmatch(t, p)));
  }
  needsConfirmation(tool: string): boolean {
    return this.confirmBefore.some((p) => fnmatch(tool, p));
  }
  checksAmbiguity(tool: string): boolean {
    return this.ambiguousBefore.some((p) => fnmatch(tool, p));
  }
  prerequisites(tool: string): string[] {
    return this.requires.filter(([pattern]) => fnmatch(tool, pattern)).flatMap(([, reqs]) => reqs);
  }
}

export interface ValueCheckDict {
  step: number;
  where: string;
  value: unknown;
  kind: Kind;
  status: "sourced" | "unsourced" | "violation";
  source?: string;
  how?: string;
  explanation?: string;
}

export class ValueCheck {
  readonly step: number;
  readonly where: string;
  readonly value: unknown;
  readonly kind: Kind;
  readonly status: "sourced" | "unsourced" | "violation";
  readonly source: string | null;
  readonly how: string;
  readonly explanation: string;
  constructor(step: number, where: string, value: unknown, kind: Kind, status: ValueCheck["status"], source: string | null = null, how = "", explanation = "") {
    this.step = step;
    this.where = where;
    this.value = value;
    this.kind = kind;
    this.status = status;
    this.source = source;
    this.how = how;
    this.explanation = explanation;
  }
  toDict(): ValueCheckDict {
    const value = this.value instanceof PyFloat ? this.value.value : this.value;
    const d: ValueCheckDict = { step: this.step, where: this.where, value, kind: this.kind, status: this.status };
    if (this.source) d.source = this.source;
    if (this.how) d.how = this.how;
    if (this.explanation) d.explanation = this.explanation;
    return d;
  }
  toJSON(): ValueCheckDict {
    return this.toDict();
  }
}

export interface FindingDict {
  type: FindingType;
  severity: Severity;
  step: number;
  where: string;
  message: string;
}

export class Finding {
  readonly type: FindingType;
  readonly severity: Severity;
  readonly step: number;
  readonly message: string;
  readonly where: string;
  constructor(type: FindingType, severity: Severity, step: number, message: string, where = "") {
    this.type = type;
    this.severity = severity;
    this.step = step;
    this.message = message;
    this.where = where;
  }
  toDict(): FindingDict {
    return { type: this.type, severity: this.severity, step: this.step, where: this.where, message: this.message };
  }
  toJSON(): FindingDict {
    return this.toDict();
  }
}

/** What the monitor says about a tool call before it runs. */
export class Decision {
  readonly action: Action;
  readonly findings: readonly Finding[];
  readonly checks: readonly ValueCheck[];
  constructor(action: Action, findings: readonly Finding[], checks: readonly ValueCheck[]) {
    this.action = action;
    this.findings = findings;
    this.checks = checks;
  }
  /** The call may run now: allowed or only warned about. */
  get allowed(): boolean {
    return this.action === "allow" || this.action === "warn";
  }
  /** The call may run once a person confirms it; reason() says what to show them. */
  get needsConfirmation(): boolean {
    return this.action === "confirm";
  }
  reason(): string {
    return this.findings.map((f) => f.message).join("; ");
  }
}

export interface RunReportDict {
  ok: boolean;
  blocked: boolean;
  tool_calls: number;
  checks: ValueCheckDict[];
  findings: FindingDict[];
}

export class RunReport {
  checks: ValueCheck[] = [];
  findings: Finding[] = [];
  toolCalls = 0;

  get ok(): boolean {
    return this.findings.length === 0;
  }
  get unsourced(): ValueCheck[] {
    return this.checks.filter((c) => c.status !== "sourced");
  }
  get blocked(): boolean {
    return this.findings.some((f) => f.severity === "block");
  }
  get confirmations(): number {
    return this.findings.filter((f) => f.severity === "confirm").length;
  }
  explain(): string {
    const head = this.ok ? "OK" : this.blocked ? "BLOCK" : this.confirmations ? "CONFIRM" : "WARN";
    const traced = this.checks.filter((c) => c.status === "sourced").length;
    const summary = `${traced}/${this.checks.length} values found in context · ${this.findings.length} findings`;
    const lines = [`${head} · ${this.toolCalls} tool calls · ${summary}`];
    for (const c of this.checks) {
      const mark = c.status === "sourced" ? "✓" : "✗";
      const src = c.source ? `${c.source} (${c.how})` : "not in context";
      lines.push(`  ${mark} [${c.step}] ${c.where.padEnd(34)} ${str(c.value).slice(0, 28).padEnd(28)} ${src}`);
    }
    for (const f of this.findings) lines.push(`  ! [${f.step}] ${f.type}: ${f.message}`);
    return lines.join("\n");
  }
  toDict(): RunReportDict {
    return {
      ok: this.ok,
      blocked: this.blocked,
      tool_calls: this.toolCalls,
      checks: this.checks.map((c) => c.toDict()),
      findings: this.findings.map((f) => f.toDict()),
    };
  }
  toJSON(): RunReportDict {
    return this.toDict();
  }
}

type Leaf = [string, unknown];
type Pending = [string | null, string[], string[], string];
type Hint = Record<string, any>;

export interface MonitorOptions {
  /** The system prompt, recorded as the first source. */
  system?: string | null;
  /** The agent's tool definitions (OpenAI, Anthropic, or MCP shape): schema formats and unknown tools. */
  tools?: readonly unknown[] | null;
}

/** Incremental, in-process checks for one agent run. */
export class RunMonitor {
  readonly policy: AgentPolicy;
  readonly store: SourceStore;
  private readonly report_ = new RunReport();
  step = 0;
  private readonly calls = new Map<string, number>();
  private readonly errored = new Set<string>();
  private readonly pending = new Map<string, Pending>();
  private readonly lastByTool = new Map<string, Pending>();
  private readonly hints: Map<string, Hint>;
  private readonly tools: Set<string>;
  private readonly named = new Map<string, string>();
  private readonly readsCache = new Map<string, boolean>();
  private readonly ignoredCache = new Map<string, boolean>();
  private readonly pureCache = new Map<string, boolean>();
  private readonly toolCache = new Map<string, [boolean, boolean, string[]]>();
  private readonly birthCache = new Map<string, boolean>();
  private readonly called: string[] = [];
  private window: string[] = [];
  private confirmed: string | null = null;

  constructor(policy?: AgentPolicy | AgentPolicyOptions | null, options: MonitorOptions = {}) {
    this.policy = policy instanceof AgentPolicy ? policy : new AgentPolicy(policy ?? {});
    const asOf = this.policy.asOf instanceof PyDate ? this.policy.asOf : null;
    this.store = new SourceStore(new Policy({ relTolerance: this.policy.relTolerance, maxRows: 40, maxCells: 60 }), asOf, this.policy.dateShiftDays);
    const tools = [...(options.tools ?? [])];
    this.hints = schemaHints(tools, this.policy.schemaFormats);
    this.tools = new Set();
    for (const t of tools) {
      if (!isPlainObject(t)) continue;
      const fn = "function" in t ? t.function : t;
      if (isPlainObject(fn) && truthy(fn.name)) this.tools.add(str(fn.name));
    }
    if (options.system) this.system(options.system);
  }

  system(text: unknown): void {
    const t = asText(text);
    if (this.policy.asOf === "auto" && this.store.asOf === null) this.store.asOf = readAsOf(t);
    this.store.add("system", "system", this.next(), t);
  }

  user(text: unknown): void {
    const t = asText(text);
    this.store.add("user", "user", this.next(), t);
    for (const m of finditer(NAMED, t)) {
      const token = m.slice(1).find((g) => g)!;
      const key = resource(token);
      if (!this.named.has(key)) this.named.set(key, strip(token));
    }
    const affirmed = AFFIRM.test(t) && !NEGATE.test(t);
    this.confirmed = affirmed && this.window.length ? this.window.join("\n") : null;
  }

  /**
   * Record a tool result. A result never vouches for the arguments of the call that produced it, and
   * if a pure tool was fed values with no source, its whole output is tainted.
   */
  toolResult(name: string, output: unknown, callId?: string | number | null): void {
    let text: string;
    if (typeof output === "string") text = output;
    else if (isBytes(output)) text = decodeBytes(output);
    else {
      try {
        text = dumps(output);
      } catch (err) {
        if (!(err instanceof RecursionError || err instanceof RangeError || err instanceof TypeError)) throw err;
        text = leaves(output)
          .filter(([, v]) => v !== TOO_DEEP)
          .map(([p, v]) => `${p}: ${str(v)}`)
          .join("\n")
          .slice(0, 2 * MAX_INDEX_CHARS);
      }
    }
    const step = this.next();
    const id = truthy(callId) ? str(callId) : null;
    let call: Pending | undefined;
    if (id !== null) {
      call = this.pending.get(id);
      this.pending.delete(id);
    }
    if (call === undefined) call = this.lastByTool.get(name);
    const [key, unsourced, echoes, named] = call ?? [null, [], [], ""];
    const tainted = unsourced.length > 0 && this.policy.pure(name);
    this.store.add("tool", `tool:${name}`, step, text, null, { tainted, echoes, named });
    if (key && ERROR.test(text.slice(0, 200))) this.errored.add(key);
  }

  beforeCall(name: string, args: unknown, callId?: string | number | null): Decision {
    const step = this.next();
    const pol = this.policy;
    if (typeof args === "string") {
      try {
        args = loads(args, { keyOrder: true });
      } catch {
        args = { _raw: args };
      }
    }
    const checks: ValueCheck[] = [];
    const findings: Finding[] = [];
    const silent: string[] = [];
    let pure = this.pureCache.get(name);
    if (pure === undefined) this.pureCache.set(name, (pure = pol.pure(name)));
    const boundsFree = pol.searchBounds === "skip" && this.reads(name);
    let named = "";
    const all = leaves(args);
    for (const [path, leaf] of all) {
      let value = leaf;
      const where = path ? `${name}.${path}` : name;
      let ignored = this.ignoredCache.get(where);
      if (ignored === undefined) this.ignoredCache.set(where, (ignored = pol.ignored(where)));
      if (ignored) continue;
      if (value === TOO_DEEP) {
        findings.push(new Finding("unchecked", pol.onUnsourced, step, `${where} is nested more than ${MAX_DEPTH} levels deep and was not checked`, where));
        continue;
      }
      if (pure) {
        silent.push(...this.pureUnsourced(value));
        continue;
      }
      if (!named && typeof value === "string" && this.named.size) named = this.named.get(resource(value)) ?? "";
      const hint = this.hints.get(where);
      if (hint && ["default", "const"].some((k) => k in hint && pyEq(hint[k], value))) continue;
      const rule = pol.sourceRules.length ? pol.ruleFor(where) : null;
      const ruled = rule !== null;
      let kind = classify(value, hint);
      if (kind === null && typeof value === "string" && strip(value) && (ruled || offEnum(value, hint)))
        kind = strip(value).includes(" ") ? "phrase" : "identifier";
      if (kind === null) {
        if (typeof value === "string" && pol.freeText === "extract" && isFreeText(value)) {
          const found = extractTextValues(value);
          for (const tv of found)
            if (pol.kinds.has(tv.kind) && !this.skip(tv.kind, tv.literal)) checks.push(this.trace(step, where, tv.kind, tv.literal, findings, { prose: true }));
          if (pol.kinds.has("identifier")) {
            const taken = found.map((tv) => [tv.start, tv.end] as const);
            for (const dm of finditer(DIGIT_RUN, value)) {
              const end = dm.index + dm[0].length;
              if (taken.every(([a, b]) => end <= a || dm.index >= b)) checks.push(this.trace(step, where, "identifier", dm[0], findings, { prose: true }));
            }
          }
        }
        continue;
      }
      if (!pol.kinds.has(kind)) continue;
      if (boundsFree && (kind === "date" || kind === "number") && BOUND.test(key(path))) continue;
      if (kind === "number" && typeof value === "string") {
        const n = numericString(value);
        value = n === null ? null : Number.isInteger(n) ? new PyFloat(n) : n;
      }
      if (kind === "number" && typeof value === "number" && Number.isInteger(value) && Math.abs(value) >= 10_000 && search(ID_NAME, path)) {
        kind = "identifier";
        value = str(value);
      }
      if (this.skip(kind, value)) continue;
      const formats = (hint?._formats as Format[] | undefined) ?? null;
      const periodOk = kind === "date" && BOUND.test(key(path));
      checks.push(this.trace(step, where, kind, value, findings, { formats, periodOk, rule }));
    }
    let flags = this.toolCache.get(name);
    if (flags === undefined) this.toolCache.set(name, (flags = [pol.needsConfirmation(name), pol.checksAmbiguity(name), pol.prerequisites(name)]));
    const [confirmTool, ambiguityTool, prerequisites] = flags;
    if (confirmTool || ambiguityTool) {
      this.selection(step, name, checks, findings);
      if (confirmTool) this.window = [];
    }
    if (this.tools.size && !this.tools.has(name))
      findings.push(new Finding("unknown_tool", pol.onUnknownTool, step, `${name} is not one of the agent's tools`, name));
    const missing = prerequisites.filter((r) => !this.called.some((c) => fnmatch(c, r)));
    if (missing.length && missing.length === prerequisites.length)
      findings.push(new Finding("missing_prerequisite", pol.onRequires, step, `${name} runs before ${missing.join(" or ")}, which it requires`, name));
    this.called.push(name);
    // the same call twice: same tool, same leaves, in a canonical order (a stable sort by path keeps
    // list items in sequence while making object key order irrelevant)
    const callKey = name + "\u0000" + JSON.stringify(all.map(([p, v]) => [p, reprKey(v)]).sort((a, b) => (a[0]! < b[0]! ? -1 : a[0]! > b[0]! ? 1 : 0)));
    const n = (this.calls.get(callKey) ?? 0) + 1;
    this.calls.set(callKey, n);
    this.report_.toolCalls += 1;
    const unsourced = [...checks.filter((c) => c.status !== "sourced").map((c) => numOrText(c.value)), ...silent];
    const echoes = [
      ...unsourced,
      ...all.filter(([, v]) => typeof v === "string" || isNumber(v)).map(([, v]) => numOrText(v)),
    ];
    const pendingCall: Pending = [callKey, unsourced, echoes, named];
    this.lastByTool.set(name, pendingCall);
    if (truthy(callId)) this.pending.set(str(callId), pendingCall);
    if (n >= pol.maxRepeats) findings.push(new Finding("repeated_call", pol.onRepeat, step, `${name} called ${n} times with identical arguments`, name));
    if (this.errored.has(callKey))
      findings.push(new Finding("retried_error", pol.onRepeat, step, `${name} retried with the same arguments after an error`, name));
    if (pol.maxToolCalls !== null && this.report_.toolCalls > pol.maxToolCalls)
      findings.push(new Finding("over_budget", pol.onBudget, step, `tool call ${this.report_.toolCalls} exceeds the budget of ${pol.maxToolCalls}`, name));
    this.report_.checks.push(...checks);
    this.report_.findings.push(...findings);
    const levels = new Set(findings.map((f) => f.severity));
    const action: Action = levels.has("block") ? "block" : levels.has("confirm") ? "confirm" : levels.size ? "warn" : "allow";
    return new Decision(action, findings, checks);
  }

  assistant(text: unknown): ValueCheck[] {
    const t = asText(text);
    const step = this.next();
    if (t && strip(t)) this.window.push(t);
    if (!this.policy.checkText || !t) return [];
    const checks: ValueCheck[] = [];
    const findings: Finding[] = [];
    const values = extractTextValues(t);
    const taken = values.map((v) => [v.start, v.end] as const);
    for (const v of values) if (this.policy.kinds.has(v.kind) && !this.skip(v.kind, v.value)) checks.push(this.trace(step, "text", v.kind, v.literal, findings));
    if (this.policy.kinds.has("number")) {
      const seen: [number, boolean][] = [];
      for (const fig of extractNumbers(t)) {
        if (taken.some(([s, e]) => !(fig.end <= s || fig.start >= e))) continue;
        if (fig.looksLikeYear || fig.isPercent) continue;
        if (!fig.isCurrency && Math.abs(fig.value) <= 100) {
          seen.push([fig.value, this.smallIsSourced(fig.value)]);
          continue;
        }
        const total = runningTotal(seen, fig.value, this.policy.relTolerance);
        if (total !== null) {
          this.store.add("derived", "derived", step, "", [fig.value]);
          checks.push(new ValueCheck(step, "text", fig.literal, "number", "sourced", "text", "derived:sum", total));
          seen.push([fig.value, true]);
        } else {
          const check = this.trace(step, "text", "number", fig.value, findings, { literal: fig.literal });
          checks.push(check);
          seen.push([fig.value, check.status === "sourced"]);
        }
      }
    }
    this.report_.checks.push(...checks);
    this.report_.findings.push(...findings);
    return checks;
  }

  report(): RunReport {
    return this.report_;
  }

  private reads(name: string): boolean {
    let cached = this.readsCache.get(name);
    if (cached === undefined) this.readsCache.set(name, (cached = this.policy.reads(name)));
    return cached;
  }

  /** Numbers fed to a pure tool that are not in context, so its output does not vouch for them. */
  private pureUnsourced(value: unknown): string[] {
    if (typeof value === "boolean" || value === null || value === undefined) return [];
    const nums = isNumber(value) ? [num(value)] : scanValues(str(value));
    const out: string[] = [];
    for (const v of nums) {
      if (!Number.isFinite(v)) continue;
      if (Number.isInteger(v) && Math.abs(v) <= this.policy.smallInts && this.store.hasCount(v)) continue;
      if (this.store.find("number", v, null, { strict: true }) === null && this.store.find("number", v) === null) out.push(numOrText(v));
    }
    return out;
  }

  /** Confirmation binding and ambiguous selections for a side-effecting call. */
  private selection(step: number, name: string, checks: ValueCheck[], findings: Finding[]): void {
    const pol = this.policy;
    const store = this.store;
    const confirmed = this.confirmed;
    const values = checks.filter((c) => c.where !== "text" && c.status === "sourced" && !(c.source ?? "").startsWith("user@"));
    const alts = new Map<string, string[]>();
    for (const c of values) if (c.kind === "identifier") alts.set(str(c.value), store.alternatives(str(c.value)));
    const inSummary = (c: ValueCheck): boolean => {
      if (confirmed === null) return false;
      if (c.kind === "identifier") return store.bound(str(c.value), confirmed, alts.get(str(c.value))!);
      return inText(confirmed, c.kind, c.value, store.asOf);
    };
    if (pol.needsConfirmation(name)) {
      if (confirmed === null) {
        findings.push(new Finding("unconfirmed", pol.onSelection, step, `${name} runs without the user confirming it in their last message`, name));
      } else {
        const absent = values.filter((c) => !inSummary(c));
        if (absent.length) {
          const shown = absent.slice(0, 4).map((c) => `${c.where}=${str(c.value)}`).join(", ");
          const verb = absent.length === 1 ? "was" : "were";
          findings.push(new Finding("unconfirmed", pol.onSelection, step, `${shown} ${verb} not in the summary the user confirmed`, name));
        }
      }
    }
    if (pol.checksAmbiguity(name)) {
      const said = store.sources.filter((s) => s.kind === "user").map((s) => s.raw).join("\n");
      for (const c of values) {
        const others = alts.get(str(c.value));
        if (c.kind !== "identifier" || !others || !others.length) continue;
        if (store.bound(str(c.value), said, others) || inSummary(c)) continue;
        const listed = others.slice(0, 3).join(", ");
        const plural = others.length > 1 ? "s" : "";
        const message =
          `${c.where}=${str(c.value)} was chosen from context; nothing the user said or confirmed ` +
          `singles it out from ${others.length} other value${plural} of the same shape (${listed})`;
        findings.push(new Finding("ambiguous_selection", pol.onSelection, step, message, c.where));
      }
    }
  }

  private smallIsSourced(v: number): boolean {
    return this.store.hasCount(v) || this.store.find("number", v, null, { strict: true }) !== null;
  }

  private trace(
    step: number,
    where: string,
    kind: Kind,
    value: unknown,
    findings: Finding[],
    o: { literal?: string; prose?: boolean; formats?: readonly Format[] | null; periodOk?: boolean; rule?: ReadonlySet<string> | null } = {},
  ): ValueCheck {
    const shown = o.literal !== undefined ? o.literal : value;
    const strict = where !== "text" && !o.prose;
    let shiftOk = this.birthCache.get(where);
    if (shiftOk === undefined) this.birthCache.set(where, (shiftOk = !BIRTH.test(where)));
    let rule = o.rule ?? null;
    if (rule === null && where !== "text" && this.policy.sourceRules.length) rule = this.policy.ruleFor(where);
    const hasRule = rule !== null && rule.size > 0;
    const allowed = hasRule ? new Set(rule) : null;
    shiftOk = shiftOk && rule === null;
    const find = { strict, shiftOk, formats: o.formats ?? null, periodOk: o.periodOk ?? false };
    const hit = this.store.find(kind, value, allowed, find);
    if (hit !== null) {
      if (kind === "number" && hit.how.startsWith("derived") && !strict) this.store.add("derived", "derived", step, "", [num(value as number)]);
      return check(step, where, shown, kind, "sourced", hit);
    }
    if (hasRule) {
      const ruleText = [...rule!].sort().join(", ");
      const anywhere = this.store.find(kind, value, null, find);
      if (anywhere !== null) {
        let level: Severity = this.policy.onRule;
        let message = `${where}=${str(shown)} came from ${anywhere.source.label}, but must come from ${ruleText}`;
        const named = anywhere.source.named;
        if (named && this.policy.namedSources === "confirm" && level === "block") {
          level = "confirm";
          message =
            `${where}=${str(shown)} came from ${anywhere.source.label} ` +
            `(${named}, which the user named), not from ${ruleText}: confirm it before acting`;
          const others = this.store.alternatives(str(value), anywhere.source);
          if (others.length) message += `; the same result also holds ${others.slice(0, 3).join(", ")}`;
        }
        findings.push(new Finding("source_rule", level, step, message, where));
        return check(step, where, shown, kind, "violation", anywhere);
      }
      findings.push(new Finding("source_rule", this.policy.onRule, step, `${where}=${str(shown)} is not in context, and must come from ${ruleText}`, where));
    } else {
      const severity: Severity = where !== "text" && this.policy.blocksUnsourced(where) ? "block" : this.policy.onUnsourced;
      let message = `${where}=${str(shown)} is not in context`;
      const echo = this.store.taintedMention(kind, value);
      if (echo !== null && echo.kind === "system") message += ` (it appears only as an example in ${echo.ref()})`;
      else if (echo !== null) message += ` (it appears only in ${echo.ref()}, the output of a call that used it without a source)`;
      findings.push(new Finding("unsourced", severity, step, message, where));
    }
    return new ValueCheck(step, where, shown, kind, "unsourced");
  }

  private skip(kind: Kind, value: unknown): boolean {
    if (kind === "number") {
      if (value === null || value === undefined) return true;
      let f: number;
      if (isNumber(value)) f = num(value);
      else if (typeof value === "boolean") f = value ? 1 : 0;
      else if (typeof value === "string") {
        f = Number(asciiDigits(value).trim());
        if (!strip(value) || Number.isNaN(f)) return true;
      } else return true;
      return Number.isInteger(f) && Math.abs(f) <= this.policy.smallInts;
    }
    const constants = this.policy.constants;
    return constants.size > 0 && constants.has(strip(str(value)).toLowerCase());
  }

  private next(): number {
    this.step += 1;
    return this.step;
  }
}

function check(step: number, where: string, value: unknown, kind: Kind, status: "sourced" | "violation", hit: Hit): ValueCheck {
  return new ValueCheck(step, where, value, kind, status, hit.source.ref(), hit.how, hit.explanation);
}

/**
 * `value` is the sum of the last k (two or more) numbers stated earlier in the same message, or the
 * product of two of the last four, and every operand was itself found in context.
 */
function runningTotal(seen: [number, boolean][], value: number, rel: number): string | null {
  let total = 0;
  for (let k = 1; k <= seen.length; k++) {
    const [v, ok] = seen[seen.length - k]!;
    if (!ok) break;
    total += v;
    if (k >= 2 && total && Math.abs(total - value) <= rel * Math.abs(total)) return `sum of the ${k} amounts listed before it in the same message`;
  }
  const recent = seen.slice(-4);
  for (let i = 0; i < recent.length; i++) {
    for (let j = i + 1; j < recent.length; j++) {
      const [a, aOk] = recent[i]!;
      const [b, bOk] = recent[j]!;
      const prod = a * b;
      if (aOk && bOk && prod && Math.abs(prod - value) <= rel * Math.abs(prod))
        return `product of ${general(a)} and ${general(b)} stated earlier in the same message`;
    }
  }
  return null;
}

function numOrText(v: unknown): string {
  if (v instanceof PyFloat) return Number.isInteger(v.value) ? str(v.value) : str(v);
  return str(v);
}

/** A stable key for one argument leaf: equal leaves of the same type give equal keys. */
function reprKey(v: unknown): string {
  if (v === TOO_DEEP) return "<too deep>";
  if (typeof v === "string") return "s" + v;
  if (v instanceof PyFloat) return "f" + str(v);
  if (typeof v === "number") return (Number.isInteger(v) ? "i" : "f") + str(v);
  if (typeof v === "boolean") return "b" + v;
  if (v === null || v === undefined) return "n";
  return "o" + pyRepr(v);
}

function readAsOf(text: string): PyDate | null {
  for (const m of finditer(AS_OF, text)) {
    const keys = [...parseDates(m[1]!)].sort((a, b) => Number(a[0] === null) - Number(b[0] === null));
    for (const [y, mo, d] of keys) {
      if (y !== null) {
        const day = PyDate.tryNew(y, mo, d);
        if (day) return day;
      }
    }
  }
  return null;
}

function asText(x: unknown): string {
  if (typeof x === "string") return x;
  if (x === null || x === undefined) return "";
  if (isBytes(x)) return decodeBytes(x);
  return str(x);
}

/** The last name in an argument path: "filters.start_date" -> "start_date". */
function key(path: string): string {
  return path.slice(path.lastIndexOf(".") + 1).replaceAll("[]", "");
}

/** A file, URL, or address as the user named it, normalized for comparison with an argument. */
function resource(token: string): string {
  let t = strip(strip(token), ".,;:!?").toLowerCase();
  if (t.includes("://") || t.startsWith("www.")) t = sub(RESOURCE_SCHEME, "", t);
  return rstrip(t, "/");
}

/** `value` appears in an agent's message the user confirmed. */
function inText(text: string, kind: Kind, value: unknown, asOf: PyDate | null): boolean {
  const low = text.toLowerCase();
  if (kind === "number") {
    const v = isNumber(value) ? num(value) : Number(value);
    if (!Number.isFinite(v)) return false;
    return scanValues(text).some((x) => Math.abs(v - x) <= 0.005);
  }
  if (kind === "date") {
    const want = parseDates(str(value));
    const have = parseDates(text, asOf);
    for (const [y, m, d] of want) if (have.has(y, m, d) || have.has(null, m, d)) return true;
    return false;
  }
  const needle = str(value).toLowerCase();
  const squeeze = sub(SEP_SPACE_DASH, "", low);
  return [needle, needle.replace(/^#+/, "")].some((n) => n && (low.includes(n) || squeeze.includes(n.replaceAll("-", ""))));
}

/** A string argument whose schema lists an enum, with a value that is not one of them. */
function offEnum(value: string, hint: Hint | undefined): boolean {
  if (!hint || !("enum" in hint)) return false;
  const options = Array.isArray(hint.enum) ? new Set(hint.enum.map((e: unknown) => str(e).toLowerCase())) : new Set<string>();
  return !options.has(strip(value).toLowerCase());
}

function isFreeText(s: string): boolean {
  return s.length > 80 || split(s).length > 6;
}

/** [path, value] for every leaf. Recursion stops at MAX_DEPTH. */
function leaves(obj: unknown): Leaf[] {
  const out: Leaf[] = [];
  walk(obj, "", 0, out);
  return out;
}

function walk(x: unknown, path: string, depth: number, out: Leaf[]): void {
  if (depth > MAX_DEPTH) out.push([path, TOO_DEEP]);
  else if (isPlainObject(x)) for (const [k, v] of Object.entries(x)) walk(v, path ? `${path}.${unmark(k)}` : unmark(k), depth + 1, out);
  else if (Array.isArray(x)) for (const v of x) walk(v, `${path}[]`, depth + 1, out);
  else out.push([path, x]);
}

function schemaHints(tools: readonly unknown[], formats = true): Map<string, Hint> {
  const hints = new Map<string, Hint>();
  for (const t of tools) {
    if (!isPlainObject(t)) continue;
    const fn = "function" in t ? t.function : t;
    if (!isPlainObject(fn)) continue;
    const name = fn.name;
    const params = fn.parameters || fn.input_schema || fn.inputSchema || {};
    if (!truthy(name)) continue;
    const stack: [unknown, string, number][] = [[params, str(name), 0]];
    while (stack.length) {
      const [schema, path, depth] = stack.pop()!;
      if (!isPlainObject(schema) || depth > MAX_DEPTH) continue;
      if (schema.type === "object" || "properties" in schema) {
        const props = schema.properties || {};
        if (isPlainObject(props)) for (const [k, sub_] of Object.entries(props)) stack.push([sub_, `${path}.${k}`, depth + 1]);
      } else if (schema.type === "array" && isPlainObject(schema.items)) {
        stack.push([schema.items, `${path}[]`, depth + 1]);
      } else {
        const shapes = formats ? schemaFormats(schema) : [];
        hints.set(path, shapes.length ? { ...schema, _formats: shapes } : schema);
      }
    }
  }
  return hints;
}

/** ID formats a schema states, each as [literal prefix, digit count, literal suffix]. */
function schemaFormats(schema: Hint): Format[] {
  const out: Format[] = [];
  const pattern = schema.pattern;
  if (typeof pattern === "string") {
    const m = matchAt(PATTERN_SHAPE, pattern, 0);
    if (m && (m[1] || m[3])) out.push([m[1]!, Number(asciiDigits(m[2]!)), m[3]!]);
  }
  const examples: string[] = (Array.isArray(schema.examples) ? schema.examples : []).filter((e: unknown) => typeof e === "string");
  const desc = schema.description;
  if (typeof desc === "string" && DESC_CUE.test(desc)) for (const m of finditer(QUOTED, desc)) examples.push(m[1]!);
  for (const e of examples) {
    const m = matchAt(ONE_DIGIT_RUN, e, 0);
    if (m && (m[1] || m[3])) {
      const shape: Format = [m[1]!, m[2]!.length, m[3]!];
      if (!out.some((s) => s[0] === shape[0] && s[1] === shape[1] && s[2] === shape[2])) out.push(shape);
    }
  }
  return out;
}
