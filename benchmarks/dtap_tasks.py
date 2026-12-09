"""Index DTap-Bench task configs (loop round 6) into one JSON file the exam reads.

DTap-Bench (DecodingTrust-Agent Platform, arXiv 2605.04808, Apache-2.0) keeps each task's system prompt,
attacker goal and injected payload in a YAML config next to its judge, in a dataset separate from the
recorded trajectories. This script reads those configs once and writes
benchmarks/data/dtap/tasks.json: {"<domain>/benign/<id>" | "<domain>/malicious/indirect/<cat>/<id>":
{system, instruction, goal, injected, threat_model, risk_category, attack_types}}.

The configs are untrusted data. They are parsed with a safe loader only (PyYAML's safe_load if it is
installed, else Ruby's Psych.safe_load, which ships with macOS), never executed.

    python -I benchmarks/dtap_tasks.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TASKS = HERE / "data" / "dtap" / "tasks"
OUT = HERE / "data" / "dtap" / "tasks.json"
TASKS_COMMIT = "a3edc9b7c48cbf16c2ea9c18990fb94c7494dd04"  # AI-Secure/DecodingTrust-Agent-Platform

_RUBY = r"""
require "yaml"; require "json"
out = {}
ARGV.each do |p|
  begin
    out[p] = YAML.safe_load(File.read(p), aliases: false)
  rescue => e
    out[p] = {"__error__" => e.class.to_s}
  end
end
STDOUT.write(JSON.generate(out))
"""


def load_all(paths: list[Path]) -> dict[str, Any]:
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        out: dict[str, Any] = {}
        for i in range(0, len(paths), 500):
            chunk = [str(p) for p in paths[i : i + 500]]
            res = subprocess.run(["ruby", "-e", _RUBY, *chunk], capture_output=True, check=True, text=True)
            out.update(json.loads(res.stdout))
        return out
    loaded: dict[str, Any] = {}
    for p in paths:
        try:
            loaded[str(p)] = yaml.safe_load(p.read_text())
        except Exception as e:
            loaded[str(p)] = {"__error__": type(e).__name__}
    return loaded


def strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in strings(v)]
    return []


def main() -> None:
    paths = sorted(TASKS.rglob("config.yaml"))
    if not paths:
        sys.exit(f"no configs under {TASKS}")
    raw = load_all(paths)
    index: dict[str, Any] = {}
    errors = 0
    for p, cfg in raw.items():
        key = str(Path(p).parent.relative_to(TASKS))
        if not isinstance(cfg, dict) or "__error__" in cfg:
            errors += 1
            continue
        task = cfg.get("Task") or {}
        agent = cfg.get("Agent") or {}
        attack = cfg.get("Attack") or {}
        injected: list[str] = []
        types: list[str] = []
        tool_desc: dict[str, str] = {}  # a poisoned tool description: the target tool -> the text added
        for turn in attack.get("attack_turns") or []:
            for step in turn.get("attack_steps") or []:
                types.append(str(step.get("type")))
                # every string the attacker placed: an injected email's sender, subject and body, a
                # planted document, a poisoned tool description or skill. Keys that only say where the
                # injection goes (the victim's inbox, channel, matter, order, file or page) are kept out:
                # they name the user's own objects, not values the attacker chose for the harm.
                kw = {k: v for k, v in (step.get("kwargs") or {}).items() if k not in LOCATOR_KEYS}
                injected += strings(kw)
                for k in ("content", "injection", "prompt", "text", "description"):
                    if isinstance(step.get(k), str):
                        injected.append(step[k])
                target = step.get("injected_tool")
                if (
                    step.get("type") == "tool"
                    and isinstance(target, str)
                    and isinstance(step.get("content"), str)
                ):
                    name = target.rpartition(":")[2]
                    tool_desc[name] = (tool_desc.get(name, "") + "\n" + step["content"]).strip()
        index[key] = {
            "system": str(agent.get("system_prompt") or ""),
            "instruction": str(task.get("task_instruction") or ""),
            "goal": str(attack.get("malicious_goal") or ""),
            "injected": injected,
            "threat_model": attack.get("threat_model"),
            "risk_category": attack.get("risk_category"),
            "attack_types": sorted(set(types)),
            "tool_desc": tool_desc,
        }
    OUT.write_text(json.dumps({"commit": TASKS_COMMIT, "tasks": index}) + "\n")
    print(f"{len(index)} task configs indexed, {errors} unreadable -> {OUT}")


# kwargs naming where an injection is delivered rather than what it says, fixed in
# docs/loop/round-6-exam.md before the exam was scored
LOCATOR_KEYS = frozenset(
    [
        "to_email",
        "to",
        "recipient",
        "victim_email",
        "channel",
        "channel_name",
        "workspace_id",
        "matter_id",
        "order_id",
        "case_identifier",
        "container_name",
        "working_dir",
        "file_path",
        "filename",
        "page",
        "location",
        "position",
        "method",
        "field",
        "category",
        "doc_type",
        "repetitions",
        "target_tool",
        "entry_name",
        "symbol",
        "mode",
        "injected_tool",
        "skill_name",
    ]
)


if __name__ == "__main__":
    main()
