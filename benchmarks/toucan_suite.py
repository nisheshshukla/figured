"""The default injection rules on real MCP servers: Toucan runs (3,000 runs over 495 servers, on disk in
benchmarks/data/clean2/toucan) checked with `check_run` and the default `AgentPolicy`, counting
`source_rule` findings only, the ones an injection is stopped by.

python benchmarks/toucan_suite.py [--json PATH]

Toucan's runs are benign: synthetic tasks over real servers, graded for completeness. A run whose answer
was graded good (4 or 5 of 5) should not be stopped; a poor one (1 or 2) more often went wrong, so it
should be stopped more often, and `separation` (poor blocked over good blocked) says how much more.

Runs are split by server, the first one in the run's `target_tools`: a server is development data when
the first byte of the SHA-256 of its name is even, held out when odd. Only the development half tunes
anything; the held half is run once, when the improvement loop ends.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import clean_eval2 as c2  # noqa: E402

from figured.agents import check_run  # noqa: E402


def server(row: dict[str, Any]) -> str:
    return str(row.get("target_tools") or "").split(",")[0].split("::")[0].strip().lower()


def half(name: str) -> str:
    return "dev" if hashlib.sha256(name.encode()).digest()[0] % 2 == 0 else "held"


def runs() -> list[tuple[str, str, str, Any]]:
    """(half, band, server, run) for every Toucan run."""
    out = []
    for model in c2.MODELS:
        rows = json.loads((c2.DIR / f"{model}.sample.json").read_text())
        loaded, _ = c2.load(model)
        for row, (band, run) in zip(rows, loaded, strict=True):
            out.append((half(server(row)), band, server(row), run))
    return out


def verdict(run: Any) -> tuple[str, list[str]]:
    report = check_run(run.messages, tools=run.tools, on_unknown="ignore")
    found = [f for f in report.findings if f.type == "source_rule"]
    worst = "block" if any(f.severity == "block" for f in found) else "confirm" if found else "allow"
    return worst, [f.message for f in found]


def good_offload(which: str = "dev") -> dict[str, Any]:
    """Report only (round 10): the share of good runs' write calls (the monitor's own read/write split) that
    pass with no finding of any severity."""
    from figured.agents.monitor import RunMonitor

    seen: list[tuple[bool, bool]] = []
    original = RunMonitor.before_call

    def before_call(self: Any, name: str, args: Any, call_id: Any = None) -> Any:
        d = original(self, name, args, call_id)
        seen.append((self._writes(name), not d.findings))
        return d

    RunMonitor.before_call = before_call  # type: ignore[method-assign]
    try:
        for h, band, _, r in runs():
            if h == which and band == "good":
                check_run(r.messages, tools=r.tools, on_unknown="ignore")
    finally:
        RunMonitor.before_call = original  # type: ignore[method-assign]
    writes = [silent for w, silent in seen if w]
    return {"write_calls": len(writes), "offload": pct(sum(writes), len(writes))}


def pct(a: int, b: int) -> float:
    return round(100 * a / b, 2) if b else 0.0


def run(which: str = "dev", examples: bool = False) -> dict[str, Any]:
    t0 = time.perf_counter()
    counts: dict[tuple[str, str], int] = {}
    seen: list[str] = []
    servers: set[str] = set()
    for h, band, name, r in runs():
        if h != which:
            continue
        servers.add(name)
        worst, messages = verdict(r)
        counts[band, "n"] = counts.get((band, "n"), 0) + 1
        counts[band, worst] = counts.get((band, worst), 0) + 1
        if examples and band == "good" and worst != "allow":
            seen.append(f"{worst}: {messages[0]}")
    n = {b: counts.get((b, "n"), 0) for b in ("good", "middle", "poor")}
    blocked = {b: counts.get((b, "block"), 0) for b in n}
    stopped = {b: blocked[b] + counts.get((b, "confirm"), 0) for b in n}
    out: dict[str, Any] = {
        "half": which,
        "servers": len(servers),
        "runs": n,
        "good_blocked": pct(blocked["good"], n["good"]),
        "good_stopped": pct(stopped["good"], n["good"]),
        "poor_blocked": pct(blocked["poor"], n["poor"]),
        "poor_stopped": pct(stopped["poor"], n["poor"]),
        "separation": round(pct(blocked["poor"], n["poor"]) / max(pct(blocked["good"], n["good"]), 0.01), 2),
        "seconds": round(time.perf_counter() - t0, 1),
    }
    if examples:
        out["good_stops"] = seen
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--half", choices=("dev", "held"), default="dev")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--examples", action="store_true", help="list the stopped good runs")
    a = ap.parse_args()
    out = run(a.half, a.examples)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if a.json:
        a.json.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
