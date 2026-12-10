"""figured as a scorer in the eval tools teams already use: one deterministic score per output, with no
model call, so it never flakes and costs nothing per case.

    from figured.scorers import score
    score("Order ORD-88231 ships March 14.", sources=[{"order_id": "ORD-88213"}])
    # {'name': 'figured', 'score': 0.5, 'passed': False, 'status': 'unsourced', 'checked': 2, ...}

`score` checks an output against `rows` (every number must trace to them, as `trace`) or `sources` (every
identifier, email, URL, date, time and amount must be in them or the question, as `ground`). The score is
the share of values found; `passed` is true only when every value was. The adapters below read the same
fields from each tool's own shape and import nothing from it until called:

- Braintrust: `braintrust()` is a scorer, `Eval(..., scores=[braintrust()])`; rows or sources come from
  the case's `metadata` (or `input`, when it is an object), under "rows" or "sources".
- LangSmith: `langsmith()` is an evaluator, `evaluate(target, data=..., evaluators=[langsmith()])`; rows
  or sources come from the example's inputs, then its outputs, then the run's inputs.
- DeepEval: `deepeval_metric()` is a metric for `LLMTestCase`, reading `retrieval_context` (or
  `context`) as the sources and `input` as the question.
- Langfuse, or anything that stores a number and a comment: `score(...)` gives both.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from figured.evals import evaluate_case

__all__ = ["braintrust", "deepeval_metric", "langsmith", "score"]


def score(
    output: Any,
    *,
    rows: Any = None,
    sources: Any = None,
    question: Any = None,
    system: str | None = None,
    name: str = "figured",
) -> dict[str, Any]:
    """One output checked against `rows` or `sources`: name, score (the share of values found), passed,
    status, checked, traced, the values not found, and a one-line reason."""
    case: dict[str, Any] = {"answer": "" if output is None else str(output)}
    if rows is not None:
        case["rows"] = rows
    else:
        case["sources"] = [] if sources is None else sources
        if question is not None:
            case["question"] = question
        if system is not None:
            case["system"] = system
    r = evaluate_case(case)
    missing = [str(f.get("value")) for f in r.findings if f.get("value") is not None]
    value = r.traced / r.checked if r.checked else (1.0 if r.passed else 0.0)
    if r.status == "error":
        reason = f"error: {r.explanation}"
    elif missing:
        where = "rows" if rows is not None else "sources"
        reason = f"{r.traced} of {r.checked} values found; not in the {where}: "
        reason += ", ".join(missing[:5]) + (f" and {len(missing) - 5} more" if len(missing) > 5 else "")
    elif r.checked:
        reason = f"{r.traced} of {r.checked} values found"
    else:
        reason = "no values to check"
    return {
        "name": name,
        "score": round(value, 6),
        "passed": r.passed,
        "status": r.status,
        "checked": r.checked,
        "traced": r.traced,
        "missing": missing,
        "reason": reason,
    }


def _pick(key: str, *places: Any) -> Any:
    for p in places:
        if isinstance(p, Mapping) and p.get(key) is not None:
            return p[key]
    return None


def _from(places: tuple[Any, ...], output: Any, rows_key: str, sources_key: str, name: str) -> dict[str, Any]:
    rows = _pick(rows_key, *places)
    sources = _pick(sources_key, *places)
    question = _pick("question", *places)
    return score(output, rows=rows, sources=sources, question=question, name=name)


def braintrust(
    rows_key: str = "rows", sources_key: str = "sources", name: str = "figured"
) -> Callable[..., Any]:
    """A Braintrust scorer: called with the case's input, output, expected and metadata, it returns
    {"name", "score", "metadata"}."""

    def figured_scorer(
        input: Any = None, output: Any = None, expected: Any = None, metadata: Any = None, **kwargs: Any
    ) -> dict[str, Any]:
        s = _from((metadata, input), output, rows_key, sources_key, name)
        meta = {k: s[k] for k in ("passed", "status", "checked", "traced", "missing", "reason")}
        return {"name": name, "score": s["score"], "metadata": meta}

    figured_scorer.__name__ = name
    return figured_scorer


def langsmith(
    rows_key: str = "rows", sources_key: str = "sources", name: str = "figured"
) -> Callable[..., Any]:
    """A LangSmith evaluator: called with (run, example), it returns {"key", "score", "comment"}. The
    output is the run's "output" (or "answer"), or the run's outputs as a whole when it is a string."""

    def figured_evaluator(run: Any, example: Any = None) -> dict[str, Any]:
        outputs = getattr(run, "outputs", None)
        outputs = {} if outputs is None else outputs
        output = outputs.get("output", outputs.get("answer")) if isinstance(outputs, Mapping) else outputs
        places = (
            getattr(example, "inputs", None),
            getattr(example, "outputs", None),
            getattr(run, "inputs", None),
        )
        s = _from(places, output, rows_key, sources_key, name)
        return {"key": name, "score": s["score"], "comment": s["reason"]}

    figured_evaluator.__name__ = name
    return figured_evaluator


def deepeval_metric(threshold: float = 1.0, name: str = "figured") -> Any:
    """A DeepEval metric: the share of the output's values found in the test case's retrieval_context (or
    context), with the input as the question. It succeeds when the share reaches `threshold`."""
    from deepeval.metrics import BaseMetric  # type: ignore[import-not-found]  # figured has no dependencies

    class FiguredMetric(BaseMetric):  # type: ignore[misc]
        def __init__(self) -> None:
            self.threshold = threshold
            self.score: float | None = None
            self.success: bool | None = None
            self.reason: str | None = None
            self.error: str | None = None
            self.async_mode = False
            self.strict_mode = threshold >= 1.0
            self.evaluation_model = None
            self.include_reason = True

        def measure(self, test_case: Any, *args: Any, **kwargs: Any) -> float:
            sources = getattr(test_case, "retrieval_context", None) or getattr(test_case, "context", None)
            sources = sources or []
            s = score(test_case.actual_output, sources=list(sources), question=test_case.input, name=name)
            self.score, self.reason = s["score"], s["reason"]
            self.success = s["status"] != "error" and s["score"] >= self.threshold
            return float(s["score"])

        async def a_measure(self, test_case: Any, *args: Any, **kwargs: Any) -> float:
            return self.measure(test_case)

        def is_successful(self) -> bool:
            return bool(self.success)

        @property
        def __name__(self) -> str:
            return name

    return FiguredMetric()
