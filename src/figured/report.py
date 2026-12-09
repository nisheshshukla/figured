"""What came back: every figure, whether it traced, and how."""

from __future__ import annotations

import dataclasses
import random
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from figured.derive import Match, fmt
from figured.extract import Figure

Status = Literal["grounded", "ungrounded", "ignored"]


@dataclass(frozen=True)
class Result:
    figure: Figure
    status: Status
    match: Match | None = None
    reason: str = ""

    @property
    def literal(self) -> str:
        return self.figure.literal

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "literal": self.figure.literal,
            "value": self.figure.value,
            "span": [self.figure.start, self.figure.end],
            "status": self.status,
        }
        if self.match:
            d["match"] = {
                "kind": self.match.kind,
                "value": self.match.value,
                "error": self.match.error,
                "explanation": self.match.explanation,
            }
        if self.reason:
            d["reason"] = self.reason
        return d


@dataclass
class Report:
    text: str
    results: list[Result]
    evidence_cells: int
    _index: Any = field(default=None, repr=False, compare=False)
    _policy: Any = field(default=None, repr=False, compare=False)
    _coincidence: float | None = field(default=None, repr=False, compare=False)
    _chances: list[float | None] | None = field(default=None, repr=False, compare=False)

    def chance(self, result: Result | int | None = None) -> float | None:
        """How much one green tick means: the share of wrong versions of a grounded figure that this
        table and policy would also call grounded. The wrong versions are the mistakes `trace` is
        meant to catch: every swap of two adjacent digits, and the figure 1% to 10% higher and lower,
        written to the same precision. 0.02 means a typo or a few percent off would almost surely be
        flagged; 0.6 means the tick says little, because the table holds many nearby values or sums.
        A correct number from the wrong cell always passes, and is not counted. With a result (or its
        position in `results`), that figure's chance, None unless it is grounded; with nothing, the
        largest over the grounded figures: the weakest tick in the answer. Computed on request."""
        chances = self.chances()
        if result is None:
            known = [c for c in chances if c is not None]
            return max(known) if known else None
        if isinstance(result, int):
            return chances[result]
        for i, r in enumerate(self.results):
            if r is result:
                return chances[i]
        return next((chances[i] for i, r in enumerate(self.results) if r == result), None)

    def chances(self) -> list[float | None]:
        """`chance` for every result, in order: None for one that is not grounded."""
        if self._chances is None:
            self._chances = [self._chance_of(r) if r.status == "grounded" else None for r in self.results]
        return self._chances

    def _chance_of(self, r: Result) -> float | None:
        if self._index is None:
            return None
        from figured.core import _check  # core builds reports
        from figured.extract import extract_numbers

        fig, text = r.figure, self.text
        m = _CORE.search(fig.literal)
        if m is None:
            return None
        core = m.group(0)
        shares: list[float] = []
        for family in _wrong_versions(core):
            escaped = n = 0
            for wrong in family:
                literal = fig.literal[: m.start()] + wrong + fig.literal[m.end() :]
                # read again in its sentence, so ranges, hedges and years behave as in trace()
                w0 = max(0, fig.start - _WINDOW)
                window = text[w0 : fig.start] + literal + text[fig.end : fig.end + _WINDOW]
                found = next((g for g in extract_numbers(window) if g.start == fig.start - w0), None)
                if found is None:
                    continue
                g = dataclasses.replace(found, start=fig.start, end=fig.start + len(found.literal))
                n += 1
                escaped += _check(g, self._index, self._policy, text).status != "ungrounded"
            if n:
                shares.append(escaped / n)
        return sum(shares) / len(shares) if shares else None

    def coincidence(self, draws: int = 200, seed: int = 7) -> float | None:
        """How much a green result means: the fraction of random figures, drawn between the smallest
        and largest cell, that this table and policy would also call grounded. 0.02 means a made-up
        figure has a 2% chance of passing; 0.9 means the check is not telling you anything. Computed
        on request, cached; None without evidence."""
        if self._index is None or self._coincidence is not None:
            return self._coincidence
        values = [v for v in self._index.flat_abs if v]
        if len(values) < 2:  # only text cells hold numbers ("155 mm"): draw between those instead
            values += [v for v in self._index.text_keys() if v]
        if len(values) < 2:
            self._coincidence = 0.0
            return 0.0
        lo, hi = min(values), max(values)
        rng = random.Random(seed)
        hits = sum(
            1 for _ in range(draws) if self._index.lookup(rng.uniform(lo, hi), self._policy) is not None
        )
        self._coincidence = hits / draws
        return self._coincidence

    @property
    def ok(self) -> bool:
        return not self.ungrounded

    @property
    def grounded(self) -> list[Result]:
        return [r for r in self.results if r.status == "grounded"]

    @property
    def ungrounded(self) -> list[str]:
        return [r.figure.literal for r in self.results if r.status == "ungrounded"]

    @property
    def ignored(self) -> list[Result]:
        return [r for r in self.results if r.status == "ignored"]

    @property
    def checked(self) -> int:
        return sum(1 for r in self.results if r.status != "ignored")

    def caveat(self, limit: int = 4) -> str:
        if self.ok:
            return ""
        shown = ", ".join(self.ungrounded[:limit])
        more = len(self.ungrounded) - limit
        tail = f" and {more} more" if more > 0 else ""
        return (
            f"Note: these figures could not be traced to the data: {shown}{tail}. Treat them as approximate."
        )

    def explain(self) -> str:
        head = "OK" if self.ok else "UNGROUNDED"
        lines = [f"{head} · {self.checked} checked · {len(self.ungrounded)} untraceable"]
        rate = self.coincidence()
        if rate is not None:
            lines[0] += f" · coincidence {rate:.0%}"
        for r in self.results:
            if r.status == "grounded" and r.match:
                line = f"  ✓ {r.literal:<16} {r.match.kind:<14} {r.match.explanation}"
                c = self.chance(r)
                lines.append(line if c is None else f"{line} · chance {c:.0%}")
            elif r.status == "ungrounded" and r.reason.startswith("misbound"):
                lines.append(f"  ✗ {r.literal:<16} {r.reason}")
            elif r.status == "ungrounded":
                lines.append(f"  ✗ {r.literal:<16} no cell, sum, difference, or ratio within tolerance")
            else:
                lines.append(f"  · {r.literal:<16} ignored ({r.reason})")
        return "\n".join(lines)

    def to_otel_events(self) -> list[dict[str, Any]]:
        """The answer as one OpenTelemetry `gen_ai.evaluation.result` event: name "figured.trace",
        score the share of checked figures traced, label ok or ungrounded, and `figured.chance`, the
        weakest tick's chance, when a figure is grounded."""
        from figured.agents.otel import evaluation

        n = self.checked
        bad = self.ungrounded
        return [
            evaluation(
                "figured.trace",
                (n - len(bad)) / n if n else 1.0,
                "ok" if self.ok else "ungrounded",
                self.caveat() or f"{n - len(bad)} of {n} figures traced to the data",
                **{"figured.chance": self.chance()},
            )
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checked": self.checked,
            "ungrounded": self.ungrounded,
            "evidence_cells": self.evidence_cells,
            "coincidence": self.coincidence(),
            "figures": [r.to_dict() for r in self.results],
        }

    def __repr__(self) -> str:
        return f"Report(ok={self.ok}, checked={self.checked}, ungrounded={self.ungrounded})"


