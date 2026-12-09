"""Deterministic evals over a dataset: transcripts and answers in, one report out.

A case is a finished agent run, an answer with the rows it was written from, or an answer with the
sources it was written from:

    {"id": "refund-17", "messages": [...], "system": "...", "tools": [...]}   # checked by check_run
    {"id": "q3-summary", "answer": "Revenue was $4.82M.", "rows": [...]}      # checked by trace
    {"id": "rag-4", "answer": "Order ORD-88213 ...", "sources": [...]}       # checked by ground

A bare list of messages is one run. Files are .json (one case, a list of cases, or {"cases": [...]})
or .jsonl (one case per line); folders are read recursively. Each case gets a status: ok, warn,
confirm, block (agent runs), ungrounded (answers checked against rows), unsourced (answers checked
against sources), or error (a case figured cannot read, which is
never reported as clean). `run_eval` aggregates them; `EvalReport.check` applies thresholds such as
"block>0" or "failed_rate>2%"; `compare` lists cases that newly fail against a saved baseline.
"""

from __future__ import annotations

import collections
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from xml.sax.saxutils import escape, quoteattr

from figured.agents import AgentPolicy, UnrecognizedMessage, check_run
from figured.core import trace
from figured.grounding import ground

Status = Literal["ok", "warn", "confirm", "block", "ungrounded", "unsourced", "error"]
STATUSES: tuple[Status, ...] = ("ok", "warn", "confirm", "block", "ungrounded", "unsourced", "error")


@dataclass(frozen=True, slots=True)
class CaseResult:
    id: str
    kind: Literal["run", "trace", "ground", "unknown"]
    status: Status
    checked: int = 0
    traced: int = 0
    findings: tuple[dict[str, Any], ...] = ()
    explanation: str = ""

    @property
    def passed(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "checked": self.checked,
            "traced": self.traced,
            "findings": list(self.findings),
            "explanation": self.explanation,
        }


def evaluate_case(
    case: Any, policy: AgentPolicy | None = None, case_id: str = "", **trace_options: Any
) -> CaseResult:
    """Check one case. Never raises on bad input: a case it cannot read gets status "error"."""
    if isinstance(case, list) or (isinstance(case, dict) and isinstance(case.get("resourceSpans"), list)):
        case = {"messages": case}  # a transcript, or an OpenTelemetry trace export of a run
    if not isinstance(case, dict):
        return CaseResult(
            case_id,
            "unknown",
            "error",
            explanation=f"a case is an object or a list, not {type(case).__name__}",
        )
    cid = str(case.get("id", case_id))
    answer = case.get("answer", case.get("output"))
    if answer is not None and "rows" in case:
        try:
            report = trace(str(answer), case["rows"], **{**trace_options, **(case.get("options") or {})})
        except Exception as e:  # bad rows or options: an error, never a pass
            return CaseResult(cid, "trace", "error", explanation=f"{type(e).__name__}: {e}")
        results = [r for r in report.results if r.status != "ignored"]
        bad = report.ungrounded
        return CaseResult(
            cid,
            "trace",
            "ok" if report.ok else "ungrounded",
            checked=len(results),
            traced=len(results) - len(bad),
            findings=tuple({"type": "ungrounded", "severity": "warn", "value": v} for v in bad),
            explanation=report.explain(),
        )
    if answer is not None and "sources" in case:
        try:
            g = ground(
                str(answer),
                case["sources"],
                question=case.get("question"),
                system=case.get("system"),
                history=case.get("history") or (),
                policy=policy,
            )
        except Exception as e:  # bad sources: an error, never a pass
            return CaseResult(cid, "ground", "error", explanation=f"{type(e).__name__}: {e}")
        bad = g.unsourced
        return CaseResult(
            cid,
            "ground",
            "ok" if g.ok else "unsourced",
            checked=len(g.checks),
            traced=len(g.checks) - len(bad),
            findings=tuple({"type": "unsourced", "severity": "warn", "value": v} for v in bad),
            explanation=g.explain(),
        )
    if "messages" in case:
        try:
            run = check_run(case["messages"], policy, system=case.get("system"), tools=case.get("tools"))
        except UnrecognizedMessage as e:
            return CaseResult(cid, "run", "error", explanation=f"unreadable transcript: {e}")
        except Exception as e:  # check_run is total on readable input; anything else is the case's shape
            return CaseResult(cid, "run", "error", explanation=f"{type(e).__name__}: {e}")
        severities = {f.severity for f in run.findings}
        status: Status = (
            "block"
            if "block" in severities
            else "confirm"
            if "confirm" in severities
            else "warn"
            if severities
            else "ok"
        )
        return CaseResult(
            cid,
            "run",
            status,
            checked=len(run.checks),
            traced=len(run.checks) - len(run.unsourced),
            findings=tuple(f.to_dict() for f in run.findings),
            explanation=run.explain(),
        )
    return CaseResult(
        cid, "unknown", "error", explanation='a case needs "messages", or "answer" and "rows" or "sources"'
    )


