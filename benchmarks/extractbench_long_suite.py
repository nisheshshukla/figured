"""Round 19 exam: `ground` on whole structured extractions of longer documents (docs/loop/round-19-exam.md).

ExtractBench (llamaindex/ExtractBench at revision 1a4a8f34, Apache-2.0, not gated) has three length splits. Round
18 used `short` (its held half is spent). This exam uses `medium` (98 documents) and `long` (20), which no round has
scored. Text is taken from the PDFs once with pypdf 7.3.1 in a separate environment, first 300 pages, into
`benchmarks/data/extractbench/text/{medium,long}_text.json`.

Scope, fixed before any score was read:
- no perception tag (rotated, scanned or handwritten pages);
- a text layer that reads as text: at least 500 characters, and at least 1 digit in the text per 4 expected
  number fields (a scan whose text layer holds only page headers fails it; the rule reads the document and the
  expected JSON's shape, never a figured result or a substring check).

Splits: dev when the first byte of sha256(id) is even, held when odd, over medium and long together. Held is read
only with --held, once, after round 19's last phase.

Unlike round 18's suite, which checks each field alone, this one checks an extraction whole: one `ground(object,
[document])` call, as a user makes it. Each scalar leaf is flagged when any check at its path is not sourced.
- `gold`: the expected JSON. Correct by construction: every flag is a false alarm (or a gold error).
- `digit`: every number with its middle digit plus one, every string replaced by the same field's value from
  another document of the same schema (kept only if this document does not hold it), all at once: what round
  18's suite does field by field. Leaves are checked independently, so all at once gives the same flags.
- `shift`: a row misread, the error long tables invite. In each list of records, a number field of record j
  takes the same field's value from record j+1 (both written in the document, and different), for every third
  j, in three calls (j mod 3). A substring check passes every one by construction, and so does a check of
  values alone.
Leaves with a field rule whose `source_policy` is `computed` or `inferred` are reported apart: the document
need not write them.

    .venv/bin/python -I benchmarks/extractbench_long_suite.py --parse-only
    .venv/bin/python -I benchmarks/extractbench_long_suite.py --jobs 12
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "data" / "extractbench"
SPLITS = ("medium", "long")
MIN_CHARS = 500
DIGITS_PER_NUMBER = 0.25

sys.path.insert(0, str(HERE))
import extractbench_suite as eb  # noqa: E402


@functools.lru_cache(maxsize=4)
def _low(text: str) -> tuple[str, str]:
    low = text.lower()
    return low, re.sub(r"(?<=[0-9]),(?=[0-9]{3})", "", low)


def substring(value: Any, text: str) -> bool:
    """Round 18's substring baseline (`extractbench_suite.substring`), with the document lowered once."""
    low, plain = _low(text)
    s = str(value).lower()
    if s in low:
        return True
    if isinstance(value, int | float):
        return s in plain or (isinstance(value, float) and value.is_integer() and str(int(value)) in plain)
    return False


def half(doc_id: str) -> str:
    return "dev" if hashlib.sha256(doc_id.encode()).digest()[0] % 2 == 0 else "held"


@functools.cache
def _texts(split: str) -> dict[str, list[str]]:
    return json.loads((DATA / "text" / f"{split}_text.json").read_text())


def _policies(rules: str) -> dict[str, str]:
    try:
        d = json.loads(rules) if rules else {}
    except ValueError:
        return {}
    return {k: v.get("source_policy", "") for k, v in d.items() if isinstance(v, dict)}


@functools.cache
def records(which: str, scope: bool = True) -> list[dict[str, Any]]:
    out = []
    for split in SPLITS:
        for line in (DATA / "raw" / f"{split}.jsonl").open():
            r = json.loads(line)
            if half(r["id"]) != which:
                continue
            if any(t.startswith("perception:") for t in r["tags"]):
                continue
            doc = "\n".join(_texts(split).get(r["pdf"]) or [])
            expected = json.loads(r["expected_output"])
            numbers = sum(not isinstance(v, str) for _, v in eb.leaves(expected))
            if scope and (
                len(doc) < MIN_CHARS or sum(c.isdigit() for c in doc) < DIGITS_PER_NUMBER * numbers
            ):
                continue
            schema = json.loads(r["data_schema"]).get("title", "") or r["id"].split("/")[1].split("_")[0]
            out.append(
                {
                    "id": r["id"],
                    "split": split,
                    "schema": schema,
                    "text": doc,
                    "expected": expected,
                    "policy": _policies(r.get("field_rules") or ""),
                }
            )
    return out


