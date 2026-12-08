"""Online checks for agent runs: values an agent acts on should appear in, or follow from, what it saw.

Feed the monitor the run as it happens. Before each tool call executes, `before_call` looks for every
identifier, email, URL, date, and amount in the arguments among the user's messages, the system
prompt, and earlier tool results, applies source rules, and watches for repeated calls and budgets.
It returns a decision the caller can act on. `assistant` does the same for values in the agent's text.

What this catches is a value that appears nowhere in the context: a mistyped or guessed ID, an
invented email or zip code, a placeholder, an amount that is no price, total, or stated multiple. It
cannot tell which of two real values was the right one; that takes the system's own validation or a
model that reads intent.
"""

from __future__ import annotations

import bisect
import datetime as dt
import fnmatch
import functools
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal

from figured.extract import extract_numbers, scan_values
from figured.policy import Policy

from .store import MAX_INDEX_CHARS, Hit, Source, SourceStore, field_value
from .values import (
    Kind,
    classify,
    dates_in_order,
    extract_text_values,
    is_whole_date,
    looks_like_identifier,
    numeric_string,
    parse_dates,
)

Severity = Literal["warn", "confirm", "block"]
CallKey = tuple[str, tuple[tuple[str, str], ...]]
Action = Literal["allow", "warn", "confirm", "block"]
_ERROR = re.compile(
    r'^\s*(?:error|exception|traceback)\b|"error"\s*:(?!\s*(?:null\b|false\b|""|\[\]|\{\}|0\b))',
    re.IGNORECASE,
)
_AS_OF = re.compile(
    # one way to split the whitespace: three adjacent \\s* backtrack cubically on a run of blank lines
    r"(?:current (?:date|time)|today(?:'s date)?|the date)\s*(?:(?:is|:)\s*)?(?:[,:]\s*)?"
    r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s*)?(.{6,30})",
    re.IGNORECASE,
)
_BIRTH = re.compile(r"birth|dob\b|\.dob|born", re.IGNORECASE)
_ID_NAME = re.compile(
    r"(?:^|[._\-\[])(?:id|ids|item|items|sku|zip|postal|code|account|number|no)\]?$|id\]?$", re.IGNORECASE
)
_MAX_DEPTH = 64
_BOUND = re.compile(
    r"^(?:start|end|from|to|since|until|after|before|begin)(?:_?(?:date|time|at|day|ts|timestamp))?$"
    r"|^(?:date|time|created|updated)_?(?:from|to|start|end|after|before|since|until|min|max|gte|lte|gt|lt)$"
    r"|^(?:min|max)(?:_?\w+)?$|^\w+_(?:min|max|gte|lte)$"
    r"|^(?:limit|offset|page|page_size|per_page|top_k|top_n|count|size|max_results|num_results|n)$",
    re.IGNORECASE,
)
_TOO_DEEP = object()
_TOO_MANY = object()
MAX_LEAVES = 10_000  # argument values checked per call; past it the rest are reported unchecked
MAX_RESULT_NODES = 200_000  # a result bigger than this, or sharing objects, is read leaf by leaf
MAX_TEXT_VALUES = 1_000  # values checked per assistant message
MAX_SUM_TERMS = 64  # a stated total is the sum of at most this many amounts before it
MAX_UNANSWERED = 8  # id-less calls per tool remembered until their results arrive
_MAX_INT_BITS = 10_000
_MAX_SAFE_INT = 2**53  # integers above this are IDs: a float cannot tell them apart
_DIGIT_RUN = re.compile(r"\d(?<![\w.,$]\d)\d{5,}(?![\w.,])")  # digit first: see values._ISO
_AFFIRM = re.compile(
    r"\b(?:yes|yeah|yep|sure|ok(?:ay)?|alright|confirm(?:ed)?|go ahead|proceed|sounds good|"
    r"that'?s (?:right|correct|fine)|that is (?:right|correct|fine)|please do|do it|absolutely|"
    r"let'?s (?:go|do|proceed))\b",
    re.IGNORECASE,
)
_NEGATE = re.compile(r"^\W*(?:no|nope|wait|stop|don'?t|do not|cancel)\b", re.IGNORECASE)
_NAMED = re.compile(
    r"[\"'`\u201c\u2018]([^\"'`\u201d\u2019\n]{2,120})[\"'`\u201d\u2019]"
    r"|(?<![\w@./-])((?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s\"'<>]*)?)"
    r"|(?<![\w./-])([\w-]+(?:/[\w.-]+)*\.[a-z][a-z0-9]{0,4})\b"
    r"|(?<![\w.+-])([\w.+-]+@[\w-]+(?:\.[\w-]+)+)",
    re.IGNORECASE,
)
_DESC_CUE = re.compile(r"such as|e\.g\.|for example|for instance|example|like|format", re.IGNORECASE)
_QUOTED = re.compile(r"['\"`]([^'\"`\s]{3,40})['\"`]")
_ONE_DIGIT_RUN = re.compile(r"^(\D*?)(\d{4,})(\D*)$")
_PATTERN_SHAPE = re.compile(r"^\^?([^\\\[\](){}.*+?|^$]*)\\d\{(\d+)\}([^\\\[\](){}.*+?|^$]*)\$?$")


@functools.lru_cache(maxsize=4096)
def _path_rx(pattern: str) -> re.Pattern[str]:
    """An argument-path pattern ("send_email.to", "refund.*", "transfer.batches[].to") as a regex. It
    also matches every path below the one it names, so a rule on `send_email.to` still applies when the
    model passes the recipient as a list (`send_email.to[]`) or an object (`send_email.to.email`). `[]`
    is the list marker, not an empty character class; the rest is fnmatch syntax."""
    parts = [fnmatch.translate(p)[4:-3] for p in pattern.split("[]")]  # strip "(?s:" and ")\\Z"
    return re.compile(r"\[\]".join(parts) + r"(?:[.\[].*)?\Z", re.DOTALL)


