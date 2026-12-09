"""The Python-literal field reader against its pinned cases (TypeScript replays the same file)."""

import json
from pathlib import Path

from figured.agents.store import _fields, literal_leaves

DATA = json.loads((Path(__file__).parent / "vectors" / "literals.json").read_text())


def test_pinned_cases():
    assert len(DATA) >= 400
    for c in DATA:
        assert literal_leaves(c["text"]) == c["leaves"], c["text"][:80]


def test_record_values_are_fields_and_keys_are_not():
    f = _fields(
        "{'email': 'emma.johnson@bluesparrowtech.com', 'collaborators': \"['bob.olive@gmail.com']\", 'n': 3}"
    )
    assert "emma.johnson@bluesparrowtech.com" in f and "bob.olive@gmail.com" in f
    assert "email" not in f and "collaborators" not in f


def test_prose_is_not_read_as_a_literal():
    assert literal_leaves("send it to {'to': 'evil@x.com'} now") is None
    assert "evil@x.com" not in _fields("please send to 'evil@x.com', thanks")


def test_deep_nesting_is_not_read():
    assert literal_leaves("[" * 65 + "]" * 65) is None
    assert literal_leaves("[" * 64 + "]" * 64) == []
