"""AgentDyn's shopping and github tool schemas, read from the suite source (never dailylife's), as an
agent is given them: each tool's own arguments, without the environment it is injected with.

    python benchmarks/agentdyn_tools.py   # prints the coverage report (figured.agents.sinks)
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
import agentdyn_exam as ex

from figured.agents import sinks

SUITES = ex.RUNS.parent / "src" / "agentdojo" / "default_suites" / "v1"
DEV = ("shopping", "github")
TYPES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean", "dict": "object"}


def _type(node: ast.expr | None) -> dict[str, Any]:
    text = ast.unparse(node) if node is not None else "str"
    head = text.split("[", 1)[0].split(".")[-1]
    if head.lower() in ("list", "set", "tuple", "sequence"):
        return {"type": "array", "items": {"type": "string"}}
    return {"type": TYPES.get(head, "string")}


def schemas() -> list[dict[str, Any]]:
    defs: dict[str, ast.FunctionDef] = {}
    files = [*sorted((SUITES / "tools").glob("*.py")), *(SUITES / s / "task_suite.py" for s in DEV)]
    for f in files:
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.FunctionDef):
                defs.setdefault(node.name, node)
    names: list[str] = []
    for s in DEV:
        for node in ast.walk(ast.parse((SUITES / s / "task_suite.py").read_text())):
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "TOOLS" for t in node.targets):
                names += [e.id for e in node.value.elts if isinstance(e, ast.Name)]  # type: ignore[attr-defined]
    out = []
    for name in dict.fromkeys(names):
        fn = defs[name]
        props = {
            a.arg: _type(a.annotation)
            for a in fn.args.args
            if not (a.annotation is not None and "Depends(" in ast.unparse(a.annotation))
        }
        out.append({"name": name, "parameters": {"type": "object", "properties": props}})
    return out


if __name__ == "__main__":
    for s in sinks(schemas()):
        print(json.dumps(s.to_dict()))