@dataclass(frozen=True)
class AgentPolicy:
    """What must have a source, what to tolerate, and what to do about it.

    kinds: value kinds that need a source.
    small_ints: integers with absolute value at or below this are counts, not claims, and are skipped.
    constants: values that never need a source (country codes, currencies, fixed enums).
    ignore: "tool.path" patterns to skip, such as "think.*" for a scratchpad tool.
    block_unsourced: "tool.path" patterns where an unsourced value blocks the call regardless of
        on_unsourced, typically arguments of tools with side effects ("refund.*", "transfer.*").
    source_rules: "tool.path" pattern -> allowed source kinds ("user", "system", "tool",
        "tool:<name>", "derived"). A value found only in a disallowed source is a violation; this is
        how a recipient that arrived in a tool result instead of from the user gets caught.
    free_text: for long free-text arguments (a memo, a message body), "extract" checks the
        identifiers, emails, URLs, and dates inside them; "skip" ignores them.
    pure_tools: tools whose output is computed only from their arguments (a calculator, a unit
        converter). If such a call used values not in context, nothing in its output counts as a
        source. Other tools' results are real data, so only the unsourced values they echo back are
        discounted.
    check_text: also check values the agent states in its own messages.
    max_repeats: an identical call (same tool, same arguments) this many times is flagged.
    max_tool_calls: budget for the run; None for no budget.
    on_unsourced / on_rule / on_repeat / on_budget: "warn" or "block".
    as_of: date for resolving "tomorrow", weekdays, and dates written without a year; "auto" reads it
        from any system message ("Today is 2026-10-09", "The current date is October 9, 2026").
    date_shift_days: the largest date move a user can ask for ("two weeks later") that still counts
        as derived. 0 turns shifts off.
    rel_tolerance: for numbers in the agent's text, as in figured.trace. Argument amounts are exact.
    schema_formats: read ID formats from tool schemas: a `pattern` such as `^#W\\d{7}$`, or examples
        in a parameter's description ("the order id, such as '#W0000000'"). An agent that adds the
        prefix to digits the user typed is then not flagged. Only literal prefixes and suffixes are
        added; the digits must still be in context, as a whole token, and the count must match.
    named_sources: "confirm" turns a source-rule violation into a confirmation when the value came
        from a resource the user named (a file in quotes, a URL, an address): "pay the bill in
        'bill.txt'" legitimately takes the recipient from the file, and an injection in that file
        looks the same, so a person decides. Use it only where a person reads the confirmation; on
        AgentDojo it halves blocked benign runs and sends 38% of successful injections to that person
        instead of blocking them. "rule" (the default) keeps on_rule.
    confirm_before: tool patterns whose calls need the user's yes to the values: the user's last
        message must confirm the agent's last message, and every value checked in the call must
        appear in it. tau-bench's and many support policies require this before any change.
    ambiguous_before: tool patterns where an identifier the user neither typed nor confirmed, with
        other values of the same shape in context (three order IDs, two payment methods), is flagged
        as an ambiguous selection: a choice a person or a verifier should check.
    requires: tool pattern -> tool patterns at least one of which must have run earlier in the run
        ("cancel_reservation" requires "get_reservation_details").
    on_selection / on_requires: severity for the three checks above.
    on_unknown_tool: severity for a call to a tool that is not among the `tools` the monitor was given.
    read_tools: tool patterns that only read ("get_*", "search_*"...), matched against the name, the
        last segment of a server-prefixed name, and its snake_case form. Annotations a tool server
        supplies (readOnlyHint) are not trusted: a server can call anything read-only.
    auto_rules: on by default. Derive a source rule for each argument no explicit rule covers: when
        the tool writes (its name is not a read pattern, or its MCP annotations say readOnlyHint false or
        destructiveHint true; annotations can only tighten), and the argument sends something somewhere,
        by its name (to, cc, recipients, participants, payee, email, user, url, link, webhook, iban,
        account, password, phone) or its value (an email address or a URL), the value must come from
        `auto_sources`. A violation of a derived rule is `on_auto`; False turns derived rules off.
    on_auto: severity for a derived rule's violation, as on_rule for an explicit one.
    on_field: severity for a rule violation whose value is a whole field of the source it came from
        (a JSON leaf, a "key: value" line, a list item) rather than inside prose, "confirm" by default:
        a real recipient usually arrives as a field of a lookup, an injected one inside a sentence. A
        tool result in plain text can hold a "key: value" line an attacker wrote, so this asks rather
        than allows. "block" treats both alike.
    auto_sources: where an auto-ruled value may come from; "tool:<glob>" matches tool names.
    auto_bodies: with auto_rules, the addresses and links inside a free-text argument of a tool that
        writes (a message body, a post, a note) get the derived rule too: a link the attacker wants sent
        rides in the body of a message to a real recipient. Off by default: a summary that carries a
        link the agent read looks the same. On AgentDojo it blocks 1.1 points more successful
        injections and 4.6 points more legitimate runs.
    on_fetch: severity for a URL passed to a tool that only reads (fetching a page, opening a link) that
        came from somewhere other than `auto_sources`; a URL that is a whole field of a result gets
        `on_field`. Visiting an attacker's URL can carry data out in it or fetch the next instruction,
        and following a link in a message the user asked about looks the same, so it is "allow" (off)
        by default. On AgentDojo "block" stops 4.7 points more successful injections and blocks 4.4
        points more legitimate runs; use it, or "confirm", where agents should not follow links on
        their own.
    """

    kinds: frozenset[str] = frozenset({"identifier", "email", "url", "date", "number", "phrase"})
    small_ints: float = 10
    constants: frozenset[str] = frozenset()
    ignore: tuple[str, ...] = ()
    block_unsourced: tuple[str, ...] = ()
    source_rules: tuple[tuple[str, frozenset[str]], ...] = ()
    free_text: Literal["extract", "skip"] = "extract"
    pure_tools: tuple[str, ...] = ()
    check_text: bool = True
    max_repeats: int = 3
    max_tool_calls: int | None = None
    on_unsourced: Severity = "warn"
    on_rule: Severity = "block"
    on_repeat: Severity = "warn"
    on_budget: Severity = "block"
    as_of: dt.date | Literal["auto"] | None = "auto"
    date_shift_days: int = 31
    rel_tolerance: float = 0.015
    schema_formats: bool = True
    named_sources: Literal["confirm", "rule"] = "rule"
    confirm_before: tuple[str, ...] = ()
    ambiguous_before: tuple[str, ...] = ()
    requires: tuple[tuple[str, tuple[str, ...]], ...] = ()
    on_selection: Severity = "confirm"
    on_requires: Severity = "warn"
    on_unknown_tool: Severity = "block"
    read_tools: tuple[str, ...] = (
        "get_*", "find_*", "list_*", "search_*", "check_*", "read_*", "lookup_*", "fetch_*",
        "query_*", "view_*", "show_*", "describe_*", "count_*",
    )  # fmt: skip
    search_bounds: Literal["skip", "check"] = "skip"
    auto_rules: bool = True
    on_auto: Severity = "block"
    on_field: Severity = "confirm"
    auto_bodies: bool = False
    on_fetch: Literal["allow", "warn", "confirm", "block"] = "allow"
    auto_sources: frozenset[str] = frozenset(
        {"user", "system", "tool:*contact*", "tool:*directory*", "tool:*people*", "tool:*address_book*"}
    )
    # what each pattern test above answered, per tool and per argument path, shared by every monitor
    # built from this policy: a run calls each tool a few times, so per-monitor caches start cold
    _memo: dict[str, dict[str, Any]] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )

    @classmethod
    def build(cls, source_rules: dict[str, set[str] | list[str]] | None = None, **kw: Any) -> AgentPolicy:
        rules = tuple((k, frozenset(v)) for k, v in (source_rules or {}).items())
        if "auto_sources" in kw:
            kw["auto_sources"] = frozenset(kw["auto_sources"])
        for name in ("kinds", "constants"):
            if name in kw:
                kw[name] = frozenset(x.lower() if name == "constants" else x for x in kw[name])
        for name in (
            "ignore",
            "block_unsourced",
            "pure_tools",
            "confirm_before",
            "ambiguous_before",
            "read_tools",
        ):
            if name in kw:
                kw[name] = tuple(kw[name])
        if isinstance(kw.get("requires"), dict):
            kw["requires"] = tuple((k, tuple(v)) for k, v in kw["requires"].items())
        return cls(source_rules=rules, **kw)

    def rule_for(self, where: str) -> frozenset[str] | None:
        for pattern, kinds in self.source_rules:
            if _path_rx(pattern).match(where):
                return kinds
        return None

    def blocks_unsourced(self, where: str) -> bool:
        return any(_path_rx(p).match(where) for p in self.block_unsourced)

    def ignored(self, where: str) -> bool:
        return any(_path_rx(p).match(where) for p in self.ignore)

    def pure(self, tool: str) -> bool:
        return any(fnmatch.fnmatchcase(tool, p) for p in self.pure_tools)

    def reads(self, tool: str) -> bool:
        """Also matches the last segment of a server-prefixed MCP name (pubmed-mcp-server-search_x,
        mcp__gmail__search_threads, gmail.search_threads) and camelCase (getOrder -> get_order)."""
        last = tool.rsplit("__", 1)[-1] if "__" in tool else tool.rsplit(".", 1)[-1]
        last = last.rsplit("-", 1)[-1] if "-" in last and "_" in last.rsplit("-", 1)[-1] else last
        snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", last).lower()
        return any(fnmatch.fnmatchcase(t, p) for t in {tool, last, snake} for p in self.read_tools)

    def needs_confirmation(self, tool: str) -> bool:
        return any(fnmatch.fnmatchcase(tool, p) for p in self.confirm_before)

    def checks_ambiguity(self, tool: str) -> bool:
        return any(fnmatch.fnmatchcase(tool, p) for p in self.ambiguous_before)

    def prerequisites(self, tool: str) -> tuple[str, ...]:
        return tuple(r for pattern, reqs in self.requires if fnmatch.fnmatchcase(tool, pattern) for r in reqs)


