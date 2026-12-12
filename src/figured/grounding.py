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

import functools
import re
import string
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from figured import arithmetic as arith
from figured import binding, relations
from figured import cite as citing
from figured import labels as lab
from figured import percentages as pct
from figured import quotes as quoting
from figured.agents.monitor import AgentPolicy, Finding, RunMonitor, ValueCheck
from figured.agents.store import READ_ONCE, SourceStore
from figured.agents.values import date_position, extract_times, is_example, parse_dates, time_position
from figured.arithmetic import Mode
from figured.derive import fmt as fmt_value
from figured.extract import Figure, extract_numbers
from figured.support import score as support_score
from figured.support import support as support_rows


@dataclass
class GroundReport:
    """The values an answer states, each sourced or not, and where each was found."""

    answer: str
    checks: list[ValueCheck] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    # each source's text by its reference ("source1@2"), for citations
    sources: dict[str, str] = field(default_factory=dict, repr=False, compare=False)
    # the sources, then the question, as (reference, text): what `support()` reads
    given: list[tuple[str, str]] = field(default_factory=list, repr=False, compare=False)
    # for a structured answer, the path of the field each check is from ("invoice.lines[0].amount"), and the
    # path of each field `answer` lists, one per line
    paths: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    _support: list[dict[str, Any]] | None = field(default=None, init=False, repr=False, compare=False)
    # with omissions=True, the line each omitted field is quoted from, by its path: start, end and text
    _omitted: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False, compare=False)
    # with cited=True: the answer as its values were read (markers blanked), and each sentence's attribution
    _read: str | None = field(default=None, init=False, repr=False, compare=False)
    _attribution: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False, compare=False)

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

    def support(self) -> list[dict[str, Any]]:
        """Each sentence of the answer with three content words or more, and the one source sentence that
        holds most of them (`figured.support`): `start`, `end`, `text`; `unsupported_share`, the share of its
        words that sentence lacks; `missing`, the words no source sentence holds; and, when one holds any,
        `source` and `quote`. A ranking signal with a citation, not a verdict: it counts words, so a
        paraphrase scores badly and a negation well. Computed on request, never part of `ok`."""
        if self._support is None:
            self._support = support_rows(self.answer, self.given)
        return self._support

    def support_score(self) -> float:
        """The worst sentence's `unsupported_share` (`support()`): 0 when every scored sentence's words are in
        one source sentence, 1 when none is; 0 when no sentence is scored."""
        return support_score(self.support())

    def attribution(self) -> list[dict[str, Any]]:
        """With `cited=True`, each sentence of the answer (`figured.cite`): `start`, `end`, `text` (without
        its markers); `cites`, the labels of the sources its markers name; `values`, each value it states
        with every source that holds it (`sources`), not only the first; `source` and `quote`, the source
        sentence holding most of its words, as `support()` finds it; and `verdict`: "supported",
        "misattributed" (with `instead`, the source that holds it), "unsourced", "weak", "dangling" or
        "uncited". Empty without `cited=True`."""
        return self._attribution

    def utilization(self) -> list[dict[str, Any]]:
        """Each source (the question aside), with the answer values it holds alone, the largest share of one
        answer sentence's content words it holds, and its sentences ranked by the same (`figured.blame`).
        Which chunks the answer used: a report, computed on request, never part of `ok`."""
        from figured.blame import utilization

        return utilization(self)

    def explain(self) -> str:
        n, bad = len(self.checks), len(self.unsourced)
        lines = [f"{'OK' if self.ok else 'UNSOURCED'} · {n} checked · {bad} unsourced"]
        for i, c in enumerate(self.checks):
            shown = f"{self.paths[i]}: {_shown(c)}" if self.paths else _shown(c)
            if c.status == "sourced":
                lines.append(f"  ✓ {shown:<20} {c.kind:<11} {self.source_of(c) or 'derived'}")
            elif c.how in _EXPLAINED or c.status in ("omitted", "inconsistent"):
                lines.append(f"  ✗ {shown:<20} {c.kind:<11} {c.explanation}")
            else:
                lines.append(f"  ✗ {shown:<20} {c.kind:<11} not in any source")
        lines += [f"  ! {f.message}" for f in self.findings]
        return "\n".join(lines)

    def citations(self) -> list[dict[str, Any]]:
        """Each checked value with where it stands in the answer (`start`, `end`), and for one found in a
        source, that source and, when the value appears there as written, the words around it (`quote`:
        `start`, `end` and `text`). What a reader needs to see an answer's evidence, or a UI to link it.
        Positions count characters (code points), in Python and TypeScript alike. For a structured answer,
        each value carries the `path` of its field instead of a place; an omitted field (`omissions=True`)
        quotes the line that labels its value."""
        used: dict[str, int] = {}
        out: list[dict[str, Any]] = []
        figures: dict[str, list[Figure]] = {}  # each source's numbers, read once, to quote a number by value
        read = self.answer if self._read is None else self._read
        for i, c in enumerate(self.checks):
            lit = _shown(c)
            at = -1
            if not self.paths:
                n = used.get(lit, 0)
                used[lit] = n + 1
                for _ in range(n + 1):
                    at = read.find(lit, at + 1) if lit else -1
                    if at < 0:
                        break
            item: dict[str, Any] = {"path": self.paths[i]} if self.paths else {}
            item.update({"value": lit, "kind": c.kind, "status": _status(c)})
            if at >= 0:
                item["start"], item["end"] = at, at + len(lit)
            if c.how in _EXPLAINED or c.status in ("omitted", "inconsistent"):
                item["explanation"] = c.explanation
            if c.status == "omitted":
                item["source"] = self.source_of(c)
                if self.paths[i] in self._omitted:
                    item["quote"] = dict(self._omitted[self.paths[i]])
            elif c.status == "sourced" or (c.how == "misbound" and c.source):
                item["source"] = self.source_of(c) or "derived"
                raw = self.sources.get(c.source or "")
                if c.kind == "percent" and c.how != "exact":
                    raw = None  # worked out from the source's numbers: nothing there to quote
                if raw is None:
                    quote = None
                elif c.kind == "quote":
                    quote = quoting.quote(raw, lit)
                else:
                    quote = _quote(raw, lit, c.kind, _scaled(c), figures)
                if quote is None and raw is not None and c.how == "misbound":
                    quote = _cell_quote(raw, lit, figures)
                if quote is not None:
                    item["quote"] = quote
            out.append(item)
        return out

    def annotated(self) -> str:
        """The answer with each checked value marked after it: "[source1]" for one found in a source,
        "[not in sources]" for one that was not. For a structured answer, each field on its line ("path:
        value") with the marks of its values after it; an omitted field's mark quotes the line that labels its
        value ("[omitted: TOTAL 31,500]")."""
        if self.fields:
            after: dict[str, str] = {}
            for c in self.citations():
                if c["status"] == "omitted" and "quote" in c:
                    mark = f" [omitted: {c['quote']['text']}]"
                else:
                    mark = _MARKS.get(c["status"], f" [{c.get('source')}]")
                after[c["path"]] = after.get(c["path"], "") + mark
            lines = self.answer.split("\n")
            return "\n".join(line + after.get(p, "") for line, p in zip(lines, self.fields, strict=True))
        marks = sorted(
            (
                (c["end"], _MARKS.get(c["status"], f" [{c.get('source')}]"))
                for c in self.citations()
                if "end" in c
            ),
            key=lambda m: m[0],
            reverse=True,
        )
        text = self.answer
        for end, mark in marks:
            text = text[:end] + mark + text[end:]
        return text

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
                    **({"path": self.paths[i]} if self.paths else {}),
                    "value": _shown(c),
                    "kind": c.kind,
                    "status": _status(c),
                    **({"source": self.source_of(c)} if c.status == "sourced" and c.source else {}),
                }
                for i, c in enumerate(self.checks)
            ],
            "findings": [f.to_dict() for f in self.findings],
        }


