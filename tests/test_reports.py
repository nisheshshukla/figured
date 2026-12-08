"""The cross-language contract is current: Python's reports equal tests/vectors/reports.json, the file
the TypeScript package is tested against. A behaviour change fails here until the file is refreshed
with `python -m tests.export_reports`, so the two implementations cannot drift silently."""

from __future__ import annotations

import json

from figured import __version__

from .export_reports import VECTORS, VECTORS_VERSION, build, dump


def test_reports_file_is_current() -> None:
    current = (VECTORS / "reports.json").read_text()
    assert dump(build()) == current, "reports changed; run `python -m tests.export_reports` if intended"


def test_vectors_version_is_shared() -> None:
    data = json.loads((VECTORS / "reports.json").read_text())
    assert data["vectors_version"] == VECTORS_VERSION
    package = VECTORS.parent.parent / "js" / "package.json"
    if package.exists():  # absent from the sdist, which ships the Python package alone
        assert json.loads(package.read_text())["figured"]["vectorsVersion"] == VECTORS_VERSION
    assert __version__  # both packages version independently; the vector set is the shared link