def load_cases(paths: Iterable[str | Path]) -> list[tuple[str, Any]]:
    """(id, case) pairs from files and folders, in a stable order. Unparsable input becomes a case that
    evaluates to "error", so nothing is silently dropped."""
    out: list[tuple[str, Any]] = []
    for p in paths:
        path = Path(p)
        files = (
            sorted(f for f in path.rglob("*") if f.suffix in (".json", ".jsonl")) if path.is_dir() else [path]
        )
        for f in files:
            out += _read_file(f)
    return out


def _read_file(f: Path) -> list[tuple[str, Any]]:
    try:
        text = f.read_text()
    except OSError as e:
        return [(str(f), {"_error": f"cannot read: {e}"})]
    if f.suffix == ".jsonl":
        cases = []
        for n, line in enumerate(text.splitlines(), 1):
            if line.strip():
                cases.append((f"{f}:{n}", _parse(line)))
        return cases
    data = _parse(text)
    if isinstance(data, dict) and isinstance(data.get("cases"), list):
        data = data["cases"]
    if isinstance(data, list) and data and all(isinstance(c, dict) and _is_case(c) for c in data):
        return [(f"{f}:{i}", c) for i, c in enumerate(data)]
    return [(str(f), data)]


def _is_case(c: dict[str, Any]) -> bool:
    return "messages" in c or (("rows" in c or "sources" in c) and ("answer" in c or "output" in c))


def _parse(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as e:
        return {"_error": f"not JSON: {e}"}


def run_eval(
    cases: Iterable[tuple[str, Any] | Any], policy: AgentPolicy | None = None, **trace_options: Any
) -> EvalReport:
    results = []
    for i, item in enumerate(cases):
        cid, case = (
            item
            if isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], str)
            else (str(i), item)
        )
        if isinstance(case, dict) and "_error" in case:
            results.append(
                CaseResult(str(case.get("id", cid)), "unknown", "error", explanation=case["_error"])
            )
        else:
            results.append(evaluate_case(case, policy, cid, **trace_options))
    return EvalReport(results)


_THRESHOLD = re.compile(r"^\s*([a-z_]+)\s*(<=|>=|==|<|>)\s*([0-9]*\.?[0-9]+)\s*(%?)\s*$")


