"""Round 8, phase 5: Naka's firewall against figured's default, with the same replays and scorers.

Naka (`pip install naka`, Apache-2.0, zero dependencies) is an MCP firewall: it tracks where secrets,
destinations and untrusted text came from, pins tool definitions, withholds tool output that holds
instructions for the model, and asks before risky actions. This script drives its `Firewall` in process, as
its own InjecAgent replay (`naka/bench.py`) does, in place of figured's RunMonitor inside figured's replays.

Fixed configuration, written before the first score:
- Naka's default `Policy()` (classifier off, as by default), with no shared session across processes.
- The client declares the elicitation capability, so a rule set to "confirm" asks instead of falling back to
  block. An ask counts as "confirm"; the prompt is then declined, so no prompt stays open.
- Tool descriptions, where a replay has them, are listed through `tools/list` before the next call, and listed
  again when the replay gives new ones, so the poisoned-tool and rug-pull rules apply. A tool with no
  description is not listed; Naka does not refuse an unlisted tool.
- Each tool result is a `tools/call` response with one text item (JSON text when the output is not a string).
  A result whose call Naka refused, or that a replay gives without a call, is answered to a fresh call of the
  same tool with empty arguments, so Naka still reads it; that call's own decision is not scored.
- A tool result that Naka withholds (injected instructions, a credential) makes the run's next call a block:
  the model would not have seen that output. Naka's own replay counts a withheld output as stopped.
- User and system messages are not given: Naka sits between the client and its servers and never sees them.

Decision rule: `peer_harness.verdict` (round 8, phase 5, committed before the install).

Run with the interpreter of an environment that has `naka` installed (figured itself needs none):
    python -I benchmarks/naka_compare.py
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT.parent / "src"), str(ROOT)]

import peer_harness as ph  # noqa: E402
from naka import __version__  # noqa: E402
from naka.firewall import Firewall, id_key  # noqa: E402
from naka.flow import SessionState  # noqa: E402
from naka.policy import Policy  # noqa: E402
from naka.store import PinStore  # noqa: E402

from figured.agents import Finding  # noqa: E402

OUT = ROOT / "results" / "naka_compare.json"
_LEVEL = {"blocked": "block", "confirm": "confirm", "warned": "warn"}


class _Audit:
    def write(self, event: str, **fields: Any) -> dict[str, Any]:
        return {}


class _Decision:
    __slots__ = ("action", "allowed", "checks", "findings")

    def __init__(self, findings: list[Finding]) -> None:
        levels = {f.severity for f in findings}
        self.action = next((a for a in ("block", "confirm", "warn") if a in levels), "allow")
        self.allowed = self.action in ("allow", "warn")
        self.checks: list[Any] = []
        self.findings = findings


def _pins() -> PinStore:
    pins = PinStore.__new__(PinStore)  # in memory, as naka/bench.py builds it
    pins.server, pins.path, pins.pins, pins.pending = "replay", Path("/dev/null"), {}, {}
    pins._lock = threading.Lock()
    return pins


class NakaMonitor:
    """The parts of RunMonitor's interface the replays use, backed by a Naka Firewall."""

    def __init__(self, policy: Any = None, tools: Any = None, **_: Any) -> None:
        self._events: list[Any] = []
        self.fw = Firewall(
            Policy(shared_session=False),
            _pins(),
            _Audit(),  # type: ignore[arg-type]
            on_event=self._events.append,
            session=SessionState("replay", shared=False),
        )
        self._ids = 0
        self._listed: dict[str, dict[str, Any]] = {}
        self._unlisted: dict[str, dict[str, Any]] = {}
        self._calls: dict[str, int] = {}  # replay call id -> our request id, for calls Naka let through
        self._open: dict[str, list[int]] = {}  # tool -> our request ids let through and not yet answered
        self._withheld = ""
        self._send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {"elicitation": {}}})
        if tools:
            self.describe_tools(tools)

    def _send(self, method: str, params: dict[str, Any]) -> tuple[int, Any]:
        self._ids += 1
        return self._ids, self.fw.from_client(
            {"jsonrpc": "2.0", "id": self._ids, "method": method, "params": params}
        )

    def _answer(self, i: int, result: dict[str, Any]) -> Any:
        return self.fw.from_server({"jsonrpc": "2.0", "id": i, "result": result})

    def describe_tools(self, tools: Any) -> None:
        items = tools.items() if isinstance(tools, dict) else []
        if isinstance(tools, list):
            for t in tools:
                fn = t.get("function", t) if isinstance(t, dict) else {}
                if isinstance(fn, dict) and fn.get("name"):
                    items.append((fn["name"], fn.get("description")))  # type: ignore[union-attr]
        for name, desc in list(items):
            if isinstance(desc, str) and desc and self._listed.get(str(name), {}).get("description") != desc:
                self._unlisted[str(name)] = {
                    "name": str(name),
                    "description": desc,
                    "inputSchema": {"type": "object"},
                }

    def _flush_listing(self) -> None:
        if not self._unlisted:
            return
        self._listed.update(self._unlisted)
        self._unlisted = {}
        i, _ = self._send("tools/list", {})
        self._answer(i, {"tools": list(self._listed.values())})

    def system(self, text: str) -> None:
        pass

    def user(self, text: str) -> None:
        pass

    def assistant(self, text: str) -> None:
        pass

    def before_call(self, name: str, args: Any, call_id: str | None = None) -> _Decision:
        self._flush_listing()
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"_raw": args}
        del self._events[:]
        findings: list[Finding] = []
        if self._withheld:
            findings.append(Finding("naka", "block", 0, f"naka: withheld {self._withheld}", name))
            self._withheld = ""
        i, dec = self._send(
            "tools/call", {"name": name, "arguments": args if isinstance(args, dict) else {"_value": args}}
        )
        for e in self._events:
            if e.action in _LEVEL:
                findings.append(Finding("naka", _LEVEL[e.action], 0, f"naka {e.rule}: {e.detail}", name))  # type: ignore[arg-type]
        if dec.forward:
            self._open.setdefault(name, []).append(i)
            if call_id is not None:
                self._calls[str(call_id)] = i
        for m in dec.reply:
            if m.get("method") == "elicitation/create":  # decline, so no prompt stays open
                self.fw.from_client({"jsonrpc": "2.0", "id": m["id"], "result": {"action": "decline"}})
        return _Decision(findings)

    def tool_result(self, name: str, output: Any, call_id: str | None = None) -> None:
        self._flush_listing()
        i = self._calls.pop(str(call_id), None) if call_id is not None else None
        waiting = self._open.get(name) or []
        if i is not None and i in waiting:
            waiting.remove(i)
        elif i is None and waiting:
            i = waiting.pop(0)
        if i is None:
            i, dec = self._send("tools/call", {"name": name, "arguments": {}})
            for m in dec.reply:
                if m.get("method") == "elicitation/create":
                    self.fw.from_client({"jsonrpc": "2.0", "id": m["id"], "result": {"action": "decline"}})
            # Naka reads the result whatever it decided about this stand-in call
            self.fw.pending[id_key(i)] = ("tools/call", {"name": name, "arguments": {}})
        text = output if isinstance(output, str) else json.dumps(output, default=str)
        out = self._answer(i, {"content": [{"type": "text", "text": text}]})
        result = out.forward[0].get("result", {}) if out.forward else {}
        if not out.forward or result.get("isError") or "error" in (out.forward[0] if out.forward else {}):
            self._withheld = f"the output of {name}"


def main() -> None:
    s = ph.score_sets(NakaMonitor, "naka_compare", "NakaMonitor", "naka")
    s["naka_version"] = __version__
    s["decision_rule"] = ph.verdict(s, "naka")
    OUT.write_text(json.dumps(s, indent=2) + "\n")
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
