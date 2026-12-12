"""How much of each answer sentence a single source sentence holds: a ranking signal with a citation.

`GroundReport.support()` reads each sentence of the answer, finds the one source sentence that holds most of
its content words, and gives the share of those words it lacks (`unsupported_share`), the words no source
sentence holds at all, and the best sentence as a quote. `GroundReport.support_score()` is the worst
sentence's share.

It is not a verdict, and never part of `ok`. It counts words: a paraphrase scores badly, and a negation or a
swapped subject scores well. On RAGBench's ten general domains it ranks unsupported answers above supported
ones about as well as the judge baselines RAGBench publishes, at no model cost.

Content words are ASCII-lowercased words of three letters or more that are not stopwords, cut to six letters
(a crude stem); numbers are kept as written, without commas. A sentence with fewer than three is not scored.
Patterns use ASCII classes only and positions count code points, so Python and TypeScript read alike.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable
from typing import Any

_SP = " \t\n\r\f\v"
# a sentence ends at ".", "!" or "?" before white space, or at a line break; the separator is the white
# space (`_bounds` starts it after the mark)
_SEPARATOR = re.compile(r"[.!?][ \t\n\r\f\v]+|\n+")
# both cases spelled out, so that text need not be lowered: lowering a long source costs more than reading it
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'\-]*|[0-9][0-9.,]*")
_LETTERS = re.compile(r"[a-z]+")
# words of letters alone, for `extractive`: numbers are left to `ground`'s value check, and an apostrophe ends
# a word ("Eiffel's" reads as "Eiffel")
_LETTER_WORD = re.compile(r"[A-Za-z][A-Za-z\-]*")
_STOP = frozenset(
    [
        "about", "above", "according", "after", "again", "against", "all", "also", "and", "answer", "any",
        "are", "based", "because", "been", "before", "being", "below", "between", "both", "but", "can",
        "context", "could", "did", "does", "doing", "document", "documents", "down", "during", "each", "few",
        "for", "from", "further", "given", "had", "has", "have", "having", "her", "here", "hers", "herself",
        "him", "himself", "his", "how", "however", "include", "includes", "including", "information", "into",
        "its", "itself", "just", "like", "may", "mentioned", "might", "more", "most", "must", "myself", "nor",
        "not", "now", "off", "once", "one", "only", "other", "our", "ours", "ourselves", "out", "over", "own",
        "passage", "passages", "provided", "question", "same", "shall", "she", "should", "some", "stated",
        "such", "text", "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
        "therefore", "these", "they", "this", "those", "three", "through", "thus", "too", "two", "under",
        "until", "use", "used", "using", "very", "was", "well", "were", "what", "when", "where", "which",
        "while", "who", "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
        "yourselves",
    ]
)  # fmt: skip
MIN_WORDS = 3  # a sentence with fewer content words is not scored
# each word's stem, kept across calls (`_stem` depends on the word alone); cleared past `_STEMS_MAX` words
_STEMS: dict[str, str] = {}
_STEMS_MAX = 50_000


def _bounds(text: str) -> list[tuple[int, int]]:
    """Where each sentence of `text` stands, white space untrimmed."""
    out: list[tuple[int, int]] = []
    pos = 0
    for m in _SEPARATOR.finditer(text):
        out.append((pos, m.start() + 1 if text[m.start()] in ".!?" else m.start()))
        pos = m.end()
    out.append((pos, len(text)))
    return out


def _trim(text: str, s: int, e: int) -> tuple[int, int]:
    while s < e and text[s] in _SP:
        s += 1
    while e > s and text[e - 1] in _SP:
        e -= 1
    return s, e


def _stem(w: str) -> str:
    """A word's content stem; "" for a stopword or a word under three characters."""
    w = w.lower()  # an ASCII word: `_WORD` matches no other
    if len(w) <= 2 or w in _STOP:
        return ""
    w = w.strip("'-.,")
    return w[:6] if _LETTERS.fullmatch(w) else w.replace(",", "")


def _label(ref: str) -> str:
    s = ref[5:] if ref.startswith("tool:") else ref
    s = s.rsplit("@", 1)[0] if "@" in s else s
    return {"user": "question"}.get(s, s)


