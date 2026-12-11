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
from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from figured import arithmetic as arith
from figured import binding
from figured import percentages as pct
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

    def explain(self) -> str:
        n, bad = len(self.checks), len(self.unsourced)
        lines = [f"{'OK' if self.ok else 'UNSOURCED'} · {n} checked · {bad} unsourced"]
        for i, c in enumerate(self.checks):
            shown = f"{self.paths[i]}: {_shown(c)}" if self.paths else _shown(c)
            if c.status == "sourced":
                lines.append(f"  ✓ {shown:<20} {c.kind:<11} {self.source_of(c) or 'derived'}")
            elif c.how in ("misbound", "direction", "extractive"):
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
        each value carries the `path` of its field instead of a place."""
        used: dict[str, int] = {}
        out: list[dict[str, Any]] = []
        figures: dict[str, list[Figure]] = {}  # each source's numbers, read once, to quote a number by value
        for i, c in enumerate(self.checks):
            lit = _shown(c)
            at = -1
            if not self.paths:
                n = used.get(lit, 0)
                used[lit] = n + 1
                for _ in range(n + 1):
                    at = self.answer.find(lit, at + 1) if lit else -1
                    if at < 0:
                        break
            item: dict[str, Any] = {"path": self.paths[i]} if self.paths else {}
            item.update({"value": lit, "kind": c.kind, "status": _status(c)})
            if at >= 0:
                item["start"], item["end"] = at, at + len(lit)
            if c.how in ("misbound", "direction", "extractive"):
                item["explanation"] = c.explanation
            if c.status == "sourced" or (c.how == "misbound" and c.source):
                item["source"] = self.source_of(c) or "derived"
                raw = self.sources.get(c.source or "")
                if c.kind == "percent" and c.how != "exact":
                    raw = None  # worked out from the source's numbers: nothing there to quote
                quote = _quote(raw, lit, c.kind, _scaled(c), figures) if raw is not None else None
                if quote is None and raw is not None and c.how == "misbound":
                    quote = _cell_quote(raw, lit, figures)
                if quote is not None:
                    item["quote"] = quote
            out.append(item)
        return out

    def annotated(self) -> str:
        """The answer with each checked value marked after it: "[source1]" for one found in a source,
        "[not in sources]" for one that was not. For a structured answer, each field on its line ("path:
        value") with the marks of its values after it."""
        if self.fields:
            after: dict[str, str] = {}
            for c in self.citations():
                after[c["path"]] = after.get(c["path"], "") + _MARKS.get(c["status"], f" [{c.get('source')}]")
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
        return _extraction(answer, monitor, opts)
    m = monitor()
    text = answer if isinstance(answer, str) else str(answer)
    checks, findings = _check_text(m, text, opts, extractive)
    return GroundReport(answer, checks, findings, {s.ref(): s.raw for s in m.store.sources}, _given(m))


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
    answer: Any, monitor: Callable[[], RunMonitor], opts: tuple[Mode, bool, bool, bool]
) -> GroundReport:
    """A structured answer, field by field. A number must be a number a source writes, sign aside, to 1e-9
    relative ("22,027", "$22,027.00" and "(22,027)" all hold 22027); counts are not exempt, since a field's
    value is never prose. A string is checked as a text answer is, extractively: a span of a source, or every
    word in one source sentence, with each value it states sourced."""
    token = READ_ONCE.set({})  # the monitor is rebuilt below: each source's numbers and dates read once
    try:
        return _fields(answer, monitor, opts)
    finally:
        READ_ONCE.reset(token)


def _fields(
    answer: Any, monitor: Callable[[], RunMonitor], opts: tuple[Mode, bool, bool, bool]
) -> GroundReport:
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
            rest = v
            for c in got:
                rest = rest.replace(_shown(c), " ", 1)
            if _LETTER.search(rest):  # words beyond its checked values ("March 14, 2024" has none)
                tools = [(s.ref(), s.raw) for s in m.store.sources if s.kind == "tool"]
                _extractive(v, got, found, tools, m.step, flats)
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
                for f in extract_numbers(s.raw)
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
    return GroundReport("\n".join(lines), checks, findings, raw, _given(m), paths, fields)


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
) -> None:
    """A one-sentence answer that is not a span of a source and whose words no one source sentence holds:
    a `sentence` check and an `unsupported_words` finding. `flats` are the sources flattened, when known."""
    flat = _flat(text)
    if flat and flats is not None and any(flat in f for f in flats):
        return  # a span: the same as below, sooner
    rows = support_rows(text, given, min_words=1, letters=True, drop=_YES)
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


def _status(c: ValueCheck) -> str:
    """A value's status: "sourced", "unsourced", "miscomputed" for a result its own arithmetic does not
    give, or "contradicted" for a number a source holds that the answer gives the wrong year or direction."""
    if c.status == "sourced":
        return "sourced"
    if c.how in ("misbound", "direction"):
        return "contradicted"
    return "miscomputed" if c.how == "arithmetic" else "unsourced"


_MARKS = {
    "unsourced": " [not in sources]",
    "miscomputed": " [miscomputed]",
    "contradicted": " [contradicted]",
}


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
    low = raw.translate(_ASCII_LOWER)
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
