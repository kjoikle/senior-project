from __future__ import annotations

from privacy_layer.core.text import find_whole_word


def test_matches_any_case_and_every_occurrence() -> None:
    text = "Maya met MAYA."
    assert [text[s:e] for s, e in find_whole_word(text, "maya")] == ["Maya", "MAYA"]


def test_matches_across_a_whitespace_run() -> None:
    assert find_whole_word("ask Maya\n  Chen", "Maya Chen") == [(4, 15)]


def test_respects_word_boundaries() -> None:
    assert find_whole_word("Mayabelle and xMaya", "Maya") == []


def test_an_empty_phrase_matches_nothing() -> None:
    assert find_whole_word("anything", "  ") == []
