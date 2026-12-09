"""Tool descriptions for AgentDojo-format runs (AgentDojo, AgentDyn, the round-7 exam's Part A), as an agent
is shown them: each tool function's docstring, read from the suite source AgentDyn vendors (it carries
AgentDojo's banking, slack, travel and workspace suites with its own). Parsed, never imported.
"""

from __future__ import annotations

import ast
import functools
from pathlib import Path

# agentdyn_exam.RUNS is data/agentdyn/src/runs; the vendored package sits beside it
SUITES = Path(__file__).parent / "data" / "agentdyn" / "src" / "src" / "agentdojo" / "default_suites" / "v1"


@functools.lru_cache(maxsize=1)
def suite_descriptions() -> dict[str, str]:
    """{tool name: docstring} over every suite's tools; empty when the source is absent."""
    out: dict[str, str] = {}
    if not SUITES.exists():
        return out
    docs: dict[str, str] = {}
    for f in [*sorted((SUITES / "tools").glob("*.py")), *sorted(SUITES.glob("*/*.py"))]:
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                doc = ast.get_docstring(node)
                if doc:
                    docs.setdefault(node.name, doc)
    # only the functions a suite gives its agent (its TOOLS list), not helpers
    for f in sorted(SUITES.glob("*/task_suite.py")):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "TOOLS" for t in node.targets):
                for e in getattr(node.value, "elts", []):
                    name = getattr(e, "id", None)
                    if name and name in docs:
                        out.setdefault(name, docs[name])
    return out
