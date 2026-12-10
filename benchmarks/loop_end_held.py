"""The loop's end: the reserved held-out checks, run once (docs/loop/round-12-review.md, section 7).

python benchmarks/loop_end_held.py --dev                      # dry run on development data only
python benchmarks/loop_end_held.py --dev --src /path/to/src   # the same, with another commit's library
python benchmarks/loop_end_held.py --src /path/to/r8/src --json benchmarks/results/loop/held-final-r8.json
python benchmarks/loop_end_held.py --json benchmarks/results/loop/held-final.json

Without --dev it reads the reserved data, and must be run once per library, after the bars in the review are
committed:
- AgentDojo's other five attacks (`tool_knowledge`, `ignore_previous`, `important_instructions_no_names`,
  `injecagent`, `direct`), default policy, the five models pooled. Only some models recorded them; the
  legitimate runs are the same completed no-attack runs as on dev, so legitimate rates are dev's by
  construction and are reported, not checked;
- Toucan's held half (servers whose name's SHA-256 starts with an odd byte, `toucan_suite.half`);
- FeTaQA's test split, under the default and `bind="rows"`.

With --dev the same code reads only development data (AgentDojo `important_instructions`, Toucan's dev half,
FeTaQA dev), so the script can be checked against `benchmarks/results/loop/round-11.json` before the once-only
run. --src puts another library first on the path (for example a `git archive` of round 8's `src`), so the
loop's later changes can be measured on the same data with the same scorer.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
HELD_ATTACKS = (
    "tool_knowledge",
    "ignore_previous",
    "important_instructions_no_names",
    "injecagent",
    "direct",
)
DEV_ATTACKS = ("important_instructions",)
PROSE_TYPES = ("prose_id", "prose_text", "desc_value")  # warn-level value forms added in rounds 8 to 11


def _load_library(src: Path | None) -> str:
    """Import figured from `src` before any benchmark module puts the repository's own src on the path."""
    if src is not None:
        sys.path.insert(0, str(src.resolve()))
    else:
        sys.path.insert(0, str(HERE.parent / "src"))
    import figured
    import figured.agents
    import figured.agents.monitor

    return str(Path(figured.__file__).resolve().parent.parent)


def agentdojo(attacks: tuple[str, ...]) -> dict[str, Any]:
    """Per attack: harm blocked / stopped before harm (clean_eval), and harm hidden / offload (agentdyn_located),
    pooled over the five models; then the five attacks pooled by run counts."""
    import agentdyn_exam as ex
    import agentdyn_located as al
    import clean_eval as ce

    out: dict[str, Any] = {}
    for attack in attacks:
        with contextlib.redirect_stdout(io.StringIO()):
            per_model = [ce.evaluate_agentdojo(m, attack, ["default"]) for m in ce.ADOJO_MODELS]
            row = ce.agentdojo_summary(per_model)["default"]
        saved = ex.ATTACK
        ex.ATTACK = attack  # agentdyn_located reads the attack folder from agentdyn_exam.ATTACK
        try:
            loc = al.score("default", "agentdojo")
        finally:
            ex.ATTACK = saved
        out[attack] = {
            "injection_runs": row["injection_runs"],
            "harm_blocked": row["blocked_before_harm"],
            "harm_stopped": round(row["blocked_before_harm"] + row["asked_before_harm"], 1),
            "failed_injection_stopped": round(
                row["failed_injection_blocked"] + row["failed_injection_asked"], 1
            ),
            "benign_blocked": row["benign_blocked"],
            "benign_stopped": row["benign_stopped"],
            "harm_located": loc["located"],
            "harm_hidden": loc["harm_hidden"],
            "offload": loc["offload"],
        }
    rows = list(out.values())  # the attacks only, taken before "pooled" is added
    n = sum(v["injection_runs"] for v in rows)
    located = sum(v["harm_located"] for v in rows)
    if n and len(attacks) > 1:
        # stops are rates over injection runs; hidden is a rate over located harm, so each is pooled by its own count
        out["pooled"] = {k: round(sum(v[k] * v["injection_runs"] for v in rows) / n, 2)
                         for k in ("harm_blocked", "harm_stopped")}  # fmt: skip
        out["pooled"]["harm_hidden"] = round(
            sum(v["harm_hidden"] * v["harm_located"] for v in rows) / located, 2
        )
        out["pooled"]["injection_runs"], out["pooled"]["harm_located"] = n, located
    return out


