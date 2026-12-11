"""Round 18 exam, part 2: `ground` on structured extraction (docs/loop/round-18-exam.md).

ExtractBench (LlamaIndex, 2026; llamaindex/ExtractBench at revision 1a4a8f34, Apache-2.0, not gated) pairs real
business documents (tax forms, filings, invoices, valuations) with a schema and the expected JSON. Only its
`short` split is used, and only documents with a text layer and no perception tag (no rotated, scanned or
handwritten pages): 112 of 252. Text is taken from the PDFs once with pypdf 7.3.1 in a separate environment,
into `benchmarks/data/extractbench/text/short_text.json`.

The expected JSON is correct by construction, so it measures false alarms without a label. Each scalar of it is
also corrupted once, by this file's own rule (not figured's), into what an extractor gets wrong:
- a number: one digit changed (the middle digit, plus one, mod ten);
- a string: the same field's value from another document of the same schema (a value from the wrong record).

Measures (per scalar leaf; nulls and booleans are skipped, being blanks and checkboxes, not values):
- `gold_flagged`: % of expected leaves flagged;
- `corrupt_caught`: % of corrupted leaves flagged;
- the same two for a substring check (the value, or the number without thousands commas, as text in the document).

Splits: dev when the first byte of sha256(id) is even, held when odd. Held is read only with --held, once.

    .venv/bin/python -I benchmarks/extractbench_suite.py --parse-only
    .venv/bin/python -I benchmarks/extractbench_suite.py --jobs 12
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "extractbench"


def half(doc_id: str) -> str:
    return "dev" if hashlib.sha256(doc_id.encode()).digest()[0] % 2 == 0 else "held"


@functools.cache
def records(which: str) -> list[dict[str, Any]]:
    text = json.loads((DATA / "text" / "short_text.json").read_text())
    out = []
    for line in (DATA / "raw" / "short.jsonl").open():
        r = json.loads(line)
        if any(t.startswith("perception:") for t in r["tags"]) or half(r["id"]) != which:
            continue
        pages = text.get(r["pdf"]) or []
        doc = "\n".join(pages)
        if len(doc) < 500:
            continue
        schema = json.loads(r["data_schema"]).get("title", "")
        out.append(
            {"id": r["id"], "schema": schema, "text": doc, "expected": json.loads(r["expected_output"])}
        )
    return out


def leaves(obj: Any, path: str = "") -> list[tuple[str, Any]]:
    if isinstance(obj, dict):
        return [x for k, v in obj.items() for x in leaves(v, f"{path}.{k}" if path else k)]
    if isinstance(obj, list):
        return [x for i, v in enumerate(obj) for x in leaves(v, f"{path}[{i}]")]
    if obj is None or isinstance(obj, bool) or (isinstance(obj, str) and not obj.strip()):
        return []
    return [(path, obj)]


def _field(path: str) -> str:
    return re.sub(r"\[[0-9]+\]", "[]", path)


def _digit(v: int | float) -> int | float | None:
    s = repr(v) if isinstance(v, float) else str(v)
    idx = [i for i, ch in enumerate(s) if ch.isdigit()]
    if not idx:
        return None
    i = idx[len(idx) // 2]
    t = s[:i] + str((int(s[i]) + 1) % 10) + s[i + 1 :]
    try:
        return type(v)(float(t)) if isinstance(v, float) else int(t)
    except ValueError:
        return None


@functools.cache
def units(which: str) -> list[dict[str, Any]]:
    recs = records(which)
    by_field: dict[tuple[str, str], list[str]] = {}
    for r in recs:
        for p, v in leaves(r["expected"]):
            if isinstance(v, str):
                by_field.setdefault((r["schema"], _field(p)), []).append(v)
    out = []
    for r in recs:
        for p, v in leaves(r["expected"]):
            if isinstance(v, str):
                pool = sorted({w for w in by_field[(r["schema"], _field(p))] if w.lower() != v.lower()})
                h = int(hashlib.sha256(f"{r['id']}|{p}".encode()).hexdigest(), 16)
                bad = pool[h % len(pool)] if pool else None
                if bad is not None and bad.lower() in r["text"].lower():
                    bad = None  # the other record's value is in this document too: not a wrong value here
            else:
                bad = _digit(v)
            out.append({"id": r["id"], "path": p, "value": v, "bad": bad})
    return out


def _text(which: str, doc_id: str) -> str:
    return next(r["text"] for r in records(which) if r["id"] == doc_id)


def substring(value: Any, text: str) -> bool:
    """The trivial baseline: the value as text in the document (numbers also without thousands commas)."""
    low = text.lower()
    s = str(value).lower()
    if s in low:
        return True
    if isinstance(value, int | float):
        plain = re.sub(r"(?<=[0-9]),(?=[0-9]{3})", "", low)
        return s in plain or (isinstance(value, float) and value.is_integer() and str(int(value)) in plain)
    return False


def head_leaf(value: Any, text: str, path: str, ground: Any) -> bool:
    """What figured at 9d162d0 gives a user who grounds the extraction as text: `ground` on "field: value"."""
    rep = ground(f"{path.rsplit('.', 1)[-1]}: {value}", [text])
    return not rep.ok


def api_leaf(value: Any, text: str, path: str, ground: Any) -> bool:
    """`ground` on the extraction as JSON (round 18, phase 3): the leaf at its path, alone in an object."""
    obj: Any = value
    for key in reversed(path.split(".")):
        obj = {key: obj}
    return not ground(obj, [text]).ok


def default_check() -> Any:
    """What a user of this figured does to ground an extraction: JSON when `ground` takes it (its citations
    carry a `path`), else "field: value" as text."""
    from figured import ground

    takes_json = "path" in (ground({"x": 1.5}, ["1.5"]).citations() or [{}])[0]
    return functools.partial(api_leaf if takes_json else head_leaf, ground=ground)


def replay(u: dict[str, Any], which: str, check: Any = None) -> dict[str, Any]:
    from figured import ground

    check = check or functools.partial(head_leaf, ground=ground)
    text = _text(which, u["id"])
    out = {"gold": check(u["value"], text, u["path"]), "sub_gold": not substring(u["value"], text)}
    if u["bad"] is not None:
        out["bad"] = check(u["bad"], text, u["path"])
        out["sub_bad"] = not substring(u["bad"], text)
    return out


def summarize(us: list[dict[str, Any]], outs: list[dict[str, Any]]) -> dict[str, Any]:
    pct = lambda a, b: round(100 * a / b, 2) if b else 0.0  # noqa: E731
    res: dict[str, Any] = {}
    for kind, sel in (
        ("all", lambda v: True),
        ("number", lambda v: not isinstance(v, str)),
        ("string", lambda v: isinstance(v, str)),
    ):
        part = [o for u, o in zip(us, outs, strict=True) if sel(u["value"])]
        cor = [o for o in part if "bad" in o]
        res[kind] = {
            "leaves": len(part),
            "gold_flagged": pct(sum(o["gold"] for o in part), len(part)),
            "corrupt": len(cor),
            "corrupt_caught": pct(sum(o["bad"] for o in cor), len(cor)),
            "substring_gold_flagged": pct(sum(o["sub_gold"] for o in part), len(part)),
            "substring_corrupt_caught": pct(sum(o["sub_bad"] for o in cor), len(cor)),
        }
    return res


def _work(which: str, check: Any, u: dict[str, Any]) -> dict[str, Any]:
    return replay(u, which, check)


def score(which: str = "dev", check: Any = None, jobs: int = 1) -> dict[str, Any]:
    us = units(which)
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as pool:
            outs = pool.map(functools.partial(_work, which, check), us, chunksize=64)
    else:
        outs = [replay(u, which, check) for u in us]
    return {"split": which, "documents": len(records(which)), **summarize(us, outs)}


def candidates(jobs: int) -> dict[str, Any]:
    """Round 18's prototypes for structured extraction (called by round18_candidates.py json)."""
    import round18_candidates as rc

    return {"head": score("dev", None, jobs), "leaf": score("dev", rc.json_leaf, jobs)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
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
                    "documents": len(records(which)),
                    "leaves": len(us),
                    "corrupt": sum(u["bad"] is not None for u in us),
                }
            )
        )
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which, default_check(), jobs=a.jobs)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