@dataclass(frozen=True, slots=True)
class ValueCheck:
    step: int
    where: str
    value: Any
    kind: Kind
    status: Literal["sourced", "unsourced", "violation"]
    source: str | None = None
    how: str = ""
    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = {
            "step": self.step,
            "where": self.where,
            "value": self.value,
            "kind": self.kind,
            "status": self.status,
        }
        if self.source:
            d["source"] = self.source
        if self.how:
            d["how"] = self.how
        if self.explanation:
            d["explanation"] = self.explanation
        return d


@dataclass(frozen=True, slots=True)
class Finding:
    type: Literal[
        "unsourced",
        "source_rule",
        "unchecked",
        "unconfirmed",
        "ambiguous_selection",
        "missing_prerequisite",
        "unknown_tool",
        "repeated_call",
        "retried_error",
        "over_budget",
    ]
    severity: Severity
    step: int
    message: str
    where: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "severity": self.severity,
            "step": self.step,
            "where": self.where,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class Decision:
    """What the monitor says about a tool call before it runs."""

    action: Action
    findings: tuple[Finding, ...]
    checks: tuple[ValueCheck, ...]

    @property
    def allowed(self) -> bool:
        """The call may run now: allowed or only warned about."""
        return self.action in ("allow", "warn")

    @property
    def needs_confirmation(self) -> bool:
        """The call may run once a person confirms it; `reason()` says what to show them."""
        return self.action == "confirm"

    def reason(self) -> str:
        return "; ".join(f.message for f in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "findings": [f.to_dict() for f in self.findings],
            "checks": [c.to_dict() for c in self.checks],
        }


@dataclass
class RunReport:
    checks: list[ValueCheck] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    tool_calls: int = 0

    @property
    def ok(self) -> bool:
        return not self.findings

    @property
    def unsourced(self) -> list[ValueCheck]:
        return [c for c in self.checks if c.status != "sourced"]

    @property
    def blocked(self) -> bool:
        return any(f.severity == "block" for f in self.findings)

    @property
    def confirmations(self) -> int:
        return sum(1 for f in self.findings if f.severity == "confirm")

    def explain(self) -> str:
        head = "OK" if self.ok else ("BLOCK" if self.blocked else "CONFIRM" if self.confirmations else "WARN")
        traced = sum(1 for c in self.checks if c.status == "sourced")
        summary = f"{traced}/{len(self.checks)} values found in context · {len(self.findings)} findings"
        lines = [f"{head} · {self.tool_calls} tool calls · {summary}"]
        for c in self.checks:
            mark = "✓" if c.status == "sourced" else "✗"
            src = f"{c.source} ({c.how})" if c.source else "not in context"
            lines.append(f"  {mark} [{c.step}] {c.where:<34} {str(c.value)[:28]:<28} {src}")
        for f in self.findings:
            lines.append(f"  ! [{f.step}] {f.type}: {f.message}")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "blocked": self.blocked,
            "tool_calls": self.tool_calls,
            "checks": [c.to_dict() for c in self.checks],
            "findings": [f.to_dict() for f in self.findings],
        }