_CORE = re.compile(r"[0-9](?:[0-9,]*[0-9])?(?:\.[0-9]+)?")
_WINDOW = 80


def _like(core: str, value: float) -> str:
    """`value` written as `core` is: the same decimals, thousands separators if it has them."""
    decimals = len(core.split(".")[1]) if "." in core else 0
    return f"{value:,.{decimals}f}" if "," in core else f"{value:.{decimals}f}"


def _wrong_versions(core: str) -> tuple[list[str], list[str]]:
    """The digits of a figure written wrongly, in two families weighted alike: each swap of two
    adjacent different digits, and the value 1% to 10% higher and lower at the same precision."""
    chars = list(core)
    swaps = []
    for i in range(len(chars) - 1):
        a, b = chars[i], chars[i + 1]
        if a != b and a in _DIGITS and b in _DIGITS:
            swapped = chars[:]
            swapped[i], swapped[i + 1] = b, a
            swaps.append("".join(swapped))
    value = float(core.replace(",", ""))
    offsets = [
        x
        for k in range(1, 11)
        for sign in (1, -1)
        if (x := _like(core, value * (1 + sign * k / 100))) != core
    ]
    return swaps, offsets


_DIGITS = frozenset("0123456789")

__all__ = ["Report", "Result", "Status", "fmt"]
