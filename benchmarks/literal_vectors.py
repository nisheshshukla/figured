"""Pinned cases for the Python-literal field reader (store.literal_leaves): records printed by repr(),
then lowercased as a source is, and broken copies of them. Writes tests/vectors/literals.json, which the
TypeScript tests replay.

    python benchmarks/literal_vectors.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from figured.agents.store import literal_leaves

OUT = Path(__file__).resolve().parent.parent / "tests" / "vectors" / "literals.json"
WORDS = [
    "emma.johnson@bluesparrowtech.com",
    "bob's",
    'say "hi"',
    "line\nbreak",
    "tab\there",
    "back\\slash",
    "ünïcødé",
    "日本",
    "P025",
    "ORDER-104674",
    "https://example.org/a?b=c",
    "",
    " ",
    "[]",
    "{}",
    "it's {}",
    "€12,50",
    "\x07bell",
    "🙂",
    "ssh-rsa AAAAB3Nza",
    "None",
    "True",
]


def value(rng: random.Random, depth: int) -> object:
    r = rng.random()
    if depth > 3 or r < 0.45:
        return rng.choice([*WORDS, rng.randint(-99, 10**6), rng.random() * 100, True, False, None])
    if r < 0.6:
        return repr([value(rng, depth + 1) for _ in range(rng.randint(0, 3))])  # a literal inside a string
    if r < 0.75:
        return [value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
    if r < 0.82:
        return tuple(value(rng, depth + 1) for _ in range(rng.randint(0, 3)))
    if r < 0.85:
        return {rng.choice(WORDS[:12]) for _ in range(rng.randint(1, 3))}
    return {
        rng.choice([*WORDS[:10], "Email", "collaborators", 7]): value(rng, depth + 1)
        for _ in range(rng.randint(0, 4))
    }


def cases(n: int = 400, seed: int = 5) -> list[dict[str, object]]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        top = rng.random()
        if top < 0.4:
            rec: object = {
                rng.choice([*WORDS[:10], "Email", "stars", 7]): value(rng, 1)
                for _ in range(rng.randint(0, 5))
            }
        elif top < 0.8:
            rec = [value(rng, 1) for _ in range(rng.randint(0, 5))]
        else:
            rec = tuple(value(rng, 1) for _ in range(rng.randint(0, 4)))
        text = repr(rec)
        if i % 5 == 4:  # broken: cut, a stray character, or prose around it
            cut = rng.choice(["cut", "stray", "prose", "depth"])
            if cut == "cut":
                text = text[: rng.randint(0, len(text))]
            elif cut == "stray":
                p = rng.randint(0, len(text))
                text = text[:p] + rng.choice("'\":,}])\\x") + text[p:]
            elif cut == "prose":
                text = f"note: {text} thanks"
            else:
                text = "[" * 70 + "'deep'" + "]" * 70
        low = text.lower()
        out.append({"text": low, "leaves": literal_leaves(low)})
    return out


if __name__ == "__main__":
    data = cases()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n")
    print(len(data), "cases,", sum(c["leaves"] is None for c in data), "not literals")
