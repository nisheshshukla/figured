"""The one function: trace(text, rows) -> Report."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from figured.bind import bind_rows, says_total
from figured.derive import Index
from figured.evidence import build_evidence
from figured.extract import Figure, counted, dated, extract_numbers, hedged, named, rounding
from figured.policy import Policy
from figured.report import Report, Result


def trace(
    text: str,
    rows: Any = None,
    *,
    results: Iterable[Any] | None = None,
    policy: Policy | None = None,
    **overrides: Any,
) -> Report:
    """Check that every substantive number in `text` traces to `rows`.

    `rows` is one result set in any common shape: a list of dicts, a list of sequences, a
    pandas DataFrame, a DB-API cursor, or a {"columns": [...], "rows": [...]} mapping.
    `results` is several of those, for answers written from more than one query.
    Policy options can be passed as keywords: trace(text, rows, rel_tolerance=0.01).
    """
    pol = (policy or Policy()).with_overrides(**overrides)
    if isinstance(text, bytes | bytearray):
        text = bytes(text).decode("utf-8", errors="replace")
    elif not isinstance(text, str):
        text = "" if text is None else str(text)
    ev = build_evidence(
        rows,
        results,
        parse_strings=pol.parse_strings,
        text_cells="text" in pol.derivations,
        keep_rows=pol.bind == "rows",
    )
    figures = extract_numbers(text)
    if ev.empty:
        return Report(text, [_without_evidence(f, pol, text) for f in figures], 0)
    index = Index(ev, pol)
    checked = [_check(f, index, pol, text) for f in figures]
    if pol.bind == "rows":
        checked = bind_rows(text, checked, ev)
    return Report(text, checked, ev.size, _index=index, _policy=pol)


def _without_evidence(fig: Figure, pol: Policy, text: str = "") -> Result:
    if _is_year(fig, pol, text):
        return Result(fig, "ignored", reason="year")
    if fig.is_percent:
        return Result(fig, "ignored", reason="percent without evidence")
    if abs(fig.value) > pol.flag_without_evidence_above:
        return Result(fig, "ungrounded", reason="no evidence")
    return Result(fig, "ignored", reason="small")


def _check(fig: Figure, index: Index, pol: Policy, text: str = "") -> Result:
    if _is_year(fig, pol, text):
        return Result(fig, "ignored", reason="year")
    if not (fig.is_percent or fig.is_currency) and abs(fig.value) <= pol.ignore_below:
        return Result(fig, "ignored", reason="small")

    # a sum across one row is a candidate only where the answer says it is a total: elsewhere it was
    # only ever a way for a wrong number to pass (a dollar amount plus an order count). Read only when
    # the search gets that far.
    def sums() -> bool:
        return says_total(text, fig.start, fig.end)

    if pol.precision == "written":
        unit = fig.unit
        hedge = unit > 0 and hedged(text, fig)
        if fig.has_scale and not hedge and unit > 2 * abs(fig.value) * pol.rel_tolerance:
            # a scaled figure ("1.2M", "16 thousand", "₹48L") is rounded the way CLDR's compact formats
            # round, to two significant digits: it may be off by half that digit's place value, where
            # that is wider than rel_tolerance (it can be only where half the written unit is)
            r = rounding(fig.value, unit)
            if r > abs(fig.value) * pol.rel_tolerance:
                unit, hedge = r, True
        match = index.lookup(
            fig.value, pol, is_percent=fig.is_percent, unit=unit, hedged=hedge, row_sums=sums
        )
    else:
        match = index.lookup(fig.value, pol, is_percent=fig.is_percent, row_sums=sums)
    if match is None and fig.is_range:
        match = index.lookup_range(*fig.bounds, pol, is_percent=fig.is_percent, row_sums=sums)
    if match is not None:
        return Result(fig, "grounded", match)
    # a figure that is part of a name ("U-371", "800 metre freestyle") is not a claim, unless the table's
    # text cells name things of the same kind with numbers: then a wrong one is a wrong claim about it
    lit = fig.literal
    if (
        2 <= len(lit) <= 4
        and lit.isdigit()
        and pol.ignore_names
        and "text" in pol.derivations
        and (words := named(text, fig))
        and index.cell_names().isdisjoint(words)
    ):
        return Result(fig, "ignored", reason="name")
    if fig.is_percent and pol.unmatched_percent == "pass":
        return Result(fig, "ignored", reason="unmatched percent allowed by policy")
    return Result(fig, "ungrounded")


def _is_year(fig: Figure, pol: Policy, text: str = "") -> bool:
    if not (pol.ignore_years and fig.looks_like_year):
        return False
    lo, hi = pol.year_range
    if dated(text, fig):  # "in 1994", "since 1989"
        return 1000 <= fig.value <= hi
    return lo <= fig.value <= hi and not counted(text, fig)
