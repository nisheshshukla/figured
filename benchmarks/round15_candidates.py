"""Round 15 candidates, prototyped in-process (docs/loop/round-15-review.md, section 4). Changes nothing on disk.

Each candidate wraps figured at run time, so the suites' own scorers measure it:

- `scale`: an amount written with a scale word ("$36,197 million", "$1,250,000") is found where a source
  writes its digits without the scale ("36197", "1,250") and that source states the scale ("in
  millions", "(Dollars in thousands)", "€m"). Only the lenient matcher (never a source rule).
- `forward`: a value an answer computes in arithmetic written out later ("the average is $34.6 ...
  $69.2 / 2 = $34.6") counts for its earlier mentions too.
- `percent`: percentages are checked in answers (today they are skipped): found when the sources write
  the same percentage, or when it is the ratio or the change between two numbers that one table row or
  column of a source holds, or that the answer states and are themselves sourced; to the precision written.

    .venv/bin/python -I benchmarks/round15_candidates.py ragbench --candidate scale,forward
    .venv/bin/python -I benchmarks/round15_candidates.py ragtruth --candidate scale
    .venv/bin/python -I benchmarks/round15_candidates.py corrupt --candidate scale,forward,percent
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import figured  # noqa: E402
import figured.grounding as G  # noqa: E402
from figured.agents import store as S  # noqa: E402
from figured.agents.monitor import ValueCheck  # noqa: E402
from figured.extract import extract_numbers  # noqa: E402

_CUES = {
    1e3: re.compile(r"thousand|\b000s\b|'000|\(000\)|[$€£] ?000|in 000"),
    1e6: re.compile(r"million|\bmn\b|\$ ?m\b|€ ?m\b|£ ?m\b|\bmm\b|in m\b"),
    1e9: re.compile(r"billion|\bbn\b|\$ ?b\b|€ ?bn?\b"),
}
_ORIG_FIND_NUMBER = S.SourceStore._find_number
SCALE_MODE = "same"
CANDS: set[str] = set()
LENIENT = 0.0  # relative slack for arithmetic an answer works out ("lenient": 0.5%)
_ORIG_GROUND = G.ground


def _scaled_find_number(self, value, allowed, strict, unit=0.0, money=False):  # type: ignore[no-untyped-def]
    hit = _ORIG_FIND_NUMBER(self, value, allowed, strict, unit, money)
    if hit is not None or strict:
        return hit
    a = abs(value)
    for d, cue in _CUES.items():
        if a < d * 0.01:
            break
        cued = [s for s in self.sources if not s.tainted and s.kind != "derived" and cue.search(s.low)]
        if not cued:
            continue
        h = _ORIG_FIND_NUMBER(self, value / d, allowed, strict, unit / d if unit else 0.0, money)
        # SCALE_MODE "same": the digits stand in a source that states the scale; "any": some source
        # (or the question) states it, and a sum or difference of the digits counts too
        if h is not None and (
            SCALE_MODE == "any"
            or (SCALE_MODE == "anyexact" and h.how == "exact")
            or (h.how == "exact" and h.source in cued)
        ):
            return S.Hit(h.source, h.how, f"{value / d:g} with the scale a source states", h.value)
    return None


def _forward(rep: Any) -> Any:
    sourced_text = {}
    for c in rep.checks:
        if c.kind == "number" and c.status == "sourced" and (c.source or "") in ("text", "derived"):
            sourced_text[_val(c)] = c
    for i, c in enumerate(rep.checks):
        if c.kind == "number" and c.status != "sourced" and _val(c) in sourced_text:
            src = sourced_text[_val(c)]
            rep.checks[i] = ValueCheck(c.step, c.where, c.value, c.kind, "sourced", src.source, "forward")
    return rep


def _val(c: Any) -> float | None:
    figs = extract_numbers(str(c.value))
    return round(abs(figs[0].value), 6) if figs else None


_ROW = re.compile(r"\[(?:\s*\"[^\"\]]*\"\s*,?)+\]")


def _pairs_pool(sources: list[str]) -> list[list[float]]:
    """Groups of numbers that sit together: each table row and column (JSON row lists), each sentence."""
    groups: list[list[float]] = []
    for s in sources:
        if not isinstance(s, str):
            s = json.dumps(s)
        rows = []
        for m in _ROW.finditer(s):
            try:
                cells = json.loads(m.group(0))
            except ValueError:
                continue
            rows.append([[f.value for f in extract_numbers(str(c))[:1]] for c in cells])
        for r in rows:
            groups.append([v[0] for v in r if v])
        width = max((len(r) for r in rows), default=0)
        for j in range(width):
            groups.append([r[j][0] for r in rows if j < len(r) and r[j]])
        for sent in re.split(r"(?<=[.;])\s+", s):
            nums = [f.value for f in extract_numbers(sent) if not f.is_percent]
            if 2 <= len(nums) <= 12:
                groups.append(nums)
    return groups


def _derives(p: float, unit: float, group: list[float]) -> bool:
    tol = max(unit, 1e-9)
    for i, a in enumerate(group):
        for j, b in enumerate(group):
            if i == j or not b:
                continue
            for c in (100 * a / b, 100 * (a - b) / b):
                if abs(abs(c) - p) <= tol:
                    return True
    return False


_PER_CENT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|per ?cent\b|percent\b)", re.I)


def _percent(rep: Any, answer: str, sources: list[Any]) -> Any:
    """Add a check for each percentage the answer states."""
    src_text = [s if isinstance(s, str) else json.dumps(s) for s in sources]
    src_pcts = [float(m.group(1)) for s in src_text for m in _PER_CENT.finditer(s)]
    groups = _pairs_pool(src_text)
    stated = [abs(f.value) for f in extract_numbers(answer) if not f.is_percent]
    sourced_vals = {_val(c) for c in rep.checks if c.kind == "number" and c.status == "sourced"}
    answer_group = [v for v in stated if round(v, 6) in sourced_vals]
    good, _ = worked(answer)
    figs = extract_numbers(answer)
    ans_pcts = [abs(f.value) for f in figs if f.is_percent]
    pct_pool = [q for q in src_pcts] + [q for q in ans_pcts if any(abs(q - x) < 1e-9 for x in src_pcts)]
    for f in figs:
        if not f.is_percent:
            continue
        p, unit = abs(f.value), (f.unit or 1.0)
        tol = max(unit / 2, LENIENT * p) + 1e-9
        ok = any(abs(abs(q) - p) <= tol for q in src_pcts)
        ok = ok or any(f.start < e and s0 < f.end for s0, e in good)  # arithmetic written out gives it
        # percentage points between two stated percentages, or their mean
        ok = ok or any(
            abs(abs(a - b) - p) <= tol or abs((a + b) / 2 - p) <= tol
            for i, a in enumerate(pct_pool)
            for b in pct_pool[i + 1 :]
        )
        ok = ok or _derives(p, tol, answer_group) or any(_derives(p, tol, g) for g in groups)
        rep.checks.append(
            ValueCheck(
                0, "text", f.literal, "number", "sourced" if ok else "unsourced", "derived" if ok else None
            )
        )
    return rep


def _exprs(vals: list[float]) -> list[float]:
    out = []
    for i, a in enumerate(vals):
        out.append(a * 100)
        for b in vals[i + 1 :]:
            if b:
                out += [100 * a / b, 100 * (a - b) / b, abs(100 * (b - a) / a) if a else 0, a * b]
    return [abs(x) for x in out]


# --- arithmetic written out, and aggregates of the values an answer states -------------------------------

_TOK = re.compile(
    r"(?P<num>[$€£¥]\s?\((?P<neg>\d[\d,]*(?:\.\d+)?)\)|[$€£¥]?\s?\d[\d,]*(?:\.\d+)?)"
    r"(?:\s?(?P<scale>million|billion|thousand|bn|mn|m|k)\b)?(?P<pct>\s?%)?"
    r"|(?P<op>[-−+*/×÷x])|(?P<lp>[(\[])|(?P<rp>[)\]])|(?P<eq>=|≈)|(?P<ws>[ \t]+)"
)
_SCALE = {"million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3, "k": 1e3}


def _runs(text: str, base: int = 0) -> list[list[list[tuple[str, Any]]]]:
    """Runs of numbers, operators, brackets and "=" with nothing else between them, cut at "="."""
    out, cur, seg, pos = [], [], [], 0
    for m in _TOK.finditer(text):
        if m.start() != pos:  # something else between tokens ends the run
            if seg or cur:
                out.append([*cur, seg])
            cur, seg = [], []
        pos = m.end()
        if m.group("ws"):
            continue
        if m.group("num"):
            raw = m.group("neg") or m.group("num")
            digits = re.sub(r"[^\d.]", "", raw)
            try:
                v = float(digits)
            except ValueError:
                continue
            if m.group("neg"):
                v = -v
            dec = len(digits.split(".")[1]) if "." in digits else 0
            sc = _SCALE.get((m.group("scale") or "").lower(), 1.0)
            seg.append(
                ("num", (v, sc, 10.0**-dec, base + m.start(), base + m.end(), bool(m.group("pct")), raw))
            )
        elif m.group("op"):
            o = {"×": "*", "x": "*", "÷": "/", "−": "-"}.get(m.group("op"), m.group("op"))
            seg.append(("op", o))
        elif m.group("lp"):
            if seg and seg[-1][0] == "num" and not cur:
                # "an increase of $1,149 thousand ($96,037 thousand - ...)": the figure before a bracket is
                # a statement; the bracket holds the arithmetic
                seg = []
            seg.append(("(", None))
        elif m.group("rp"):
            seg.append((")", None))
        elif m.group("eq"):
            cur.append(seg)
            seg = []
    if seg or cur:
        out.append([*cur, seg])
    return out


_LINE = re.compile(r"^[ \t]*(?:[-*•][ \t]+)?([A-Za-z][^=\n]{0,80}?)?[ \t]*[=≈][ \t]*(.+?)[ \t]*$", re.M)


def _chains(text: str) -> list[list[list[tuple[str, Any]]]]:
    out = [c for c in _runs(text) if sum(1 for g in c if g) >= 2]
    # a derivation written one line at a time: "Percentage Change = (4 / 14) * 100%" then
    # "Percentage Change = 0.2857 * 100%": consecutive lines with the same label (or none) are one chain
    prev_label, prev_end, chain = None, -2, []
    for m in _LINE.finditer(text):
        label = (m.group(1) or "").strip().lower()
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


def _balance(seg: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """Drop brackets that close nothing or are never closed ("72 million (246 - 174 = 72)")."""
    keep, stack = [True] * len(seg), []
    for i, (k, _) in enumerate(seg):
        if k == "(":
            stack.append(i)
        elif k == ")":
            if stack:
                stack.pop()
            else:
                keep[i] = False
    for i in stack:
        keep[i] = False
    return [t for t, k in zip(seg, keep, strict=True) if k]


def _is_year(n: Any) -> bool:
    return n[1] == 1.0 and n[2] == 1.0 and 1900 <= n[0] <= 2100 and not n[5] and not re.match(r"[$€£¥]", n[6])


def _eval(seg: list[tuple[str, Any]], scaled: bool, pct: bool = False) -> float | None:
    toks = _balance(seg)
    i = 0

    def atom() -> float | None:
        nonlocal i
        if i >= len(toks):
            return None
        k, v = toks[i]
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
            x = v[0] * (v[1] if scaled else 1.0)
            return x / 100 if pct and v[5] else x
        return None

    def term() -> float | None:
        nonlocal i
        a = atom()
        while a is not None and i < len(toks) and toks[i][0] == "op" and toks[i][1] in "*/":
            o = toks[i][1]
            i += 1
            b = atom()
            if b is None:
                return None
            if o == "/" and b == 0:
                return None
            a = a * b if o == "*" else a / b
        return a

    def expr() -> float | None:
        nonlocal i
        a = term()
        while a is not None and i < len(toks) and toks[i][0] == "op" and toks[i][1] in "+-":
            o = toks[i][1]
            i += 1
            b = term()
            if b is None:
                return None
            a = a + b if o == "+" else a - b
        return a

    r = expr()
    return r if i == len(toks) else None


def _close(e: float, n: Any, scaled: bool, divides: bool = True) -> bool:
    v = n[0] * (n[1] if scaled else 1.0)
    u = n[2] * (n[1] if scaled else 1.0)
    slack = LENIENT if (divides or "lenient" in CANDS) else 0.0
    tol = max(u / 2, 1e-9 * abs(v), slack * abs(v)) * 1.0001  # rounded to the last digit written
    if abs(abs(e) - abs(v)) <= tol:
        return True
    return bool(n[5]) and abs(abs(e) * 100 - abs(v)) <= tol  # "= 40.6%" for a ratio of 0.406


def _single(seg: list[tuple[str, Any]]) -> Any:
    seg = _balance(seg)
    if len(seg) == 1 and seg[0][0] == "num":
        return seg[0][1]
    if len(seg) == 2 and seg[0] == ("op", "-") and seg[1][0] == "num":
        return seg[1][1]
    return None


def _evals(seg: list[tuple[str, Any]]) -> list[float]:
    out = []
    for sc in (True, False):
        for pc in (False, True):
            e = _eval(seg, sc, pc)
            if e is not None:
                out.append(e)
    return out


def _usable(seg: list[tuple[str, Any]]) -> bool:
    seg = _balance(seg)
    if not seg or (seg[0][0] == "op" and seg[0][1] != "-") or seg[-1][0] == "op":
        return False
    nums = [v for k, v in seg if k == "num"]
    return bool(nums) and not all(_is_year(n) for n in nums)


def worked(text: str) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """Positions of numbers that written arithmetic gives correctly, and of those it gives wrongly."""
    good, bad = set(), set()
    for chain in _chains(text):
        for a, b in itertools.pairwise(chain):
            if not _usable(a) or not _usable(b):
                continue
            sa, sb = _single(a), _single(b)
            if sa is not None and sb is not None:
                continue
            if sa is None and sb is None:
                xs, ys = _evals(a), _evals(b)
                if any(abs(abs(x) - abs(y)) <= 5e-3 * max(abs(x), abs(y), 1e-9) for x in xs for y in ys):
                    continue  # "(a - b - c) / 3 = (3,484) / 3": equal, nothing to mark
                if b[0][0] == "num":
                    res, lhs = b[0][1], a  # sloppy: "a + b + c = 53,866 / 3 = ..."
                else:
                    continue
            elif sb is not None:
                res, lhs = sb, a
            else:
                res, lhs = sa, b
            es = _evals(lhs)
            if not es:
                continue
            divides = any(k == "op" and v == "/" for k, v in lhs) or bool(res[5])
            ok = any(_close(e, res, sc, divides) for e in es for sc in (True, False))
            (good if ok else bad).add((res[3], res[4]))
    return good, bad - good


def _operand_spans(text: str) -> list[tuple[int, int]]:
    """Where numbers stand as operands of written arithmetic (in a segment with an operator)."""
    out = []
    for chain in _chains(text):
        for seg in chain:
            if any(k == "op" for k, _ in seg) and _single(seg) is None:
                out += [(v[3], v[4]) for k, v in seg if k == "num"]
    return out


def _arith(rep: Any, answer: str) -> Any:
    good, wrong = worked(answer)
    if "wrongarith" in CANDS:
        # a result its own written arithmetic does not give is a finding, whatever its kind or size
        # ("= 0.327", "= 32.7%" are not checked as values today)
        for s0, e0 in sorted(wrong):
            lit = answer[s0:e0].strip()
            rep.checks.append(ValueCheck(0, "text", lit, "number", "unsourced", None, "arithmetic"))
    good_vals = set()
    for s0, e0 in good:
        figs = extract_numbers(answer[s0:e0])
        if figs:
            good_vals.add(round(abs(figs[0].value), 4))
            good_vals.add(round(abs(float(re.sub(r"[^\d.]", "", answer[s0:e0]) or 0)), 4))
    operands = _operand_spans(answer)
    figs_all = [f for f in extract_numbers(answer) if not f.is_percent]
    # the pool: values found in a source as written, not worked out in the answer
    srcd = {
        round(_val(c) or 0, 4)
        for c in rep.checks
        if c.kind == "number"
        and c.status == "sourced"
        and not (c.how or "").startswith("derived")
        and c.source not in ("text", "derived")
    }
    stated = [abs(f.value) for f in figs_all if round(abs(f.value), 4) in srcd]
    for i, c in enumerate(rep.checks):
        if c.kind != "number" or c.status == "sourced":
            continue
        figs = extract_numbers(str(c.value))
        if not figs:
            continue
        f = figs[0]
        v, u = abs(f.value), (f.unit or 1.0)
        ok = round(v, 4) in good_vals
        if not ok:
            # a value written as an operand of arithmetic must come from a source, not from other arithmetic
            places = [g for g in figs_all if round(abs(g.value), 4) == round(v, 4)]
            is_operand = any(any(g.start < e and s < g.end for s, e in operands) for g in places)
            ok = not is_operand and _aggregate(v, u, stated)
        if ok:
            rep.checks[i] = ValueCheck(c.step, c.where, c.value, c.kind, "sourced", "text", "worked")
    return rep


def _aggregate(v: float, u: float, stated: list[float]) -> bool:
    """A sum or mean of a run of values the answer states (in order) and are sourced, or the difference
    of two; rounded to the last digit written."""
    tol = max(u / 2, 1e-9 * v, LENIENT * v) * 1.0001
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


def uninstall() -> None:
    S.SourceStore._find_number = _ORIG_FIND_NUMBER  # type: ignore[method-assign]
    G.ground = _ORIG_GROUND
    figured.ground = _ORIG_GROUND


def install(cands: set[str]) -> None:
    global SCALE_MODE, LENIENT, CANDS
    CANDS = set(cands)
    SCALE_MODE = "same"
    LENIENT = 0.005 if ("lenient" in cands or "divlenient" in cands) else 0.0
    if "scale_any" in cands:
        SCALE_MODE = "any"
        cands.add("scale")
    if "scale_anyexact" in cands:
        SCALE_MODE = "anyexact"
        cands.add("scale")
    if "scale" in cands:
        S.SourceStore._find_number = _scaled_find_number  # type: ignore[method-assign]

    def ground(answer, sources=None, **kw):  # type: ignore[no-untyped-def]
        rep = _ORIG_GROUND(answer, sources, **kw)
        if "forward" in cands:
            rep = _forward(rep)
        if "arith" in cands:
            rep = _arith(rep, answer)
        if "percent" in cands:
            rep = _percent(rep, answer, sources if isinstance(sources, list) else [sources])
        return rep

    G.ground = ground
    figured.ground = ground


def corrupt(cands: set[str], seed: int = 15, n: int = 2000) -> dict[str, Any]:
    """On supported RAGBench dev answers that both the baseline and the candidate pass, for each number both
    find in a source, write it 7% off or with two adjacent digits swapped, and count how often the answer
    is then flagged, under each. Same cases for both, so the two rates compare."""
    import ragbench_suite as rb

    rng = random.Random(seed)
    recs = [r for r in rb.records("dev") if r["supported"]]
    rng.shuffle(recs)
    cases = []
    for r in recs[:n]:
        uninstall()
        b = _ORIG_GROUND(r["response"], r["sources"], question=r["question"])
        install(set(cands))
        c = G.ground(r["response"], r["sources"], question=r["question"])
        if not (b.ok and c.ok):
            continue
        lits = {str(x.value) for x in b.checks if x.kind == "number" and x.status == "sourced"}
        lits &= {str(x.value) for x in c.checks if x.kind == "number" and x.status == "sourced"}
        for lit in sorted(lits):
            if lit not in r["response"]:
                continue
            for how in ("7", "swap"):
                bad = _corrupt_literal(lit, how, rng)
                if bad is not None:
                    cases.append((r, lit, bad, how))
    out: dict[str, Any] = {}
    for name in ("baseline", "candidate"):
        uninstall()
        if name == "candidate":
            install(set(cands))
        g = G.ground
        hit = {"7": [0, 0], "swap": [0, 0]}
        for r, lit, bad, how in cases:
            rep = g(r["response"].replace(lit, bad), r["sources"], question=r["question"])
            hit[how][1] += 1
            hit[how][0] += not rep.ok
        out[name] = {k: {"caught": round(100 * a / b, 2) if b else None, "n": b} for k, (a, b) in hit.items()}
    return out


def _corrupt_literal(lit: str, how: str, rng: random.Random) -> str | None:
    m = re.search(r"[0-9][0-9,]*(?:\.[0-9]+)?", lit)
    if not m:
        return None
    body = m.group(0)
    digits = body.replace(",", "")
    if how == "7":
        dec = len(digits.split(".")[1]) if "." in digits else 0
        v = float(digits) * (1.07 if rng.random() < 0.5 else 0.93)
        new = f"{v:,.{dec}f}" if "," in body else f"{v:.{dec}f}"
    else:
        pos = [
            i
            for i in range(len(body) - 1)
            if body[i].isdigit() and body[i + 1].isdigit() and body[i] != body[i + 1]
        ]
        if not pos:
            return None
        i = rng.choice(pos)
        new = body[:i] + body[i + 1] + body[i] + body[i + 2 :]
    if new == body:
        return None
    return lit[: m.start()] + new + lit[m.end() :]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("suite", choices=["ragbench", "ragtruth", "corrupt", "tau2"])
    ap.add_argument("--candidate", default="")
    a = ap.parse_args()
    cands = {c for c in a.candidate.split(",") if c}
    install(cands)
    if a.suite == "ragbench":
        import ragbench_suite as rb

        print(json.dumps(rb.score("dev", G.ground), indent=1))
    elif a.suite == "ragtruth":
        import ragtruth_suite as rt

        rt_ground = G.ground
        figured.ground = rt_ground
        print(json.dumps(rt.score("dev"), indent=1))
    elif a.suite == "corrupt":
        print(json.dumps(corrupt(cands), indent=1))
    elif a.suite == "tau2":
        import scorecard

        print(json.dumps(scorecard.ground_tau2(), indent=1))


if __name__ == "__main__":
    main()
