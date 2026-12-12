"""Quotations in an answer, matched word for word against its sources (`ground(..., quotes=True)`).

A quotation is text between straight double quotes ("...") or curly ones (“...”), on one line, at most 600
characters, holding a letter or a digit. It stands in a source when the source writes it, case, white space
and punctuation aside: both are ASCII-lowercased and every character but ASCII letters and digits is dropped.
Across an ellipsis ("...", "…") or an editor's bracket ("[…]", "[the court]"), its parts must stand in one
source, in order. The question counts as a source, after the sources; the answer never does.

Everything here is ASCII, and positions count code points, so Python and TypeScript read alike.
"""

from __future__ import annotations

import functools
import re
import string
from typing import Any

from figured.agents.monitor import Finding, ValueCheck
from figured.support import support as support_rows

_QUOTE = re.compile(r'"([^"\n]{1,600})"|“([^“”\n]{1,600})”')
# an ellipsis or an editor's bracket inside a quotation: the parts on either side must stand in order
_ELIDE = re.compile(r"\.\.\.|…|\[[^\]\n]*\]")
_ALNUM = re.compile(r"[a-z0-9]+")
_SPACE = re.compile(r"[ \t\n\r\f\v]+")
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
_LONG = 2000  # characters: a longer source is flattened once, for every quotation checked against it


def quotations(text: str) -> list[tuple[int, int, list[str]]]:
    """Each quotation in `text`: where it stands, its marks included, and its flattened parts (one, unless it
    elides)."""
    out = []
    for m in _QUOTE.finditer(text):
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        parts = [p for p in (flat(x) for x in _ELIDE.split(inner)) if p]
        if parts:
            out.append((m.start(), m.end(), parts))
    return out


def flat(s: str) -> str:
    """`s` ASCII-lowercased, with every character but ASCII letters and digits dropped."""
    return "".join(_ALNUM.findall(s.translate(_ASCII_LOWER)))


@functools.lru_cache(maxsize=64)
def _flat_long(s: str) -> str:
    return flat(s)


def flat_source(s: str) -> str:
    """`flat(s)`; a long source once."""
    return _flat_long(s) if len(s) > _LONG else flat(s)


def held(parts: list[str], flattened: str) -> tuple[int, int] | None:
    """Where `parts` stand in order in a flattened text: the first part's start and the last part's end."""
    at, first = 0, -1
    for p in parts:
        k = flattened.find(p, at)
        if k < 0:
            return None
        if first < 0:
            first = k
        at = k + len(p)
    return first, at


def span(raw: str, parts: list[str]) -> tuple[int, int] | None:
    """Where the quotation `parts` stands in `raw` itself: from its first letter or digit to its last."""
    kept: list[int] = []  # the position in `raw` of each character `flat` keeps
    for m in _ALNUM.finditer(raw.translate(_ASCII_LOWER)):
        kept.extend(range(m.start(), m.end()))
    where = held(parts, flat_source(raw))
    if where is None:
        return None
    return kept[where[0]], kept[where[1] - 1] + 1


def holder(parts: list[str], given: list[tuple[str, str]]) -> str | None:
    """The reference of the first of `given` ((reference, text) pairs) that holds the quotation, if any."""
    for ref, raw in given:
        if held(parts, flat_source(raw)) is not None:
            return ref
    return None


def quote(raw: str, text: str) -> dict[str, Any] | None:
    """A sourced quotation's place in its source, with up to 40 characters either side, as `citations()`
    gives a value's."""
    found = quotations(text)
    if not found:
        return None
    where = span(raw, found[0][2])
    if where is None:
        return None
    a, b = max(0, where[0] - 40), min(len(raw), where[1] + 40)
    shown = ("…" if a else "") + _SPACE.sub(" ", raw[a:b]).strip(" ") + ("…" if b < len(raw) else "")
    return {"start": where[0], "end": where[1], "text": shown}


WHY = "no source writes this quotation"


def check(
    text: str,
    checks: list[ValueCheck],
    findings: list[Finding],
    tools: list[tuple[str, str]],
    asks: list[tuple[str, str]],
    step: int,
) -> None:
    """A `quote` check for each quotation in `text`, against the sources (`tools`) and then the question
    (`asks`), as (reference, text) pairs: sourced in the first that holds it, or else unsourced, with a
    `misquoted` finding naming the closest source sentence."""
    for s, e, parts in quotations(text):
        value = text[s:e]
        ref = holder(parts, tools + asks)
        if ref is not None:
            checks.append(ValueCheck(step, "text", value, "quote", "sourced", ref, "exact"))
            continue
        why = WHY
        rows = support_rows(value, tools, min_words=1)
        best = min(rows, key=lambda r: r["unsupported_share"]) if rows else None
        if best is not None and "quote" in best:
            why += f'; the closest, in {best["source"]}: "{best["quote"]["text"]}"'
        checks.append(ValueCheck(step, "text", value, "quote", "unsourced", None, "verbatim", why))
        findings.append(Finding("misquoted", "warn", step, f"{value}: {why}", "text"))
