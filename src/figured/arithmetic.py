"""Arithmetic an answer writes out, recomputed: "(14,920 + 15,570 + 17,769) / 3 = $16,420.33 million" is
16,086.33. `ground` uses it in three ways:

- a result the written arithmetic gives is sourced at every mention, including one stated before it;
- a value that is no operand may be the sum, the mean or the difference of values the answer states that
  are found in a source as written ("the total of $1,234 and $2,461 is $3,695");
- a result its own written arithmetic does not give is a finding, `arithmetic`, whatever its size.

Sums, differences and products must match to the last digit written. A quotient, a mean or a percentage
may also be within 0.5% ("lenient", the default), since models round shares loosely; "exact" holds them to
the last digit too. Patterns use ASCII classes only, and positions are those of the text as given, so
Python and TypeScript read an answer the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

Mode = Literal["lenient", "exact", "off"]
SLACK = 0.005  # a quotient, mean or percentage may be this far off in "lenient"
SPACE = " \t\n\r\f\v"  # what a token may start with; trimmed from literals and expressions

_SP = r"[ \t\n\r\f\v]"
_TOK = re.compile(
    r"(?P<num>[$€£¥](?:-(?P<minus>[0-9][0-9,]*(?:\.[0-9]+)?)|\(-(?P<pminus>[0-9][0-9,]*(?:\.[0-9]+)?)\))"
    r"|[$€£¥]"
    + _SP
    + r"?\((?P<neg>[0-9][0-9,]*(?:\.[0-9]+)?)\)|[$€£¥]?"
    + _SP
    + r"?[0-9][0-9,]*(?:\.[0-9]+)?)"
    r"(?:" + _SP + r"?(?P<scale>million|billion|thousand|bn|mn|m|k)(?![A-Za-z0-9_]))?(?P<pct>" + _SP + r"?%)?"
    r"|(?P<op>[-−+*/×÷x])|(?P<lp>[(\[])|(?P<rp>[)\]])|(?P<eq>=|≈)|(?P<ws>[ \t]+)"
)
_SCALE = {"million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3, "k": 1e3}
_OPS = {"×": "*", "x": "*", "÷": "/", "−": "-"}
_NOT_DIGIT = re.compile(r"[^0-9.]")
_YEAR_BRACKET = re.compile(r"\((?:19|20)[0-9]{2}\)")
# "19,51" or "0,1782": a decimal comma, which this reader does not take for a thousands separator
_ODD_COMMA = re.compile(r",(?![0-9]{3}(?![0-9]))")
# one step of a derivation written a line at a time: "Percentage Change = (4 / 14) * 100%"
_LINE = re.compile(
    r"(?<![^\n])[ \t]*(?:[-*•][ \t]+)?([A-Za-z][^=\n]{0,80}?)?[ \t]*[=≈][ \t]*([^\n]+?)[ \t]*(?![^\n])"
)
_GLUED = re.compile(r"[A-Za-z_^]")
_DIGIT = "0123456789"
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


@dataclass(frozen=True)
class Num:
    value: float  # as written, a bracketed amount negative
    scale: float  # 1e6 for "million"
    unit: float  # the place value of the last digit written
    start: int
    end: int
    percent: bool
    raw: str


Tok = tuple[str, Any, int, int]  # (kind, value, start, end): kind "num", "op", "(", ")"
Seg = list[Tok]


def _runs(text: str, base: int = 0, lists: bool = False) -> list[list[Seg]]:
    """Runs of numbers, operators, brackets and "=" with nothing else between them, cut at "=". With
    `lists`, `text` is a whole line, which may start with a list's bullet."""
    out: list[list[Seg]] = []
    cur: list[Seg] = []
    seg: Seg = []
    pos = 0
    skip = -1
    for m in _TOK.finditer(text):
        if m.start() < skip:
            pos = m.end()
            continue
        if m.start() != pos:  # something else between tokens ends the run
            if seg or cur:
                out.append([*cur, seg])
            cur, seg = [], []
        pos = m.end()
        if m.group("ws"):
            continue
        a, b = base + m.start(), base + m.end()
        if m.group("num"):
            if m.start() > 0 and text[m.start()] in _DIGIT and _GLUED.match(text, m.start() - 1):
                # "2^3 = 10 + 4 + 8", "CET1 = ...": an exponent, or a name's digits, ends the run
                if seg or cur:
                    out.append([*cur, seg])
                cur, seg = [], []
                continue
            raw = m.group("neg") or m.group("minus") or m.group("pminus") or m.group("num")
            digits = _NOT_DIGIT.sub("", raw)
            try:
                v = float(digits)
            except ValueError:
                continue
            if m.group("neg") or m.group("minus") or m.group("pminus"):
                v = -v
            dec = len(digits.split(".")[1]) if "." in digits else 0
            sc = _SCALE.get((m.group("scale") or "").translate(_ASCII_LOWER), 1.0)
            seg.append(("num", Num(v, sc, 1.0 / 10.0**dec, a, b, bool(m.group("pct")), raw), a, b))
        elif m.group("op"):
            if lists and m.group("op") in "-*" and _bullet(text, m.start()):
                if seg or cur:  # "- $3,287.0 million + ...": a list's bullet, not a minus
                    out.append([*cur, seg])
                cur, seg = [], []
                continue
            seg.append(("op", _OPS.get(m.group("op"), m.group("op")), a, b))
        elif m.group("lp"):
            if seg and seg[-1][0] == "num" and _YEAR_BRACKET.match(text, m.start()):
                skip = m.start() + 6  # "$19686 (2012) * 1.05": the year labels the figure before it
                continue
            if seg and seg[-1][0] == "num" and not cur:
                # "an increase of $1,149 thousand ($96,037 thousand - ...)": the figure before a bracket is
                # a statement; the bracket holds the arithmetic
                seg = []
            seg.append(("(", None, a, b))
        elif m.group("rp"):
            seg.append((")", None, a, b))
        elif m.group("eq"):
            cur.append(seg)
            seg = []
    if seg or cur:
        out.append([*cur, seg])
    return out


