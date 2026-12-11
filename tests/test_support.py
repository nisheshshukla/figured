"""`GroundReport.support()`: how much of each answer sentence one source sentence holds, on request."""

from __future__ import annotations

from figured.grounding import ground

SOURCE = "The Eiffel Tower stands in Paris. Gustave Eiffel's company built it for the 1889 World's Fair."


def test_each_sentence_with_its_best_source_sentence() -> None:
    r = ground("The Eiffel Tower stands in Paris. Its lattice was painted green by hand.", [SOURCE])
    first, second = r.support()
    assert (first["start"], first["end"], first["unsupported_share"]) == (0, 33, 0.0)
    assert first["source"] == "source1"
    assert first["quote"] == {"start": 0, "end": 33, "text": "The Eiffel Tower stands in Paris."}
    assert second["unsupported_share"] == 1.0
    assert second["missing"] == ["lattice", "painted", "green", "hand"]
    assert "source" not in second and "quote" not in second
    assert r.support_score() == 1.0


def test_not_part_of_the_verdict() -> None:
    r = ground("Its lattice was painted green by hand.", [SOURCE])
    before = r.to_dict()
    assert r.ok and r.support_score() == 1.0
    assert r.to_dict() == before
    assert r.support() is r.support()  # computed once


def test_short_sentences_are_not_scored() -> None:
    r = ground("Yes. It is.", [SOURCE])
    assert r.support() == [] and r.support_score() == 0.0


def test_the_question_counts_and_a_tie_goes_to_the_earlier_sentence() -> None:
    r = ground("Paris holds the tower and the fair.", ["The tower is tall."], question="Paris and the fair?")
    (s,) = r.support()
    # the question holds "Paris" and "fair", source1 only "tower"; sources come first, the question last
    assert (s["source"], s["unsupported_share"], s["missing"]) == ("question", 0.5, ["holds"])
    r = ground("The tower stands tall today.", ["The tower stands.", "The tower stands tall."])
    assert r.support()[0]["source"] == "source2"
    r = ground("The tower stands proud.", ["The tower stands.", "A tower stands."])
    assert r.support()[0]["quote"]["text"] == "The tower stands."


def test_words_are_stemmed_crudely_and_numbers_kept_whole() -> None:
    # six letters: "buildings" and "building" meet, "painted" and "paint" do not; "1,889" is "1889"
    r = ground("The buildings were finished in 1,889 days.", ["The building was finished in 1889 days."])
    assert r.support()[0]["unsupported_share"] == 0.0
    r = ground("The fence was painted twice.", ["They paint the fence twice."])
    assert r.support()[0]["missing"] == ["painted"]


def test_a_long_source_is_indexed_once_with_the_same_rows(monkeypatch) -> None:
    # a source over 2,000 characters is indexed whole, once, and reused; the rows are what a fresh read gives
    from figured import support as sup

    filler = "".join(f"Vendor {k} shipped crates of copper wire to the depot in May. " for k in range(60))
    long = filler + "The board approved a dividend of 22,027 in fiscal 2023. Copper wire shipped late."
    short = "The board approved a buyback. Copper wire shipped late."
    answer = "The board approved a dividend of 22,027 in 2023. Copper wire shipped late in May!"
    given = [("tool:a", long), ("tool:b", short)]
    sup._source_index.cache_clear()
    cached = [sup.support(answer, given), sup.support(answer, given, letters=True, min_words=1)]
    assert sup.support(answer, given) == cached[0]
    assert sup._source_index.cache_info()[:2] == (1, 2)  # (hits, misses): one read per source and mode
    monkeypatch.setattr(sup, "_INDEX_MIN", 10**9)  # every source read fresh, for the answer's words alone
    fresh = [sup.support(answer, given), sup.support(answer, given, letters=True, min_words=1)]
    assert cached == fresh
    assert cached[0][1]["source"] == "a"  # a tie goes to the earlier source
