"""Round 18 exam: binding on report prose and year tables it has never read (docs/loop/round-18-exam.md).

MultiHiertt (Zhao et al., ACL 2022; yilunzhao/MultiHiertt at revision f18473da, MIT, not gated) holds pages of
annual reports: paragraphs of the company's own prose and several HTML tables per page, most with year columns.
Its question-answer pairs are not used here. What is used is the prose: sentences a company wrote about its own
tables ("Total revenues declined to $2,275 million in 2007 from $2,839 million in 2006"). They are correct by
construction, or nearly, so they measure binding's false alarms without a label; and one number in each simple
sentence, moved to the same row's other-year cell, is the wrong-year pick binding exists to catch.

Splits: dev is MultiHiertt's train and dev files, held is its test file; no page is in both (by table hash). Its pages
come from the same FinTabNet reports as FinQA, so every sentence RAGBench's FinQA or TAT-QA documents hold is
left out (`--parse-only` prints how many). Held is read only with --held, once.

The replay is `ground(sentence, tables)`: the page's tables, one source each, in a format (`--fmt`):
- `json`: rows as a JSON list of lists, the one form binding reads at 9d162d0;
- `markdown`: a pipe table, the form most document parsers give a RAG pipeline;
- `html`: the page's own table markup.

Measures, per format:
- `prose_contradicted`: % of prose sentences (a year and another number in them) with a `contradicted` value;
  every one is a false alarm unless the report itself is wrong;
- `wrongyear_caught`: % of corrupted sentences whose moved number is `contradicted`;
- `wrongyear_originals`: % of the same sentences, uncorrupted, whose number is `contradicted`.

The corruptions are chosen by this file's own table reader, not figured's, so no version picks its own cases:
a sentence naming exactly one year Y, a number in it written once whose value is, in exactly one row of the
page's tables, the cell under Y; it is replaced by that row's cell under the nearest other year, in the
sentence's own format.

    .venv/bin/python -I benchmarks/multihiertt_suite.py --parse-only     # counts only, figured not imported
    .venv/bin/python -I benchmarks/multihiertt_suite.py --jobs 8         # dev, every format
    .venv/bin/python -I benchmarks/multihiertt_suite.py --fmt json --json PATH
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "multihiertt" / "raw"
RAGBENCH = HERE / "data" / "ragbench"
FILES = {"dev": ("train.json", "dev.json"), "held": ("test.json",)}
FORMATS = ("json", "markdown", "html")

_YEAR = re.compile(r"(?<![0-9$.,])((?:19|20)[0-9][0-9])(?![0-9]|,[0-9]{3})")
_NUM = re.compile(r"\$?[ ]?\(?(?<![0-9.,])[0-9][0-9,]*(?:\.[0-9]+)?(?![0-9])")
_SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z(])")
_HEAD_YEAR = re.compile(r"^(?:.{0,30}[^0-9])?((?:19|20)[0-9][0-9])\s*$")


class _Table(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self.cell is not None:
            if not self.rows:
                self.rows.append([])
            self.rows[-1].append(" ".join("".join(self.cell).split()))
            self.cell = None

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)


def table_rows(markup: str) -> list[list[str]]:
    p = _Table()
    p.feed(markup)
    return [r for r in p.rows if any(c for c in r)]


def _key(s: str) -> str:
    return re.sub(r"\W+", "", s.lower())[:80]


@functools.cache
def _ragbench_sentences() -> frozenset[str]:
    out = set()
    for name in ("finqa", "tatqa"):
        for split in ("train", "validation", "test"):
            path = RAGBENCH / f"{name}-{split}.jsonl"
            if not path.exists():
                continue
            for line in path.open():
                for doc in json.loads(line)["documents"]:
                    for s in re.split(r"(?<=[.])\s+", doc):
                        k = _key(s)
                        if len(k) > 60:
                            out.add(k)
    return frozenset(out)


@functools.cache
def documents(which: str) -> list[dict[str, Any]]:
    """One record per page (MultiHiertt repeats a page for each question on it)."""
    seen: dict[str, dict[str, Any]] = {}
    for r in (r for f in FILES[which] for r in json.loads((DATA / f).read_text())):
        k = hashlib.sha256("".join(r["tables"]).encode()).hexdigest()[:16]
        if k not in seen:
            seen[k] = {"doc": k, "paragraphs": r["paragraphs"], "markup": r["tables"]}
    if which == "held":  # two pages of the test file are also in train or dev: left out of held
        dev = {d["doc"] for d in documents("dev")}
        return [seen[k] for k in sorted(seen) if k not in dev]
    return [seen[k] for k in sorted(seen)]


_MONTH = re.compile(
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ ]*$|(?:note|notes|item|section|and)[ ]*$",
    re.I,
)


def _amount(s: str, m: re.Match[str]) -> bool:
    """A number that is an amount: not a year, a day of a date, a note's number or a share."""
    lit = m.group(0).rstrip(",.")
    bare = lit.strip("$ (")
    if _YEAR.fullmatch(bare) or _MONTH.search(s[max(0, m.start() - 12) : m.start()]):
        return False
    return not re.match(r"[ ]?(?:%|percent|basis)", s[m.start() + len(lit) :])