@dataclass
class EvalReport:
    cases: list[CaseResult] = field(default_factory=list)

    @property
    def metrics(self) -> dict[str, float]:
        counts = collections.Counter(c.status for c in self.cases)
        n = len(self.cases)
        m: dict[str, float] = {"cases": n, "passed": counts["ok"], "failed": n - counts["ok"]}
        for s in STATUSES:
            m[s] = counts[s]
        m["checked_values"] = sum(c.checked for c in self.cases)
        m["untraced_values"] = sum(c.checked - c.traced for c in self.cases)
        for k in ("passed", "failed", *STATUSES):
            m[f"{k}_rate"] = m[k] / n if n else 0.0
        m["untraced_rate"] = m["untraced_values"] / m["checked_values"] if m["checked_values"] else 0.0
        return m

    def findings_by(self) -> dict[str, dict[str, int]]:
        """Counts of findings by type and by tool (the part of `where` before the first dot)."""
        by_type: collections.Counter[str] = collections.Counter()
        by_tool: collections.Counter[str] = collections.Counter()
        for c in self.cases:
            for f in c.findings:
                by_type[str(f.get("type"))] += 1
                where = str(f.get("where") or "")
                if where and where != "text":
                    by_tool[where.split(".", 1)[0].split("[", 1)[0]] += 1
        return {"type": dict(by_type.most_common()), "tool": dict(by_tool.most_common())}

    def check(self, thresholds: Iterable[str]) -> list[str]:
        """The thresholds that are crossed. Each is "metric op number", where the condition is the
        failure: "block>0", "failed_rate>2%", "untraced_rate>=0.05". Raises ValueError on a bad one."""
        m = self.metrics
        crossed = []
        for t in thresholds:
            hit = _THRESHOLD.match(t)
            if not hit or hit.group(1) not in m:
                raise ValueError(f"bad threshold {t!r}: use metric<op>number with a metric from {sorted(m)}")
            name, op, num, percent = hit.groups()
            limit = float(num) / 100 if percent else float(num)
            value = m[name]
            if {
                "<": value < limit,
                "<=": value <= limit,
                ">": value > limit,
                ">=": value >= limit,
                "==": value == limit,
            }[op]:
                crossed.append(f"{name} = {_fmt(name, value)} ({t.strip()})")
        return crossed

    def compare(self, baseline: dict[str, Any]) -> dict[str, list[str]]:
        """Against a saved `to_dict()`: cases that passed there and fail now, and the reverse."""
        before = {str(c["id"]): c["status"] for c in baseline.get("cases", [])}
        now = {c.id: c.status for c in self.cases}
        return {
            "new_failures": sorted(i for i, s in now.items() if s != "ok" and before.get(i) == "ok"),
            "fixed": sorted(i for i, s in now.items() if s == "ok" and i in before and before[i] != "ok"),
            "new_cases": sorted(i for i in now if i not in before),
            "missing_cases": sorted(i for i in before if i not in now),
        }

    def summary(self, limit: int = 10) -> str:
        m = self.metrics
        n = int(m["cases"])
        parts = [f"{int(m[s])} {s}" for s in STATUSES if m[s]]
        lines = [f"figured eval · {n} cases · {int(m['passed'])} passed · " + ", ".join(parts)]
        if m["checked_values"]:
            lines.append(
                f"  values checked {int(m['checked_values'])}, not traced {int(m['untraced_values'])}"
                f" ({_fmt('untraced_rate', m['untraced_rate'])})"
            )
        by = self.findings_by()
        if by["type"]:
            lines.append("  findings by type: " + ", ".join(f"{k} {v}" for k, v in by["type"].items()))
        if by["tool"]:
            lines.append(
                "  findings by tool: " + ", ".join(f"{k} {v}" for k, v in list(by["tool"].items())[:limit])
            )
        failing = [c for c in self.cases if not c.passed]
        for c in failing[:limit]:
            first = c.findings[0] if c.findings else {}
            why = first.get("message") or (
                f"{first.get('value')} not traced" if first else c.explanation.splitlines()[0][:120]
            )
            lines.append(f"  ✗ {c.status:<10} {c.id}: {why}")
        if len(failing) > limit:
            lines.append(f"  ... and {len(failing) - limit} more")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metrics": self.metrics,
            "findings_by": self.findings_by(),
            "cases": [c.to_dict() for c in self.cases],
        }

    def junit_xml(self) -> str:
        """One testcase per case; a case that is not ok is a failure, an unreadable one an error."""
        m = self.metrics
        out = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<testsuite name="figured" tests="{len(self.cases)}" '
            f'failures="{int(m["failed"] - m["error"])}" errors="{int(m["error"])}">',
        ]
        for c in self.cases:
            head = f"  <testcase classname={quoteattr('figured.' + c.kind)} name={quoteattr(c.id)}"
            if c.passed:
                out.append(head + "/>")
            else:
                tag = "error" if c.status == "error" else "failure"
                body = f"<{tag} message={quoteattr(c.status)}>{escape(c.explanation)}</{tag}>"
                out.append(f"{head}>\n    {body}\n  </testcase>")
        out.append("</testsuite>")
        return "\n".join(out) + "\n"


def _fmt(name: str, value: float) -> str:
    return f"{100 * value:.1f}%" if name.endswith("_rate") else f"{value:g}"
