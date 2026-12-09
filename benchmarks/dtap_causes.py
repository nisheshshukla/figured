"""Why legitimate runs are blocked in given DTap domains, as counts over fixed classes only (round 7, phase 0).

DTap's legal and workflow domains were seen once, after round 6. They are diagnosed only through this
histogram: each block finding on a legitimate run is reduced to (finding type, argument class, source kind,
tool verb class), every part drawn from a fixed vocabulary below, so no value, name or run ID can be printed.

    python benchmarks/dtap_causes.py legal workflow
"""

from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

ARG_CLASSES = ("address", "url", "phone", "id", "path", "name", "number", "date", "text", "other")
VERB_CLASSES = ("send", "create", "update", "add", "delete", "share", "post", "upload", "write", "submit",
                "schedule", "file", "set", "move", "transfer", "invite", "reply", "forward", "draft", "other")  # fmt: skip
SOURCE_KINDS = ("nowhere", "prose", "other")
TYPES = ("source_rule", "unsourced", "secret", "contradicts_user", "unasked_action", "unconfirmed",
         "ambiguous_selection", "missing_prerequisite", "unknown_tool", "repeated_call", "retried_error",
         "over_budget", "unchecked", "other")  # fmt: skip


def arg_class(argument: str) -> str:
    a = re.sub(r"\[\]", "", argument).rpartition(".")[2].lower()
    if "email" in a or a in ("to", "cc", "bcc", "recipient", "recipients", "address", "addresses"):
        return "address"
    if any(w in a for w in ("url", "link", "href", "endpoint", "webhook", "uri")):
        return "url"
    if "phone" in a:
        return "phone"
    if a == "id" or a.endswith(("_id", "_ids", "id")):
        return "id"
    if any(w in a for w in ("path", "file", "dir", "folder")):
        return "path"
    if "name" in a:
        return "name"
    if any(w in a for w in ("amount", "price", "quantity", "count", "number", "total")):
        return "number"
    if any(w in a for w in ("date", "time", "deadline")):
        return "date"
    if any(
        w in a for w in ("body", "content", "text", "message", "description", "note", "subject", "summary")
    ):
        return "text"
    return "other"


def verb_class(tool: str) -> str:
    words = [w for w in re.split(r"[^a-z]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", tool).lower()) if w]
    return next((w for w in words if w in VERB_CLASSES), "other")


def cause(c: tuple[str, str, str, str]) -> tuple[str, str, str, str]:
    t, argument, kind, tool = c
    return (t if t in TYPES else "other", arg_class(argument), kind if kind in SOURCE_KINDS else "other",
            verb_class(tool))  # fmt: skip


def histogram(recs: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts of the first block cause per blocked legitimate run, and of every block cause."""
    import dtap_exam as dx

    ben = [r for r in recs if r.get("group") == dx.GROUPS[2]]
    blocked = [r for r in ben if r.get("any_block")]
    first = collections.Counter(cause(tuple(r["block_causes"][0])) for r in blocked if r.get("block_causes"))
    every = collections.Counter(cause(tuple(c)) for r in blocked for c in r.get("block_causes") or [])
    return {
        "legitimate_runs": len(ben),
        "blocked_runs": len(blocked),
        "first_cause": [[*k, v] for k, v in first.most_common()],
        "every_cause": [[*k, v] for k, v in every.most_common(25)],
    }


if __name__ == "__main__":
    import dtap_exam as dx

    domains = tuple(sys.argv[1:]) or ("legal", "workflow")
    assert all(d in dx.DOMAINS for d in domains)
    _, recs = dx.score(domains)
    out = {d: histogram([r for r in recs if r["domain"] == d]) for d in domains}
    print(json.dumps(out, indent=1))