def _value(lit: str) -> float | None:
    s = re.sub(r"[^0-9.]", "", lit)
    try:
        return float(s)
    except ValueError:
        return None


def _year_columns(rows: list[list[str]]) -> dict[int, int]:
    cols: dict[int, int] = {}
    for r in rows[:4]:
        ys = {j: int(m.group(1)) for j, c in enumerate(r) if j and (m := _HEAD_YEAR.match(html.unescape(c)))}
        if len(set(ys.values())) >= 2:
            for j, y in ys.items():
                cols.setdefault(j, y)
    return cols if len(set(cols.values())) >= 2 else {}


def _fmt_like(lit: str, v: float) -> str:
    body = re.search(r"[0-9][0-9,]*(?:\.[0-9]+)?", lit)
    assert body
    b = body.group(0)
    dec = len(b.split(".")[1]) if "." in b else 0
    txt = f"{v:,.{dec}f}" if "," in b or (v >= 1000 and "," in lit) else f"{v:.{dec}f}"
    return lit[: body.start()] + txt + lit[body.end() :]


@functools.cache
def units(which: str) -> list[dict[str, Any]]:
    """Fresh prose sentences with a year and another number, and the wrong-year corruption of each simple one."""
    seen = _ragbench_sentences()
    out = []
    for d in documents(which):
        tabs = [table_rows(t) for t in d["markup"]]
        cols = [_year_columns(t) for t in tabs]
        n = 0
        for p in d["paragraphs"]:
            if p.startswith("## Table"):
                continue
            for s in _SENT.split(p):
                s = s.strip()
                if len(s) < 20 or len(s) > 600 or _key(s) in seen:
                    continue
                years = {int(m.group(1)) for m in _YEAR.finditer(s)}
                nums = [m for m in _NUM.finditer(s) if _amount(s, m)]
                if not years or not nums:
                    continue
                u: dict[str, Any] = {"doc": d["doc"], "i": n, "text": s}
                n += 1
                if len(years) == 1:
                    u["case"] = _corrupt(s, years.pop(), nums, tabs, cols)
                out.append(u)
    return out


def _corrupt(
    s: str, y: int, nums: list[re.Match[str]], tabs: list[list[list[str]]], cols: list[dict[int, int]]
) -> dict[str, Any] | None:
    for m in nums:
        lit = m.group(0).strip().rstrip(",.")
        v = _value(lit)
        if v is None or v < 10 or s.count(lit) != 1:
            continue
        hits = []
        for t, (rows, c) in enumerate(zip(tabs, cols, strict=True)):
            for i, r in enumerate(rows[1:], 1):
                for j, yy in c.items():
                    if yy == y and j < len(r) and _value(r[j]) == v and re.search(r"[0-9]", r[j]):
                        hits.append((t, i))
        if len(hits) != 1:
            continue
        t, i = hits[0]
        others = sorted(
            ((abs(yy - y), yy, j) for j, yy in cols[t].items() if yy != y and j < len(tabs[t][i])),
        )
        for _, yy, j in others:
            w = _value(tabs[t][i][j])
            if w is None or w == v or not re.search(r"[0-9]", tabs[t][i][j]):
                continue
            new = _fmt_like(lit, w)
            at = s.index(lit)
            return {
                "value": lit,
                "wrong": new,
                "year": y,
                "other": yy,
                "start": at,
                "bad": s[:at] + new + s[at + len(lit) :],
            }
    return None


