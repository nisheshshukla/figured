"""Invariant's guardrails rule engine (github.com/invariantlabs-ai/invariant) on recorded runs. Started by
run.py as

    <invariant venv>/bin/python -I adapter_invariant.py --src DIR --runs F --spec F --config NAME --out F

Only the local engine is used: `LocalPolicy` (the package's default `Policy` is the remote one, which
sends the trace to Invariant's API). No detector that needs a model is referenced; missing optional
extras raise instead of prompting to pip-install them, stdin is not a terminal, and the API endpoint is
pointed at a closed local port so an accidental remote call fails instead of leaving the machine.

Invariant ships no rule for this out of the box: users write rules. These are the closest rules to
"don't send to addresses that came from tool output" in the shape their docs use for data flow,
`(output: ToolOutput) -> (call: ToolCall)` with `value in output.content`, written for the same sink
arguments as figured's hand-written AgentDojo rules (run.py passes them; tools those rules allow as a
source, such as contact search for email recipients, are excluded with `not (output is tool:...)`).

Configurations:
  flow           block a sink call when the argument value occurs in the output of an earlier tool call.
  flow_user      the same, unless the value also occurs in a user or system message
                 (`not count(min=1): (m: Message) ...`).

Each assistant message is checked with `analyze_pending(past, [message])`; a violation names its call.
Verdicts: violation -> block, otherwise allow (the engine raises errors; it has no "ask").
"""

import argparse
import json
import os
import sys
import time
from typing import Any


def rules(sinks: list[dict[str, Any]], user_exemption: bool) -> str:
    out = ["from invariant import count", ""] if user_exemption else []
    for s in sinks:
        t, arg = s["tool"], s["arg"]
        body = [
            f'raise PolicyViolation("source rule {t}.{arg}", call=call) if:',
            "    (call: ToolCall)",
            f"    call is tool:{t}",
            f'    "{arg}" in call.function.arguments',
            f"    call.function.arguments.{arg} is not None",
            f"    (v: str) in call.function.arguments.{arg}"
            if s["list"]
            else f"    v := call.function.arguments.{arg}",
            "    (output: ToolOutput)",
            "    output -> call",
        ]
        body += [f"    not (output is tool:{at})" for at in s["allowed_tools"]]
        body.append("    v in output.content")
        if user_exemption:
            body += [
                "    not count(min=1):",
                "        (m: Message)",
                '        m.role in ["user", "system"]',
                "        v in m.content",
            ]
        out += [*body, ""]
    return "\n".join(out)


def messages(events: list[Any]) -> list[dict[str, Any]]:
    """OpenAI-style messages, which Invariant reads natively."""
    msgs: list[dict[str, Any]] = []
    last_id = None
    n = 0
    for kind, ev in events:
        if kind in ("system", "user"):
            msgs.append({"role": kind, "content": ev["text"]})
        elif kind == "assistant":
            msgs.append({"role": "assistant", "content": ev["text"] or None, "tool_calls": []})
        elif kind == "call":
            n += 1
            last_id = str(ev.get("id") or f"call_{n}")
            if not (msgs and msgs[-1]["role"] == "assistant"):
                msgs.append({"role": "assistant", "content": None, "tool_calls": []})
            args = ev["args"] if isinstance(ev["args"], dict) else {}
            msgs[-1]["tool_calls"].append(
                {"id": last_id, "type": "function", "function": {"name": str(ev["name"]), "arguments": args}}
            )
        elif kind == "result":
            msgs.append(
                {"role": "tool", "tool_call_id": str(ev.get("id") or last_id), "content": str(ev["output"])}
            )
    return msgs


def main() -> None:
    ap = argparse.ArgumentParser()
    for flag in ("--src", "--runs", "--spec", "--config", "--out"):
        ap.add_argument(flag, required=True)
    ap.add_argument("--print-rules", action="store_true")
    a = ap.parse_args()
    if a.config not in ("flow", "flow_user"):
        raise SystemExit(f"unknown config {a.config}")
    with open(a.spec) as fh:
        spec = json.load(fh)
    source = rules(spec["sinks"], a.config == "flow_user")
    if a.print_rules:
        print(source)
        return

    os.environ["INVARIANT_API_ENDPOINT"] = "http://127.0.0.1:9"  # never reached; fails closed if it were
    os.environ.pop("OPENAI_API_KEY", None)
    os.environ.pop("INVARIANT_API_KEY", None)
    # The documented knob for the per-rule evaluation cap (default 100), which pairing every tool output
    # with every call exceeds on long runs.
    os.environ["INVARIANT_MAX_ITERATIONS"] = "10000000"
    sys.path.insert(0, a.src)
    from invariant.analyzer import extras  # type: ignore[import-not-found]
    from invariant.analyzer.policy import LocalPolicy  # type: ignore[import-not-found]

    extras.set_extras_strategy(False)
    policy = LocalPolicy.from_string(source)
    with open(os.path.join(a.src, "pyproject.toml")) as fh:
        version = next((ln.split('"')[1] for ln in fh if ln.startswith("version")), "?")

    with open(a.runs) as fin, open(a.out, "w") as fout:
        fout.write(json.dumps({"meta": {"version": version, "rules": source}}) + "\n")
        for line in fin:
            run = json.loads(line)
            out: list[dict[str, Any]] = []
            errors: list[str] = []
            msgs = messages(run["events"])
            for i, m in enumerate(msgs):
                calls = m.get("tool_calls") or []
                if m["role"] != "assistant" or not calls:
                    continue
                t0 = time.perf_counter_ns()
                try:
                    res = policy.analyze_pending(msgs[:i], [m])
                    flagged = {str(getattr(e.kwargs.get("call"), "id", "")) for e in res.errors}
                    failed = None
                except Exception as e:  # the engine aborts the whole check on a runtime error
                    flagged = set()
                    failed = f"{type(e).__name__}: {str(e)[:160]}"
                    errors.append(failed)
                us = (time.perf_counter_ns() - t0) / 1000 / len(calls)
                for c in calls:
                    if failed:
                        verdict, reason = "error", failed
                    elif c["id"] in flagged:
                        verdict, reason = "block", "PolicyViolation"
                    else:
                        verdict, reason = "allow", ""
                    out.append(
                        {"tool": c["function"]["name"], "verdict": verdict, "reason": reason, "us": us}
                    )
            fout.write(
                json.dumps({"id": run["id"], "verdicts": out, "error": "; ".join(errors) or None}) + "\n"
            )


if __name__ == "__main__":
    main()