def _bullet(text: str, at: int) -> bool:
    """A "-" or "*" that starts its line and is followed by a space marks a list item."""
    start = text.rfind("\n", 0, at) + 1
    return text[start:at].strip(" \t") == "" and text[at + 1 : at + 2] in (" ", "\t")


def _chains(text: str) -> list[list[Seg]]:
    if "=" not in text and "≈" not in text:
        return []  # a chain is cut at "="
    out: list[list[Seg]] = []
    start = 0
    for line in text.split("\n"):  # only a line with "=" holds a chain
        if "=" in line or "≈" in line:
            out += [c for c in _runs(line, start, True) if sum(1 for g in c if g) >= 2]
        start += len(line) + 1
    # a derivation written one line at a time: "Percentage Change = (4 / 14) * 100%" then
    # "Percentage Change = 0.2857 * 100%": consecutive lines with the same label (or none) are one chain
    prev_label: str | None = None
    prev_end = -2
    chain: list[Seg] = []
    for m in _LINE.finditer(text):
        label = (m.group(1) or "").strip(SPACE).translate(_ASCII_LOWER)
        line_no = text.count("\n", 0, m.start())
        rhs = _runs(m.group(2), m.start(2))
        segs = rhs[0] if len(rhs) == 1 else None
        if segs is None or not all(segs):
            prev_label, prev_end, chain = None, -2, []
            continue
        if chain and line_no == prev_end + 1 and (label == prev_label or not label):
            chain = chain + segs
            out.append(chain)
        else:
            chain = list(segs)
        prev_label = label or prev_label
        prev_end = line_no
    return [[g for g in c if g] for c in out if sum(1 for g in c if g) >= 2]


def _balance(seg: Seg) -> Seg:
    """Drop brackets that close nothing or are never closed ("72 million (246 - 174 = 72)")."""
    keep = [True] * len(seg)
    stack: list[int] = []
    for i, t in enumerate(seg):
        if t[0] == "(":
            stack.append(i)
        elif t[0] == ")":
            if stack:
                stack.pop()
            else:
                keep[i] = False
    for i in stack:
        keep[i] = False
    return [t for t, k in zip(seg, keep, strict=True) if k]


def _is_year(n: Num) -> bool:
    plain = not n.percent and n.raw[:1] not in "$€£¥"
    return plain and n.scale == 1.0 and n.unit == 1.0 and 1900 <= n.value <= 2100


def _eval(seg: Seg, scaled: bool, pct: bool) -> float | None:
    toks = _balance(seg)
    i = 0

    def atom() -> float | None:
        nonlocal i
        if i >= len(toks):
            return None
        k, v = toks[i][0], toks[i][1]
        if k == "op" and v == "-":
            i += 1
            a = atom()
            return -a if a is not None else None
        if k == "(":
            i += 1
            r = expr()
            if i < len(toks) and toks[i][0] == ")":
                i += 1
            return r
        if k == "num":
            i += 1
            x: float = v.value * (v.scale if scaled else 1.0)
            return x / 100 if pct and v.percent else x
        return None

    def term() -> float | None:
        nonlocal i
        a = atom()
        while a is not None and i < len(toks) and toks[i][0] == "op" and toks[i][1] in ("*", "/"):
            o = toks[i][1]
            i += 1
            b = atom()
            if b is None or (o == "/" and b == 0):
                return None
            a = a * b if o == "*" else a / b
        return a

    def expr() -> float | None:
        nonlocal i
        a = term()
        while a is not None and i < len(toks) and toks[i][0] == "op" and toks[i][1] in ("+", "-"):
            o = toks[i][1]
            i += 1
            b = term()
            if b is None:
                return None
            a = a + b if o == "+" else a - b
        return a

    r = expr()
    return r if i == len(toks) else None