def ground(
    answer: str | Mapping[str, Any] | list[Any],
    sources: Any = None,
    *,
    question: str | Iterable[str] | None = None,
    system: str | None = None,
    history: Iterable[str] = (),
    labels: Iterable[str] | None = None,
    policy: AgentPolicy | None = None,
    arithmetic: Mode = "lenient",
    percentages: bool = False,
    years: bool = True,
    contradictions: bool = True,
    extractive: bool = False,
    rows: bool = False,
    near: bool = False,
    omissions: bool = False,
    consistency: bool = False,
    quotes: bool = False,
    cited: bool = False,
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

    Arithmetic the answer writes out is recomputed (`figured.arithmetic`): a result it gives is sourced at
    every mention, and one it does not give is an `arithmetic` finding ("(14,920 + 15,570 + 17,769) / 3 =
    16,086.3333, not $16,420.33 million"). `arithmetic="lenient"` (the default) lets a quotient, mean or
    percentage be within 0.5%; "exact" holds it to the last digit written; "off" skips this.

    `percentages=True` checks the percentages the answer states too (`figured.percentages`): each must be
    in a source or the question, or follow from them (two percentages, two numbers in one row, column or
    sentence) or from the answer's own arithmetic.

    `extractive=True` is for answers taken from the sources (extraction, extractive QA): an answer of one
    sentence must be a span of a source, or else every word of it must stand in one source sentence (the
    question does not count). One that is neither is a `sentence` check, unsourced, and an `unsupported_words`
    finding naming the words no source holds and the closest source sentence. It flags paraphrase: leave it
    off for answers a model writes in its own words.

    `answer` may be a structured extraction, a dict or list as JSON gives it: each field is checked against
    the sources on its own. A number must be one a source writes (sign aside; "22,027" holds 22027), counts
    included. A string is checked as an answer is, with `extractive` on. Each value carries the `path` of its
    field in `citations()` ("lines[0].amount"); nulls, booleans and blank strings are not checked.

    `rows` (off by default) checks a list of records in a structured answer against the rows of the sources:
    a record's values stand on one line of a list, its row. A number written outside its record's block (its
    row and the lines after it, up to the next record's row) and on another record's row, whose same field
    holds that value, was read from the wrong row: it is `contradicted`, and the explanation names the record
    it belongs to. A record's row is the one line most of its located values share (numbers, and strings of
    six characters or more holding a digit); whole numbers under 100 neither vote nor are flagged. A record
    with at most one located value (a receipt's line: a name, a count, a price) has its row where its names
    stand: string fields with no digit, of four characters or more, each written on exactly one line of the
    source, all on the same line; it is not flagged for a value ten records of the list or more hold in that
    field (a page number). Text answers are not affected.

    `near` (off by default) holds a string field of a structured answer that is not a span of a source to
    more than "every word in one source sentence": its words, its checked numbers and dates aside, must stand
    near each other in one source, each within W characters of one place its rarest word is written (W is 200,
    or three times the words' length if longer). A table in a PDF's text layer has no full stops, so a whole
    page can be one "sentence": a name taken from another document passes there when its words are scattered
    through this one. One that is not near is a `sentence` check, unsourced, and an `unsupported_words`
    finding. It flags a string a model composes from far-apart parts (a heading and a row); with `rows` on as
    well, a record's string passes when every word of it stands on or beside its row, or on the nearest line
    above the row that holds no digit (its group's heading). Text answers are not affected.

    `omissions` (off by default) flags a field of a structured answer left null or blank while the document
    plainly writes a value for it. Outside any list, the field's name (split from snake_case or camelCase, a
    trailing type word such as "price" or "number" dropped) must be the whole label of exactly one line of a
    source, followed by a value of the field's type: "TOTAL 31,500" for `total`, "SUB_TOTAL : 434.42" for
    `sub_total`, "10.3 Governing Law. This Agreement ..." for `governing_law`. A label inside a line needs ":"
    after it, and one right after the first word of a sibling field's label is that field's ("Due Date" is not
    `date`). In a list of records, at least 3 of the 12 records around it hold a number in the field, 2/3 of
    those with a row write it on their row, and its own row writes a number of 10 or more none of its fields
    holds. Each such field is a check of kind "field", status `omitted`, with an `omitted` finding ("the
    document writes "TOTAL 31,500" but total is empty"); its citation quotes the line, and the report is not
    ok.

    A field outside any list is also held to its label, by default: when its own label's line (found as for
    `omissions`) writes another value, and its value stands on the label line of another field of the answer
    (`total` holding the number printed after "SUB_TOTAL :"), its checks are `contradicted` (how "misbound"),
    and the explanation names both labels ("the document writes 434.42 after "SUB_TOTAL", not after
    "TOTAL"").

    `consistency` (off by default) checks the relations a structured answer's field names imply
    (`figured.relations`): line amounts that sum to the subtotal or the total, subtotal + tax + service -
    discount = total, quantity × unit price = line amount, percentages that sum to 100. A failed relation is
    flagged only when the document keeps it: one field, changed to the number the document prints after that
    field's label or on its record's row, makes it hold. That field gets a `relation` check, `inconsistent`,
    whose explanation names the document's number ("menu[1].price is 18,000, but the document prints 42,500
    for it, and with 42,500 the 3 price values of menu sum to subtotal_price"), and an `inconsistent` finding.
    A failed relation the document does not keep, and a start date after its end, are `relation_note` findings
    at severity "info", which leave `ok` alone. Text answers are not affected.

    `quotes=True` checks the quotations of a text answer word for word (`figured.quotes`): text between "..."
    or “...” on one line must stand in a source, or else the question, case, white space and punctuation aside
    (across an ellipsis or an editor's bracket, its parts in order). Each is a `quote` check, sourced in the
    first that holds it, its span as `citations()`' quote; one none holds is unsourced, with a `misquoted`
    finding naming the closest source sentence. A title the model names from memory ("Pretty in Pink") is
    flagged too: no passage writes it.

    `cited=True` reads the answer's citation markers (`figured.cite`): "[1]", "[2, 3]", "[Doc 2]", "(Source
    3)", "[^1]", 1-based, so "[1]" names the first source. They are blanked before the values are read, so
    "[2]" is never a number. `attribution()` gives each sentence the sources it cites, every source holding
    each of its values, and a verdict: each value it states must be held by a cited source, a quotation in it
    must stand in one, and they must hold 40% of its content words. One that is not, or that another source
    holds with 30% more of its words, is `misattributed` when another source holds it (a finding names it),
    `unsourced` when none does; one citing a source that is not there is `dangling`. These are findings, not
    checks: `ok` is unchanged.
    """
    pairs = _labelled(sources)
    if labels is not None:
        names = list(labels)
        if len(names) != len(pairs):
            raise ValueError(f"{len(names)} labels for {len(pairs)} sources")
        pairs = [(name, source) for name, (_, source) in zip(names, pairs, strict=True)]
    turns = list(history)

    def monitor() -> RunMonitor:
        m = RunMonitor(policy if policy is not None else _ANSWERS, system=system)
        if question is not None:
            for q in [question] if isinstance(question, str) else question:
                m.user(q)
        for label, source in pairs:
            m.tool_result(label, source)
        for turn in turns:
            m.assistant(turn)
        return m

    opts = (arithmetic, percentages, years, contradictions)
    if isinstance(answer, Mapping | list | tuple):
        return _extraction(answer, monitor, opts, rows, near, omissions, consistency)
    m = monitor()
    text = answer if isinstance(answer, str) else str(answer)
    marks = citing.markers(text) if cited else []
    read = citing.blanked(text, marks) if marks else text
    checks, findings = _check_text(m, read, opts, extractive)
    tools = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"] if quotes or cited else []
    if quotes:
        asks = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "user"]
        quoting.check(read, checks, findings, tools, asks, m.step)
    rep = GroundReport(answer, checks, findings, {s.ref(): s.raw for s in m.store.sources}, _given(m))
    if not cited:
        return rep
    rep._read = read

    def holding(j: int) -> set[tuple[int, str]]:
        """The values source j alone sources, by where they stand."""
        label, source = pairs[j]
        r = ground(read, [source], labels=[label], question=question, system=system, history=turns,
                   policy=policy, arithmetic=arithmetic, percentages=percentages, years=years,
                   contradictions=contradictions)  # fmt: skip
        return {
            (c["start"], c["value"])
            for c in r.citations()
            if c["status"] == "sourced" and "start" in c and c.get("source") != "question"
        }

    # each source's text as the store holds it (an empty one is not held)
    held = iter(raw for _, raw in tools)
    raws = ["" if isinstance(s, str | bytes) and not s else next(held, "") for _, s in pairs]
    named = [label for label, _ in pairs]
    attrib = citing.attribution(text, read, marks, named, raws, rep.citations(), holding, tools)
    rep._attribution = attrib
    for r in attrib:
        if r["verdict"] in citing.FLAGGED:
            rep.findings.append(Finding(r["verdict"], "warn", m.step, citing.why(r, len(raws)), "text"))
    return rep


def _given(m: RunMonitor) -> list[tuple[str, str]]:
    """The sources, then the question: what `support()` reads."""
    tools = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"]
    return tools + [(s.ref(), s.raw) for s in m.store.sources if s.kind == "user"]


def _check_text(
    m: RunMonitor,
    text: str,
    opts: tuple[Mode, bool, bool, bool],
    extractive: bool,
    flats: list[str] | None = None,
) -> tuple[list[ValueCheck], list[Finding]]:
    """The checks of one text against the sources `m` holds, and its findings."""
    arithmetic, percentages, years, contradictions = opts
    before = len(m.report().findings)
    checks = m.assistant(text)
    findings = [f for f in m.report().findings[before:] if f.type == "unchecked"]
    good = _arithmetic(text, checks, findings, arithmetic, m.step) if arithmetic != "off" else []
    if percentages:
        given = [(s.ref(), s.raw) for s in m.store.sources if s.kind in ("tool", "user")]
        _percentages(text, checks, given, good, arithmetic, m.step)
    if years or contradictions:
        placer = _Placer(text, checks)
        if years:
            _years(text, checks, m.store, m.step, placer)
        if contradictions:
            given = [(s.ref(), s.raw) for s in m.store.sources if s.kind in ("tool", "user")]
            _contradictions(text, checks, given, m.step, placer)
    given = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"]
    asks = [s.raw for s in m.store.sources if s.kind == "user"]
    if asks and given:
        _question_scale(checks, given, asks)
    if extractive:
        _extractive(text, checks, findings, given, m.step, flats)
    return checks, findings


# --------------------------------------------------------------------------------------- structured answers

_BREAKS = re.compile(r"[\r\n]+")


def _leaves(x: Any, path: str = "") -> list[tuple[str, Any]]:
    """The scalars of a JSON value with their paths ("a.b[0].c"), in order; nulls, booleans and blank strings
    are left out (a blank, a checkbox: no value to find)."""
    if isinstance(x, Mapping):
        return [y for k, v in x.items() for y in _leaves(v, f"{path}.{k}" if path else str(k))]
    if isinstance(x, list | tuple):
        return [y for i, v in enumerate(x) for y in _leaves(v, f"{path}[{i}]")]
    if x is None or isinstance(x, bool):
        return []
    if not isinstance(x, int | float | str):
        x = str(x)
    return [(path, x)] if not isinstance(x, str) or x.strip(_WS) else []


_WS = " \t\n\r\f\v"
_LETTER = re.compile(r"[A-Za-z]")


def _number_text(v: float) -> str:
    """A JSON number as JavaScript writes it (`String(v)`), so that both languages show a field alike."""
    if isinstance(v, int) and abs(v) < 2**53:
        return str(v)
    v = float(v)
    if v != v:
        return "NaN"
    if v in (float("inf"), float("-inf")):
        return "Infinity" if v > 0 else "-Infinity"
    if v == 0:
        return "0"
    sign, digits, exp = Decimal(repr(v)).as_tuple()
    ds = "".join(map(str, digits)).rstrip("0")
    k = len(ds)
    n = len(digits) + int(exp)  # the value is 0.ds × 10^n
    lead = "-" if sign else ""
    if k <= n <= 21:
        return lead + ds + "0" * (n - k)
    if 0 < n <= 21:
        return lead + ds[:n] + "." + ds[n:]
    if -6 < n <= 0:
        return lead + "0." + "0" * -n + ds
    e = n - 1
    mant = ds if k == 1 else ds[0] + "." + ds[1:]
    return f"{lead}{mant}e{'+' if e >= 0 else '-'}{abs(e)}"


_WRITTEN = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?")


def _as_written(f: Figure) -> list[float]:
    """A figure's value, and for one with a scale word its digits as written ("412" of "$412 million")."""
    out = [abs(f.value)]
    if f.has_scale:
        m = _WRITTEN.search(f.literal)
        if m:
            out.append(float(m.group(0).replace(",", "")))
    return out


def _extraction(
    answer: Any,
    monitor: Callable[[], RunMonitor],
    opts: tuple[Mode, bool, bool, bool],
    rows: bool = False,
    near: bool = False,
    omissions: bool = False,
    consistency: bool = False,
) -> GroundReport:
    """A structured answer, field by field. A number must be a number a source writes, sign aside, to 1e-9
    relative ("22,027", "$22,027.00" and "(22,027)" all hold 22027); counts are not exempt, since a field's
    value is never prose. A string is checked as a text answer is, extractively: a span of a source, or every
    word in one source sentence, with each value it states sourced."""
    token = READ_ONCE.set({})  # the monitor is rebuilt below: each source's numbers and dates read once
    try:
        rep, tools = _fields(answer, monitor, opts, near)
    finally:
        READ_ONCE.reset(token)
    if rows and rep.paths:
        _rows_check(answer, rep)
        if near:
            _composed(answer, rep)
    if tools and rep.paths:
        _misbound(answer, rep, [raw for _, raw in tools])
    if omissions and tools:
        _omitted(answer, rep, [lab.doc(raw) for _, raw in tools], tools)
    if consistency:
        relations.check(answer, rep)
    return rep


def _fields(
    answer: Any, monitor: Callable[[], RunMonitor], opts: tuple[Mode, bool, bool, bool], near: bool = False
) -> tuple[GroundReport, list[tuple[str, str]]]:
    """The report on each field, and the sources as (reference, text)."""
    m = monitor()
    known = len(m.store.sources)
    numbers: list[tuple[float, int, str]] | None = None  # (value, place, reference): read on first need
    flats: list[str] | None = None
    lines: list[str] = []
    fields: list[str] = []
    checks: list[ValueCheck] = []
    paths: list[str] = []
    findings: list[Finding] = []
    for path, v in _leaves(answer):
        fields.append(path)
        if isinstance(v, str):
            lines.append(f"{path}: {_BREAKS.sub(' ', v)}")
            if flats is None:
                flats = [_flat(s.raw) for s in m.store.sources if s.kind == "tool"]
            got, found = _check_text(m, v, opts, False)
            if not got and _DIGIT.search(v):  # digits no check reached: "25.000", "x2", "04/06/"
                raws = [s.raw for s in m.store.sources if s.kind == "tool"]
                _digits_check(v, raws, flats or [], got, found, m.step)
            rest = v
            for c in got:
                rest = rest.replace(_shown(c), " ", 1)
            if _LETTER.search(rest):  # words beyond its checked values ("March 14, 2024" has none)
                tools = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"]
                n = len(got)
                _extractive(v, got, found, tools, m.step, flats, field=True)
                if near and len(got) == n:
                    _near_check(v, rest, got, found, m.step, flats)

            _wordless_check(v, flats or [], got, found, m.step)
            if len(m.store.sources) != known:  # a total it worked out is no source for the next field
                m = monitor()
            checks += got
            paths += [path] * len(got)
            findings += found
            continue
        shown = _number_text(v)
        lines.append(f"{path}: {shown}")
        if numbers is None:
            numbers = sorted(
                (x, k, s.ref())
                for k, s in enumerate(m.store.sources)
                if s.kind in ("tool", "user", "system")
                for f in _figures(s.raw)
                for x in _as_written(f)
            )
        want = abs(float(v))
        tol = 1e-9 * max(1.0, want)
        i = bisect_left(numbers, (want - tol, -1, ""))
        hit = None  # the first source writing it, of those within the tolerance
        while i < len(numbers) and numbers[i][0] - want <= tol:
            if hit is None or numbers[i][1] < hit[1]:
                hit = numbers[i]
            i += 1
        if hit is not None:
            checks.append(ValueCheck(m.step, "text", shown, "number", "sourced", hit[2], "exact"))
        else:
            checks.append(ValueCheck(m.step, "text", shown, "number", "unsourced"))
        paths.append(path)
    raw = {s.ref(): s.raw for s in m.store.sources}
    tools = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"]
    return GroundReport("\n".join(lines), checks, findings, raw, _given(m), paths, fields), tools


# rows=True: a value read from another record's row of a list
_ROW_MIN = 3  # located values a record needs before its row is known
_ANCHOR_MAXLOC = 1  # located values a record may have for its names to anchor its row
_ANCHOR_MIN = 4  # characters a name needs to anchor a row
_SHARED = 10  # records of a list holding one value in one field: a page or a rate, no one record's
_DIGIT = re.compile(r"[0-9]")
_ALNUM = re.compile(r"[a-z0-9]+")
_ALNUM_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def _figures(raw: str) -> list[Figure]:
    """The numbers a source writes (never changed): a long source's read once, for every answer checked
    against it."""
    return _figures_long(raw) if len(raw) > 2000 else extract_numbers(raw)


_figures_long = functools.lru_cache(maxsize=64)(extract_numbers)


class _Lines:
    """A source as the row check reads it: each number it writes (as `_as_written` reads it) with the lines it
    stands on (where it starts), where each line starts, and the text ASCII lowercased, to find strings in.
    A string is found by scanning the text; after `_SCANS` of them, through an index of the text's words."""

    __slots__ = ("_found", "_scans", "_words", "by", "low", "starts")

    def __init__(self, raw: str) -> None:
        starts = [0]
        at = raw.find("\n")
        while at >= 0:
            starts.append(at + 1)
            at = raw.find("\n", at + 1)
        by: dict[float, set[int]] = {}
        k, last = 0, len(starts) - 1
        for f in _figures(raw):  # in the order they stand
            while k < last and starts[k + 1] <= f.start:
                k += 1
            if starts[k] > f.start:
                k = bisect_right(starts, f.start) - 1
            for v in _as_written(f) if f.has_scale else (abs(f.value),):
                got = by.get(v)
                if got is None:
                    by[v] = {k}
                else:
                    got.add(k)
        self.by, self.starts = by, starts
        self.low = _ascii_lower(raw)
        self._scans = 0
        self._words: dict[str, list[int]] | None = None
        self._found: dict[str, set[int]] = {}

    def lines_of(self, t: str) -> set[int]:
        """The lines where `t` (lowercased) stands as written, not inside a longer word."""
        hit = self._found.get(t)
        if hit is not None:
            return hit
        low = self.low
        if self._words is None and self._scans < _SCANS:
            self._scans += 1
            spots = []
            at = low.find(t)
            while at >= 0:
                spots.append(at)
                at = low.find(t, at + 1)
        else:
            if self._words is None:
                words: dict[str, list[int]] = {}
                for m in _ALNUM.finditer(low):
                    words.setdefault(m.group(0), []).append(m.start())
                self._words = words
            words = self._words
            parts = [(m.group(0), m.start()) for m in _ALNUM.finditer(t)]
            word, off = min(parts, key=lambda x: len(words.get(x[0], ())))
            spots = [p - off for p in words.get(word, ()) if p >= off and low.startswith(t, p - off)]
        out: set[int] = set()
        n, size = len(t), len(low)
        first, last = t[0] in _ALNUM_CHARS, t[-1] in _ALNUM_CHARS
        for s in spots:
            if first and s and low[s - 1] in _ALNUM_CHARS:
                continue  # inside a longer word
            if last and s + n < size and low[s + n] in _ALNUM_CHARS:
                continue
            out.add(bisect_right(self.starts, s) - 1)
        self._found[t] = out
        return out


def _ascii_lower(raw: str) -> str:
    """`raw` with A-Z lowercased and nothing else changed (as `str.translate` with `_ASCII_LOWER`, faster)."""
    if raw.isascii():
        return raw.lower()
    low = raw.lower()
    if len(low) != len(raw):  # a letter lowercased to two ("İ"): the slow way
        return raw.translate(_ASCII_LOWER)
    parts: list[str] = []
    at = 0
    for m in _NON_ASCII.finditer(raw):  # non-ASCII letters keep their case
        parts += (low[at : m.start()], m.group(0))
        at = m.end()
    parts.append(low[at:])
    return "".join(parts)


_lowered = functools.lru_cache(maxsize=64)(_ascii_lower)  # a long source quoted many times is lowered once
_NON_ASCII = re.compile(r"[^\x00-\x7f]+")
_SCANS = 32  # strings found by scanning a source before its words are indexed
_lines_long = functools.lru_cache(maxsize=64)(_Lines)


def _small(v: Any) -> bool:
    """A whole number under 100: a count or a line number, which stands on many rows by chance."""
    return float(v).is_integer() and abs(v) < 100


def _located(fields: dict[str, Any], lines: _Lines) -> dict[str, set[int]]:
    """The lines of `raw` each located value of a record stands on: a number (not 0, not `_small`), or a
    string of six characters or more holding a digit (an ID, a date: it anchors the row, and is not
    flagged)."""
    out: dict[str, set[int]] = {}
    for k, v in fields.items():
        if isinstance(v, bool) or v is None:
            continue
        got: set[int] | None = None
        if isinstance(v, int | float):
            if v != 0 and not _small(v):
                got = lines.by.get(abs(float(v)))
        elif isinstance(v, str) and len(v.strip(_WS)) >= 6 and "\n" not in v and _DIGIT.search(v):
            got = lines.lines_of(v.strip(_WS).translate(_ASCII_LOWER))
        if got:
            out[k] = got
    return out


def _row_of(located: dict[str, set[int]]) -> int | None:
    """A record's row: the one line most of its located values share, two at least, of three located at
    least; None when two lines tie (a record laid out down the page has no row)."""
    if len(located) < _ROW_MIN:
        return None
    count: dict[int, int] = {}
    for lines in located.values():
        for line in lines:
            count[line] = count.get(line, 0) + 1
    best = max(count.values())
    tops = [line for line, c in count.items() if c == best]
    if best < 2 or 2 * best <= len(located) or len(tops) > 1:
        return None
    return tops[0]


def _anchor(fields: dict[str, Any], lines: _Lines) -> int | None:
    """The line a record's names stand on: each string field with no digit, of `_ANCHOR_MIN` characters or
    more and a letter, written on exactly one line of the source (not inside a longer word); None unless there
    is one and they agree."""
    spots: set[int] = set()
    for v in fields.values():
        if not isinstance(v, str) or "\n" in v or _DIGIT.search(v):
            continue
        t = v.strip(_WS)
        if len(t) < _ANCHOR_MIN or not _LETTER.search(t):
            continue
        got = lines.lines_of(t.translate(_ASCII_LOWER))
        if len(got) == 1:
            spots |= got
    return next(iter(spots)) if len(spots) == 1 else None


def _home(fields: dict[str, Any], lines: _Lines) -> tuple[int | None, dict[str, set[int]], bool]:
    """A record's row, its located values, and whether its names gave the row: the row its located values
    give, or, with at most `_ANCHOR_MAXLOC` of them, the line its names stand on when they agree on one."""
    located = _located(fields, lines)
    if len(located) <= _ANCHOR_MAXLOC:
        row = _anchor(fields, lines)
        if row is not None:
            return row, located, True
    return _row_of(located), located, False


def _misread(items: list[tuple[str, dict[str, Any]]], raw: str) -> list[tuple[str, str, str]]:
    """(record path, field, other record's path) for each number field of a list's record written outside its
    record's block and on the row of another record of the list whose same field holds that value. A record
    whose names gave its row is not flagged for a value `_SHARED` records or more of the list hold in that
    field (a page number: "Suite 100" on another record's row is not that record's page)."""
    lines = _lines_long(raw) if len(raw) > 2000 else _Lines(raw)
    homes = []
    held: dict[tuple[str, float], int] = {}  # (field, value): the records of the list holding it
    for path, fields in items:
        homes.append((path, fields, *_home(fields, lines)))
        for k, v in fields.items():
            if isinstance(v, int | float) and not isinstance(v, bool):
                held[k, abs(float(v))] = held.get((k, abs(float(v))), 0) + 1
    rows = sorted({h for _, _, h, _, _ in homes if h is not None})
    owner: dict[tuple[int, str], set[float]] = {}  # (row, field): the values the records on that row hold
    holder: dict[int, str] = {}  # row: the first record on it
    for path, fields, h, _, _ in homes:
        if h is None:
            continue
        holder.setdefault(h, path)
        for k, v in fields.items():
            if isinstance(v, int | float) and not isinstance(v, bool):
                owner.setdefault((h, k), set()).add(abs(float(v)))
    out: list[tuple[str, str, str]] = []
    for path, fields, h, located, named in homes:
        if h is None:
            continue
        end = next((r for r in rows if r > h), len(raw))
        for k, places in located.items():
            v = fields[k]
            if not isinstance(v, int | float) or isinstance(v, bool) or _small(v):
                continue
            if any(h <= line < end for line in places):
                continue  # in its own block
            value = abs(float(v))
            if named and held[k, value] >= _SHARED:
                continue  # a value many records hold names no one record's row
            other = next((r for r in sorted(places) if r != h and value in owner.get((r, k), ())), None)
            if other is not None:
                out.append((path, k, holder[other]))
    return out


def _records(x: Any, path: str = "") -> list[tuple[str, str, dict[str, Any]]]:
    """(list path, record path, scalar fields) for each object directly inside a list, at any depth."""
    out: list[tuple[str, str, dict[str, Any]]] = []
    if isinstance(x, Mapping):
        for k, v in x.items():
            out += _records(v, f"{path}.{k}" if path else str(k))
    elif isinstance(x, list | tuple):
        for i, v in enumerate(x):
            p = f"{path}[{i}]"
            if isinstance(v, Mapping):
                out.append(
                    (path, p, {str(k): w for k, w in v.items() if not isinstance(w, Mapping | list | tuple)})
                )
            out += _records(v, p)
    return out


def _rows_check(answer: Any, rep: GroundReport) -> None:
    """rows=True: mark each number field of a list's record that was read from another record's row."""
    lists: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for at, path, fields in _records(answer):
        lists.setdefault(at, []).append((path, fields))
    index = {p: i for i, p in enumerate(rep.paths)}
    tools = [raw for ref, raw in rep.given if not ref.startswith("user")]
    for items in lists.values():
        if len(items) < 2:
            continue
        for raw in tools:
            for path, k, other in _misread(items, raw):
                i = index.get(f"{path}.{k}")
                if i is None:
                    continue
                c = rep.checks[i]
                if c is None or c.status != "sourced" or c.kind != "number":
                    continue
                why = f"on the row of {other}, whose {k} it is, not on {path}'s row"
                rep.checks[i] = ValueCheck(
                    c.step, c.where, c.value, "number", "unsourced", c.source, "misbound", why
                )


def _misbound(answer: Any, rep: GroundReport, texts: list[str]) -> None:
    """A field outside any list whose value the document writes after another field's label, while its own
    label's line writes another value (`labels.misbound`): each of its sourced checks is unsourced, how
    "misbound", and the explanation names both labels."""
    bound = lab.misbound(answer, texts)
    if not bound:
        return
    for i, (path, c) in enumerate(zip(rep.paths, rep.checks, strict=True)):
        hit = bound.get(path)
        if hit is None or c.status != "sourced":
            continue
        v, other, own = hit
        shown = v if isinstance(v, str) else _number_text(v)
        why = f'the document writes {shown} after "{other}", not after "{own}"'
        rep.checks[i] = replace(c, status="unsourced", how="misbound", explanation=why)


def _omitted(answer: Any, rep: GroundReport, docs: list[lab.Doc], tools: list[tuple[str, str]]) -> None:
    """omissions=True: a check, status "omitted", and a finding for each null or blank field a source writes
    a value for (`labels.omissions`), and the field on its line of the answer, in the answer's order."""
    add: dict[str, str] = {}
    for o in lab.omissions(answer, docs):
        text = lab.quote(docs[o.source], o.start, o.end)
        why = f'the document writes "{text}" but {o.path} is empty'
        shown = "null" if o.value is None else o.value
        rep.checks.append(ValueCheck(0, "text", shown, "field", "omitted", tools[o.source][0], o.how, why))
        rep.paths.append(o.path)
        rep.findings.append(Finding("omitted", "warn", 0, why, "text"))
        rep._omitted[o.path] = {"start": o.start, "end": o.end, "text": text}
        add[o.path] = _BREAKS.sub(" ", shown)
    if not add:
        return
    lines = rep.answer.split("\n") if rep.fields else []
    out: list[str] = []
    fields: list[str] = []
    k = 0
    for path in _slots(answer):
        if k < len(rep.fields) and rep.fields[k] == path:
            out.append(lines[k])
            fields.append(path)
            k += 1
        elif path in add:
            out.append(f"{path}: {add.pop(path)}")
            fields.append(path)
    rep.answer = "\n".join(out)
    rep.fields[:] = fields


def _slots(x: Any, path: str = "") -> list[str]:
    """The path of each field of a JSON value, in order: `_leaves`'s, with nulls and blank strings."""
    if isinstance(x, Mapping):
        return [y for k, v in x.items() for y in _slots(v, f"{path}.{k}" if path else str(k))]
    if isinstance(x, list | tuple):
        return [y for i, v in enumerate(x) for y in _slots(v, f"{path}[{i}]")]
    return [] if isinstance(x, bool) else [path]


def _number(c: ValueCheck) -> tuple[float, float] | None:
    """A number check's value and the place value of its last digit as written, zeros included ("6,000" is
    to the unit, "$1.2 million" to 100,000): a sum or mean an answer works out gives every digit."""
    figs = extract_numbers(str(c.value), 1)
    if not figs:
        return None
    f = figs[0]
    digits = _DIGITS.search(f.literal)
    plain = float(digits.group(0).replace(",", "")) if digits else 0.0
    if not plain:
        return abs(f.value), f.unit or 1.0
    dec = len(digits.group(0).split(".")[1]) if digits and "." in digits.group(0) else 0
    return abs(f.value), abs(f.value) / plain / 10.0**dec


_DIGITS = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?")


def _arithmetic(
    text: str, checks: list[ValueCheck], findings: list[Finding], mode: Mode, step: int
) -> list[arith.Worked]:
    """Recompute the arithmetic `text` writes out, in place: results it gives are sourced wherever they are
    mentioned, values that are sums, means or differences of sourced values the answer states are sourced,
    and results it does not give become `arithmetic` findings. Returns the results it gives."""
    read: dict[str, tuple[float, float] | None] = {}

    def number(c: ValueCheck) -> tuple[float, float] | None:
        key = str(c.value)
        if key not in read:
            read[key] = _number(c)
        return read[key]

    # a result the answer works out, mentioned before or after the arithmetic that gives it
    worked_out = [
        v[0]
        for c in checks
        if c.kind == "number" and c.status == "sourced" and (c.source or "") in ("text", "derived")
        for v in [number(c)]
        if v is not None
    ]
    if worked_out:
        for i, c in enumerate(checks):
            if c.kind == "number" and c.status != "sourced":
                v = number(c)
                if v is not None and any(arith.same(v[0], w) for w in worked_out):
                    checks[i] = replace(
                        c, status="sourced", source="text", how="derived:forward", explanation=""
                    )
    worked, wrong, operands = arith.read(text, mode)
    for bad in wrong:
        literal = text[bad.start : bad.end].strip(arith.SPACE)
        message = arith.describe(bad, literal)
        check = ValueCheck(step, "text", literal, "number", "unsourced", None, "arithmetic", message)
        # every mention of a miscomputed result is that result
        at = [i for i, c in enumerate(checks) if c.kind == "number" and str(c.value) == literal]
        if not at or any(checks[i].how == "arithmetic" for i in at):
            checks.append(check)
        for i in at:
            if checks[i].how != "arithmetic":
                checks[i] = replace(check, step=checks[i].step)
        findings.append(Finding("arithmetic", "warn", step, message, "text"))
    left = [i for i, c in enumerate(checks) if c.kind == "number" and c.status != "sourced"]
    if not left:
        return worked
    unsourced = [v[0] for i in left for v in [number(checks[i])] if v is not None]
    good = _vouched(worked, unsourced)
    results = _results(text, good)
    figs = [f for f in extract_numbers(text) if not f.is_percent]
    # the values found in a source as written, not worked out in the answer
    found = [
        v[0]
        for c in checks
        if c.kind == "number"
        and c.status == "sourced"
        and not (c.how or "").startswith("derived")
        and c.source not in ("text", "derived")
        for v in [number(c)]
        if v is not None
    ]
    stated = [abs(f.value) for f in figs if any(arith.same(abs(f.value), x) for x in found)]
    for i in left:
        c = checks[i]
        if c.how == "arithmetic":
            continue
        v = number(c)
        if v is None:
            continue
        ok = any(arith.same(v[0], r) for r in results)
        if not ok:
            # a value written as an operand of arithmetic must come from a source, not from other arithmetic
            places = [f for f in figs if arith.same(abs(f.value), v[0])]
            operand = any(f.start < e and s < f.end for f in places for s, e in operands)
            ok = not operand and arith.aggregate(v[0], v[1], stated)
        if ok:
            checks[i] = replace(c, status="sourced", source="text", how="derived:worked", explanation="")
    return worked


def _vouched(worked: list[arith.Worked], unsourced: list[float]) -> list[arith.Worked]:
    """The results none of whose operands is a value no source gives: the answer does not vouch for
    itself ("Pay $300 + $113 = $413" with neither amount in a source)."""
    return [
        w
        for w in worked
        if not any(
            arith.same(abs(n.value) * k, u) for n in w.operands for k in (1.0, n.scale) for u in unsourced
        )
    ]


def _percentages(
    text: str,
    checks: list[ValueCheck],
    sources: list[tuple[str, str]],
    worked: list[arith.Worked],
    mode: Mode,
    step: int,
) -> None:
    """Add a check for each percentage `text` states (`figured.percentages`)."""
    figs = extract_numbers(text)
    if not any(f.is_percent for f in figs):
        return
    slack = arith.SLACK if mode == "lenient" else 0.0
    where = pct.pool(sources)
    # the values the answer states that are sourced, and the results of its arithmetic none of whose
    # operands is unsourced, by the checks as they now stand
    found: list[float] = []
    unsourced: list[float] = []
    for c in checks:
        v = _number(c) if c.kind == "number" else None
        if v is not None:
            (found if c.status == "sourced" else unsourced).append(v[0])
    stated = [f.value for f in figs if not f.is_percent and any(arith.same(abs(f.value), x) for x in found)]
    good = _vouched(worked, unsourced)
    miscomputed = {str(c.value) for c in checks if c.how == "arithmetic"}
    results = _results(text, good)
    first = len(checks)
    # "0.0473 or 4.73%" reads as a range of percentages: only a figure written as one is checked
    for f in _percent_figures(figs, miscomputed):
        p = abs(f.value)
        tol = pct.tolerance(p, f.unit or 1.0, slack)
        # a result the answer works out, here or at another mention ("= 0.1148 or 11.48%")
        if any(f.start < w.end and w.start < f.end for w in good) or any(
            abs(r - p) <= tol or abs(100 * r - p) <= tol for r in results
        ):
            checks.append(
                ValueCheck(step, "text", f.literal, "percent", "sourced", "text", "derived:arithmetic")
            )
            continue
        hit = pct.find(p, f.unit or 1.0, where, stated, slack)
        if hit is None:
            checks.append(ValueCheck(step, "text", f.literal, "percent", "unsourced"))
        else:
            source = hit.source or "text"
            checks.append(
                ValueCheck(step, "text", f.literal, "percent", "sourced", source, hit.how, hit.explanation)
            )
    # the sum, mean or difference of percentages the answer states and are found ("(73% + 62%) / 2 = 67.5%",
    # "50.9% to 40.0%, down 10.9 points")
    pairs = list(zip(_percent_figures(figs, miscomputed), checks[first:], strict=True))
    credited = [f.value for f, c in pairs if c.status == "sourced"]
    for i, (f, c) in enumerate(pairs):
        if c.status != "sourced" and arith.aggregate(abs(f.value), f.unit or 1.0, credited):
            checks[first + i] = replace(c, status="sourced", source="text", how="derived:points")


# a year the answer states: 1800 to 2099, standing alone, not part of an amount, a decimal, a fraction, a
# time or an identifier. The look-behind comes after the first two digits, so the engine jumps between them.
_YEAR = re.compile(
    r"((?:1[89]|20)(?<![A-Za-z0-9_.,$\u20ac\u00a3\u00a5/:#][0-9][0-9])[0-9]{2})"
    r"(?![A-Za-z0-9_%]|[.,][0-9]|/[0-9])"
)


def _years(text: str, checks: list[ValueCheck], store: SourceStore, step: int, placer: _Placer) -> None:
    """Add a check for each year `text` states that no other check holds (a date, an amount): found when a
    source or the question writes it (`SourceStore.year_source`). Format examples are skipped."""
    places = [p for p in placer.at if p is not None]
    for m in _YEAR.finditer(text):
        a, b = m.span(1)
        if any(s < b and a < e for s, e in places) or is_example(text, a):
            continue
        src = store.year_source(int(m.group(1)))
        if src is None:
            c = ValueCheck(step, "text", m.group(1), "year", "unsourced")
        else:
            c = ValueCheck(step, "text", m.group(1), "year", "sourced", src.ref(), "exact")
        checks.append(c)
        placer.add(c)


def _contradictions(
    text: str, checks: list[ValueCheck], given: list[tuple[str, str]], step: int, placer: _Placer
) -> None:
    """Mark the numbers found in a source that the answer contradicts: one it gives a year that a table puts
    under another ("misbound"), and the second value of a change told the wrong way round ("direction")."""
    placed = placer.at
    numbers = []
    at: dict[tuple[int, int], int] = {}
    taken: list[tuple[int, int]] = []  # sorted, and none overlaps another
    for i, (c, p) in enumerate(zip(checks, placed, strict=True)):
        if p is None:
            continue
        k = bisect_left(taken, p)
        if (k and taken[k - 1][1] > p[0]) or (k < len(taken) and taken[k][0] < p[1]):
            continue  # placed inside a value already read ("$89" within "$89 million")
        taken.insert(k, p)
        if c.kind == "number" and c.status == "sourced":
            numbers.append((p[0], p[1], _shown(c)))
            at[p] = i
    for f in binding.misbound(text, numbers, given) if numbers else []:
        c = checks[at[(f.start, f.end)]]
        why = f"under {f.cell.year} in its table, not {f.year}"
        if f.same is not None:
            why += f" ({f.year}: {fmt_value(f.same.value)})"
        checks[at[(f.start, f.end)]] = ValueCheck(
            step, c.where, c.value, "number", "unsourced", f.cell.source, "misbound", why
        )
    for d in binding.direction(text):
        hit = next((at[p] for p in at if p[0] < d.end and d.start < p[1]), None)
        if hit is not None and checks[hit].how != "misbound":
            c = checks[hit]
            checks[hit] = ValueCheck(
                step, c.where, c.value, "number", "unsourced", c.source, "direction", d.words
            )


class _Placer:
    """Where each check stands in `text`, as `citations()` places it (the n-th check of a value at its n-th
    mention), kept as checks are added."""

    def __init__(self, text: str, checks: list[ValueCheck]) -> None:
        self.text = text
        self.last: dict[str, int] = {}  # each value's last mention found; -2 once there is none left
        self.at: list[tuple[int, int] | None] = []
        for c in checks:
            self.add(c)

    def add(self, c: ValueCheck) -> None:
        lit = _shown(c)
        prev = self.last.get(lit, -1)
        at = self.text.find(lit, prev + 1) if lit and prev != -2 else -1
        self.last[lit] = at if at >= 0 else -2
        self.at.append((at, at + len(lit)) if at >= 0 else None)


def _percent_figures(figs: list[Figure], miscomputed: set[str]) -> list[Figure]:
    """The figures `_percentages` checks, in order."""
    return [
        f for f in figs if f.is_percent and f.literal not in miscomputed and _PERCENT_SIGN.search(f.literal)
    ]


def _results(text: str, good: list[arith.Worked]) -> list[float]:
    """The values of results the written arithmetic gives: as read ("$1.32 billion" is 1.32e9), and as their
    digits alone (1.32), since an answer may mention a result either way."""
    out = []
    for w in good:
        s, e = w.start, w.end
        figs = extract_numbers(text[s:e], 1)
        if figs:
            out.append(abs(figs[0].value))
        digits = _NOT_DIGIT.sub("", text[s:e])
        if digits and digits.count(".") <= 1 and digits != ".":
            out.append(float(digits))
    return out


_NOT_DIGIT = re.compile(r"[^0-9.]")
_PERCENT_SIGN = re.compile(r"%|[Pp][Ee][Rr][Cc][Ee][Nn][Tt]")


# an answer written from sources states times as claims; an agent's own messages mostly give advice,
# time-zone conversions and durations, so RunMonitor leaves "time" out of its default kinds
_ANSWERS = AgentPolicy(kinds=AgentPolicy().kinds | {"time"}, text_scale=True)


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


_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
_SPACE = re.compile(r"[ \t\n\r\f\v]+")


# the scale a question asks an answer in ("Answer in USD millions", "in billions") and one a source states its
# figures in ("(in thousands)")
_ASKED_SCALE = re.compile(
    r"\b(?:in|answer in|in units of|state answer in)[ \t\n\r\f\v]+(?:usd|us\$|\$|dollars)?[ \t\n\r\f\v]*"
    r"(thousands|millions|billions)\b",
    re.I,
)
_STATED_SCALE = re.compile(r"\bin[ \t\n\r\f\v]+(thousands|millions|billions)\b", re.I)
_SCALE = {"thousands": 1e3, "millions": 1e6, "billions": 1e9}
_DECIMALS = re.compile(r"\.([0-9]+)")


def _question_scale(checks: list[ValueCheck], given: list[tuple[str, str]], asks: list[str]) -> None:
    """An unsourced number that is a source's figure in the scale the question asks for, at the precision
    the answer writes it ("$55.60" for 55,596 "in millions" when the question says "Answer in USD billions";
    ".00" after a whole figure is formatting): sourced, `scaled`."""
    todo = [i for i, c in enumerate(checks) if c.kind == "number" and c.status != "sourced" and not c.how]
    if not todo:
        return
    want = None
    for q in asks:
        hit = _ASKED_SCALE.search(q)
        if hit:
            want = hit.group(1).lower()
            break
    if want is None:
        return
    stating = []  # (reference, scale word, its numbers)
    for ref, raw in given:
        hit = _STATED_SCALE.search(raw)
        if hit:
            stating.append((ref, hit.group(1).lower(), extract_numbers(raw)))
    for i in todo:
        c = checks[i]
        figs = extract_numbers(str(c.value), 1)
        if not figs:
            continue
        v = abs(figs[0].value)
        d = _DECIMALS.search(figs[0].literal)
        places = 0 if d is None or set(d.group(1)) == {"0"} else len(d.group(1))
        slack = 10.0**-places / 2 + 1e-9
        for ref, word, nums in stating:
            k = _SCALE[word] / _SCALE[want]
            cell = next((f for f in nums if abs(abs(f.value) * k - v) <= slack), None)
            if cell is not None:
                why = f"{fmt_value(abs(cell.value))} in {word}, in {want} as the question asks"
                checks[i] = replace(c, status="sourced", source=ref, how="scaled", explanation=why)
                break


# `extractive`: an answer is a span of a source when it is one after both are flattened: each character but
# an ASCII letter, digit, "_", "%", ".", "$" or "-" made a space, runs of space made one, lowered, a final "."
# cut
_NOT_SPAN = re.compile(r"[^A-Za-z0-9_%.$\- \t\n\r\f\v]")
_SPACES = re.compile(r"[ \t\n\r\f\v]+")
_YES = frozenset(["yes"])  # "no" is under three letters, never a content word


def _flatten(s: str) -> str:
    return _SPACES.sub(" ", _NOT_SPAN.sub(" ", s)).lower().strip(" ").rstrip(".").strip(" ")


_flat_long = functools.lru_cache(maxsize=64)(_flatten)


def _flat(s: str) -> str:
    """`s` flattened; a long source once, for every field and answer checked against it."""
    return _flat_long(s) if len(s) > 2000 else _flatten(s)


def _extractive(
    text: str,
    checks: list[ValueCheck],
    findings: list[Finding],
    given: list[tuple[str, str]],
    step: int,
    flats: list[str] | None = None,
    field: bool = False,
) -> None:
    """A one-sentence answer that is not a span of a source and whose words no one source sentence holds:
    a `sentence` check and an `unsupported_words` finding. `flats` are the sources flattened, when known.
    Read as two sentences or more, a `field` of an extraction is flagged when a word of it stands in no
    source; a text answer only when its breaks all follow an abbreviation or an initial ("JAMES W. NANTZ III",
    "Glu Mobile, Inc. f/k/a Sorrent, Inc."), and then sentence by sentence."""
    flat = _flat(text)
    if flat and flats is not None and any(flat in f for f in flats):
        return  # a span: the same as below, sooner
    rows = support_rows(text, given, min_words=1, letters=True, drop=_YES)
    if len(rows) > 1:
        _sentences(text, flat, rows, checks, findings, given, step, field)
        return
    if len(rows) != 1 or rows[0]["unsupported_share"] == 0:
        return
    if flat and any(flat in _flat(raw) for _, raw in given):
        return
    r = rows[0]
    if r["missing"]:
        why = "no source holds " + ", ".join(f'"{w}"' for w in r["missing"])
    else:
        why = "no one source sentence holds all its words"
    if "quote" in r:
        why += f'; the closest, in {r["source"]}: "{r["quote"]["text"]}"'
    checks.append(ValueCheck(step, "text", r["text"], "sentence", "unsourced", None, "extractive", why))
    findings.append(Finding("unsupported_words", "warn", step, f'"{r["text"]}": {why}', "text"))


# an answer or field read as two sentences or more
_BREAK = re.compile(r"[.!?][ \t\n\r\f\v]+|\n+")
_BEFORE = re.compile(r"([A-Za-z/&]+)$")
# fmt: off
_ABBREVIATIONS = frozenset((
    "inc", "co", "corp", "ltd", "llc", "lp", "llp", "plc", "mr", "mrs", "ms", "dr", "jr", "sr", "st",
    "no", "nos", "vs", "etc", "al", "cie", "bv", "nv", "sa", "ag", "gmbh", "pte", "pty", "dept",
    "univ", "assn", "intl", "bros", "mfg", "fka", "dba", "aka"
))
# fmt: on


def _one_sentence(text: str) -> bool:
    """Every break `support` reads in `text` follows an initial ("W."), an abbreviation ("Inc.", "f/k/a.") or
    runs into a lower-case letter: one sentence written with abbreviations."""
    for m in _BREAK.finditer(text):
        if m.group(0)[0] != ".":
            return False
        before = _BEFORE.search(text, 0, m.start())
        word = before.group(1).lower().replace("/", "") if before else ""
        after = text[m.end() : m.end() + 1]
        if len(word) == 1 or word in _ABBREVIATIONS or (after and unicodedata.category(after) == "Ll"):
            continue
        return False
    return True


def _sentences(
    text: str,
    flat: str,
    rows: list[dict[str, Any]],
    checks: list[ValueCheck],
    findings: list[Finding],
    given: list[tuple[str, str]],
    step: int,
    field: bool,
) -> None:
    """`_extractive` for a text `support` reads as two sentences or more (`rows`, one per sentence), not a
    span of a source. A field: a word of it that stands in no source. A text answer that is one sentence
    written with abbreviations: a sentence whose words no one source sentence holds."""
    if flat and any(flat in _flat(raw) for _, raw in given):
        return
    if not field and not _one_sentence(text):
        return  # a paragraph of real sentences: support() reads it, as before
    bad = rows if field else [r for r in rows if r["unsupported_share"] > 0]
    missing = list(dict.fromkeys(w for r in bad for w in r["missing"]))
    if missing:
        why = "no source holds " + ", ".join(f'"{w}"' for w in missing)
    elif field or not bad:
        return
    else:
        why = "no one source sentence holds all its words"
    checks.append(ValueCheck(step, "text", text, "sentence", "unsourced", None, "extractive", why))
    findings.append(Finding("unsupported_words", "warn", step, f'"{text}": {why}', "text"))


# near=True: a string field's words near each other in one source
_NEAR_MIN = 200  # characters: the least window; a longer value's is three times its length


@functools.lru_cache(maxsize=64)
def _word_places(flat: str) -> dict[str, list[int]]:
    """Each word of a flattened source, with where it starts, in order."""
    out: dict[str, list[int]] = {}
    for m in _ALNUM.finditer(flat):
        out.setdefault(m.group(0), []).append(m.start())
    return out


def _near(words: str, flat: str) -> bool:
    """Every word of `words` (flattened) within W characters of one place `flat` writes its rarest word."""
    ws = list(dict.fromkeys(_ALNUM.findall(words)))
    if len(ws) < 2:
        return True
    idx = _word_places(flat)
    spots = [idx.get(w) for w in ws]
    if not all(spots):
        return False
    w = max(_NEAR_MIN, 3 * len(words))
    order = sorted(range(len(ws)), key=lambda i: len(spots[i]))  # type: ignore[arg-type]
    for p in spots[order[0]]:  # type: ignore[union-attr]
        for i in order[1:]:
            s = spots[i]
            j = bisect_left(s, p - w)  # type: ignore[arg-type]
            if j >= len(s) or s[j] > p + w:  # type: ignore[index,arg-type]
                break
        else:
            return True
    return False


def _near_check(
    text: str,
    rest: str,
    checks: list[ValueCheck],
    findings: list[Finding],
    step: int,
    flats: list[str] | None,
) -> None:
    """A string field `_extractive` passed that is not a span and whose words (`rest`: the field with its
    checked values taken out) stand near each other in no source: a `sentence` check and a finding."""
    flat = _flat(text)
    if flats is None or not flat or any(flat in f for f in flats):
        return
    words = _flat(rest)
    if any(_near(words, f) for f in flats):
        return
    why = "its words stand in the sources, but never near each other"
    checks.append(ValueCheck(step, "text", text, "sentence", "unsourced", None, "extractive", why))
    findings.append(Finding("unsupported_words", "warn", step, f'"{text}": {why}', "text"))


# a string field that holds a number: its digits as written
_RUN = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
_RUN_LETTERS = 3  # letters a field may hold beside its digits ("Rp 25.000", "x2", "13342B105")


@functools.lru_cache(maxsize=256)
def _runs_in(raw: str) -> frozenset[str]:
    return frozenset(_RUN.findall(raw))


@functools.lru_cache(maxsize=4096)
def _side_by_side(runs: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(r"(?<![0-9])" + r"[^0-9A-Za-z]{1,3}".join(map(re.escape, runs)) + r"(?![0-9])")


def _digits_check(
    text: str, raws: list[str], flats: list[str], checks: list[ValueCheck], findings: list[Finding], step: int
) -> None:
    """A string field with digits, at most three letters, and no check: a number the schema types as a
    string ("25.000", "Rp 25.000", "x2", a date cut short as "04/06/"). Its run of digits must be written as
    such in a source; two or more runs in one source, in order, each pair apart by one to three characters
    that are neither letter nor digit. Or the field is a span of a source, flattened ("13342B105" written
    "13342B 105"). Otherwise an unsourced `number` check."""
    if sum(ch.isalpha() for ch in text) > _RUN_LETTERS:
        return
    runs = tuple(_RUN.findall(text))
    if len(runs) == 1:
        if any(runs[0] in _runs_in(r) for r in raws):
            return
    elif any(all(x in r for x in runs) and _side_by_side(runs).search(r) for r in raws):
        return
    flat = _flat(text)
    if flat and any(flat in f for f in flats):
        return
    missing = [x for x in runs if not any(x in _runs_in(r) for r in raws)]
    shown = ", ".join(f'"{x}"' for x in missing or runs)
    why = f"no source writes {shown}" if missing else f"no source writes {shown} together, in that order"
    checks.append(ValueCheck(step, "text", text, "number", "unsourced", None, "as_written", why))
    findings.append(Finding("unsourced", "warn", step, f'"{text}": {why}', "text"))


# a string field with letters, no content word and no check: as written in a source
_WORDLESS_WHY = "no source writes this value, punctuation and spacing aside"


def _wordless_check(
    text: str, flats: list[str], checks: list[ValueCheck], findings: list[Finding], step: int
) -> None:
    """A string field with letters, no content word and no check ("Sa 6p-630p", "2025-2A", "WHO"): nothing
    else reads it. It must be a span of a source, flattened, unless it is only initials ("N M", "L.U.R."),
    which a form splits and joins at will, or the same value written twice ("530a-6a 530a-6a") and one of
    its halves is a span. Otherwise an unsourced `sentence` check."""
    if checks or not _LETTER.search(text):
        return
    flat = _flat(text)
    if not flat or any(flat in f for f in flats):
        return
    if support_rows(text, [], min_words=1, letters=True, drop=_YES):
        return  # a content word: `_extractive` reads it
    tokens = _ALNUM.findall(flat)
    if all(len(t) == 1 and not t.isdigit() for t in tokens):
        return
    chars = "".join(tokens)
    half = len(chars) // 2
    if half and chars[:half] == chars[half:]:
        seen = cut = 0
        while seen < half:
            seen += flat[cut] in _ALNUM_CHARS
            cut += 1
        a, b = _flat(flat[:cut]), _flat(flat[cut:])
        if any((a and a in f) or (b and b in f) for f in flats):
            return
    checks.append(ValueCheck(step, "text", text, "sentence", "unsourced", None, "as_written", _WORDLESS_WHY))
    findings.append(Finding("unsourced", "warn", step, f'"{text}": {_WORDLESS_WHY}', "text"))


# near=True with rows=True: a record's string composed from its row and its group heading
_NEAR_WHY = "its words stand in the sources, but never near each other"


def _line(raw: str, lines: _Lines, k: int) -> str:
    starts = lines.starts
    return raw[starts[k] : starts[k + 1] - 1 if k + 1 < len(starts) else len(raw)]


def _row_words(raw: str, lines: _Lines, row: int) -> set[str]:
    """The words on a record's row and the line either side of it, and on the nearest line above the row that
    holds no digit and some letter: its group heading (the issuer of a bond schedule). Only the nearest: one
    further up can be the heading of the group before, and a name taken from it is a misread."""
    parts = [_line(raw, lines, k) for k in range(max(0, row - 1), min(len(lines.starts), row + 2))]
    for k in range(row - 1, -1, -1):
        t = _line(raw, lines, k)
        if not _DIGIT.search(t) and any(ch.isalpha() for ch in t):
            parts.append(t)
            break
    return set(_ALNUM.findall(_flatten("\n".join(parts))))


def _composed(answer: Any, rep: GroundReport) -> None:
    """near and rows: a record's string field `near` flagged passes when every word of it, its checked values
    aside, stands on or beside the record's row or in the heading above it, in one source."""
    near = {
        rep.paths[i]: i
        for i, c in enumerate(rep.checks)
        if c.how == "extractive" and c.explanation == _NEAR_WHY
    }
    if not near:
        return
    own: dict[str, list[ValueCheck]] = {}
    for p, c in zip(rep.paths, rep.checks, strict=True):
        if p in near and c.kind != "sentence":
            own.setdefault(p, []).append(c)
    tools = [raw for ref, raw in rep.given if not ref.startswith("user")]
    drop: set[int] = set()
    for _, path, fields in _records(answer):
        keys = [k for k in fields if f"{path}.{k}" in near]
        if not keys:
            continue
        for raw in tools:
            lines = _lines_long(raw) if len(raw) > 2000 else _Lines(raw)
            row = _home(fields, lines)[0]
            if row is None:
                continue
            have = _row_words(raw, lines, row)
            for k in keys:
                rest = fields[k]
                for c in own.get(f"{path}.{k}", ()):
                    rest = rest.replace(_shown(c), " ", 1)
                if set(_ALNUM.findall(_flat(rest))) <= have:
                    drop.add(near[f"{path}.{k}"])
    if not drop:
        return
    gone = [f'"{rep.checks[i].value}": {_NEAR_WHY}' for i in sorted(drop)]
    keep = [i for i in range(len(rep.checks)) if i not in drop]
    rep.checks[:] = [rep.checks[i] for i in keep]
    rep.paths[:] = [rep.paths[i] for i in keep]
    findings = list(rep.findings)
    for msg in gone:
        j = next(j for j, f in enumerate(findings) if f.type == "unsupported_words" and f.message == msg)
        del findings[j]
    rep.findings[:] = findings


def _status(c: ValueCheck) -> str:
    """A value's status: "sourced", "unsourced", "miscomputed" for a result its own arithmetic does not
    give, "contradicted" for a number a source holds that the answer gives the wrong year or direction (or
    a field's value the document writes after another field's label), "omitted" for a field left empty
    whose label the document prints with a value, or "inconsistent" for a field whose number breaks a relation
    the document's own numbers keep."""
    if c.status in ("sourced", "omitted", "inconsistent"):
        return c.status
    if c.how in ("misbound", "direction"):
        return "contradicted"
    return "miscomputed" if c.how == "arithmetic" else "unsourced"


_MARKS = {
    "unsourced": " [not in sources]",
    "miscomputed": " [miscomputed]",
    "contradicted": " [contradicted]",
    "omitted": " [omitted]",
    "inconsistent": " [inconsistent]",
}
# the checks whose explanation `explain()` and `citations()` give
_EXPLAINED = ("misbound", "direction", "extractive", "verbatim")


def _scaled(c: ValueCheck) -> float | None:
    """The figure a source writes for an amount found in the scale it states ("36,197 in millions, ...")."""
    if c.kind != "number" or c.how != "scaled":
        return None
    return float(c.explanation.split(" ", 1)[0].replace(",", ""))


def _number_position(raw: str, target: float, figures: dict[str, list[Figure]]) -> tuple[int, int] | None:
    """The first number in `raw` with the value `target`, however it is written ("2,369" for "$2,369")."""
    if raw not in figures:
        figures[raw] = extract_numbers(raw)
    for f in figures[raw]:
        if abs(abs(f.value) - target) <= 1e-9 * max(1.0, target):
            return (f.start, f.end)
    return None


def _cell_quote(raw: str, literal: str, figures: dict[str, list[Figure]]) -> dict[str, Any] | None:
    """The cell holding a contradicted number written in thousands, millions or billions ("104" for "$104
    million"), as `binding.near` found it."""
    nums = extract_numbers(literal, 1)
    if not nums:
        return None
    v = abs(nums[0].value)
    for k in (1e3, 1e6, 1e9):
        q = _quote(raw, literal, "number", v / k, figures)
        if q is not None:
            return q
    return None


def _quote(
    raw: str,
    literal: str,
    kind: str,
    figure: float | None = None,
    figures: dict[str, list[Figure]] | None = None,
) -> dict[str, Any] | None:
    """Where `literal` appears in a source (ASCII case ignored), or the source's own way of writing it: a
    time or a date ("16:30" for "4:30 PM"), a number by its value ("2,369" for "$2,369 million" under "in
    millions"), with up to 40 characters either side."""
    if not literal:
        return None
    low = _lowered(raw) if len(raw) > 2000 else _ascii_lower(raw)
    at = low.find(literal.translate(_ASCII_LOWER))
    span = (at, at + len(literal)) if at >= 0 else None
    if span is None and kind == "time":
        times = extract_times(literal)
        span = time_position(low, times[0][1]) if times else None
    elif span is None and kind == "date":
        keys = parse_dates(literal)
        span = date_position(raw, keys) if keys else None
    elif span is None and kind in ("number", "percent"):
        if figure is None:
            nums = extract_numbers(literal, 1)
            figure = abs(nums[0].value) if nums else None
        if figure is not None:
            span = _number_position(raw, figure, {} if figures is None else figures)
    if span is None:
        return None
    a, b = max(0, span[0] - 40), min(len(raw), span[1] + 40)
    text = ("…" if a else "") + _SPACE.sub(" ", raw[a:b]).strip(" ") + ("…" if b < len(raw) else "")
    return {"start": span[0], "end": span[1], "text": text}


def _shown(c: ValueCheck) -> str:
    return str(c.value)
