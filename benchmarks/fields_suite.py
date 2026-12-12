"""Round 24's measures for extractions, through `ground` itself: omissions, swapped fields, and numbers replaced by
another number the document writes.

All three are measured on dev halves, with the corruptions of `benchmarks/round24_candidates.py`, by the paths a
report flags (any check that is not sourced, as `extractbench_long_suite._flagged` reads them):

- **omit:** each gold document is filled out to its schema with nulls (every key a dev document of the same
  schema uses at that place). `false_per_1000_nulls` counts the null paths the report flags. `caught` nulls one
  gold field at a time (a sample of at most 400 per document), and counts the times its path is flagged.
- **swap:** two fields of one document trade values (sub_total and total, date and due_date, CORD's subtotal and
  total). Caught when either path is flagged and was not flagged on the gold.
- **consist:** one number of the gold is replaced by another number the document writes (at most 300 per
  document), so value checks find it in the source. Caught when the report flags a path it did not flag on the
  gold. `docs_flagged` counts the gold documents with a path flagged that the default leaves alone.

Options (`omissions=True`, `consistency=True`) are passed only when `ground` takes them, so before they exist each
measure reads the default.

    python -I benchmarks/fields_suite.py omit fatura --opts '{"omissions": true}' --jobs 12
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

import round24_candidates as rc  # noqa: E402

SETS = ("fatura", "cord", "vrdu", "cuad", "short", "long")
PAIRS = (("sub_total", "total"), ("date", "due_date"), ("subtotal_price", "total_price"))


def _ground(opts: dict[str, Any]) -> Any:
    from figured import ground

    ok = inspect.signature(ground).parameters
    kw = {k: v for k, v in opts.items() if k in ok}
    return lambda obj, text: ground(obj, [text], **kw)


def _flagged(rep: Any) -> set[str]:
    return {p for p, c in zip(rep.paths, rep.checks, strict=True) if c.status != "sourced"}


def _copy(o: Any) -> Any:
    return json.loads(json.dumps(o))


def _is_null(obj: Any, path: str) -> bool:
    try:
        parent, last = rc._get_parent(obj, path)
        v = parent[int(last[1:-1])] if last.startswith("[") else parent[last]
    except (KeyError, IndexError, TypeError, ValueError):
        return False
    return v is None or (isinstance(v, str) and not v.strip())


_KEYS: dict[str, Any] = {}
_RECS: dict[str, list[dict[str, Any]]] = {}


def _recs(name: str, which: str = "dev") -> list[dict[str, Any]]:
    if which != "dev":  # FATURA's held half only: round 24's held bars, read once
        assert name == "fatura", name
        import fatura_suite as fa

        key = f"{name}:{which}"
        if key not in _RECS:
            _RECS[key] = fa.records(which)
        return _RECS[key]
    if name not in _RECS:
        if name == "long":
            # the CORD, VRDU, CUAD and FATURA suites put their own `records` into extractbench_long_suite (for
            # its pool), so ExtractBench medium and long are read from a fresh copy of the module
            import importlib.util

            spec = importlib.util.spec_from_file_location(
                "_extractbench_long", HERE / "extractbench_long_suite.py"
            )
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _RECS[name] = mod.records("dev")
        else:
            _RECS[name] = rc._recs(name)
    return _RECS[name]


def _keys(name: str) -> Any:
    if name not in _KEYS:
        _KEYS[name] = rc.schema_keys(_recs(name))
    return _KEYS[name]


def omit_one(
    name: str, i: int, opts: dict[str, Any], recall: bool = True, which: str = "dev"
) -> dict[str, Any]:
    g = _ground(opts)
    r = _recs(name, which)[i]
    gold = rc.filled(_copy(r["expected"]), _keys(name), r.get("schema", ""))
    nul = rc.nulls(gold)
    false = sorted(p for p in _flagged(g(gold, r["text"])) if _is_null(gold, p))
    hits = []
    if recall:
        leaves = rc._gold_leaves(r["expected"])
        if len(leaves) > 400:
            leaves = sorted(leaves, key=lambda x: hashlib.sha256(f"{r['id']}|{x[0]}".encode()).digest())[:400]
        for p, _ in leaves:
            obj = _copy(gold)
            rc._set(obj, p, None)
            hits.append({"path": p, "list": "[" in p, "hit": p in _flagged(g(obj, r["text"]))})
    return {"id": r["id"], "nulls": len(nul), "false": false, "recall": hits}


def consist_one(name: str, i: int, opts: dict[str, Any], which: str = "dev") -> dict[str, Any]:
    g, d = _ground(opts), _ground({})
    r = _recs(name, which)[i]
    gold = r["expected"]
    base = _flagged(g(gold, r["text"]))
    plain = _flagged(d(gold, r["text"]))
    swaps = []
    sc = rc._top_scalars(gold)
    for a, b in PAIRS:
        pa = next((q for q, (k, _) in sc.items() if k == a), None)
        pb = next((q for q, (k, _) in sc.items() if k == b), None)
        if not (pa and pb) or sc[pa][1] == sc[pb][1]:
            continue
        obj = _copy(gold)
        rc._set(obj, pa, sc[pb][1])
        rc._set(obj, pb, sc[pa][1])
        swaps.append({"pair": f"{a}/{b}", "caught": bool((_flagged(g(obj, r["text"])) - base) & {pa, pb})})
    nums = sorted({x for line in rc._lines(r["text"]) for x in rc._line_numbers(line)})
    cor = []
    leaves = [
        (p, v) for p, v in rc._gold_leaves(gold) if not isinstance(v, list) and rc._numval(v) is not None
    ]
    if len(leaves) > 300:
        leaves = sorted(leaves, key=lambda t: hashlib.sha256(f"{r['id']}|{t[0]}".encode()).digest())[:300]
    for p, v in leaves:
        x = rc._numval(v)
        others = [y for y in nums if abs(y - x) > 1e-9 and y != 0]
        if not others:
            continue
        y = others[int(hashlib.sha256(f"{r['id']}|{p}".encode()).hexdigest(), 16) % len(others)]
        obj = _copy(gold)
        rc._set(obj, p, int(y) if float(y).is_integer() and isinstance(v, int) else y)
        cor.append({"path": p, "caught": bool(_flagged(g(obj, r["text"])) - base)})
    return {"id": r["id"], "doc_flagged": bool(base - plain), "swaps": swaps, "corr": cor}


def _work(args: tuple[str, str, int, dict[str, Any], bool, str]) -> dict[str, Any]:
    what, name, i, opts, recall, which = args
    return omit_one(name, i, opts, recall, which) if what == "omit" else consist_one(name, i, opts, which)


def _pct(a: float, b: float) -> float:
    return round(100 * a / b, 2) if b else 0.0


def score(
    what: str,
    name: str,
    opts: dict[str, Any] | None = None,
    jobs: int = 4,
    recall: bool | None = None,
    which: str = "dev",
) -> dict[str, Any]:
    """`omit`: caught (%, top-level and in lists), false alarms per 1,000 nulls. `consist`: corruptions caught
    (%), swaps caught (%), gold documents flagged beyond the default (%)."""
    opts = opts or {}
    recall = name in ("fatura", "cord") if recall is None else recall
    recs = _recs(name, which)
    order = sorted(range(len(recs)), key=lambda i: -len(recs[i]["text"]))
    args = [(what, name, i, opts, recall, which) for i in order]
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(jobs) as pool:
            outs = list(pool.map(_work, args, chunksize=4))
    else:
        outs = [_work(a) for a in args]
    if what == "omit":
        rec = [x for o in outs for x in o["recall"]]
        top = [x for x in rec if not x["list"]]
        nulls = sum(o["nulls"] for o in outs)
        false = sum(len(o["false"]) for o in outs)
        return {
            "documents": len(outs),
            "fields": len(rec),
            "caught": _pct(sum(x["hit"] for x in rec), len(rec)),
            "caught_top": _pct(sum(x["hit"] for x in top), len(top)),
            "nulls": nulls,
            "false": false,
            "false_per_1000_nulls": round(1000 * false / nulls, 3) if nulls else 0.0,
        }
    cor = [x for o in outs for x in o["corr"]]
    sw = [x for o in outs for x in o["swaps"]]
    return {
        "documents": len(outs),
        "corruptions": len(cor),
        "caught": _pct(sum(x["caught"] for x in cor), len(cor)),
        "swaps": len(sw),
        "swap_caught": _pct(sum(x["caught"] for x in sw), len(sw)),
        "docs_flagged": _pct(sum(o["doc_flagged"] for o in outs), len(outs)),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["omit", "consist"])
    ap.add_argument("name", choices=SETS)
    ap.add_argument("--opts", default="{}", help="ground's options, as JSON")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--no-recall", action="store_true", help="omit: false alarms only")
    ap.add_argument("--held", action="store_true", help="FATURA's held half: round 24's bars, read once")
    ap.add_argument("--json")
    a = ap.parse_args()
    which = "held" if a.held else "dev"
    out = score(a.what, a.name, json.loads(a.opts), a.jobs, False if a.no_recall else None, which)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