def _markdown(rows: list[list[str]]) -> str:
    w = max(len(r) for r in rows)
    lines = []
    for k, r in enumerate(rows):
        cells = [html.unescape(c).replace("|", "/") for c in r] + [""] * (w - len(r))
        lines.append("| " + " | ".join(cells) + " |")
        if k == 0:
            lines.append("|" + "---|" * w)
    return "\n".join(lines)


@functools.cache
def _sources(which: str, doc: str, fmt: str) -> tuple[str, ...]:
    d = next(x for x in documents(which) if x["doc"] == doc)
    if fmt == "html":
        return tuple(d["markup"])
    rows = [table_rows(t) for t in d["markup"]]
    if fmt == "json":
        return tuple(json.dumps([[html.unescape(c) for c in r] for r in t]) for t in rows if t)
    return tuple(_markdown(t) for t in rows if t)


def _contradicted_at(report: Any, start: int | None = None) -> bool:
    for c in report.citations():
        if c["status"] != "contradicted":
            continue
        if start is None or ("start" in c and c["start"] <= start < c["end"] + 1):
            return True
    return False


def replay(u: dict[str, Any], which: str, fmt: str, ground: Any = None) -> dict[str, Any]:
    if ground is None:
        from figured import ground
    src = list(_sources(which, u["doc"], fmt))
    rep = ground(u["text"], src)
    out = {"contradicted": _contradicted_at(rep)}
    case = u.get("case")
    if case:
        out["orig"] = _contradicted_at(ground(u["text"], src), case["start"])
        out["caught"] = _contradicted_at(ground(case["bad"], src), case["start"])
    return out


def summarize(us: list[dict[str, Any]], outs: list[dict[str, Any]]) -> dict[str, Any]:
    cases = [o for u, o in zip(us, outs, strict=True) if u.get("case")]
    pct = lambda a, b: round(100 * a / b, 2) if b else 0.0  # noqa: E731
    return {
        "prose": len(outs),
        "prose_contradicted": pct(sum(o["contradicted"] for o in outs), len(outs)),
        "wrongyear_cases": len(cases),
        "wrongyear_caught": pct(sum(o["caught"] for o in cases), len(cases)),
        "wrongyear_originals": pct(sum(o["orig"] for o in cases), len(cases)),
        "substring_baseline_caught": 0.0,  # the moved number is a cell of the sources, so a substring check passes it
    }


def _work(which: str, fmt: str, u: dict[str, Any]) -> dict[str, Any]:
    return replay(u, which, fmt)


def score(which: str = "dev", fmt: str = "json", ground: Any = None, jobs: int = 1) -> dict[str, Any]:
    us = units(which)
    if ground is None and jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as pool:
            outs = pool.map(functools.partial(_work, which, fmt), us, chunksize=32)
    else:
        outs = [replay(u, which, fmt, ground) for u in us]
    return {"split": which, "format": fmt, **summarize(us, outs)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--held", action="store_true", help="MultiHiertt's test file: read once, at the round's end"
    )
    ap.add_argument("--fmt", choices=FORMATS)
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.parse_only:
        us = units(which)
        print(
            json.dumps(
                {
                    "documents": len(documents(which)),
                    "prose": len(us),
                    "cases": sum(1 for u in us if u.get("case")),
                    "ragbench_sentences_left_out": len(_ragbench_sentences()) > 0,
                },
                indent=1,
            )
        )
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = [score(which, f, jobs=a.jobs) for f in ([a.fmt] if a.fmt else FORMATS)]
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