def support(
    answer: str,
    given: Iterable[tuple[str, str]],
    *,
    min_words: int = MIN_WORDS,
    letters: bool = False,
    drop: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Each scored sentence of `answer`, against the sentences of `given` (`(reference, text)` pairs, in
    order; a tie goes to the earlier sentence). A sentence is scored from `min_words` content words; with
    `letters`, words are read without their digits and numbers not at all; stems in `drop` are not content
    words. What it gives for each:

    - `start`, `end`, `text`: the sentence in the answer;
    - `unsupported_share`: the share of its content words the best source sentence lacks, 0 to 1;
    - `missing`: its words that no source sentence holds, as written but for punctuation around them;
    - `source` and `quote` (`start`, `end`, `text`): the best source sentence, when one holds any word."""
    stems = _STEMS
    if len(stems) > _STEMS_MAX:
        stems.clear()
    word = _LETTER_WORD if letters else _WORD
    scored: list[tuple[int, int, list[tuple[str, str]]]] = []
    for s, e in _bounds(answer):
        words = []  # (stem, the word as written)
        for w in word.findall(answer, s, e):
            st = stems.get(w)
            if st is None:
                st = stems[w] = _stem(w)
            if st and st not in drop:
                words.append((st, w))
        if len(words) >= min_words:
            scored.append((*_trim(answer, s, e), words))
    if not scored:
        return []
    wanted = {w for _, _, words in scored for w, _ in words}
    # each source's sentences, and for each stem the answer uses, the sentences holding it (in order)
    sources: list[tuple[str, str, list[tuple[int, int]], dict[str, list[int]]]] = []
    held: set[str] = set()
    for ref, raw in given:
        if len(raw) > _INDEX_MIN:
            bounds, index = _source_index(raw, letters)
        else:
            bounds, index = _index(raw, letters, wanted)
        sources.append((ref, raw, bounds, index))
        held.update(w for w in wanted if w in index)
    out: list[dict[str, Any]] = []
    for s, e, words in scored:
        counts: dict[str, int] = {}
        for w, _ in words:
            counts[w] = counts.get(w, 0) + 1
        best, at = 0, (-1, -1)  # at: (source, sentence), the earliest of the best
        for k, (_, _, _, index) in enumerate(sources):
            score: dict[int, int] = {}
            for w, c in counts.items():
                for u in index.get(w, ()):
                    score[u] = score.get(u, 0) + c
            for u, c in score.items():
                if c > best or (c == best and (k, u) < at):
                    best, at = c, (k, u)
        missing: list[str] = []
        gone: set[str] = set()
        for w, written in words:
            if w not in held and w not in gone:
                gone.add(w)
                missing.append(written.strip("'-.,"))
        item: dict[str, Any] = {
            "start": s,
            "end": e,
            "text": answer[s:e],
            "unsupported_share": 1 - best / len(words),
            "missing": missing,
        }
        if at[0] >= 0:
            ref, raw, bounds, _ = sources[at[0]]
            qs, qe = _trim(raw, *bounds[at[1]])
            item["source"] = _label(ref)
            item["quote"] = {"start": qs, "end": qe, "text": raw[qs:qe]}
        out.append(item)
    return out


def _index(
    raw: str, letters: bool, wanted: set[str] | None = None
) -> tuple[list[tuple[int, int]], dict[str, list[int]]]:
    """A source's sentences, and for each stem (each one in `wanted`, when given) the sentences holding it."""
    stems = _STEMS
    word = _LETTER_WORD if letters else _WORD
    bounds = _bounds(raw)
    index: dict[str, list[int]] = {}
    for u, (s, e) in enumerate(bounds):
        seen = set()
        for w in word.findall(raw, s, e):
            st = stems.get(w)
            if st is None:
                st = stems[w] = _stem(w)
            if st and (wanted is None or st in wanted):
                seen.add(st)
        for st in seen:
            index.setdefault(st, []).append(u)
    return bounds, index


# a long source is indexed once, for every answer checked against it (each field of an extraction, each
# answer of a batch): its sentences and every stem it holds, for the last `_INDEXED` long sources
_INDEX_MIN = 2000
_INDEXED = 64
_source_index = functools.lru_cache(maxsize=_INDEXED)(_index)


def stems(text: str) -> list[str]:
    """The content stems of `text`, in order, as `support` reads its words (numbers included)."""
    cache = _STEMS
    if len(cache) > _STEMS_MAX:
        cache.clear()
    out = []
    for w in _WORD.findall(text):
        st = cache.get(w)
        if st is None:
            st = cache[w] = _stem(w)
        if st:
            out.append(st)
    return out


def score(rows: list[dict[str, Any]]) -> float:
    """The worst sentence's share, 0 when no sentence is scored."""
    return max((r["unsupported_share"] for r in rows), default=0.0)
