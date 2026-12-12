"""figured: show your work.

Verify that every number in an LLM-generated answer traces to the rows it was derived from,
directly or as a sum, difference, ratio, or percentage of them.

    >>> from figured import trace
    >>> report = trace("California has 39.3 million people.", [{"state": "CA", "pop": 39346023}])
    >>> report.ok
    True

`ground` checks the identifiers, emails, URLs, dates and amounts of a free-text answer against the
sources it was written from (retrieved passages, tool results).
"""

from figured.blame import blame
from figured.core import trace
from figured.evidence import build_evidence
from figured.extract import Figure, extract_numbers
from figured.policy import DERIVATIONS, LENIENT, STRICT, Policy
from figured.report import Report, Result

__version__ = "0.5.0"
__all__ = [
    "DERIVATIONS",
    "LENIENT",
    "STRICT",
    "Figure",
    "Policy",
    "Report",
    "Result",
    "__version__",
    "blame",
    "build_evidence",
    "extract_numbers",
    "ground",
    "trace",
]


def __getattr__(name: str) -> object:
    # ground() pulls in the agent checks; `import figured` for trace() alone stays light
    if name in ("ground", "GroundReport"):
        from figured import grounding

        return getattr(grounding, name)
    raise AttributeError(f"module 'figured' has no attribute {name!r}")