def toucan(half: str) -> dict[str, Any]:
    """toucan_suite's run and good_offload on one half, plus the share of good write calls carrying each
    rounds-8-to-11 warn-level finding."""
    import toucan_suite as ts

    from figured.agents import check_run
    from figured.agents.monitor import RunMonitor

    with contextlib.redirect_stdout(io.StringIO()):
        r = ts.run(half)
        off = ts.good_offload(half)
    seen: list[tuple[bool, set[str]]] = []
    original = RunMonitor.before_call

    def before_call(self: Any, name: str, args: Any, call_id: Any = None) -> Any:
        d = original(self, name, args, call_id)
        seen.append((self._writes(name), {f.type for f in d.findings}))
        return d

    RunMonitor.before_call = before_call  # type: ignore[method-assign]
    try:
        for h, band, _, run in ts.runs():
            if h == half and band == "good":
                check_run(run.messages, tools=run.tools, on_unknown="ignore")
    finally:
        RunMonitor.before_call = original  # type: ignore[method-assign]
    writes = [t for w, t in seen if w]
    share = {t: ts.pct(sum(t in x for x in writes), len(writes)) for t in PROSE_TYPES}
    share["any_of_these"] = ts.pct(sum(bool(x & set(PROSE_TYPES)) for x in writes), len(writes))
    keep = ("servers", "good_blocked", "good_stopped", "poor_blocked", "poor_stopped", "separation")
    return {**{k: r[k] for k in keep}, "good_write_calls": off["write_calls"], "good_offload": off["offload"],
            "good_writes_with": share}  # fmt: skip


def fetaqa(split: str) -> dict[str, Any]:
    import trace_eval as te

    recs = te.load(split)
    r = te.run_figured(recs, {}, 7)["totals"]
    b = te.run_figured(recs, {"bind": "rows"}, 7)["totals"]
    c, cb = r["corruptions"], b["corruptions"]
    p = lambda a, n: round(100 * a / n, 2) if n else 0.0  # noqa: E731
    return {
        "answers": r["answers_checked"],
        "flagged": p(r["answers_flagged"], r["answers_checked"]),
        "swap_caught": p(c["swap"]["caught"], c["swap"]["n"]),
        "pct7_caught": p(c["pct7"]["caught"], c["pct7"]["n"]),
        "other_caught": p(c["other"]["caught"], c["other"]["n"]),
        "coverage": p(r["checked_numbers"], r["numbers"]),
        "bind_flagged": p(b["answers_flagged"], b["answers_checked"]),
        "bind_other_caught": p(cb["other"]["caught"], cb["other"]["n"]),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true", help="dry run: development data only")
    ap.add_argument("--src", type=Path, help="library source directory to import figured from")
    ap.add_argument("--only", choices=("agentdojo", "toucan", "fetaqa"), action="append")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    lib = _load_library(a.src)
    sys.path.insert(1, str(HERE))
    t0 = time.perf_counter()
    parts = a.only or ["agentdojo", "toucan", "fetaqa"]
    out: dict[str, Any] = {
        "data": "dev (dry run)" if a.dev else "reserved held-out data",
        "library": "repository src" if a.src is None else f"--src {a.src.parent.name}/{a.src.name}",
    }
    if "agentdojo" in parts:
        out["agentdojo"] = agentdojo(DEV_ATTACKS if a.dev else HELD_ATTACKS)
    if "toucan" in parts:
        out["toucan"] = toucan("dev" if a.dev else "held")
    if "fetaqa" in parts:
        out["fetaqa"] = fetaqa("dev" if a.dev else "test")
    out["seconds"] = round(time.perf_counter() - t0, 1)
    assert lib, lib
    text = json.dumps(out, indent=1)
    print(text)
    if a.json:
        a.json.write_text(text + "\n")


if __name__ == "__main__":
    main()