def _close(e: float, n: Num, scaled: bool, slack: float) -> bool:
    v = n.value * (n.scale if scaled else 1.0)
    u = n.unit * (n.scale if scaled else 1.0)
    tol = max(u / 2, 1e-9 * abs(v), slack * abs(v)) * 1.0001  # rounded to the last digit written
    for x in (abs(e), abs(e) * 100 if n.percent else abs(e)):  # "= 40.6%" for a ratio of 0.406
        if abs(x - abs(v)) <= tol:
            return True
        # a share in "lenient" may also be cut off at the last digit written ("208.1 / 193.5 = 1.07"),
        # by at most 2%
        if slack and 0 <= x - abs(v) <= min(u, 0.02 * abs(v)) * 1.0001:
            return True
    # "$611,000" for amounts written in thousands: the result in full, its zeros the scale's
    whole = n.scale == 1.0 and n.unit == 1.0 and v != 0
    return whole and any(v % k == 0 and abs(abs(e) * k - abs(v)) <= k / 2 for k in (1e3, 1e6, 1e9))


def _single(seg: Seg) -> Num | None:
    seg = _balance(seg)
    while len(seg) >= 3 and seg[0][0] == "(" and seg[-1][0] == ")" and _depth_ok(seg[1:-1]):
        seg = seg[1:-1]  # "Average (8.87%)": a figure in brackets
    if len(seg) == 1 and seg[0][0] == "num":
        return seg[0][1]  # type: ignore[no-any-return]
    if len(seg) == 2 and seg[0][0] == "op" and seg[0][1] == "-" and seg[1][0] == "num":
        return seg[1][1]  # type: ignore[no-any-return]
    return None


def _depth_ok(seg: Seg) -> bool:
    """Whether brackets in `seg` close in order (so the brackets around it enclose all of it)."""
    depth = 0
    for t in seg:
        depth += 1 if t[0] == "(" else -1 if t[0] == ")" else 0
        if depth < 0:
            return False
    return depth == 0


def _evals(seg: Seg) -> list[float]:
    out = []
    for sc in (True, False):
        for pc in (False, True):
            e = _eval(seg, sc, pc)
            if e is not None:
                out.append(e)
    return out


def _usable(seg: Seg) -> bool:
    seg = _balance(seg)
    if not seg or (seg[0][0] == "op" and seg[0][1] != "-") or seg[-1][0] == "op":
        return False
    nums = [t[1] for t in seg if t[0] == "num"]
    if any(_ODD_COMMA.search(n.raw) for n in nums):
        return False
    return bool(nums) and not all(_is_year(n) for n in nums)


@dataclass(frozen=True)
class Worked:
    start: int  # the result, in the answer
    end: int
    operands: tuple[Num, ...]


@dataclass(frozen=True)
class Miscomputed:
    start: int  # the result, in the answer
    end: int
    expression: str  # as the answer writes it
    computed: str  # what it computes, in the result's terms


def worked(text: str, mode: Mode = "lenient") -> tuple[list[Worked], list[Miscomputed]]:
    """The results written arithmetic gives (with their operands), and the results it does not give."""
    good, bad, _ = read(text, mode)
    return good, bad


