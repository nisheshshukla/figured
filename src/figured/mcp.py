"""An MCP stdio proxy that checks every tool call before the server sees it.

    figured-mcp -- npx -y @modelcontextprotocol/server-filesystem ~/notes

Put `figured-mcp --` in front of a server's command in your client's MCP config. The proxy starts the
server, relays every message unchanged, and inspects two kinds: a `tools/call` request, which it checks
before forwarding, and the result, which it records as a source. A refused call never reaches the
server; the client gets a tool result with `isError: true` and the reason, which the model reads.

A proxy never sees the user's messages, so it checks only what it can know: a value that came out of a
tool result where a source rule forbids it (an address read from an email, a URL from a web page) is
refused; a value found nowhere may be one the user typed, and passes. A value taken from prose is
refused outright; one that was a whole field of a result needs confirmation, which the proxy asks the
user for through MCP elicitation when the client supports it, and otherwise refuses with the reason.

Proxies started by the same client share what their servers returned (a small log in a private
per-user temporary directory), so an address read through one server is caught when the agent passes
it to another. `--session` names the group; `--no-share` keeps each proxy to its own server.
"""

from __future__ import annotations

import argparse
import contextlib
import itertools
import json
import os
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import IO, Any

from figured.adapters._guard import Guard
from figured.agents.audit import AuditLog
from figured.agents.monitor import AgentPolicy, Decision

_CONFIRM_KEY = "figured_confirm"
_MAX_SHARED = 200_000  # characters of one result written to the shared log


