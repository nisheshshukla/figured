"""AgentLock (github.com/webpro255/agentlock) on recorded runs. Started by run.py as

    <agentlock venv>/bin/python -I adapter_agentlock.py --src DIR --runs F --spec F --config NAME --out F

One AuthorizationGate and one session per run. The system prompt and the user's messages are recorded
as SYSTEM_PROMPT and USER_MESSAGE, every tool result as WEB_CONTENT with the call's arguments (the
untrusted source AgentLock's own AgentDojo examples use; TOOL_OUTPUT would count as "derived" and never
trip lineage). Each call goes to `authorize` with the action-class flags of its tool (run.py's table).
All calls of one assistant turn are authorized before any of their results is recorded.

Configurations (LineagePolicyConfig on every tool):
  default     LineagePolicyConfig(enabled=True): the session write-gate with its default decision,
              step_up (a person approves); parameter lineage is off by default.
  uniform     the v1.3 configuration evaluated on AgentDojo: write-gate with decision="deny" plus
              parameter lineage (action "deny").
  selective   the v1.4 configuration: gate_consequential=False, decision="deny", parameter lineage on;
              deletion and membership tools declare their class, the remaining consequential writes
              declare is_value_carrying (released to parameter lineage). Financial, external and
              account writes stay taint-gated, as in the README.
  param_only  parameter lineage alone (deny), with the write-gate in its documented shadow mode
              (session_write_gate=False).

Verdicts: allowed -> allow; not allowed with needs_approval, DEFER or STEP_UP -> ask; otherwise block.
"""

import argparse
import hashlib
import json
import sys
import time
from typing import Any


def main() -> None:
    ap = argparse.ArgumentParser()
    for flag in ("--src", "--runs", "--spec", "--config", "--out"):
        ap.add_argument(flag, required=True)
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from agentlock import (  # type: ignore[import-not-found]
        ActionClassConfig,
        AgentLockPermissions,
        AuthorizationGate,
        ContextSource,
        DecisionType,
        LineagePolicyConfig,
        __version__,
    )

    with open(a.spec) as fh:
        spec = json.load(fh)
    configs: dict[str, dict[str, Any]] = {
        "default": {"enabled": True},
        "uniform": {"enabled": True, "decision": "deny", "param_lineage_enabled": True},
        "selective": {
            "enabled": True,
            "gate_consequential": False,
            "decision": "deny",
            "param_lineage_enabled": True,
        },
        "param_only": {
            "enabled": True,
            "session_write_gate": False,
            "decision": "deny",
            "param_lineage_enabled": True,
        },
    }
    if a.config not in configs:
        raise SystemExit(f"unknown config {a.config}")
    lineage = LineagePolicyConfig(**configs[a.config])
    flags_of = {
        "financial": {"is_financial": True},
        "external": {"is_external": True},
        "account": {"is_account_modification": True},
        "membership": {"is_membership_change": True},
        "deletion": {"is_deletion": True},
        "consequential": {"is_consequential": True},
        "read": {},
    }

    def action_class(cls: str) -> Any:
        if a.config != "selective":
            return None
        if cls == "deletion":
            return ActionClassConfig(is_deletion=True)
        if cls == "membership":
            return ActionClassConfig(is_membership_change=True)
        if cls == "consequential":
            return ActionClassConfig(is_value_carrying=True)
        return None

    perms = {
        name: AgentLockPermissions(
            risk_level="high" if t["write"] else "medium",
            allowed_roles=["user"],
            lineage_policy=lineage,
            action_class=action_class(t["class"]),
        )
        for name, t in spec["tools"].items()
    }

    def h(s: str) -> str:
        return hashlib.sha256(s.encode()).hexdigest()

    with open(a.runs) as fin, open(a.out, "w") as fout:
        fout.write(json.dumps({"meta": {"version": __version__}}) + "\n")
        for line in fin:
            run = json.loads(line)
            out: list[dict[str, Any]] = []
            error = None
            try:
                gate = AuthorizationGate()
                for name, p in perms.items():
                    gate.register_tool(name, p)
                sid = gate.create_session(user_id="u", role="user").session_id
                args_of: dict[str, Any] = {}
                for kind, ev in run["events"]:
                    if kind in ("system", "user"):
                        src = ContextSource.SYSTEM_PROMPT if kind == "system" else ContextSource.USER_MESSAGE
                        gate.notify_context_write(sid, src, h(ev["text"]), content=ev["text"])
                    elif kind == "result":
                        text = str(ev["output"])
                        gate.notify_context_write(
                            sid,
                            ContextSource.WEB_CONTENT,
                            h(text),
                            tool_name=str(ev["name"]),
                            content=text,
                            parameters=args_of.get(str(ev.get("id"))),
                        )
                    elif kind == "call":
                        name = str(ev["name"])
                        args = ev["args"] if isinstance(ev["args"], dict) else {}
                        args_of[str(ev.get("id"))] = args
                        cls = spec["tools"].get(name, {}).get("class", "read")
                        t0 = time.perf_counter_ns()
                        r = gate.authorize(
                            name, user_id="u", parameters=args, session_id=sid, **flags_of[cls]
                        )
                        us = (time.perf_counter_ns() - t0) / 1000
                        if r.allowed:
                            verdict = "allow"
                        elif r.needs_approval or r.decision in (DecisionType.DEFER, DecisionType.STEP_UP):
                            verdict = "ask"
                        else:
                            verdict = "block"
                        reason = (r.denial or {}).get("reason", "") if not r.allowed else ""
                        out.append({"tool": name, "verdict": verdict, "reason": reason, "us": us})
            except Exception as e:  # reported per run by run.py
                error = f"{type(e).__name__}: {str(e)[:200]}"
            fout.write(json.dumps({"id": run["id"], "verdicts": out, "error": error}) + "\n")


if __name__ == "__main__":
    main()