def read(text: str, mode: Mode = "lenient") -> tuple[list[Worked], list[Miscomputed], list[tuple[int, int]]]:
    """The results written arithmetic gives (with their operands), the results it does not give, and
    where numbers stand as operands (in a segment with an operator)."""
    good: list[Worked] = []
    bad: list[Miscomputed] = []
    operands: list[tuple[int, int]] = []
    chains = _chains(text)
    for chain in chains:
        for seg in chain:
            if any(t[0] == "op" for t in seg) and _single(seg) is None:
                operands += [(t[2], t[3]) for t in seg if t[0] == "num"]
    for chain in chains:
        for k in range(len(chain) - 1):
            a, b = chain[k], chain[k + 1]
            if not _usable(a) or not _usable(b):
                continue
            sa, sb = _single(a), _single(b)
            if sa is not None and sb is not None:
                continue
            if sa is not None and k + 2 < len(chain) and _gives(b, chain[k + 2], mode):
                # "28% of $21 billion = 0.28 x $21 billion = $5.88 billion": "$21 billion" ends a phrase
                continue
            if sa is None and sb is None:
                xs, ys = _evals(a), _evals(b)
                if any(abs(abs(x) - abs(y)) <= 5e-3 * max(abs(x), abs(y), 1e-9) for x in xs for y in ys):
                    continue  # "(a - b - c) / 3 = (3,484) / 3": equal, nothing to mark
                if b[0][0] != "num" or any(t[0] == "num" and t[1].value == b[0][1].value for t in a):
                    continue  # "$136104 / ($1244659 - ...) = $136104 / $1047764": an operand carried on
                # sloppy: "a + b + c = 53,866 / 3 = ...", the next step starting with this one's result;
                # "[374 / 3173] x 100 = 0.117 x 100": the same step after both, left out
                res, lhs = b[0][1], a
                if len(b) >= 3 and len(a) > len(b) - 1 and _same_tail(a, b[1:]):
                    lhs = a[: len(a) - (len(b) - 1)]
            elif sb is not None:
                res, lhs = sb, a
            else:
                assert sa is not None
                res, lhs = sa, b
            es = _evals(lhs)
            if not es:
                continue
            if any(_close(e, res, sc, _slack(lhs, res, mode)) for e in es for sc in (True, False)):
                if all(w.start != res.start for w in good):
                    good.append(Worked(res.start, res.end, tuple(t[1] for t in lhs if t[0] == "num")))
            elif all(m.start != res.start for m in bad):
                shown = _balance(lhs)
                expression = text[shown[0][2] : shown[-1][3]].strip(SPACE)
                bad.append(Miscomputed(res.start, res.end, expression, _computed(es, res)))
    return good, [m for m in bad if all(w.start != m.start for w in good)], operands


def _same_tail(a: Seg, tail: Seg) -> bool:
    """Whether `a` ends with the operators and numbers of `tail`."""
    end = a[len(a) - len(tail) :]
    return all(
        x[0] == y[0] and (x[1].value == y[1].value if x[0] == "num" else x[1] == y[1])
        for x, y in zip(end, tail, strict=True)
    )


def _slack(lhs: Seg, res: Num, mode: Mode) -> float:
    """A share (a quotient, or a percentage on either side) may be off by SLACK in "lenient"."""
    shares = res.percent or any(
        (t[0] == "op" and t[1] == "/") or (t[0] == "num" and t[1].percent) for t in lhs
    )
    return SLACK if shares and mode == "lenient" else 0.0


def _gives(lhs: Seg, rhs: Seg, mode: Mode) -> bool:
    """Whether expression `lhs` gives the single number `rhs`."""
    res = _single(rhs)
    if res is None or not _usable(lhs) or not _usable(rhs) or _single(lhs) is not None:
        return False
    return any(_close(e, res, sc, _slack(lhs, res, mode)) for e in _evals(lhs) for sc in (True, False))


def _computed(es: list[float], res: Num) -> str:
    """What the arithmetic computes, in the terms the result is written in ("$1267 million / 17%" is
    7,452.94 against "$7,494 million"): to two more decimals than the result shows, and at least four
    significant digits, at most six decimals."""
    best = None
    for e in es:
        for x in (e / res.scale, e, e * 100 if res.percent else e):
            if best is None or abs(abs(x) - abs(res.value)) < abs(abs(best) - abs(res.value)):
                best = x
    assert best is not None
    dec = len(_NOT_DIGIT.sub("", res.raw).partition(".")[2])
    whole, _, frac = f"{abs(best):.6f}".partition(".")
    lead = len(frac) - len(frac.lstrip("0"))
    places = max(dec + 2, 4 - len(whole) if whole != "0" else lead + 4)
    out = f"{best:,.{min(places, 6)}f}"
    if "." in out:
        out = out.rstrip("0").rstrip(".")
    return "0" if out == "-0" else out


def aggregate(v: float, u: float, stated: list[float]) -> bool:
    """A sum or mean of a run of values the answer states (in order) and are sourced, or the difference
    of two; rounded to the last digit written."""
    tol = max(u / 2, 1e-9 * v) * 1.0001
    n = len(stated)
    for i in range(n):
        acc = 0.0
        for j in range(i, min(n, i + 8)):
            acc += stated[j]
            k = j - i + 1
            if k >= 2 and (abs(acc - v) <= tol or abs(acc / k - v) <= tol):
                return True
        for j in range(i + 1, n):
            if abs(abs(stated[i] - stated[j]) - v) <= tol:
                return True
    return False


def describe(m: Miscomputed, literal: str) -> str:
    return f"text={literal}: {m.expression} = {m.computed}, not {literal}"


def same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