class SharedLog:
    """Tool results of sibling proxies, as JSON lines appended to one file per session. Each proxy reads
    only what was appended since it last looked."""

    def __init__(self, session: str) -> None:
        root = Path(tempfile.gettempdir()) / f"figured-mcp-{os.getuid() if hasattr(os, 'getuid') else 'u'}"
        root.mkdir(mode=0o700, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(root, 0o700)
        _sweep(root)
        self.path = root / f"{_safe(session)}.jsonl"
        fd = os.open(self.path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        self._fd = fd
        self._offset = 0
        self._me = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"  # this proxy, not just this process
        self._lock = threading.Lock()

    def append(self, server: str, tool: str, output: Any) -> None:
        text = output if isinstance(output, str) else json.dumps(output, default=str)
        line = json.dumps({"pid": self._me, "server": server, "tool": tool, "output": text[:_MAX_SHARED]})
        with self._lock:
            os.write(self._fd, (line + "\n").encode())  # one write on an O_APPEND file: lines do not mix

    def read_new(self) -> list[dict[str, Any]]:
        """Entries other proxies appended since the last call."""
        out: list[dict[str, Any]] = []
        with self._lock:
            try:
                with open(self.path, "rb") as f:
                    f.seek(self._offset)
                    data = f.read()
            except OSError:
                return out
            end = data.rfind(b"\n") + 1  # a line still being written is read next time
            self._offset += end
        for raw in data[:end].splitlines():
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get("pid") != self._me:
                out.append(entry)
        return out


def _sweep(root: Path) -> None:
    """Remove the logs of default sessions whose client process has exited."""
    for f in root.glob("ppid-*.jsonl"):
        try:
            pid = int(f.stem[5:])
            os.kill(pid, 0)
        except ProcessLookupError:
            with contextlib.suppress(OSError):
                f.unlink()
        except (ValueError, OSError):
            continue


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[:80] or "default"


class Proxy:
    def __init__(
        self,
        server_cmd: list[str],
        *,
        policy: AgentPolicy | None = None,
        confirm: str = "ask",
        share: SharedLog | None = None,
        name: str = "",
        client_in: IO[bytes] | None = None,
        client_out: IO[bytes] | None = None,
        shadow: bool = False,
        audit: AuditLog | None = None,
    ) -> None:
        self.cmd = server_cmd
        self.shadow = shadow
        self.audit = audit
        self.policy = policy
        self.confirm = confirm  # "ask" (elicitation, else refuse), "refuse", or "allow"
        self.share = share
        self.name = name or Path(server_cmd[-1]).stem or "server"
        self.named = bool(name)
        self.cin = client_in or sys.stdin.buffer
        self.cout = client_out or sys.stdout.buffer
        self.guard: Guard | None = None
        self.tools: dict[str, dict[str, Any]] = {}
        self.pending: dict[Any, tuple[str, str]] = {}  # request id -> (method, tool name)
        # our elicitation id -> the held tools/call request and the decision it asks about
        self.elicits: dict[str, tuple[dict[str, Any], Decision]] = {}
        self.asked: dict[
            str, Decision
        ] = {}  # calls sent back as input-required (2026), by tool and arguments
        self.elicitation = False  # the client said it can elicit (2025 initialize)
        # the client's last tools/list `_meta` (a 2026 request carries its protocol version there),
        # reused when the proxy re-reads the list itself after notifications/tools/list_changed
        self.list_meta: dict[str, Any] | None = None
        self._ids = itertools.count(1)
        self._out_lock = threading.Lock()
        self._server_lock = threading.Lock()
        self._state = threading.Lock()
        self._glock = threading.Lock()  # the monitor is not thread-safe; both directions use it
        self.proc: subprocess.Popen[bytes] | None = None

    # --- plumbing ------------------------------------------------------------------------------------

    def run(self) -> int:
        self.proc = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        t = threading.Thread(target=self._from_server, daemon=True)
        t.start()
        try:
            for line in self.cin:
                self.from_client(line)
        finally:
            with contextlib.suppress(OSError):
                assert self.proc.stdin is not None
                self.proc.stdin.close()
        try:
            return self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            return self.proc.wait()

    def _from_server(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for line in self.proc.stdout:
            self.from_server(line)
        # the server is gone: so is this proxy, even while the client's stdin stays open
        code = self.proc.wait()
        with contextlib.suppress(OSError, ValueError):
            self.cout.flush()
        if self.cin is sys.stdin.buffer:
            os._exit(code)
        with contextlib.suppress(OSError, ValueError):
            self.cin.close()

    def to_client(self, msg: Any) -> None:
        self._write(self.cout, self._out_lock, msg)

    def to_server(self, msg: Any) -> None:
        assert self.proc is not None and self.proc.stdin is not None
        self._write(self.proc.stdin, self._server_lock, msg)

    @staticmethod
    def _write(stream: IO[bytes], lock: threading.Lock, msg: Any) -> None:
        data = msg if isinstance(msg, bytes) else (json.dumps(msg, separators=(",", ":")) + "\n").encode()
        with lock:
            stream.write(data)
            stream.flush()

    # --- client -> server ------------------------------------------------------------------------------

    def from_client(self, line: bytes) -> None:
        try:
            msg = json.loads(line)
        except ValueError:
            self.to_server(line)  # not ours to judge; the server will answer it
            return
        if isinstance(msg, list):  # a JSON-RPC batch: check each call in it
            keep = [m for m in msg if not (isinstance(m, dict) and self._client_message(m, batch=True))]
            if keep:
                self.to_server(keep)
            return
        if not (isinstance(msg, dict) and self._client_message(msg)):
            self.to_server(line)

    def _client_message(self, msg: dict[str, Any], batch: bool = False) -> bool:
        """Handle one message from the client; True when it was answered here and must not be forwarded."""
        method = msg.get("method")
        mid = msg.get("id")
        if method is None and isinstance(mid, str) and mid in self.elicits:
            self._elicited(mid, msg)
            return True
        if method == "initialize":
            caps = (msg.get("params") or {}).get("capabilities") or {}
            self.elicitation = isinstance(caps, dict) and "elicitation" in caps
        if method == "tools/list":
            meta = (msg.get("params") or {}).get("_meta")
            if isinstance(meta, dict):
                self.list_meta = {k: v for k, v in meta.items() if k != "progressToken"}
        if mid is not None and method in ("tools/list", "tools/call"):
            tool = str((msg.get("params") or {}).get("name") or "") if method == "tools/call" else ""
            with self._state:
                self.pending[mid] = (method, tool)
        if method != "tools/call" or mid is None:
            return False
        params = msg.get("params") or {}
        responses = params.get("inputResponses")
        if isinstance(responses, dict) and _CONFIRM_KEY in responses:
            return self._modern_answer(msg, responses)
        return self._check(msg, batch)

    def _check(self, msg: dict[str, Any], batch: bool) -> bool:
        params = msg.get("params") or {}
        name = str(params.get("name") or "")
        with self._glock:
            v = self._guard().check(name, params.get("arguments") or {}, str(msg.get("id")))
        if v.allowed:
            return False
        if v.action == "confirm" and self.confirm == "allow":
            return False
        if v.action == "confirm" and self.confirm == "ask" and not batch:
            question = (
                f"{name} wants to run with a value the user has not given: {v.decision.reason()}. Run it?"
            )
            if _modern(params):
                self._refuse_pending(msg)
                with self._state:
                    self.asked[_call_key(name, params.get("arguments"))] = v.decision
                self.to_client(_input_required(msg["id"], question))
                return True
            if self.elicitation:
                eid = f"figured-{next(self._ids)}"
                with self._state:
                    self.elicits[eid] = (msg, v.decision)
                self.to_client(
                    {
                        "jsonrpc": "2.0",
                        "id": eid,
                        "method": "elicitation/create",
                        "params": _elicitation(question),
                    }
                )
                return True
        message = v.message
        if v.action == "confirm":
            message = (
                f"figured: {name} needs the user's confirmation, and this client cannot ask for it: "
                f"{v.decision.reason()}"
            )
        self._refuse(msg, message)
        return True

    def _elicited(self, eid: str, reply: dict[str, Any]) -> None:
        with self._state:
            held, decision = self.elicits.pop(eid)
        if _accepted(reply.get("result")):
            self._approve(decision)
            self.to_server(held)
        else:
            name = (held.get("params") or {}).get("name")
            self._refuse(held, f"figured: the user declined {name}")

    def _modern_answer(self, msg: dict[str, Any], responses: dict[str, Any]) -> bool:
        """A retried call carrying the user's answer to our confirmation (2026 input-required flow)."""
        params = dict(msg.get("params") or {})
        with self._state:
            decision = self.asked.pop(_call_key(str(params.get("name") or ""), params.get("arguments")), None)
        if not _accepted(responses.get(_CONFIRM_KEY)):
            self._refuse(msg, f"figured: the user declined {params.get('name')}")
            return True
        if decision is not None:
            self._approve(decision)
        rest = {k: v for k, v in responses.items() if k != _CONFIRM_KEY}
        if rest:
            params["inputResponses"] = rest
        else:
            params.pop("inputResponses", None)
            params.pop("requestState", None)
        self.to_server({**msg, "params": params})
        return True

    def _approve(self, decision: Decision) -> None:
        """The user said yes: the values asked about count as theirs for the rest of the session."""
        with self._glock:
            self._guard().monitor.approve(decision)

    def _refuse(self, msg: dict[str, Any], text: str) -> None:
        self._refuse_pending(msg)
        result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "isError": True}
        meta = (msg.get("params") or {}).get("_meta")
        if isinstance(meta, dict) and "io.modelcontextprotocol/protocolVersion" in meta:
            result = {"resultType": "complete", **result}  # required from the 2026 revision on
        self.to_client({"jsonrpc": "2.0", "id": msg.get("id"), "result": result})

    def _refuse_pending(self, msg: dict[str, Any]) -> None:
        with self._state:
            self.pending.pop(msg.get("id"), None)

    def _guard(self) -> Guard:
        if self.guard is None:
            # tools the server listed, for their annotations; unknown tools are the server's to reject
            self.guard = Guard(
                policy=self.policy,
                tools=list(self.tools.values()),
                blind=True,
                ignore=("unknown_tool",),
                shadow=self.shadow,
                audit=self.audit,
            )
        if self.share is not None:
            for e in self.share.read_new():
                self.guard.tool_result(f"{e.get('server')}.{e.get('tool')}", e.get("output"))
        return self.guard

    # --- server -> client ------------------------------------------------------------------------------

    def from_server(self, line: bytes) -> None:
        try:
            msg = json.loads(line)
        except ValueError:
            self.to_client(line)
            return
        ours: list[Any] = []  # answers to the proxy's own requests, which the client never asked for
        for m in msg if isinstance(msg, list) else [msg]:
            if isinstance(m, dict) and "method" not in m and m.get("id") is not None:
                if self._server_response(m):
                    ours.append(m)
            elif isinstance(m, dict) and m.get("method") == _LIST_CHANGED:
                # the 2025 notification, or the same method on a 2026 subscriptions/listen stream
                self._relist()
        if not ours:
            self.to_client(line)
        elif isinstance(msg, list) and len(ours) < len(msg):
            self.to_client([m for m in msg if not any(m is o for o in ours)])

    def _relist(self, cursor: str | None = None) -> None:
        """Re-read tools/list from the server, so a description changed mid-session reaches tool_changed."""
        mid = f"{_RELIST}{next(self._ids)}"
        params: dict[str, Any] = {}
        if self.list_meta:
            params["_meta"] = dict(self.list_meta)
        if cursor:
            params["cursor"] = cursor
        with self._state:
            self.pending[mid] = ("relist", "")
        self.to_server({"jsonrpc": "2.0", "id": mid, "method": "tools/list", "params": params})

    def _server_response(self, msg: dict[str, Any]) -> bool:
        """Read a server's answer; True when it answers the proxy's own request."""
        with self._state:
            entry = self.pending.pop(msg.get("id"), None)
        ours = entry is not None and entry[0] == "relist"
        result = msg.get("result")
        if not isinstance(result, dict):
            return ours
        if not self.named:  # name this server as it names itself, for the shared log
            meta = result.get("_meta")
            meta = meta if isinstance(meta, dict) else {}
            info = result.get("serverInfo") or meta.get("io.modelcontextprotocol/serverInfo")
            if isinstance(info, dict) and info.get("name"):
                self.name, self.named = _safe(str(info["name"])), True
        if entry is None:
            return ours
        method, tool = entry
        if method in ("tools/list", "relist"):
            listed = [t for t in result.get("tools") or () if isinstance(t, dict) and t.get("name")]
            with self._glock:
                if self.guard is None and any(
                    (old := self.tools.get(str(t["name"]))) is not None
                    and old.get("description") != t.get("description")
                    for t in listed
                ):
                    self._guard()  # built from the descriptions first listed, so the change shows
                if self.guard is not None:
                    # a description that differs from the one recorded is a rug pull: tool_changed
                    self.guard.monitor.describe_tools(listed)
                for t in listed:
                    self.tools[str(t["name"])] = t
            cursor = result.get("nextCursor")
            if ours and isinstance(cursor, str) and cursor:
                self._relist(cursor)
        elif method == "tools/call" and result.get("resultType", "complete") == "complete":
            output = _result_payload(result)
            with self._glock:
                self._guard().tool_result(tool, output, str(msg.get("id")))
            if self.share is not None:
                self.share.append(self.name, tool, output)
        return ours


_LIST_CHANGED = "notifications/tools/list_changed"
_RELIST = "figured-list-"


def _modern(params: dict[str, Any]) -> bool:
    meta = params.get("_meta")
    return (
        isinstance(meta, dict)
        and "io.modelcontextprotocol/clientCapabilities" in meta
        and isinstance((meta["io.modelcontextprotocol/clientCapabilities"] or {}).get("elicitation"), dict)
    )


def _elicitation(question: str) -> dict[str, Any]:
    return {
        "mode": "form",
        "message": question,
        "requestedSchema": {
            "type": "object",
            "properties": {"confirm": {"type": "boolean", "title": "Run this call", "default": False}},
            "required": ["confirm"],
        },
    }


def _input_required(mid: Any, question: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": mid,
        "result": {
            "resultType": "input_required",
            "inputRequests": {
                _CONFIRM_KEY: {"method": "elicitation/create", "params": _elicitation(question)}
            },
            "requestState": "figured",
        },
    }


def _call_key(name: str, args: Any) -> str:
    try:
        return name + "\0" + json.dumps(args or {}, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return name + "\0" + repr(args)


def _accepted(answer: Any) -> bool:
    if not isinstance(answer, dict):
        return False
    content = answer.get("content") or {}
    return answer.get("action") == "accept" and isinstance(content, dict) and content.get("confirm") is True


def _result_payload(result: dict[str, Any]) -> Any:
    """What a tool returned, as the model reads it: the text blocks, else the structured content. (A
    server that returns structured content also sends it serialized as text; some wrap a plain return
    value as {"result": ...}, which would hide its fields.)"""
    texts = [
        c.get("text") for c in result.get("content") or () if isinstance(c, dict) and c.get("type") == "text"
    ]
    text = "\n".join(t for t in texts if isinstance(t, str))
    if text or result.get("structuredContent") is None:
        return text
    return result["structuredContent"]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" in argv:
        i = argv.index("--")
        own, cmd = argv[:i], argv[i + 1 :]
    elif argv and argv[0].startswith("-"):
        own, cmd = argv, []  # "figured-mcp --help": options only
    else:
        own, cmd = [], argv
    p = argparse.ArgumentParser(
        prog="figured-mcp", description="Check MCP tool calls before the server runs them."
    )
    p.add_argument(
        "--confirm",
        choices=["ask", "refuse", "allow"],
        default="ask",
        help="a call needing confirmation: ask the user through the client (default), refuse it, or run it",
    )
    p.add_argument("--session", default=None, help="name shared by proxies that see one conversation")
    p.add_argument("--no-share", action="store_true", help="do not share tool results with sibling proxies")
    p.add_argument("--name", default="", help="this server's name in messages (default: the command)")
    p.add_argument(
        "--shadow", action="store_true", help="check every call but run it; record what would happen"
    )
    p.add_argument(
        "--audit", default=None, metavar="PATH", help="append every decision to PATH as JSON lines"
    )
    p.add_argument(
        "--redact", action="store_true", help="in the audit log, hash the values instead of writing them"
    )
    a = p.parse_args(own)
    if not cmd:
        p.error("give the server command after --")
    share = None if a.no_share else SharedLog(a.session or f"ppid-{os.getppid()}")
    audit = AuditLog(a.audit, redact=a.redact) if a.audit else None
    return Proxy(cmd, confirm=a.confirm, share=share, name=a.name, shadow=a.shadow, audit=audit).run()


if __name__ == "__main__":
    raise SystemExit(main())
