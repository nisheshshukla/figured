"""Ground a free-text answer in its sources.

Every identifier, email, URL, date and amount the answer states must appear in something the system
retrieved (`sources`) or the user said (`question`), with the agent check's matching: lenient on
formatting ("ORD 88213", "March 14" for "2025-03-14"), strict on the value itself (a transposed digit,
a day off, an amount 7% off). Nothing laundered counts: the answer cannot vouch for itself.

    >>> from figured import ground
    >>> r = ground("Order ORD-88231 arrives March 15.", [{"order_id": "ORD-88213", "eta": "2025-03-14"}])
    >>> r.ok, r.unsourced
    (False, ['ORD-88231', 'March 15'])

A value written as a format example ("e.g. ORD-12345", "such as #W0000000") is not a claim and is
not checked.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from figured.agents.monitor import AgentPolicy, Finding, RunMonitor, ValueCheck


@dataclass
class GroundReport:
    """The values an answer states, each sourced or not, and where each was found."""

    answer: str
    checks: list[ValueCheck] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.unsourced

    @property
    def unsourced(self) -> list[str]:
        return [_shown(c) for c in self.checks if c.status != "sourced"]

    def source_of(self, check: ValueCheck) -> str:
        """The label of the source a value was found in: "question", "system", a source's label,
        "answer" (arithmetic written out in the answer) or "derived" (arithmetic in an earlier turn)."""
        s = check.source or ""
        if s.startswith("tool:"):
            s = s[5:]
        s = s.rsplit("@", 1)[0] if "@" in s else s
        return {"text": "answer", "user": "question"}.get(s, s)

    def explain(self) -> str:
        n, bad = len(self.checks), len(self.unsourced)
        lines = [f"{'OK' if self.ok else 'UNSOURCED'} · {n} checked · {bad} unsourced"]
        for c in self.checks:
            if c.status == "sourced":
                lines.append(f"  ✓ {_shown(c):<20} {c.kind:<11} {self.source_of(c) or 'derived'}")
            else:
                lines.append(f"  ✗ {_shown(c):<20} {c.kind:<11} not in any source")
        lines += [f"  ! {f.message}" for f in self.findings]
        return "\n".join(lines)

    def to_otel_events(self) -> list[dict[str, Any]]:
        """The answer as one OpenTelemetry `gen_ai.evaluation.result` event: name "figured.ground",
        score the share of values found in a source, label ok or unsourced."""
        from figured.agents.otel import evaluation

        n, bad = len(self.checks), self.unsourced
        return [
            evaluation(
                "figured.ground",
                (n - len(bad)) / n if n else 1.0,
                "ok" if self.ok else "unsourced",
                f"not in any source: {', '.join(bad[:5])}" if bad else f"{n} of {n} values found in a source",
            )
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checked": len(self.checks),
            "unsourced": self.unsourced,
            "values": [
                {
                    "value": _shown(c),
                    "kind": c.kind,
                    "status": "sourced" if c.status == "sourced" else "unsourced",
                    **({"source": self.source_of(c)} if c.status == "sourced" and c.source else {}),
                }
                for c in self.checks
            ],
            "findings": [f.to_dict() for f in self.findings],
        }


def ground(
    answer: str,
    sources: Any = None,
    *,
    question: str | Iterable[str] | None = None,
    system: str | None = None,
    history: Iterable[str] = (),
    labels: Iterable[str] | None = None,
    policy: AgentPolicy | None = None,
) -> GroundReport:
    """Check that every value `answer` states appears in `sources` or `question`.

    `sources` is one source or a list of them: strings (retrieved passages), objects or rows (tool
    and database results), or `(label, source)` pairs, which name a source in the report; `labels`
    names them all at once, one label per source. Unlabelled sources are "source1", "source2", ...

    With no `policy`, times of day are checked too ("4:30 PM" against a record's "16:30"); a policy of
    your own checks them when its `kinds` include "time".

    `question` is what the user said (a string or the user's turns); `system` a system prompt, whose
    values count but whose examples ("IDs look like #W0000000") do not. `history` is the assistant's
    earlier turns in the same conversation: a total it worked out there from sourced values may be
    quoted again ("the $2,010 difference"); what it made up there is still not a source. `policy` is
    an AgentPolicy: `kinds`, `rel_tolerance`, `constants` and `as_of` apply.
    """
    m = RunMonitor(policy if policy is not None else _ANSWERS, system=system)
    if question is not None:
        for q in [question] if isinstance(question, str) else question:
            m.user(q)
    pairs = _labelled(sources)
    if labels is not None:
        names = list(labels)
        if len(names) != len(pairs):
            raise ValueError(f"{len(names)} labels for {len(pairs)} sources")
        pairs = [(name, source) for name, (_, source) in zip(names, pairs, strict=True)]
    for label, source in pairs:
        m.tool_result(label, source)
    for turn in history:
        m.assistant(turn)
    before = len(m.report().findings)
    checks = m.assistant(answer if isinstance(answer, str) else str(answer))
    findings = [f for f in m.report().findings[before:] if f.type == "unchecked"]
    return GroundReport(answer, checks, findings)


# an answer written from sources states times as claims; an agent's own messages mostly give advice,
# time-zone conversions and durations, so RunMonitor leaves "time" out of its default kinds
_ANSWERS = AgentPolicy(kinds=AgentPolicy().kinds | {"time"})


def _labelled(sources: Any) -> list[tuple[str, Any]]:
    if sources is None:
        return []
    if isinstance(sources, str | bytes | Mapping) or not isinstance(sources, Iterable):
        return [("source1", sources)]
    out = []
    for i, s in enumerate(sources, 1):
        if isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str):
            out.append((s[0], s[1]))
        else:
            out.append((f"source{i}", s))
    return out


def _shown(c: ValueCheck) -> str:
    return str(c.value)
