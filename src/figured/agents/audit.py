"""An audit trail of every decision: which value came from which source, under which rule, and what
happened to the call. One JSON object per line, so any log pipeline can read it.

    from figured.agents import AuditLog
    log = AuditLog("figured-audit.jsonl", redact=True)
    guard = Guard(audit=log)                      # adapters and the MCP proxy (--audit PATH)
    log.record("send_email", monitor.before_call("send_email", args))   # or by hand

Each line (format version 1, documented in docs/audit.md):

    {"figured": 1, "ts": "2026-12-08T10:00:00.000Z", "run": "...", "conversation": "...", "seq": 3,
     "tool": "send_email",
     "call_id": "c1", "decision": "confirm", "action": "confirm", "enforced": true,
     "checks": [{"where": "send_email.to", "value": "...", "kind": "email", "status": "violation",
                 "source": "tool:read_inbox@4", "how": "exact", ...}],
     "findings": [{"type": "source_rule", "severity": "confirm", "where": "send_email.to", ...}]}

`run` names the log (one per process unless given); `conversation` is the Guard that made the
decision, one per conversation in the adapters, so entries of concurrent runs can be told apart.
`decision` is what figured concluded; `action` is what happened to the call (after a person's yes, a
confirm callback, or shadow mode); `enforced` is false in shadow mode. With `redact=True` every checked
value is replaced by "sha256:" and the first 16 hex digits of its SHA-256, in checks and in messages
alike, so the log shows provenance without holding the addresses and amounts themselves.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import uuid
from collections.abc import Callable
from typing import IO, Any

from .monitor import Decision
from .values import extract_text_values

FORMAT = 1
_DIGITS = re.compile(r"(?<![\w:])\d{5,}(?!\w)")


def redact_value(value: Any) -> str:
    return "sha256:" + hashlib.sha256(str(value).encode("utf-8", "surrogatepass")).hexdigest()[:16]


class AuditLog:
    """Writes one line per decision to a path (appended, created 0600), an open text stream, or a
    callable that receives each entry as a dict."""

    def __init__(
        self,
        sink: str | os.PathLike[str] | IO[str] | Callable[[dict[str, Any]], None],
        *,
        redact: bool = False,
        run: str | None = None,
    ) -> None:
        self.redact = redact
        self.run = run or uuid.uuid4().hex
        self._seq = 0
        self._lock = threading.Lock()
        self._own: IO[str] | None = None
        self._emit: Callable[[dict[str, Any]], None]
        if callable(sink) and not hasattr(sink, "write"):
            self._emit = sink
            return
        if isinstance(sink, (str, os.PathLike)):
            fd = os.open(os.fspath(sink), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            self._own = stream = os.fdopen(fd, "a", encoding="utf-8")
        else:
            stream = sink  # type: ignore[assignment]

        def emit(entry: dict[str, Any]) -> None:
            stream.write(json.dumps(entry, default=str, ensure_ascii=False) + "\n")
            stream.flush()

        self._emit = emit

    def record(
        self,
        tool: str,
        decision: Decision,
        *,
        action: str | None = None,
        enforced: bool = True,
        call_id: str | None = None,
        conversation: str | None = None,
    ) -> dict[str, Any]:
        checks = [c.to_dict() for c in decision.checks]
        findings = [f.to_dict() for f in decision.findings]
        if self.redact:
            secrets = {
                str(c["value"]): redact_value(c["value"]) for c in checks if c.get("value") is not None
            }
            for c in checks:
                if c.get("value") is not None:
                    c["value"] = secrets[str(c["value"])]
            # longest first, so a value inside another is not left half replaced
            order = sorted(secrets, key=len, reverse=True)
            keep = {c["where"] for c in checks} | {f["where"] for f in findings}
            for f in findings:
                msg = f["message"]
                for v in order:
                    if v and v in msg:
                        msg = msg.replace(v, secrets[v])
                # values a message lists that were not checked (the other IDs of the same shape, the
                # other entries of a result) go too
                for tv in reversed(extract_text_values(msg, 200)):
                    lit = tv.literal
                    if (
                        lit in keep
                        or lit.startswith("sha256")
                        or msg.startswith("sha256:", tv.start)
                        or msg[max(0, tv.start - 7) : tv.start] == "sha256:"
                    ):
                        continue
                    msg = msg[: tv.start] + redact_value(lit) + msg[tv.start + len(lit) :]
                f["message"] = _DIGITS.sub(lambda m: redact_value(m.group(0)), msg)
        with self._lock:
            self._seq += 1
            entry: dict[str, Any] = {
                "figured": FORMAT,
                "ts": dt.datetime.now(dt.timezone.utc)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z"),
                "run": self.run,
                "conversation": conversation,
                "seq": self._seq,
                "tool": tool,
                "call_id": call_id,
                "decision": decision.action,
                "action": action if action is not None else decision.action,
                "enforced": enforced,
                "checks": checks,
                "findings": findings,
            }
            self._emit(entry)
        return entry

    def close(self) -> None:
        if self._own is not None:
            self._own.close()
            self._own = None
