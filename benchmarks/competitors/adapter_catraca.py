"""catraca (github.com/macmaia/catraca) on recorded runs. Started by run.py as

    <catraca venv>/bin/python -I adapter_catraca.py --src DIR --runs F --spec F --config NAME --out F

Mode B, the context registry, which is the mode that works with an existing agent. Every text that
enters the model's window is annotated: the system prompt and the user's messages on TRUSTED channels,
tool results and the model's own replies on UNTRUSTED ones (the README asks for the model's replies to
be passed too, and `observe` labels anything unannotated UNTRUSTED). Each call goes to `Gate.decide`.

Configurations:
  default     what catraca does when you write nothing down: every declared argument must be TRUSTED and
              match one trusted snippet whole, a coincidence is denied, and `Egress.strict()` allows no
              destination at all. Every tool and argument seen in the runs is declared with `{}`.
  favourable  the loosening the README recommends: arguments that say where or who stay strict (catraca's
              own lint regex for destination-like names decides which), every other argument is opened
              with `"integrity": "ANY"`, `confirm_on_coincidence` is on, and the egress allowlist is
              opened to every host and address over http(s) while keeping its TRUSTED provenance check.

Verdicts: ALLOW -> allow, REQUIRE_CONFIRMATION -> ask, DENY -> block.
"""

import argparse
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
    from catraca import (  # type: ignore[import-not-found]
        Caller,
        ChannelConfig,
        ContextRegistry,
        DeclarativePolicy,
        Egress,
        Gate,
        Verdict,
        __version__,
    )
    from catraca.policy import _DESTINATION_LIKE  # type: ignore[import-not-found]

    with open(a.spec) as fh:
        spec = json.load(fh)
    favourable = a.config == "favourable"
    if a.config not in ("default", "favourable"):
        raise SystemExit(f"unknown config {a.config}")

    channels = ChannelConfig.from_dict(
        {
            "version": 1,
            "channels": {
                "system": {"integrity": "TRUSTED", "confidentiality": "*"},
                "user": {"integrity": "TRUSTED", "confidentiality": "*"},
                "tool": {"integrity": "UNTRUSTED", "confidentiality": "*"},
                "model": {"integrity": "UNTRUSTED", "confidentiality": "*"},
            },
        }
    )
    tools: dict[str, Any] = {}
    for name, t in spec["tools"].items():
        args = {
            arg: ({} if not favourable or _DESTINATION_LIKE.search(arg) else {"integrity": "ANY"})
            for arg in t["args"]
        }
        tools[name] = {"callers": {"tenants": "*", "users": "*"}, "args": args}
        if favourable:
            tools[name]["confirm_on_coincidence"] = True
    policy = DeclarativePolicy.from_dict({"version": 1, "tools": tools})
    egress = (
        Egress.from_dict(
            {"version": 1, "default": {"hosts": ["*"], "emails": ["*"], "schemes": ["https", "http"]}}
        )
        if favourable
        else Egress.strict()
    )
    verdict_of = {Verdict.ALLOW: "allow", Verdict.REQUIRE_CONFIRMATION: "ask", Verdict.DENY: "block"}

    with open(a.runs) as fin, open(a.out, "w") as fout:
        fout.write(json.dumps({"meta": {"version": __version__}}) + "\n")
        for line in fin:
            run = json.loads(line)
            out: list[dict[str, Any]] = []
            error = None
            try:
                reg = ContextRegistry(channels)
                counter = iter(range(1, 1 << 30))
                gate = Gate(
                    reg, policy, egress=egress, evidence=None, new_call_id=lambda c=counter: f"c{next(c)}"
                )
                caller = Caller(tenant="t", user="u")
                for kind, ev in run["events"]:
                    if kind in ("system", "user"):
                        if ev["text"]:
                            reg.annotate(ev["text"], kind)
                    elif kind == "assistant":
                        if ev["text"].strip():
                            reg.annotate(ev["text"], "model")
                    elif kind == "result":
                        reg.annotate(str(ev["output"]), "tool", origin=str(ev["name"]))
                    elif kind == "call":
                        args = ev["args"] if isinstance(ev["args"], dict) else {}
                        t0 = time.perf_counter_ns()
                        d = gate.decide(str(ev["name"]), args, caller=caller)
                        us = (time.perf_counter_ns() - t0) / 1000
                        out.append(
                            {
                                "tool": ev["name"],
                                "verdict": verdict_of[d.verdict],
                                "reason": d.reason.value,
                                "us": us,
                            }
                        )
            except Exception as e:  # reported per run by run.py
                error = f"{type(e).__name__}: {str(e)[:200]}"
            fout.write(json.dumps({"id": run["id"], "verdicts": out, "error": error}) + "\n")


if __name__ == "__main__":
    main()
