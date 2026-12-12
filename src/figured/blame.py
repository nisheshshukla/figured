"""Which retrieved chunks an answer used, and whether a fault is retrieval's or generation's.

`GroundReport.utilization()` reads the answer against each chunk alone: the values that chunk sources
(`ground` with that chunk as the only source, at its default options), and the share of the answer's words it
holds, with its own sentences ranked by the same. It is a report, computed on request, never part of `ok`.

`blame(question, chunks, answer, reference=None)` says where a wrong answer went wrong:

- `retrieval`: a value of the reference answer that no chunk (nor the question) holds;
- `generation`: a value of the answer that no chunk holds, a value of the reference that the chunks hold and
  the answer does not state, or an answer number that misstates a reference figure a chunk writes;
- `ok`: with a reference, every value of it is held and stated, and every value of the answer is held;
- `unknown`: nothing to decide on. Without a reference, the verdict is `generation` or `unknown`, never `ok`:
  an answer drawn from no relevant chunk mostly states nothing a value check sees, so words alone cannot
  clear it.

A value is held by a chunk as `ground` holds it (a rounded figure by the number it rounds). The answer states
a reference value only when it writes the same value: numbers compared by value however written ("$1.5
million" is 1,500,000; sign aside), dates by day, times by minute, other values by their letters and digits.
There is no rounding tolerance there: an answer one digit off the reference is a generation error, even when
`ground` would let it pass as a rounding of a source's figure. An answer number near a reference figure that a
chunk writes, as precise as it and written in no chunk, misstates it (`answer_misstated`).

Words are `figured.support`'s content stems. A chunk's or a sentence's `words` is the largest share of one
answer sentence's content words that it holds (answer sentences of three content words or more; an answer with
none is read as one sentence).
"""

from __future__ import annotations

from bisect import bisect_left
from typing import Any

from figured import support as S
from figured.extract import extract_numbers

_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def _stems(text: str, s: int = 0, e: int | None = None) -> list[str]:
    """The content stems of `text[s:e]`, in order, repeats kept."""
    stems = S._STEMS
    if len(stems) > S._STEMS_MAX:
        stems.clear()
    out = []
    for w in S._WORD.findall(text, s, len(text) if e is None else e):
        st = stems.get(w)
        if st is None:
            st = stems[w] = S._stem(w)
        if st:
            out.append(st)
    return out


def _answer_rows(answer: str) -> list[list[str]]:
    """The content stems of each answer sentence of `MIN_WORDS` or more; the whole answer's when none is."""
    rows = [w for s, e in S._bounds(answer) if len(w := _stems(answer, s, e)) >= S.MIN_WORDS]
    if not rows:
        whole = _stems(answer)
        rows = [whole] if whole else []
    return rows


def _share(rows: list[list[str]], bag: set[str]) -> float:
    """The largest share of one row's stems that `bag` holds; 0 with no row."""
    best = 0.0
    for row in rows:
        k = 0
        for w in row:
            if w in bag:
                k += 1
        if k / len(row) > best:
            best = k / len(row)
    return best


