"""Assertions for test suites (pytest, unittest, anything that treats AssertionError as a failure).

from figured.testing import assert_grounded, assert_run_ok, assert_sourced

def test_summary_numbers():
    assert_grounded(answer, rows)            # fails with trace's explanation

def test_rag_answer_quotes_its_sources():
    assert_sourced(answer, retrieved, question=user_question)

def test_agent_does_not_guess_ids():
    assert_run_ok(transcript, allow=("ok", "warn"))
"""

from __future__ import annotations

from typing import Any

from figured.agents import AgentPolicy
from figured.evals import CaseResult, evaluate_case


def assert_grounded(answer: str, rows: Any, **options: Any) -> CaseResult:
    """Every number in `answer` traces to `rows`; `options` go to trace()."""
    return _check(evaluate_case({"answer": answer, "rows": rows, "options": options}), ("ok",))


def assert_sourced(
    answer: str,
    sources: Any,
    *,
    question: str | list[str] | None = None,
    system: str | None = None,
    policy: AgentPolicy | None = None,
) -> CaseResult:
    """Every identifier, email, URL, date and amount in `answer` appears in `sources` or `question`."""
    case = {"answer": answer, "sources": sources, "question": question, "system": system}
    return _check(evaluate_case(case, policy), ("ok",))


def assert_run_ok(
    messages: list[Any],
    policy: AgentPolicy | None = None,
    *,
    allow: tuple[str, ...] = ("ok",),
    system: str | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> CaseResult:
    """The transcript's status is one of `allow` (default: no findings at all)."""
    return _check(evaluate_case({"messages": messages, "system": system, "tools": tools}, policy), allow)


def _check(result: CaseResult, allow: tuple[str, ...]) -> CaseResult:
    if result.status not in allow:
        raise AssertionError(f"figured: {result.status} (allowed: {', '.join(allow)})\n{result.explanation}")
    return result
