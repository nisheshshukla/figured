"""Tunable rules for what counts as grounded."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

DERIVATIONS = (
    "cell", "text", "column_sum", "column_mean", "share", "row_sum",
    "difference", "sum", "ratio", "percent", "percent_change",
)  # fmt: skip
DEFAULT_DERIVATIONS = ("cell", "text", "column_sum", "column_mean", "share", "row_sum")
PAIRWISE = ("difference", "sum", "ratio", "percent", "percent_change")


@dataclass(frozen=True)
class Policy:
    """How strictly to match, what to ignore, and which derivations to allow.

    rel_tolerance: relative error allowed between a figure and a candidate (0.015 is 1.5%).
    abs_tolerance: absolute error allowed in addition to the relative one.
    precision: "written" (the default) matches a figure to the precision it is written with: "4.82M"
        must be within 10,000 of the source, "13,936" within 1, never looser than `rel_tolerance`. A
        source cell written more coarsely than the figure ("13,940") lends its own precision. After a
        word such as "about", "nearly" or "over", the figure's precision applies even when looser
        ("about $5M" grounds 4.82M). "relative" uses `rel_tolerance` alone, as before 0.6.
    ignore_below: plain figures at or below this value are not checked (counts of items, rankings);
        currency and percent figures are always checked.
    ignore_years: treat bare four-digit integers between year_range as years and skip them, and
        earlier ones (from 1000) when a month or "in", "born", "since", "from", "until" comes before.
    ignore_names: a figure nothing grounds that is part of a name is skipped, not flagged: a designation
        ("U-371", "Flight 940", "Bf 109"), an event's distance ("800 metre freestyle"), a year before 1900
        naming an event ("the 1874 German federal election"), or a side of a dimension ("720×576"). Only
        plain integers of two to four digits, and not when the table's text cells name things of the same
        kind with numbers; a figure that grounds is never affected. Needs the "text" derivation, which
        reads those cells.
    unmatched_percent: "flag" (the default) treats a percentage that matches nothing like any other
        figure; "pass" lets it through, for answers that quote shares of a total outside the rows.
    max_rows / max_cells: how many rows and flat cells feed the pairwise derivations.
    derivations: which candidate kinds are generated. The default is cells, numbers written inside
        text cells ("100 m hurdles", "966 days"; matched directly, never summed), column sums and
        means, a cell's share of its column total (for percentages), and row sums, which count only for a
        figure whose clause says it is a total ("in total", "combined", "altogether").
        "all" adds the pairwise arithmetic (difference, sum, ratio, percent, percent change). Pairwise
        candidates over more than a handful of cells cover almost any value at 1.5% tolerance, so
        turn them on only for small tables, and read `Report.coincidence()` first.
    parse_strings: coerce numeric strings in the rows ("39,346,023", "$1,200", "12%").
    flag_without_evidence_above: with no rows at all, figures above this are flagged.
    bind: "rows" also reports a figure that matches one cell but sits in a clause naming another row
        and none holding that value ("Smith received 4,210 votes" when 4,210 is Jones's): ungrounded,
        reason "misbound: <row>". Off ("none") by default, because it adds false alarms: on FeTaQA's
        development split it catches 30% of numbers moved to another row's cell, for 2.8 points more
        answers flagged. See figured.bind.
    """

    rel_tolerance: float = 0.015
    abs_tolerance: float = 0.0
    precision: Literal["written", "relative"] = "written"
    ignore_below: float = 100.0
    ignore_years: bool = True
    year_range: tuple[int, int] = (1900, 2100)
    ignore_names: bool = True
    unmatched_percent: Literal["pass", "flag"] = "flag"
    max_rows: int = 12
    max_cells: int = 40
    derivations: frozenset[str] = frozenset(DEFAULT_DERIVATIONS)
    parse_strings: bool = True
    flag_without_evidence_above: float = 1000.0
    bind: Literal["none", "rows"] = "none"

    def with_overrides(self, **overrides: Any) -> Policy:
        if not overrides:
            return self
        if "derivations" in overrides and not isinstance(overrides["derivations"], frozenset):
            d = overrides["derivations"]
            overrides["derivations"] = frozenset(DERIVATIONS if d == "all" else d)
        unknown = set(overrides) - set(self.__dataclass_fields__)
        if unknown:
            raise TypeError(f"unknown policy option(s): {', '.join(sorted(unknown))}")
        return replace(self, **overrides)

    def close(self, a: float, b: float) -> bool:
        if a == b:
            return True
        if abs(a - b) <= self.abs_tolerance:
            return True
        if b == 0:
            return abs(a) <= self.abs_tolerance
        return abs(a - b) / abs(b) <= self.rel_tolerance


STRICT = Policy(rel_tolerance=0.005, unmatched_percent="flag", ignore_below=10.0)
LENIENT = Policy(rel_tolerance=0.05, unmatched_percent="pass", precision="relative")