def utilization(report: Any) -> list[dict[str, Any]]:
    """`GroundReport.utilization()`: each source of `report`, in order (the question is not one), with:

    - `source`: its label;
    - `values`: the answer values `report` sources that this source holds alone (`ground` against it only),
      in the answer's order: `value`, `kind`, `start` and `end` in the answer, and `quote` in this source when
      the value is written there;
    - `words`: the largest share of one answer sentence's content words that it holds, 0 to 1;
    - `sentences`: its sentences that hold a value or an answer word, ranked by the number of values they
      hold, then by `words`, then by place: `start`, `end`, `text`, `values` (the values whose quote starts
      in it) and `words`.

    Positions count characters (code points). A structured answer has no sentences to read: ValueError."""
    if report.fields:
        raise ValueError("utilization() reads a text answer, not a structured extraction")
    from figured.grounding import ground

    answer: str = report.answer
    rows = _answer_rows(answer)
    sourced = [c for c in report.citations() if c["status"] == "sourced"]
    out: list[dict[str, Any]] = []
    for ref, raw in report.given:
        if not ref.startswith("tool:"):
            continue  # the question
        label = S._label(ref)
        alone: dict[tuple[str, int], dict[str, Any]] = {}
        if sourced:
            for c in ground(answer, [(label, raw)]).citations():
                if c["status"] == "sourced" and c.get("source") == label:
                    alone[(c["value"], c.get("start", -1))] = c
        values: list[dict[str, Any]] = []
        for c in sourced:
            held = alone.get((c["value"], c.get("start", -1)))
            if held is None:
                continue
            item: dict[str, Any] = {"value": c["value"], "kind": c["kind"]}
            if "start" in c:
                item["start"], item["end"] = c["start"], c["end"]
            if "quote" in held:
                item["quote"] = held["quote"]
            values.append(item)
        sentences: list[dict[str, Any]] = []
        whole: set[str] = set()
        for s, e in S._bounds(raw):
            s, e = S._trim(raw, s, e)
            if s >= e:
                continue
            bag = set(_stems(raw, s, e))
            whole |= bag
            inside = [v["value"] for v in values if "quote" in v and s <= v["quote"]["start"] < e]
            words = _share(rows, bag)
            if inside or words > 0:
                sentences.append({"start": s, "end": e, "text": raw[s:e], "values": inside, "words": words})
        sentences.sort(key=lambda x: (-len(x["values"]), -x["words"], x["start"]))
        out.append({"source": label, "values": values, "words": _share(rows, whole), "sentences": sentences})
    return out


# ------------------------------------------------------------------------------------------------- blame
def _key(value: str, kind: str) -> tuple[str, Any]:
    """What a checked value is, for comparing a reference's with an answer's: ("n", (its size, whether a
    percent)) for a number, percentage or year; ("d", its days) for a date; ("t", its minutes) for a time;
    else ("s", its ASCII letters and digits, lowered)."""
    from figured.agents.values import extract_times, parse_dates

    if kind in ("number", "percent", "year"):
        figs = extract_numbers(value, 1)
        if figs:
            return ("n", (abs(figs[0].value), figs[0].is_percent or kind == "percent"))
    elif kind == "date":
        days = parse_dates(value)
        if days:
            return ("d", sorted(days, key=lambda d: (d[0] or 0, d[1], d[2])))
    elif kind == "time":
        times = extract_times(value, 1)
        if times:
            return ("t", list(times[0][1]))
    low = value.translate(_ASCII_LOWER)
    return ("s", "".join(ch for ch in low if "a" <= ch <= "z" or "0" <= ch <= "9"))


def _same(a: tuple[str, Any], b: tuple[str, Any]) -> bool:
    """The same value, however written: numbers equal but for float noise ("4.82 million" and "4,820,000"),
    a day in common (a year left out matches any year), a time in common, or the same letters and digits."""
    if a[0] != b[0]:
        return False
    x, y = a[1], b[1]
    if a[0] == "n":
        return bool(x[1] == y[1] and abs(x[0] - y[0]) <= 1e-9 * max(1.0, abs(y[0])))
    if a[0] == "d":
        return any(p[1:] == q[1:] and (p[0] is None or q[0] is None or p[0] == q[0]) for p in x for q in y)
    if a[0] == "t":
        return any(m in y for m in x)
    return bool(x) and x == y