def _set(obj: Any, path: str, value: Any) -> None:
    keys = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    for k in keys[:-1]:
        obj = obj[int(k[1:-1])] if k.startswith("[") else obj[k]
    last = keys[-1]
    if last.startswith("["):
        obj[int(last[1:-1])] = value
    else:
        obj[last] = value


@functools.cache
def _pools(which: str) -> dict[tuple[str, str], list[str]]:
    by: dict[tuple[str, str], list[str]] = {}
    for r in records(which):
        for p, v in eb.leaves(r["expected"]):
            if isinstance(v, str):
                by.setdefault((r["schema"], eb._field(p)), []).append(v)
    return by


def digit_corruption(r: dict[str, Any], which: str) -> tuple[Any, dict[str, Any]]:
    """The expected JSON with every leaf corrupted (round 18's rule), and the corrupted leaves by path."""
    obj = json.loads(json.dumps(r["expected"]))
    low = _low(r["text"])[0]
    bad: dict[str, Any] = {}
    for p, v in eb.leaves(r["expected"]):
        if isinstance(v, str):
            pool = sorted({w for w in _pools(which)[(r["schema"], eb._field(p))] if w.lower() != v.lower()})
            h = int(hashlib.sha256(f"{r['id']}|{p}".encode()).hexdigest(), 16)
            new = pool[h % len(pool)] if pool else None
            if new is not None and new.lower() in low:
                new = None
        else:
            new = eb._digit(v)
        if new is not None:
            bad[p] = new
            _set(obj, p, new)
    return obj, bad


