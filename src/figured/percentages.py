"""Percentages an answer states, checked: `ground(answer, sources, percentages=True)`.

`ground` leaves percentages alone by default: most are worked out from a source's numbers rather than
copied, and a check that only looks for them as written flags the work. With `percentages=True`, a
percentage is found when one of these holds:

- a source or the question writes it ("32.4%", "32.4 per cent");
- arithmetic the answer writes out gives it ("(2,804.0 - 2,753.0) / 2,753.0 × 100 = 1.9%");
- it is the difference or the mean of two percentages a source writes ("up 3.5 points", from 41.2% to 44.7%);
- it is one number as a share of another, or the change from one to the other, for two numbers that sit
  together in a source (one table row, one column, one sentence) or two values the answer states that a
  source gives.

Each to the digit written, or within 0.5% with `arithmetic="lenient"` (the default). Patterns use ASCII
classes only, so Python and TypeScript read a source the same way.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from figured.derive import fmt
from figured.extract import extract_numbers

_PCT = re.compile(r"(?<![0-9.,])([0-9][0-9,]*(?:\.[0-9]+)?)[ \t]?(?:%|[Pp]er ?[Cc]ent(?![A-Za-z]))")
_ROW = re.compile(r'\[(?:[ \t]*"[^"\]]*"[ \t]*,?)+\]')  # a table row written as a JSON list of cells
_SENTENCE = re.compile(r"(?<=[.;])[ \t\n\r\f\v]+")


@dataclass
class Pool:
    """What a percentage may be found in: the percentages the sources write, the other numbers they write
    (a record's `"chance_of_rain": 35`, a column headed "%"), and groups of numbers that sit together,
    each with the reference of its source. The numbers and groups are read on first use (`fill`)."""

    sources: list[tuple[str, str]]
    percents: list[tuple[float, str]] = field(default_factory=list)
    numbers: list[tuple[float, str]] = field(default_factory=list)
    groups: list[tuple[list[float], str]] = field(default_factory=list)
    filled: bool = False

    def fill(self) -> None:
        if self.filled:
            return
        self.filled = True
        for ref, raw in self.sources:
            rows: list[list[float | None]] = []
            for m in _ROW.finditer(raw):
                try:
                    cells = json.loads(m.group(0))
                except ValueError:
                    continue
                row: list[float | None] = []
                for cell in cells:
                    figs = extract_numbers(str(cell), 1)
                    row.append(figs[0].value if figs and not figs[0].is_percent else None)
                rows.append(row)
            for row in rows:
                self.groups.append(([v for v in row if v is not None], ref))
            for j in range(max((len(r) for r in rows), default=0)):
                column = [v for r in rows if j < len(r) for v in [r[j]] if v is not None]
                self.groups.append((column, ref))
            for sentence in _SENTENCE.split(raw):
                nums = [f.value for f in extract_numbers(sentence) if not f.is_percent]
                self.numbers += [(abs(v), ref) for v in nums]
                if 2 <= len(nums) <= 12:
                    self.groups.append((nums, ref))


def pool(sources: list[tuple[str, str]]) -> Pool:
    """Read `(reference, text)` sources."""
    out = Pool(sources)
    for ref, raw in sources:
        for m in _PCT.finditer(raw):
            out.percents.append((float(m.group(1).replace(",", "")), ref))
    return out


def tolerance(p: float, unit: float, slack: float) -> float:
    """How far a percentage written to `unit` may be from what it states."""
    return max(unit / 2, slack * p) * 1.0001 + 1e-9


def _ratio(p: float, tol: float, group: list[float]) -> str | None:
    """How two numbers of `group` (signed) give the percentage `p`: as a share, or as a change."""
    for i, a in enumerate(group):
        for j, b in enumerate(group):
            if i == j or not b:
                continue
            if abs(abs(100 * a / b) - p) <= tol:
                return f"{fmt(a)} / {fmt(b)}"
            if abs(abs(100 * (a - b) / b) - p) <= tol:
                return f"({fmt(a)} - {fmt(b)}) / {fmt(b)}"
    return None


@dataclass(frozen=True)
class Found:
    how: str  # "exact", "derived:points", "derived:ratio"
    source: str | None  # a source's reference, or None for the answer's own values
    explanation: str


def find(p: float, unit: float, where: Pool, stated: list[float], slack: float) -> Found | None:
    """Whether the percentage `p`, written to `unit`, is found: as a source writes it, from two percentages,
    as a number a source writes without "%", or from two numbers that sit together (or two the answer
    states, `stated`)."""
    tol = tolerance(p, unit, slack)
    for q, ref in where.percents:
        if abs(q - p) <= tol:
            return Found("exact", ref, "")
    pcts = where.percents
    for i, (a, ref) in enumerate(pcts):
        for b, _ in pcts[i + 1 :]:
            if abs(abs(a - b) - p) <= tol:
                return Found("derived:points", ref, f"{fmt(a)}% - {fmt(b)}%")
            if abs((a + b) / 2 - p) <= tol:
                return Found("derived:points", ref, f"the mean of {fmt(a)}% and {fmt(b)}%")
    where.fill()
    for q, ref in where.numbers:  # written without "%": to the digit written
        if abs(q - p) <= unit / 2 * 1.0001 + 1e-9:
            return Found("exact", ref, "")
    for group, ref in where.groups:
        how = _ratio(p, tol, group)
        if how is not None:
            return Found("derived:ratio", ref, how)
    how = _ratio(p, tol, stated)
    if how is not None:
        return Found("derived:ratio", None, how)
    return None