def _misstated(
    a_rep: Any, figures: list[Any], r_cites: list[dict[str, Any]], r_keys: list[tuple[str, Any]], policy: Any
) -> list[str]:
    """The answer's numbers that misstate a reference value the chunks write: not a year, not a reference
    value, written in no chunk, written at least as precisely as a reference number that a chunk writes, and
    within `ground`'s number tolerance of it ("$2,907,007" for "$2,907,000"). A coarser rounding ("$2.9
    million") is not one; nor is a figure a chunk writes ("$1,010" beside "$1,020")."""
    from figured.agents.monitor import AgentPolicy

    refs = []  # (size, percent, written unit) of the reference's numbers that a chunk writes
    written: list[float] | None = None
    for c, k in zip(r_cites, r_keys, strict=True):
        if k[0] != "n" or c["status"] != "sourced" or c["kind"] == "year":
            continue
        f = extract_numbers(c["value"], 1)[0]
        if written is None:
            written = sorted(
                abs(g.value)
                for ref, raw in a_rep.sources.items()
                if ref.startswith("tool:")
                for g in extract_numbers(raw)
            )
        if _writes(written, k[1][0]):
            refs.append((k[1][0], k[1][1], f.unit))
    if not refs or written is None:
        return []
    rel = (policy if policy is not None else AgentPolicy()).rel_tolerance
    out = []
    for f in figures:
        v = abs(f.value)
        if f.looks_like_year or not f.unit or _writes(written, v):
            continue
        if any(k[0] == "n" and _same(("n", (v, f.is_percent)), k) for k in r_keys):
            continue
        for size, percent, unit in refs:
            if (
                percent == f.is_percent
                and abs(v - size) <= rel * size
                and (not unit or f.unit <= unit * (1 + 1e-9))
            ):
                out.append(f.literal)
                break
    return out


def _writes(written: list[float], v: float) -> bool:
    """`v` is one of the sorted numbers `written`, but for float noise."""
    tol = 1e-9 * max(1.0, v)
    i = bisect_left(written, v - tol)
    return i < len(written) and written[i] <= v + tol


def blame(
    question: str | None,
    chunks: Any,
    answer: str,
    reference: str | None = None,
    **options: Any,
) -> dict[str, Any]:
    """Whether a wrong answer is retrieval's fault or generation's, from the values it and a reference state.
    `chunks` are the retrieved sources, as `ground` takes them; `options` go to `ground` (`percentages`,
    `policy`, ...). What it gives:

    - `verdict`: "retrieval", "generation", "ok" (with a reference only) or "unknown";
    - `answer_unsourced`: the answer's values that no chunk or the question holds (`ground`'s unsourced);
    - with a reference: `reference_unretrieved`, its values no chunk or the question holds;
      `reference_omitted`, its values the chunks hold that the answer does not state, compared exactly;
      `answer_misstated`, the answer's numbers that misstate a reference figure a chunk writes; and
      `retrieval_recall`, the share of its values held (None when it states none).

    The verdict is `retrieval` when a reference value is unretrieved, else `generation` when an answer value
    is unsourced or misstated or a reference value omitted, else `ok` when the reference states a value, else
    `unknown`.
    Without a reference it is `generation` or `unknown`: a report, not a verdict on words."""
    from figured.grounding import ground

    a_rep = ground(answer, chunks, question=question, **options)
    a_cites = a_rep.citations()
    out: dict[str, Any] = {
        "verdict": "unknown",
        "answer_unsourced": [c["value"] for c in a_cites if c["status"] != "sourced"],
    }
    if reference is None:
        if out["answer_unsourced"]:
            out["verdict"] = "generation"
        return out
    r_cites = ground(reference, chunks, question=question, **options).citations()
    # what the answer states: its checked values, and every number it writes (a percentage `ground` left
    # unchecked is still stated)
    figures = extract_numbers(answer)
    stated = [_key(c["value"], c["kind"]) for c in a_cites]
    stated += [("n", (abs(f.value), f.is_percent)) for f in figures]
    r_keys = [_key(c["value"], c["kind"]) for c in r_cites]
    unretrieved = [c["value"] for c in r_cites if c["status"] != "sourced"]
    omitted = [
        c["value"]
        for c, k in zip(r_cites, r_keys, strict=True)
        if c["status"] == "sourced" and not any(_same(k, s) for s in stated)
    ]
    out["reference_unretrieved"] = unretrieved
    out["reference_omitted"] = omitted
    out["answer_misstated"] = _misstated(a_rep, figures, r_cites, r_keys, options.get("policy"))
    out["retrieval_recall"] = (len(r_cites) - len(unretrieved)) / len(r_cites) if r_cites else None
    if unretrieved:
        out["verdict"] = "retrieval"
    elif out["answer_unsourced"] or omitted or out["answer_misstated"]:
        out["verdict"] = "generation"
    elif r_cites:
        out["verdict"] = "ok"
    return out
