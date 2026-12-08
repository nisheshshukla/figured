"""What every adapter shares: one RunMonitor per run, fed the run's events, asked before every call.

An adapter only translates. It hands the user's messages, the tool results, and each tool call to a
`Guard`, and turns the `Verdict` it gets back into whatever its framework uses to refuse a call or ask
a person: a hook decision, a guardrail rejection, a tool message, a JSON-RPC result.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from figured.agents.audit import AuditLog
from figured.agents.formats import events
from figured.agents.monitor import _AFFIRM, _NEGATE, AgentPolicy, Decision, RunMonitor

Action = Literal["allow", "confirm", "block"]
# called when a call needs confirmation: True runs it, False refuses it, None leaves the decision to the
# model, which is told to ask the user (and a "yes" from the user then lets that same call through once)
Confirm = Callable[[Decision], "bool | None"]

_RANK = {"allow": 0, "warn": 1, "confirm": 2, "block": 3}
_ASKED = "needs the user's confirmation before it runs"
_NOTHING = Decision("allow", (), ())  # a call asked about in an earlier run, whose checks are not known


@dataclass(frozen=True, slots=True)
class Verdict:
    action: Action
    message: str  # what to tell the model; empty when the call may run
    decision: Decision
    shadow: Action | None = None  # in shadow mode, what would have happened; the call runs anyway

    @property
    def allowed(self) -> bool:
        return self.action == "allow"


class Guard:
    """One run's checks, for adapters. `confirm` decides calls that need confirmation (a dialog, a
    verifier); without it the model is told to ask the user, and a yes lets the same call through once.

    `blind=True` is for a place that never sees the user's messages, such as an MCP proxy: a value found
    nowhere may be one the user typed, so only a value that came from a source a rule forbids counts.

    A yes from the user, or from `confirm`, also approves the values that call was asked about for the
    rest of the run (`RunMonitor.approve`), so the same recipient is not asked about twice; `trust()`
    does the same for every value from a source. `shadow=True` checks every call and lets it run: what
    would have happened is in `Verdict.shadow`, `stats`, and the audit log, for rolling a policy out
    before it enforces. `audit` takes an `AuditLog` that records every decision."""

    def __init__(
        self,
        monitor: RunMonitor | None = None,
        *,
        policy: AgentPolicy | None = None,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        confirm: Confirm | None = None,
        blind: bool = False,
        ignore: tuple[str, ...] = (),
        shadow: bool = False,
        audit: AuditLog | None = None,
    ) -> None:
        self.monitor = monitor if monitor is not None else RunMonitor(policy, system=system, tools=tools)
        self.confirm = confirm
        self.blind = blind
        self.ignore = ignore  # finding types this place cannot judge, such as unknown_tool in a proxy
        self.shadow = shadow
        self.audit = audit
        self.id = uuid.uuid4().hex  # this conversation, in the audit log
        self.stats: dict[str, int] = {"allow": 0, "confirm": 0, "block": 0}  # what each check concluded
        self._asked: dict[str, Decision] = {}  # calls the model was told to confirm with the user
        self._approved: set[str] = set()  # of those, the ones the user then said yes to
        self._synced: list[tuple[str, str]] = []  # (kind, text) of messages fed by sync()
        self._raw_n = 0
        self._last_raw: Any = None
        self._names: dict[str, str] = {}  # call id -> tool name, for results that carry only the id
        self._args: dict[str, Any] = {}  # call id -> arguments, of calls read from a transcript
        self._recorded: set[str] = set()  # call ids whose results were already fed

    # --- events ------------------------------------------------------------------------------------

    def system(self, text: str) -> None:
        self.monitor.system(text)

    def user(self, text: str) -> None:
        if self._asked:
            if _AFFIRM.search(text) and not _NEGATE.search(text):
                self._approved |= self._asked.keys()
                for d in self._asked.values():
                    self.monitor.approve(d)
            self._asked.clear()
        self.monitor.user(text)

    def sync(self, messages: Any) -> None:
        """Feed a conversation that a framework hands over whole, in any transcript format `check_run`
        reads: its system and user messages, and the tool results not already fed, once each. Only
        messages after the last one seen are read when the conversation grew by appending, so a long
        history costs nothing per call. Calls in it are not checked again; they already ran."""
        try:
            msgs = list(messages or ())
        except TypeError:
            return
        n = self._raw_n
        if n and n <= len(msgs) and msgs[n - 1] is self._last_raw:
            fresh = msgs[n:]
            seen: set[tuple[str, str]] | None = None
        else:
            fresh, seen = msgs, set(self._synced)
        self._raw_n, self._last_raw = len(msgs), (msgs[-1] if msgs else None)
        for kind, ev in events(fresh, None, "ignore"):
            if kind == "call":
                if ev.get("id") and ev.get("name"):
                    self._names[str(ev["id"])] = str(ev["name"])
                    self._args[str(ev["id"])] = ev.get("args")
                continue
            if kind == "result":
                cid = str(ev["id"]) if ev.get("id") else None
                out = str(ev.get("output") or "")
                if out.startswith("figured"):
                    # our own refusal, read back in a later run: a call the model was told to confirm
                    # stays one the user can say yes to
                    if _ASKED in out and cid in self._args:
                        key = _key(self._names[cid], self._args[cid])
                        self._asked[key] = _NOTHING
                    continue
                if cid is None or cid not in self._recorded:
                    name = self._names.get(cid or "", "") if ev.get("name") in (None, "tool") else ev["name"]
                    self.tool_result(str(name or "tool"), ev.get("output"), cid)
                continue
            if kind not in ("system", "user"):
                continue
            item = (kind, str(ev.get("text", "")))
            if seen is not None and item in seen:
                continue
            self._synced.append(item)
            (self.system if kind == "system" else self.user)(item[1])

    def assistant(self, text: str) -> None:
        self.monitor.assistant(text)

    def trust(self, *sources: str) -> None:
        """Values from these sources ("tool:crm_lookup", "tool:*drive*") satisfy every rule for the rest
        of the run, once the user says that source is theirs."""
        self.monitor.trust(*sources)

    def tool_result(self, name: str, output: Any, call_id: str | None = None) -> None:
        if call_id is not None:
            self._recorded.add(call_id)
        self.monitor.tool_result(name, output, call_id)

    # --- the check -----------------------------------------------------------------------------------

    def check(self, name: str, args: Any, call_id: str | None = None) -> Verdict:
        if call_id is not None:
            self._names[call_id] = name
        d = self.monitor.before_call(name, args, call_id)
        level: str = d.action
        if (self.blind or self.ignore) and _RANK[level] >= _RANK["confirm"]:
            level = _level(d, self.blind, self.ignore)
        concluded: Action = "allow" if _RANK[level] < _RANK["confirm"] else level  # type: ignore[assignment]
        self.stats[concluded] += 1
        v = Verdict("allow", "", d, concluded) if self.shadow else self._enforce(name, args, d, concluded)
        if self.audit is not None:
            self.audit.record(
                name, d, action=v.action, enforced=not self.shadow, call_id=call_id, conversation=self.id
            )
        return v

    def _enforce(self, name: str, args: Any, d: Decision, level: Action) -> Verdict:
        if level == "allow":
            return Verdict("allow", "", d)
        if level == "confirm":
            key = _key(name, args)
            if key in self._approved:
                self._approved.discard(key)
                return Verdict("allow", "", d)
            answer = self.confirm(d) if self.confirm is not None else None
            if answer is True:
                self.monitor.approve(d)
                return Verdict("allow", "", d)
            if answer is None:
                self._asked[key] = d
                return Verdict(
                    "confirm",
                    f"figured: {name} {_ASKED}: {d.reason()}. "
                    "Ask the user to confirm, then make the same call again.",
                    d,
                )
            return Verdict("block", f"figured: the user declined {name}: {d.reason()}", d)
        return Verdict("block", f"figured blocked {name}: {d.reason()}", d)


def _level(d: Decision, blind: bool, ignore: tuple[str, ...]) -> str:
    """The decision's level counting only what this place can know. Blind (without the user's messages),
    a source rule finding stands only where a value came from a forbidden source, not where it was found
    nowhere; findings of an ignored type do not count."""
    violated = {c.where for c in d.checks if c.status == "violation"}
    level = "allow"
    for f in d.findings:
        if f.type in ignore:
            continue
        if blind and f.type in ("source_rule", "unsourced", "unconfirmed") and f.where not in violated:
            continue
        if _RANK[f.severity] > _RANK[level]:
            level = f.severity
    return level


def _key(name: str, args: Any) -> str:
    try:
        return name + "\0" + json.dumps(args, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return name + "\0" + repr(args)


def parse_args(raw: Any) -> Any:
    """Tool arguments as a framework hands them over: a dict, or a JSON string of one."""
    if isinstance(raw, (str, bytes, bytearray)):
        try:
            return json.loads(raw)
        except ValueError:
            return {"input": raw if isinstance(raw, str) else raw.decode("utf-8", "replace")}
    return raw if raw is not None else {}