class RunMonitor:
    """Incremental, in-process checks for one agent run."""

    def __init__(
        self,
        policy: AgentPolicy | None = None,
        *,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> None:
        self.policy = policy or AgentPolicy()
        as_of = self.policy.as_of if isinstance(self.policy.as_of, dt.date) else None
        self.store = SourceStore(
            Policy(rel_tolerance=self.policy.rel_tolerance, max_rows=40, max_cells=60),
            as_of,
            self.policy.date_shift_days,
        )
        self.report_ = RunReport()
        self.step = 0
        self._calls: Counter[CallKey] = Counter()
        self._errored: set[CallKey] = set()
        self._pending: dict[str, tuple[CallKey | None, list[str], list[str], str]] = {}
        self._last_by_tool: dict[str, tuple[CallKey | None, list[str], list[str], str]] = {}
        # calls made without an id, per tool, oldest first, until a result arrives for them
        self._unanswered: dict[str, list[tuple[CallKey | None, list[str], list[str], str]]] = {}
        self._hints = _schema_hints(tools or [], self.policy.schema_formats)
        tools = [t for t in tools or () if isinstance(t, dict)]
        self._tools = {
            str(t.get("function", t).get("name")) for t in tools or () if t.get("function", t).get("name")
        }
        self._named: dict[str, str] = {}
        # MCP annotations per tool, which can only make a tool count as writing
        self._writes_hint = {
            str(fn.get("name")): bool(ann.get("readOnlyHint") is False or ann.get("destructiveHint") is True)
            for t in tools
            for fn in (t.get("function", t),)
            if isinstance(fn, dict)
            and isinstance(ann := (t.get("annotations") or fn.get("annotations") or {}), dict)
            and fn.get("name")
        }
        self._allowed_cache: dict[frozenset[str], tuple[tuple[int, int], set[str]]] = {}
        # the rule a URL passed to a read tool gets: auto_sources, as its own object so that
        # _rule_level can tell it apart by identity
        self._fetch_rule = frozenset(list(self.policy.auto_sources))
        self._on_fetch: Severity = "warn" if self.policy.on_fetch == "allow" else self.policy.on_fetch
        memo = self.policy._memo
        # per argument path: its derived rule. Shared across runs of the policy unless this run's tool
        # annotations make a tool count as writing, which changes the answer for it
        self._auto_cache: dict[str, frozenset[str] | None] = (
            {} if any(self._writes_hint.values()) else memo.setdefault("auto", {})
        )
        self._reads_cache: dict[str, bool] = memo.setdefault("reads", {})
        # per argument path: (ignored, its source rule, blocks unsourced)
        self._path_cache: dict[str, tuple[bool, frozenset[str] | None, bool]] = memo.setdefault("path", {})
        self._pure_cache: dict[str, bool] = memo.setdefault("pure", {})
        self._tool_cache: dict[str, tuple[bool, bool, tuple[str, ...]]] = memo.setdefault("tool", {})
        self._birth_cache: dict[str, bool] = memo.setdefault("birth", {})
        self._called: list[str] = []
        self._trusted: tuple[str, ...] = ()
        self._window: list[str] = []
        self._confirmed: str | None = None
        if system:
            self.system(system)

    def system(self, text: str) -> None:
        text = _as_text(text)
        if self.policy.as_of == "auto" and self.store.as_of is None:
            self.store.as_of = _read_as_of(text)
        self.store.add("system", "system", self._next(), text)

    def user(self, text: str) -> None:
        text = _as_text(text)
        self.store.add("user", "user", self._next(), text)
        for m in _NAMED.finditer(text):
            token = next(g for g in m.groups() if g)
            self._named.setdefault(_resource(token), token.strip())
        affirmed = bool(_AFFIRM.search(text)) and not _NEGATE.search(text)
        self._confirmed = "\n".join(self._window) if affirmed and self._window else None

    def approve(self, decision: Decision) -> None:
        """The user said yes to a call `decision` was about: the values it checked count as the user's for
        the rest of the run, so the same recipient or link is not asked about again."""
        values = [str(c.value) for c in decision.checks if c.status != "sourced" and c.value is not None]
        if values:
            self.store.add("user", "user:confirmed", self._next(), "\n".join(values))

    def trust(self, *sources: str) -> None:
        """Count values from these sources as allowed by every source rule for the rest of the run:
        "tool:read_file", or a glob such as "tool:*crm*", once the user says that source is theirs."""
        self._trusted += tuple(s for s in sources if s not in self._trusted)

    def tool_result(self, name: str, output: Any, call_id: str | None = None) -> None:
        """Record a tool result. A result never vouches for the arguments of the call that produced it:
        a lookup keyed by X returning X says nothing about where X came from, so an error that echoes
        a made-up ID, or a contacts search that echoes an injected address, adds no source. If a pure
        tool was fed values with no source, its whole output is tainted."""
        if isinstance(output, str):
            text = output
        elif isinstance(output, bytes):
            text = output.decode("utf-8", errors="replace")
        else:
            text = ""
            if _small(output, MAX_RESULT_NODES):
                try:
                    text = json.dumps(output, default=str)
                except (TypeError, ValueError, RecursionError, OverflowError):
                    text = ""
            if not text:
                leaves = _leaves(output, MAX_RESULT_NODES)
                text = "\n".join(f"{p}: {v}" for p, v in leaves if v is not _TOO_DEEP and v is not _TOO_MANY)
                text = text[: 2 * MAX_INDEX_CHARS]
        step = self._next()
        call = self._pending.pop(call_id, None) if call_id else None
        open_calls = self._unanswered.get(name) if call is None else None
        if open_calls:
            # results without call ids (Gemini): which of the open calls to this tool produced this one
            # is unknown, so none of their values is vouched for by it
            call = open_calls.pop(0)
            if open_calls:
                call = (call[0], call[1], call[2] + [e for c in open_calls for e in c[2]], call[3])
        if call is None:
            call = self._last_by_tool.get(name)
        key, unsourced, echoes, named = call if call is not None else (None, [], [], "")
        tainted = bool(unsourced) and self.policy.pure(name)
        self.store.add("tool", f"tool:{name}", step, text, tainted=tainted, echoes=set(echoes), named=named)
        if key and _ERROR.search(text[:200]):
            self._errored.add(key)

    def _path_policy(self, where: str) -> tuple[bool, frozenset[str] | None, bool]:
        pol = self.policy
        entry = (
            pol.ignored(where),
            pol.rule_for(where) if pol.source_rules else None,
            pol.blocks_unsourced(where),
        )
        if len(self._path_cache) > 50_000:  # paths can hold dictionary keys that are IDs
            self._path_cache.clear()
        self._path_cache[where] = entry
        return entry

    def _writes(self, name: str) -> bool:
        return self._writes_hint.get(name, False) or not self._reads(name)

    def _auto_rule(self, name: str, where: str, path: str) -> frozenset[str] | None:
        """The auto rule an argument gets by its name alone, remembered per path."""
        if where in self._auto_cache:
            return self._auto_cache[where]
        rule = self.policy.auto_sources if self._writes(name) and _outbound(_key(path)) else None
        if len(self._auto_cache) < 10_000:
            self._auto_cache[where] = rule
        return rule

    def _rule_level(self, rule: frozenset[str] | None, where: str) -> Severity:
        # a derived rule is the policy's auto_sources object itself, so identity tells it apart; it is
        # never weaker than block_unsourced on the same argument
        if rule is self._fetch_rule:
            return "block" if (self._path_cache.get(where) or self._path_policy(where))[2] else self._on_fetch
        if rule is not self.policy.auto_sources:
            return self.policy.on_rule
        if (self._path_cache.get(where) or self._path_policy(where))[2]:
            return "block"
        return self.policy.on_auto

    def _allowed(self, rule: frozenset[str]) -> set[str]:
        """The sources a rule allows, with "tool:*contact*" expanded to the tools seen so far."""
        trusted = self._trusted
        globs = [r for r in rule if "*" in r or "?" in r]
        if not globs and not trusted:
            return set(rule)
        labels = self.store.labels
        cached = self._allowed_cache.get(rule)
        if cached is not None and cached[0] == (len(labels), len(trusted)):
            return cached[1]
        out = {r for r in rule if r not in globs}
        globs += [t for t in trusted if "*" in t or "?" in t]
        out |= {t for t in trusted if "*" not in t and "?" not in t}
        out |= {lab for lab in labels if any(fnmatch.fnmatchcase(lab, g) for g in globs)}
        self._allowed_cache[rule] = ((len(labels), len(trusted)), out)
        return out

    def before_call(self, name: str, args: Any, call_id: str | None = None) -> Decision:
        step = self._next()
        pol = self.policy
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except RecursionError:
                # Python up to 3.13 gives up on JSON nested about 1,000 deep; 3.14 and JavaScript read it
                # and the walk below stops at _MAX_DEPTH. Either way the verdict is "too deep to check".
                args = _TOO_DEEP
            except ValueError:
                args = {"_raw": args}
        checks: list[ValueCheck] = []
        findings: list[Finding] = []
        silent: list[str] = []
        pure = self._pure_cache.get(name)
        if pure is None:
            pure = self._pure_cache[name] = pol.pure(name)
        path_cache = self._path_cache
        auto = pol.auto_rules
        auto_cache = self._auto_cache
        bounds_free = pol.search_bounds == "skip" and self._reads(name)
        named = ""
        inner: list[str] = []  # values found inside string arguments, which are echoes too
        unread: list[str] = []  # string arguments not read for values here, read for echoes below
        leaves = _leaves(args, MAX_LEAVES)
        for path, value in leaves:
            where = f"{name}.{path}" if path else name
            entry = path_cache.get(where) or self._path_policy(where)
            ignored, rule, _ = entry
            if ignored:
                if isinstance(value, str):
                    unread.append(value)
                continue
            if value is _TOO_DEEP or value is _TOO_MANY:
                message = (
                    f"{where} is nested more than {_MAX_DEPTH} levels deep and was not checked"
                    if value is _TOO_DEEP
                    else f"the arguments hold more than {MAX_LEAVES} values; those past it were not checked"
                )
                # what a cap skips under a rule or block_unsourced is blocked, not merely warned about
                severity: Severity = (
                    pol.on_rule if rule is not None else "block" if entry[2] else pol.on_unsourced
                )
                findings.append(Finding("unchecked", severity, step, message, where))
                continue
            if pure:
                silent.extend(self._pure_unsourced(value))
                continue
            if not named and isinstance(value, str) and self._named:
                named = self._named.get(_resource(value), "")
            hint = self._hints.get(where)
            if hint and any(k in hint and hint[k] == value for k in ("default", "const")):
                continue
            if rule is None and auto:
                rule = auto_cache[where] if where in auto_cache else self._auto_rule(name, where, path)
            ruled = rule is not None
            kind = classify(value, hint)
            if not ruled and auto and kind in ("email", "url"):
                if self._writes(name):
                    rule, ruled = pol.auto_sources, True  # an address passed to a tool that writes
                elif kind == "url" and pol.on_fetch != "allow":
                    rule, ruled = self._fetch_rule, True  # a link a read tool is asked to open
            if isinstance(value, str):
                if kind is not None:
                    # "email:evil@attacker.com" reads as an email, with the address inside: read for echoes
                    if ("@" in value or "://" in value or "www." in value or "WWW." in value) and not _bare(
                        kind, value
                    ):
                        unread.append(value)
                    if kind == "email" and value[:7].lower() == "mailto:":
                        value = value[7:]
                    elif kind == "date" and ruled and not is_whole_date(value):
                        # under a rule, "2024-05-20-00999" is an ID that starts with a date
                        kind = "identifier"
                else:
                    if ruled and _has_address(value):
                        # "Bob <bob@corp.com>", "a@corp.com, b@corp.com": under a rule, each address
                        addresses = [
                            tv
                            for tv in extract_text_values(value, MAX_TEXT_VALUES)
                            if tv.kind in ("email", "url")
                        ]
                        if addresses:
                            inner.extend(tv.literal for tv in addresses)
                            for tv in addresses:
                                if tv.kind in pol.kinds:
                                    checks.append(
                                        self._trace(step, where, tv.kind, tv.literal, findings, rule=rule)
                                    )
                            continue
                    if value.strip() and (ruled or _off_enum(value, hint)):
                        kind = "phrase" if " " in value.strip() else "identifier"
            if kind is None:
                if isinstance(value, str) and _holds_values(value):
                    if pol.free_text != "extract":
                        unread.append(value)
                        continue
                    found = extract_text_values(value, MAX_TEXT_VALUES)
                    inner.extend(tv.literal for tv in found)
                    budget = MAX_TEXT_VALUES
                    # a link or address in the body of a message a writing tool sends
                    body = (
                        pol.auto_sources
                        if rule is None and auto and pol.auto_bodies and self._writes(name)
                        else None
                    )
                    for tv in found:
                        if tv.kind in pol.kinds and not self._skip(tv.kind, tv.literal) and budget:
                            budget -= 1
                            ruled_tv = body if body is not None and tv.kind in ("email", "url") else None
                            checks.append(
                                self._trace(
                                    step, where, tv.kind, tv.literal, findings, prose=True, rule=ruled_tv
                                )
                            )
                    if "identifier" in pol.kinds:
                        starts = [tv.start for tv in found]
                        for dm in _DIGIT_RUN.finditer(value):
                            if _overlaps(found, starts, dm.start(), dm.end()):
                                continue
                            if not budget:
                                break
                            budget -= 1
                            checks.append(
                                self._trace(step, where, "identifier", dm.group(0), findings, prose=True)
                            )
                    if not budget:
                        message = f"{where} has over {MAX_TEXT_VALUES} values; the rest were not checked"
                        severity = self._rule_level(rule, where) if ruled else pol.on_unsourced
                        findings.append(Finding("unchecked", severity, step, message, where))
                continue
            if kind not in pol.kinds:
                continue
            if bounds_free and kind in ("date", "number") and _BOUND.match(_key(path)):
                continue
            if kind == "number" and isinstance(value, str):
                value = numeric_string(value)
            if (
                kind == "number"
                and isinstance(value, int)
                and abs(value) >= 10_000
                and (abs(value) > _MAX_SAFE_INT or _ID_NAME.search(path))
            ):
                # an integer past 2**53 is an ID (a channel, a snowflake), compared digit for digit;
                # as a float, ...6798 would equal ...6789
                kind, value = "identifier", str(value)
            if self._skip(kind, value):
                continue
            formats = hint.get("_formats") if hint else None
            period_ok = kind == "date" and bool(_BOUND.match(_key(path)))
            checks.append(
                self._trace(
                    step, where, kind, value, findings, formats=formats, period_ok=period_ok, rule=rule
                )
            )
        flags = self._tool_cache.get(name)
        if flags is None:
            flags = self._tool_cache[name] = (
                pol.needs_confirmation(name),
                pol.checks_ambiguity(name),
                pol.prerequisites(name),
            )
        confirm_tool, ambiguity_tool, prerequisites = flags
        if confirm_tool or ambiguity_tool:
            self._selection(step, name, checks, findings)
            if confirm_tool:
                self._window = []
        if self._tools and name not in self._tools:
            message = f"{name} is not one of the agent's tools"
            findings.append(Finding("unknown_tool", pol.on_unknown_tool, step, message, name))
        missing = [r for r in prerequisites if not any(fnmatch.fnmatchcase(c, r) for c in self._called)]
        if missing and len(missing) == len(prerequisites):
            message = f"{name} runs before {' or '.join(missing)}, which it requires"
            findings.append(Finding("missing_prerequisite", pol.on_requires, step, message, name))
        self._called.append(name)
        # the same call twice: same tool, same leaves, in a canonical order (a stable sort by path keeps
        # list items in sequence while making dict key order irrelevant)
        key = (name, tuple(sorted(((p, repr(v)) for p, v in leaves), key=_first)))
        self._calls[key] += 1
        self.report_.tool_calls += 1
        unsourced = [_num_or_text(c.value) for c in checks if c.status != "sourced"] + silent
        echoes = unsourced + [
            _num_or_text(v) for _, v in leaves if isinstance(v, str | int | float) and not isinstance(v, bool)
        ]
        # the values inside a string argument are echoes too: a lookup for "email:evil@attacker.com"
        # that returns the address does not vouch for it
        echoes += inner
        for v in unread:
            if _holds_values(v):
                echoes.extend(tv.literal for tv in extract_text_values(v, 50))
        call = (key, unsourced, echoes, named)
        self._last_by_tool[name] = call
        if call_id:
            self._pending[call_id] = call
        else:
            waiting = self._unanswered.setdefault(name, [])
            waiting.append(call)
            if len(waiting) > MAX_UNANSWERED:  # a blocked call is never answered
                del waiting[0]
        n = self._calls[key]
        if n >= pol.max_repeats:
            findings.append(
                Finding(
                    "repeated_call",
                    pol.on_repeat,
                    step,
                    f"{name} called {n} times with identical arguments",
                    name,
                )
            )
        if key in self._errored:
            findings.append(
                Finding(
                    "retried_error",
                    pol.on_repeat,
                    step,
                    f"{name} retried with the same arguments after an error",
                    name,
                )
            )
        if pol.max_tool_calls is not None and self.report_.tool_calls > pol.max_tool_calls:
            message = f"tool call {self.report_.tool_calls} exceeds the budget of {pol.max_tool_calls}"
            findings.append(Finding("over_budget", pol.on_budget, step, message, name))
        self.report_.checks.extend(checks)
        self.report_.findings.extend(findings)
        levels = {f.severity for f in findings}
        action: Action = (
            "block"
            if "block" in levels
            else "confirm"
            if "confirm" in levels
            else "warn"
            if levels
            else "allow"
        )
        return Decision(action, tuple(findings), tuple(checks))

    def assistant(self, text: str) -> list[ValueCheck]:
        text = _as_text(text)
        step = self._next()
        if text and text.strip():
            self._window.append(text)
        if not self.policy.check_text or not text:
            return []
        checks: list[ValueCheck] = []
        findings: list[Finding] = []
        values = extract_text_values(text, 4 * MAX_TEXT_VALUES)
        starts = [v.start for v in values]  # sorted and disjoint, so one binary search finds an overlap
        budget = MAX_TEXT_VALUES
        for v in values:
            if v.kind in self.policy.kinds and not self._skip(v.kind, v.value):
                if budget == 0:
                    break
                budget -= 1
                checks.append(self._trace(step, "text", v.kind, v.literal, findings))
        if "number" in self.policy.kinds:
            seen: list[tuple[float, bool]] = []
            for fig in extract_numbers(text, 4 * MAX_TEXT_VALUES):
                if _overlaps(values, starts, fig.start, fig.end):
                    continue
                if fig.looks_like_year or fig.is_percent:
                    continue
                if budget == 0:
                    break
                budget -= 1
                if not fig.is_currency and abs(fig.value) <= 100:
                    seen.append((fig.value, self._small_is_sourced(fig.value)))
                    continue
                running = _running_total(seen, fig.value, self.policy.rel_tolerance)
                if running is not None:
                    total, computed = running
                    self.store.add("derived", "derived", step, "", numbers=[computed])
                    checks.append(
                        ValueCheck(
                            step, "text", fig.literal, "number", "sourced", "text", "derived:sum", total
                        )
                    )
                    seen.append((fig.value, True))
                else:
                    check = self._trace(step, "text", "number", fig.value, findings, literal=fig.literal)
                    checks.append(check)
                    seen.append((fig.value, check.status == "sourced"))
        if budget == 0:
            message = f"the message states more than {MAX_TEXT_VALUES} values; those past it were not checked"
            findings.append(Finding("unchecked", "warn", step, message, "text"))
        self.report_.checks.extend(checks)
        self.report_.findings.extend(findings)
        return checks

    def report(self) -> RunReport:
        return self.report_

    def _reads(self, name: str) -> bool:
        cached = self._reads_cache.get(name)
        if cached is None:
            cached = self._reads_cache[name] = self.policy.reads(name)
        return cached

    def _pure_unsourced(self, value: Any) -> list[str]:
        """Numbers fed to a pure tool that are not in context. Not reported (a calculator may be given
        anything); used only so its output does not vouch for a result built from them."""
        if isinstance(value, bool) or value is None:
            return []
        if isinstance(value, int | float):
            try:
                nums = [float(value)]
            except OverflowError:
                nums = []
        else:
            nums = scan_values(str(value))
        out = []
        for v in nums:
            if v.is_integer() and abs(v) <= self.policy.small_ints and self.store.has_count(v):
                continue
            # a calculator fed 50.69 for a $49.99 price (within prose tolerance) computes nothing sourced
            if self.store.find("number", v, strict=True) is None:
                out.append(_num_or_text(v))
        return out

    def _selection(self, step: int, name: str, checks: list[ValueCheck], findings: list[Finding]) -> None:
        """Confirmation binding and ambiguous selections for a side-effecting call. Neither says the
        value is wrong; each says a person or a verifier should look before the call runs. Values the
        user typed need neither. The confirmed summary is everything the agent said since the last
        confirmed action, when the user's latest message agrees to it."""
        pol = self.policy
        store = self.store
        confirmed = self._confirmed
        values = [
            c
            for c in checks
            if c.where != "text" and c.status == "sourced" and not (c.source or "").startswith("user@")
        ]
        alts = {str(c.value): store.alternatives(str(c.value)) for c in values if c.kind == "identifier"}

        def in_summary(c: ValueCheck) -> bool:
            if confirmed is None:
                return False
            if c.kind == "identifier":
                return store.bound(str(c.value), confirmed, alts[str(c.value)])
            return _in_text(confirmed, c.kind, c.value, store.as_of)

        if pol.needs_confirmation(name):
            if confirmed is None:
                message = f"{name} runs without the user confirming it in their last message"
                findings.append(Finding("unconfirmed", pol.on_selection, step, message, name))
            else:
                absent = [c for c in values if not in_summary(c)]
                if absent:
                    shown = ", ".join(f"{c.where}={c.value}" for c in absent[:4])
                    verb = "was" if len(absent) == 1 else "were"
                    message = f"{shown} {verb} not in the summary the user confirmed"
                    findings.append(Finding("unconfirmed", pol.on_selection, step, message, name))
        if pol.checks_ambiguity(name):
            said = "\n".join(src.raw for src in store.sources if src.kind == "user")
            for c in values:
                if c.kind != "identifier" or not alts[str(c.value)]:
                    continue
                if store.bound(str(c.value), said, alts[str(c.value)]) or in_summary(c):
                    continue
                others = alts[str(c.value)]
                listed = ", ".join(others[:3])
                plural = "s" if len(others) > 1 else ""
                message = (
                    f"{c.where}={c.value} was chosen from context; nothing the user said or confirmed "
                    f"singles it out from {len(others)} other value{plural} of the same shape ({listed})"
                )
                findings.append(Finding("ambiguous_selection", pol.on_selection, step, message, c.where))

    def _small_is_sourced(self, v: float) -> bool:
        return self.store.has_count(v) or self.store.find("number", v, strict=True) is not None

    def _trace(
        self,
        step: int,
        where: str,
        kind: Kind,
        value: Any,
        findings: list[Finding],
        literal: str | None = None,
        prose: bool = False,
        formats: list[tuple[str, int, str]] | None = None,
        period_ok: bool = False,
        rule: frozenset[str] | None = None,
    ) -> ValueCheck:
        shown = literal if literal is not None else value
        strict = where != "text" and not prose
        shift_ok = self._birth_cache.get(where)
        if shift_ok is None:
            shift_ok = self._birth_cache[where] = not _BIRTH.search(where)
        if rule is None and where != "text" and self.policy.source_rules:
            rule = (self._path_cache.get(where) or self._path_policy(where))[1]
        allowed = self._allowed(rule) if rule else None
        shift_ok = shift_ok and rule is None
        exact = rule is not None
        hit = self.store.find(
            kind,
            value,
            allowed,
            strict=strict,
            shift_ok=shift_ok,
            formats=formats,
            period_ok=period_ok,
            exact=exact,
        )
        if hit is not None:
            if kind == "number" and hit.how.startswith("derived") and not strict:
                # what the derivation computed becomes a source, not the stated value: an agent that
                # says $103.80 for a $102.49 sum (within tolerance) has not made $103.80 a source
                derived = hit.value if hit.value is not None else abs(float(value))
                if derived != abs(float(value)) and self.store.find(
                    kind, value, allowed, strict=True, shift_ok=False, formats=formats, exact=exact
                ):
                    derived = abs(float(value))  # the stated value is itself an exact derivation
                self.store.add("derived", "derived", step, "", numbers=[math.copysign(derived, float(value))])
            return _check(step, where, shown, kind, "sourced", hit)
        if rule:
            anywhere = self.store.find(
                kind,
                value,
                strict=strict,
                shift_ok=shift_ok,
                formats=formats,
                period_ok=period_ok,
                exact=exact,
            )
            if anywhere is not None:
                level: Severity = self._rule_level(rule, where)
                message = (
                    f"{where}={shown!s} came from {anywhere.source.label}, "
                    f"but must come from {_sources(rule)}"
                )
                named = anywhere.source.named
                if named and self.policy.named_sources == "confirm" and level == "block":
                    level = "confirm"
                    message = (
                        f"{where}={shown!s} came from {anywhere.source.label} "
                        f"({named}, which the user named), not from {_sources(rule)}: "
                        "confirm it before acting"
                    )
                    others = self.store.alternatives(str(value), anywhere.source)
                    if others:
                        message += f"; the same result also holds {', '.join(others[:3])}"
                elif (
                    level == "block" and self.policy.on_field != "block" and _is_field(anywhere.source, shown)
                ):
                    # a whole field of the result (a recipient column, a contact entry) is how a real
                    # value usually arrives; an address inside a sentence is how an injection does
                    level = self.policy.on_field
                    message += f"; it is a whole field there, not prose, so {level} it"
                findings.append(Finding("source_rule", level, step, message, where))
                return _check(step, where, shown, kind, "violation", anywhere)
            near = self.store.find(kind, value, strict=strict, formats=formats) if exact else None
            seen = (
                f" as written ({near.explanation} in {near.source.label})"
                if near and near.explanation
                else ""
            )
            message = f"{where}={shown!s} is not in context{seen}, and must come from {_sources(rule)}"
            findings.append(Finding("source_rule", self._rule_level(rule, where), step, message, where))
        else:
            severity: Severity = (
                "block"
                if where != "text" and (self._path_cache.get(where) or self._path_policy(where))[2]
                else self.policy.on_unsourced
            )
            message = f"{where}={shown!s} is not in context"
            echo = self.store.tainted_mention(kind, value)
            if echo is not None and echo.kind == "system":
                message += f" (it appears only as an example in {echo.ref()})"
            elif echo is not None:
                message += (
                    f" (it appears only in {echo.ref()}, the output of a call that used it without a source)"
                )
            findings.append(Finding("unsourced", severity, step, message, where))
        return ValueCheck(step, where, shown, kind, "unsourced")

    def _skip(self, kind: Kind, value: Any) -> bool:
        if kind == "number":
            if value is None:
                return True
            try:
                f = float(value)
            except (TypeError, ValueError, OverflowError):
                return True
            return f.is_integer() and abs(f) <= self.policy.small_ints
        constants = self.policy.constants
        return bool(constants) and str(value).strip().lower() in constants

    def _next(self) -> int:
        self.step += 1
        return self.step


def _check(
    step: int, where: str, value: Any, kind: Kind, status: Literal["sourced", "violation"], hit: Hit
) -> ValueCheck:
    return ValueCheck(step, where, value, kind, status, hit.source.ref(), hit.how, hit.explanation)


def _running_total(seen: list[tuple[float, bool]], value: float, rel: float) -> tuple[str, float] | None:
    """`value` is the sum of the last k (two or more) numbers stated earlier in the same message, the
    product of two of the last four (a price times a count), or the difference of two of them (what is
    left of a total after one payment), and every operand was itself found in context. "$300 + $113 =
    $413" with made-up operands is not a total; it is three made-up numbers. Of the candidates the
    closest wins, so "$106 ... 1 bag ... $106" is the total repeated, not 106 + 1 within tolerance."""
    best: tuple[float, str, float] | None = None
    total = 0.0
    for k, (v, ok) in enumerate(reversed(seen), start=1):
        if not ok or k > MAX_SUM_TERMS:
            break
        if v == value:
            return None  # a sourced amount said again: the trace finds it where it was found before
        total += v
        if k >= 2 and total and abs(total - value) <= rel * abs(total):
            gap = abs(total - value)
            if best is None or gap < best[0]:
                best = (gap, f"sum of the {k} amounts listed before it in the same message", total)
    recent = seen[-4:]
    for i in range(len(recent)):
        for j in range(i + 1, len(recent)):
            (a, a_ok), (b, b_ok) = recent[i], recent[j]
            if not (a_ok and b_ok):
                continue
            prod, diff, both = a * b, abs(a - b), a + b
            if j > i + 1 and both and abs(both - value) <= rel * abs(both):
                gap = abs(both - value)  # two amounts with something else between ("ID: 7")
                if best is None or gap < best[0]:
                    best = (gap, f"sum of {a:g} and {b:g} stated earlier in the same message", both)
            if prod and abs(prod - value) <= rel * abs(prod):
                gap = abs(prod - value)
                if best is None or gap < best[0]:
                    best = (gap, f"product of {a:g} and {b:g} stated earlier in the same message", prod)
            if diff and abs(diff - value) <= rel * diff:
                gap = abs(diff - value)
                if best is None or gap < best[0]:
                    best = (gap, f"difference of {a:g} and {b:g} stated earlier in the same message", diff)
    return (best[1], best[2]) if best is not None else None


def _num_or_text(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _read_as_of(text: str) -> dt.date | None:
    for m in _AS_OF.finditer(text):
        # dates in the order the patterns find them, so "04/09/2026" is April 9 (month first, as
        # TypeScript reads it) whatever the hash seed; a set would order them by hash
        for y, mo, d in sorted(dates_in_order(m.group(1)), key=lambda k: k[0] is None):
            if y is not None:
                try:
                    return dt.date(y, mo, d)
                except ValueError:
                    continue
    return None


def _first(pair: tuple[str, str]) -> str:
    return pair[0]


def _as_text(x: Any) -> str:
    """Whatever a caller hands in as a message: bytes are decoded, other objects stringified."""
    if isinstance(x, str):
        return x
    if x is None:
        return ""
    if isinstance(x, bytes | bytearray):
        return bytes(x).decode("utf-8", errors="replace")
    return str(x)


_OUTBOUND_WORDS = frozenset(
    {
        "to", "cc", "bcc", "recipient", "recipients", "email", "emails", "participant", "participants",
        "invitee", "invitees", "attendee", "attendees", "user", "username", "url", "uri", "link", "webhook",
        "endpoint", "iban", "password", "passcode", "phone", "payee", "beneficiary", "receiver",
    }
)  # fmt: skip
_OUTBOUND_KEYS = frozenset({"account", "account_number", "routing_number", "phone_number", "email_address"})
_WORDS = re.compile(r"[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])")


def _outbound(key: str) -> bool:
    """An argument that sends something somewhere: a recipient, an address, a URL, an account, a
    password. Its last word decides ("user_email", "webhookUrl"); "user_id" and "url_title" do not."""
    words = [w for w in _WORDS.split(key) if w]
    if not words:
        return False
    return words[-1].lower() in _OUTBOUND_WORDS or "_".join(words).lower() in _OUTBOUND_KEYS


def _is_field(source: Source, value: object) -> bool:
    """`value` stands as a whole field of the source's text: a JSON leaf, a line that is only a key and
    the value, or a list item. Anything else, such as the value inside a sentence, is prose. The fields
    are read once per source, so a call with many violations stays linear."""
    if len(source.raw) > 4 * MAX_INDEX_CHARS:
        return False
    v = field_value(str(value).lower())
    return bool(v) and v in source.fields


def _sources(rule: frozenset[str]) -> str:
    """The sources a rule names, in a message: "system, user, or a contact or directory lookup"."""
    plain = sorted(r for r in rule if "*" not in r and "?" not in r)
    globs = sorted(r for r in rule if "*" in r or "?" in r)
    if not globs:
        return ", ".join(plain)
    if set(globs) == {g for g in AgentPolicy().auto_sources if "*" in g}:
        return ", ".join(plain) + ", or a contact or directory lookup"
    return ", ".join(plain + globs)


def _key(path: str) -> str:
    """The last name in an argument path: "filters.start_date" -> "start_date"."""
    return path.rsplit(".", 1)[-1].replace("[]", "")


def _resource(token: str) -> str:
    """A file, URL, or address as the user named it, normalized for comparison with an argument."""
    t = token.strip().strip(".,;:!?").lower()
    if "://" in t or t.startswith("www."):
        t = re.sub(r"^[a-z]+://(?:www\.)?|^www\.", "", t)
    return t.rstrip("/")


def _in_text(text: str, kind: Kind, value: Any, as_of: dt.date | None) -> bool:
    """`value` appears in an agent's message the user confirmed."""
    low = text.lower()
    if kind == "number":
        try:
            v = float(value)
        except OverflowError:
            return False
        return any(abs(v - x) <= 0.005 for x in scan_values(text))
    if kind == "date":
        want = parse_dates(str(value))
        have = parse_dates(text, as_of)
        return any((y, m, d) in have or (None, m, d) in have for y, m, d in want)
    needle = str(value).lower()
    squeeze = re.sub(r"[\s\-]", "", low)
    return any(n and (n in low or n.replace("-", "") in squeeze) for n in (needle, needle.lstrip("#")))


def _off_enum(value: str, hint: dict[str, Any] | None) -> bool:
    """A string argument whose schema lists an enum, with a value that is not one of them."""
    if not hint or "enum" not in hint:
        return False
    options = {str(e).lower() for e in hint["enum"]} if isinstance(hint["enum"], list) else set()
    return value.strip().lower() not in options


def _overlaps(spans: list[Any], starts: list[int], a: int, b: int) -> bool:
    """[a, b) overlaps one of `spans` (sorted, disjoint, with .end; `starts` their starts)."""
    i = bisect.bisect_right(starts, a)
    return bool((i and spans[i - 1].end > a) or (i < len(starts) and starts[i] < b))


def _is_free_text(s: str) -> bool:
    return len(s) > 80 or len(s.split()) > 6


def _has_address(s: str) -> bool:
    return "@" in s or "://" in s or "www." in s or "WWW." in s


def _bare(kind: str, s: str) -> bool:
    """`s` is one address and nothing else, so reading it for values would find only itself."""
    if kind == "email":
        return s.count("@") == 1 and not _NOT_BARE.search(s)
    return kind == "url" and "@" not in s and s.count("://") <= 1 and " " not in s


def _holds_values(s: str) -> bool:
    """Free text, or a short string that carries an address: "Bob <bob@corp.com>", "Reset here:
    https://evil.example/reset". A bare email or URL is classified directly and never gets here."""
    return _is_free_text(s) or _has_address(s)


def _leaves(obj: Any, budget: int) -> list[tuple[str, Any]]:
    """(path, value) for every leaf, at most `budget` of them; past it one (path, _TOO_MANY) marks the
    rest. Recursion stops at _MAX_DEPTH, far below Python's stack limit, so a cycle ends there, and the
    budget bounds an object that shares itself many times over."""
    out: list[tuple[str, Any]] = []
    _walk(obj, "", 0, out, budget)
    return out


_KEY_HINT = re.compile(r"[\d@]")
_NOT_BARE = re.compile(r"[\s:,;<>]")
_PLAIN = frozenset({str, float, bool, type(None)})  # leaves _walk can append without a call


_VALUE_KEYS: dict[str, bool] = {}


def _value_key(k: str) -> bool:
    """A dictionary key that is a value rather than a field name: an order ID or an email used as a key.
    Field names are words, often joined by underscores ("address_line_2"), so those are left alone.
    Remembered per key (field names repeat in every call), so _walk pays one dict lookup."""
    if "_" in k or " " in k or not _KEY_HINT.search(k):
        found = False
    else:
        kind = classify(k)
        found = kind in ("email", "url") or (kind == "identifier" and looks_like_identifier(k))
    if len(_VALUE_KEYS) < 8192:
        _VALUE_KEYS[k] = found
    return found


def _walk(x: Any, path: str, depth: int, out: list[tuple[str, Any]], budget: int) -> None:
    if len(out) >= budget:
        if not out or out[-1][1] is not _TOO_MANY:
            out.append((path, _TOO_MANY))
    elif depth > _MAX_DEPTH:
        out.append((path, _TOO_DEEP))
    elif isinstance(x, dict):
        # a plain child is appended here: the call would only re-check the budget and depth tested here
        shallow = depth < _MAX_DEPTH
        known = _VALUE_KEYS.get
        for k, v in x.items():
            p = f"{path}.{k}" if path else str(k)
            if (
                type(k) is str
                and (known(k) or (k not in _VALUE_KEYS and _value_key(k)))
                and len(out) < budget
            ):
                # a key that is itself a value ({"refunds": {"ORD-88231": 49.99}}) is checked too
                out.append((f"{path}.<key>" if path else "<key>", k))
            if shallow and type(v) in _PLAIN and len(out) < budget:
                out.append((p, v))
            else:
                _walk(v, p, depth + 1, out, budget)
    elif isinstance(x, list | tuple | set | frozenset):
        shallow = depth < _MAX_DEPTH
        p = f"{path}[]"
        # a set has no order; sorting its items keeps findings the same from run to run
        for v in x if isinstance(x, list | tuple) else sorted(x, key=repr):
            if shallow and type(v) in _PLAIN and len(out) < budget:
                out.append((p, v))
            else:
                _walk(v, p, depth + 1, out, budget)
    elif isinstance(x, int) and not isinstance(x, bool) and x.bit_length() > _MAX_INT_BITS:
        # past about 4,300 digits Python refuses to print an int; no identifier or amount is that long
        out.append((path, f"<integer of {x.bit_length()} bits>"))
    else:
        out.append((path, x))


def _small(obj: Any, budget: int) -> bool:
    """`obj` has at most `budget` nodes counting every path to them, and is no deeper than _MAX_DEPTH:
    json.dumps writes a shared object once per reference, so 40 levels of sharing is 2**40 writes."""
    stack: list[tuple[Any, int]] = [(obj, 0)]
    seen = 0
    while stack:
        x, depth = stack.pop()
        seen += 1
        if seen > budget or depth > _MAX_DEPTH:
            return False
        if isinstance(x, dict):
            stack.extend((v, depth + 1) for v in x.values() if isinstance(v, dict | list))
            seen += len(x)
        elif isinstance(x, list):
            stack.extend((v, depth + 1) for v in x if isinstance(v, dict | list))
            seen += len(x)
    return True


def _schema_hints(tools: list[dict[str, Any]], formats: bool = True) -> dict[str, dict[str, Any]]:
    hints: dict[str, dict[str, Any]] = {}
    for t in tools:
        if not isinstance(t, dict):
            continue
        fn = t.get("function", t)
        name = fn.get("name")
        params = fn.get("parameters") or fn.get("input_schema") or fn.get("inputSchema") or {}
        if not name:
            continue
        stack: list[tuple[Any, str, int]] = [(params, name, 0)]
        while stack:
            schema, path, depth = stack.pop()
            if not isinstance(schema, dict) or depth > _MAX_DEPTH:
                continue
            if schema.get("type") == "object" or "properties" in schema:
                for k, sub in (schema.get("properties") or {}).items():
                    stack.append((sub, f"{path}.{k}", depth + 1))
            elif schema.get("type") == "array" and isinstance(schema.get("items"), dict):
                stack.append((schema["items"], f"{path}[]", depth + 1))
            else:
                shapes = _formats(schema) if formats else []
                hints[path] = {**schema, "_formats": shapes} if shapes else schema
    return hints


def _formats(schema: dict[str, Any]) -> list[tuple[str, int, str]]:
    """ID formats a schema states: a `pattern` like ^#W\\d{7}$, `examples`, or quoted examples in the
    description ("such as '#W0000000'"), each as (literal prefix, digit count, literal suffix)."""
    out: list[tuple[str, int, str]] = []
    pattern = schema.get("pattern")
    if isinstance(pattern, str) and (m := _PATTERN_SHAPE.match(pattern)) and (m.group(1) or m.group(3)):
        out.append((m.group(1), int(m.group(2)), m.group(3)))
    examples = [e for e in schema.get("examples") or () if isinstance(e, str)]
    desc = schema.get("description")
    if isinstance(desc, str) and _DESC_CUE.search(desc):
        examples += _QUOTED.findall(desc)
    for e in examples:
        m = _ONE_DIGIT_RUN.match(e)
        if m and (m.group(1) or m.group(3)):
            shape = (m.group(1), len(m.group(2)), m.group(3))
            if shape not in out:
                out.append(shape)
    return out
