"""Citation markers in an answer, and whether the sources they name hold what they cite
(`ground(..., cited=True)`, `GroundReport.attribution()`).

Markers are `[n]`, `[n, m]`, `[n-m]`, `[Doc n]`, `[Source n]`, `[Passage n]`, `[Ref n]`, `(Source n)` and
`[^n]`, 1-based: `[1]` names the first source. A marker at the head of a sentence, with nothing but other
markers and punctuation before it, belongs to the sentence before ("... in 1824. [2] It ..."). Each sentence
that cites gets a verdict:

- **supported:** its cited sources hold it: each value it states (numbers, IDs, dates `ground` checks and
  finds in a source) stands in a cited source, every quotation in it stands in one, and together they hold at
  least `TAU` of its content words (`figured.support`'s stems).
- **misattributed:** another source holds all its values and quotations, and at least `TAU` of its words and
  `DELTA` more than the cited sources do (even when they hold it too), or the cited sources lack a value or a
  quotation it holds: `instead` names it. A quotation the cited sources lack and another holds is
  misattributed whatever the words.
- **unsourced:** no source holds it: a value or a quotation stands in none, or all the sources together hold
  under `TAU` of its words.
- **weak:** the sources together hold it, and no one of them does. Not flagged.
- **dangling:** it cites a source that is not there.

Patterns are ASCII and positions count code points, so Python and TypeScript read alike.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from figured import quotes as quoting
from figured.support import _bounds, stems
from figured.support import support as support_rows

# a marker names sources 1 to 999 ("[2019]" is a year, not a marker)
_MARK = re.compile(
    r"\[(?:(?:doc(?:ument)?|source|passage|ref)[ \t]*)?([0-9]{1,3}(?:[ \t]*[,;\-–][ \t]*[0-9]{1,3})*)\]"
    r"|\((?:doc(?:ument)?|source|passage)[ \t]*([0-9]{1,3}(?:[ \t]*[,;][ \t]*[0-9]{1,3})*)\)"
    r"|\[\^([0-9]{1,3})\]",
    re.I,
)
_PART = re.compile(r"[ \t]*[,;][ \t]*")
_RANGE = re.compile(r"([0-9]+)[ \t]*[\-–][ \t]*([0-9]+)")
_DIGITS = re.compile(r"[0-9]+")
_HEAD = " \t\n\r\f\v.,;:[]0123456789^"  # what may stand before a marker at the head of a sentence
_BEFORE_MARK = re.compile(r"[ \t\n\r\f\v]+([.,;:!?])")
_WS = " \t\n\r\f\v"

# Measured on HAGRID dev (benchmarks/attribution_suite.py, round 25): words and values both, with the relative
# rule, catch more swapped citations for as few flags on attributable sentences as the split rule does.
TAU = 0.4  # the share of a sentence's content words its cited sources must hold
DELTA = 0.3  # how many more of them another source must hold to be named instead
SPLIT = False  # True: a sentence that states values is decided on them alone; False: on words and values both
RELATIVE = (
    True  # flag a held sentence too when another source holds all its values and DELTA more of its words
)
FLAGGED = frozenset(("misattributed", "unsourced", "dangling"))


def _numbers(spec: str) -> list[int]:
    """The numbers a marker names: "1, 3-5" is 1, 3, 4, 5 (a range of more than 20 is its two ends)."""
    out: list[int] = []
    for part in _PART.split(spec):
        m = _RANGE.fullmatch(part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out += list(range(a, b + 1)) if 0 <= b - a <= 20 else [a, b]
        elif _DIGITS.fullmatch(part):
            out.append(int(part))
    return out


def markers(text: str) -> list[tuple[int, int, list[int]]]:
    """Each marker in `text`: where it stands, and the 1-based numbers it names."""
    return [
        (m.start(), m.end(), _numbers(m.group(1) or m.group(2) or m.group(3))) for m in _MARK.finditer(text)
    ]


def blanked(text: str, marks: list[tuple[int, int, list[int]]]) -> str:
    """`text` with each marker written over in spaces: what the value checks read, so "[2]" is never a number
    and every position stays where it was."""
    out, last = [], 0
    for s, e, _ in marks:
        out += [text[last:s], " " * (e - s)]
        last = e
    out.append(text[last:])
    return "".join(out)


def sentences(text: str, marks: list[tuple[int, int, list[int]]]) -> list[dict[str, Any]]:
    """The sentences of `text` that hold a word once their markers are taken out: `start`, `end`, `text`
    (without markers) and `cites`, the 0-based sources named. They are split as `figured.support` splits
    them, with the markers blanked, so "in 1824.[1] It" is two. A marker between two sentences, or at the head
    of one with nothing but markers and punctuation before it, cites for the sentence before."""
    read = blanked(text, marks)
    bounds = _bounds(read)
    cites: list[list[int]] = [[] for _ in bounds]
    k = 0
    for s, _, ns in marks:
        while k + 1 < len(bounds) and bounds[k + 1][0] <= s:
            k += 1
        at = k - 1 if k > 0 and not read[bounds[k][0] : s].strip(_HEAD) else k
        cites[at] += [n - 1 for n in ns]
    out = []
    for (s, e), cs in zip(bounds, cites, strict=True):
        parts, last = [], s
        for ms, me, _ in marks:
            if s <= ms < e:
                parts.append(text[last:ms])
                last = me
        parts.append(text[last:e])
        t = _BEFORE_MARK.sub(r"\1", "".join(parts)).strip(_WS)
        if t:
            out.append({"start": s, "end": e, "text": t, "cites": sorted(set(cs))})
    return out


def _cover(words: list[str], bag: set[str]) -> float:
    return sum(w in bag for w in words) / len(words) if words else 1.0


def verdict(
    words: list[str],
    cited: list[int],
    bags: list[set[str]],
    values: list[set[int]],
    quoted: list[set[int]],
) -> tuple[str, int]:
    """A cited sentence's verdict, and the source to name instead (-1 if none). `words` are its content stems,
    `bags` each source's, `values` the sources holding each value it states, `quoted` those holding each
    quotation in it."""
    n = len(bags)
    if any(c < 0 or c >= n for c in cited):
        return "dangling", -1
    cs = set(cited)
    if quoted and not all(q & cs for q in quoted) and all(quoted):
        alt = sorted(set.intersection(*quoted) - cs)
        if alt:
            return "misattributed", alt[0]
    qok = all(q & cs for q in quoted)
    vok = all(v & cs for v in values)
    by_values = SPLIT and bool(values)
    cov = _cover(words, set().union(*(bags[c] for c in cs)))
    held = by_values or cov >= TAU
    if held and vok and qok and not RELATIVE:
        return "supported", -1
    best, bj = -1.0, -1
    for j in range(n):
        if j in cs or not all(j in v for v in values) or not all(j in q for q in quoted):
            continue
        cj = _cover(words, bags[j])
        if cj > best:
            best, bj = cj, j
    if bj >= 0:
        if by_values and not (vok and qok):
            return "misattributed", bj
        if not by_values and best >= TAU and (best >= cov + DELTA or not vok or not qok):
            return "misattributed", bj
    if held and vok and qok:
        return "supported", -1
    if not all(values) or not all(quoted):
        return "unsourced", -1
    if not by_values and _cover(words, set().union(*bags)) < TAU:
        return "unsourced", -1
    return "weak", -1


def attribution(
    answer: str,
    read: str,
    marks: list[tuple[int, int, list[int]]],
    labels: list[str],
    raws: list[str],
    citations: list[dict[str, Any]],
    holding: Callable[[int], set[tuple[int, str]]],
    tools: list[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Each sentence of `answer` with what it cites and its verdict (see the module), as `attribution()` gives
    it. `read` is the answer with its markers blanked, `labels` and `raws` each source's label and text,
    `citations` the report's, `holding(j)` the (start, value) pairs source j alone sources, and `tools` the
    sources as `support()` reads them."""
    n = len(raws)
    rows = sentences(answer, marks)
    citing = any(row["cites"] for row in rows)
    bags = [set(stems(r)) for r in raws] if citing else []
    flats = [quoting.flat_source(r) for r in raws] if citing else []
    held: dict[int, set[tuple[int, str]]] = {}
    out = []
    for row in rows:
        s, e, cites = row["start"], row["end"], row["cites"]
        item: dict[str, Any] = {"start": s, "end": e, "text": row["text"]}
        item["cites"] = [labels[c] if 0 <= c < n else f"[{c + 1}]" for c in cites]
        vals = []
        for c in citations:
            if c["kind"] == "quote" or not s <= c.get("start", -1) < e:
                continue
            if c["status"] == "sourced" and c.get("source") in ("question", "system", "answer", "derived"):
                continue  # what the user said, or the answer's own arithmetic: no source to cite
            holders: list[int] = []
            if c["status"] == "sourced":
                for j in range(n):
                    if j not in held:
                        held[j] = holding(j)
                    if (c["start"], c["value"]) in held[j]:
                        holders.append(j)
            vals.append({"value": c["value"], "start": c["start"], "end": c["end"], "sources": holders})
        item["values"] = [{**v, "sources": [labels[j] for j in v["sources"]]} for v in vals]
        best = support_rows(row["text"], tools, min_words=1)
        if best and "quote" in best[0]:
            item["source"], item["quote"] = best[0]["source"], best[0]["quote"]
        if not cites:
            item["verdict"] = "uncited"
        else:
            quoted = [
                {j for j in range(n) if quoting.held(parts, flats[j]) is not None}
                for _, _, parts in quoting.quotations(read[s:e])
            ]
            v, j = verdict(stems(row["text"]), cites, bags, [set(x["sources"]) for x in vals], quoted)
            item["verdict"] = v
            if j >= 0:
                item["instead"] = labels[j]
        out.append(item)
    return out


def why(row: dict[str, Any], n: int) -> str:
    """The finding's message for a flagged row."""
    cited = ", ".join(row["cites"])
    if row["verdict"] == "dangling":
        return f'"{row["text"]}": cites {cited}, but there are {n} sources'
    if row["verdict"] == "misattributed":
        return f'"{row["text"]}": cites {cited}, which does not hold it; {row["instead"]} does'
    return f'"{row["text"]}": cites {cited}; no source holds it'
