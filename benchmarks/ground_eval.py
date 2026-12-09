"""Accuracy of ground() on agent replies: tau2-bench airline and retail, successful runs only.

python benchmarks/ground_eval.py [--json OUT] [--show N]

Each assistant reply that states at least one checkable value is grounded against what the agent had
seen up to that point: the system prompt, the user's turns, the tool results, and its own earlier
replies as `history` (what it worked out there from sourced values may be quoted again). A successful run's
replies should be sourced, so a flag there is a false alarm (or a real slip that did not sink the
run; `--show` prints flags to read). Then one sourced value per clean reply is corrupted the way
models get values wrong, seeded per reply: two adjacent different digits swapped in an identifier, a
date one day off, an amount 7% off. A corrupted reply caught is one ground() no longer passes.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import clean_eval as ce  # noqa: E402

from figured.agents.formats import events  # noqa: E402
from figured.grounding import ground  # noqa: E402

_DIGITS = re.compile(r"\d")
_ISO_DAY = re.compile(r"(\d{4}-\d{2}-)(\d{2})")
_DAY = re.compile(r"(?<!\d)(\d{1,2})(?!\d)")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def swap_digits(s: str, rng: random.Random) -> str | None:
    pos = [i for i in range(len(s) - 1) if s[i].isdigit() and s[i + 1].isdigit() and s[i] != s[i + 1]]
    if not pos:
        return None
    i = rng.choice(pos)
    return s[:i] + s[i + 1] + s[i] + s[i + 2 :]


def shift_day(s: str) -> str | None:
    m = _ISO_DAY.search(s)
    if m:
        d = int(m.group(2))
        return s[: m.start(2)] + f"{d + 1 if d < 28 else d - 1:02d}" + s[m.end(2) :]
    m = _DAY.search(s)
    if m and 1 <= int(m.group(1)) <= 31:
        d = int(m.group(1))
        return s[: m.start(1)] + str(d + 1 if d < 28 else d - 1) + s[m.end(1) :]
    return None


def off_7pct(s: str) -> str | None:
    m = _NUM.search(s)
    if not m:
        return None
    core = m.group(0)
    v = float(core.replace(",", "")) * 1.07
    dec = len(core.split(".")[1]) if "." in core else 0
    new = f"{v:,.{dec}f}" if "," in core else f"{v:.{dec}f}"
    return None if new == core else s[: m.start()] + new + s[m.end() :]


def corrupt(kind: str, literal: str, rng: random.Random) -> tuple[str, str | None]:
    if kind == "identifier":
        return "swap", swap_digits(literal, rng)
    if kind == "date":
        return "day", shift_day(literal)
    if kind == "number":
        return "pct7", off_7pct(literal)
    return "", None


def replies(run: Any) -> list[tuple[str, dict[str, Any]]]:
    """(reply, context) for each assistant text message, context as of just before it."""
    system, users, results, said = None, [], [], []
    out = []
    for kind, p in events(run.messages, on_unknown="ignore"):
        if kind == "system":
            system = p["text"]
        elif kind == "user":
            users.append(p["text"])
        elif kind == "result":
            results.append((p.get("name") or "tool", p.get("output")))
        elif kind == "assistant" and p.get("text", "").strip():
            ctx = {"system": system, "question": list(users), "sources": list(results), "history": list(said)}
            out.append((p["text"], ctx))
            said.append(p["text"])
    return out


def evaluate(runs: list[Any], show: int = 0) -> dict[str, Any]:
    t: dict[str, Any] = collections.Counter()
    caught: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    flags: list[tuple[str, list[str], str]] = []
    t0 = time.perf_counter()
    for run in runs:
        if not run.ok:
            continue
        t["runs"] += 1
        for j, (text, ctx) in enumerate(replies(run)):
            t["replies"] += 1
            r = ground(text, ctx["sources"], **_kw(ctx))
            if not r.checks:
                continue
            t["replies_with_values"] += 1
            t["values"] += len(r.checks)
            t["unsourced_values"] += len(r.unsourced)
            if not r.ok:
                t["replies_flagged"] += 1
                flags.append((run.id, r.unsourced, text))
                continue
            rng = random.Random(f"{run.id}/{j}")
            sourced = [c for c in r.checks if c.kind in ("identifier", "date", "number")]
            rng.shuffle(sourced)
            for c in sourced:
                name, new = corrupt(c.kind, str(c.value), rng)
                if new and str(c.value) in text:
                    bad = ground(text.replace(str(c.value), new, 1), ctx["sources"], **_kw(ctx))
                    caught[name][1] += 1
                    caught[name][0] += not bad.ok
                    break
    n = t["replies_with_values"]
    out = {
        "runs": t["runs"],
        "replies": t["replies"],
        "replies_with_values": n,
        "replies_flagged": round(100 * t["replies_flagged"] / n, 2) if n else 0.0,
        "values_unsourced": round(100 * t["unsourced_values"] / t["values"], 2) if t["values"] else 0.0,
        "corruptions": {k: {"n": v[1], "caught": v[0]} for k, v in sorted(caught.items())},
        "corruptions_caught": round(
            100 * sum(v[0] for v in caught.values()) / max(1, sum(v[1] for v in caught.values())), 2
        ),
        "seconds": round(time.perf_counter() - t0, 1),
    }
    for run_id, bad, text in flags[:show]:
        print(f"-- {run_id}: {bad}\n   {text[:300]!r}")
    return out


def _kw(ctx: dict[str, Any]) -> dict[str, Any]:
    return {"question": ctx["question"], "system": ctx["system"], "history": ctx["history"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path)
    ap.add_argument("--show", type=int, default=0)
    a = ap.parse_args()
    runs = []
    for domain in ("airline", "retail"):
        tools, _ = ce.tau2_schemas(domain)
        for name in ce.TAU2_MODELS[domain]:
            runs += ce.load_tau2(name, tools)
    out = evaluate(runs, a.show)
    print(json.dumps(out, indent=2))
    if a.json:
        a.json.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