def _lists(obj: Any, path: str = "") -> list[tuple[str, list[Any]]]:
    out: list[tuple[str, list[Any]]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _lists(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        if sum(isinstance(x, dict) for x in obj) >= 2:
            out.append((path, obj))
        for i, v in enumerate(obj):
            out += _lists(v, f"{path}[{i}]")
    return out


def _num(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def shift_corruptions(r: dict[str, Any]) -> list[tuple[Any, dict[str, Any]]]:
    """Three objects (j mod 3): in each, for every third record j of every list of records, the first number
    field (in key order) whose value differs from record j+1's same field, both written in the document as
    numbers, takes record j+1's value."""
    out = []
    for offset in range(3):
        obj = json.loads(json.dumps(r["expected"]))
        bad: dict[str, Any] = {}
        for path, items in _lists(r["expected"]):
            for j in range(offset, len(items) - 1, 3):
                a, b = items[j], items[j + 1]
                if not isinstance(a, dict) or not isinstance(b, dict):
                    continue
                for k, v in a.items():
                    w = b.get(k)
                    if not _num(v) or not _num(w) or abs(float(v)) == abs(float(w)):
                        continue
                    if not (substring(v, r["text"]) and substring(w, r["text"])):
                        continue
                    p = f"{path}[{j}].{k}"
                    bad[p] = w
                    _set(obj, p, w)
                    break
        if bad:
            out.append((obj, bad))
    return out


def _flagged(report: Any) -> set[str]:
    """The paths with a check that is not sourced (what `citations()` gives, without quoting every value)."""
    return {p for p, c in zip(report.paths, report.checks, strict=True) if c.status != "sourced"}


def replay(r: dict[str, Any], which: str, ground: Any = None) -> dict[str, Any]:
    if ground is None:
        from figured import ground
    gold = eb.leaves(r["expected"])
    g = _flagged(ground(r["expected"], [r["text"]]))
    obj, bad = digit_corruption(r, which)
    d = _flagged(ground(obj, [r["text"]])) if bad else set()
    shifted: dict[str, bool] = {}
    for sobj, sbad in shift_corruptions(r):
        f = _flagged(ground(sobj, [r["text"]]))
        shifted.update({p: p in f for p in sbad})
    rows = []
    for p, v in gold:
        row = {
            "path": p,
            "number": not isinstance(v, str),
            "policy": r["policy"].get(p, ""),
            "gold": p in g,
            "sub_gold": not substring(v, r["text"]),
        }
        if p in bad:
            row["bad"] = p in d
            row["sub_bad"] = not substring(bad[p], r["text"])
        if p in shifted:
            row["shift"] = shifted[p]
        rows.append(row)
    return {"id": r["id"], "split": r["split"], "rows": rows}


def summarize(outs: list[dict[str, Any]]) -> dict[str, Any]:
    pct = lambda a, b: round(100 * a / b, 2) if b else 0.0  # noqa: E731
    rows = [x for o in outs for x in o["rows"]]
    res: dict[str, Any] = {"documents": len(outs)}
    for kind, sel in (
        ("all", lambda x: True),
        ("number", lambda x: x["number"]),
        ("string", lambda x: not x["number"]),
        ("verbatim", lambda x: x["policy"] in ("verbatim", "")),
        ("computed_or_inferred", lambda x: x["policy"] in ("computed", "inferred")),
    ):
        part = [x for x in rows if sel(x)]
        cor = [x for x in part if "bad" in x]
        sh = [x for x in part if "shift" in x]
        res[kind] = {
            "leaves": len(part),
            "gold_flagged": pct(sum(x["gold"] for x in part), len(part)),
            "corrupt": len(cor),
            "corrupt_caught": pct(sum(x["bad"] for x in cor), len(cor)),
            "substring_gold_flagged": pct(sum(x["sub_gold"] for x in part), len(part)),
            "substring_corrupt_caught": pct(sum(x["sub_bad"] for x in cor), len(cor)),
        }
        if kind in ("all", "number"):
            res[kind].update({"shifts": len(sh), "shift_caught": pct(sum(x["shift"] for x in sh), len(sh))})
    # each document counts once, whatever its size (long lists dominate the pooled rates)
    per = []
    for o in outs:
        rs = o["rows"]
        cor = [x for x in rs if "bad" in x]
        per.append((pct(sum(x["gold"] for x in rs), len(rs)), pct(sum(x["bad"] for x in cor), len(cor))))
    res["macro_gold_flagged"] = round(sum(a for a, _ in per) / len(per), 2) if per else 0.0
    res["macro_corrupt_caught"] = round(sum(b for _, b in per) / len(per), 2) if per else 0.0
    res["worst"] = sorted(
        (
            {
                "id": o["id"],
                "leaves": len(o["rows"]),
                "gold_flagged": sum(x["gold"] for x in o["rows"]),
                "substring_gold_flagged": sum(x["sub_gold"] for x in o["rows"]),
            }
            for o in outs
        ),
        key=lambda x: -x["gold_flagged"],
    )[:6]
    return res


def _opt_ground(rows: bool = False, near: bool = False) -> Any:
    """`ground` with the row check (`rows=True`, round 19) and the near check (`near=True`, round 20) as asked;
    None for the default."""
    from figured import ground

    kw = {k: True for k, on in (("rows", rows), ("near", near)) if on}
    return functools.partial(ground, **kw) if kw else None


def _work(which: str, i: int, rows: bool = False, near: bool = False) -> dict[str, Any]:
    return replay(records(which)[i], which, _opt_ground(rows, near))


def score(
    which: str = "dev", ground: Any = None, jobs: int = 1, rows: bool = False, near: bool = False
) -> dict[str, Any]:
    """The split's summary; `rows` and `near` check with `ground(..., rows=True)` and `near=True`."""
    if ground is None and jobs <= 1:
        ground = _opt_ground(rows, near)
    recs = records(which)
    order = sorted(range(len(recs)), key=lambda i: -len(recs[i]["text"]))  # longest first, for the pool
    if ground is None and jobs > 1:
        from concurrent.futures import ProcessPoolExecutor, as_completed

        got: dict[int, dict[str, Any]] = {}
        with ProcessPoolExecutor(jobs) as pool:
            futures = {pool.submit(_work, which, i, rows, near): i for i in order}
            for f in as_completed(futures):
                got[futures[f]] = f.result()
                print(f"{len(got)}/{len(recs)} {recs[futures[f]]['id']}", file=sys.stderr, flush=True)
        outs = [got[i] for i in range(len(recs))]
    else:
        outs = [replay(r, which, ground) for r in recs]
    return {"split": which, **summarize(outs)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--held", action="store_true", help="the held half: read once, at the round's end")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--json")
    ap.add_argument("--rows", action="store_true", help="check with ground(..., rows=True)")
    ap.add_argument("--near", action="store_true", help="check with ground(..., near=True)")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    if a.parse_only:
        every = records(which, scope=False)
        recs = records(which)
        print(
            json.dumps(
                {
                    "documents_without_perception_tag": len(every),
                    "documents_in_scope": len(recs),
                    "by_split": {s: sum(r["split"] == s for r in recs) for s in SPLITS},
                    "leaves": sum(len(eb.leaves(r["expected"])) for r in recs),
                    "left_out": sorted(set(r["id"] for r in every) - set(r["id"] for r in recs)),
                },
                indent=1,
            )
        )
        return
    sys.path.insert(0, str(ROOT / "src"))
    out = score(which, jobs=a.jobs, rows=a.rows, near=a.near)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
