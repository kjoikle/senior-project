"""Plain-text helpers shared by steps and adapters."""

from __future__ import annotations

import re


def find_whole_word(text: str, phrase: str) -> list[tuple[int, int]]:
    """(start, end) of every whole-word, any-case occurrence of phrase in text.
    Any run of whitespace in text matches a space in phrase."""
    words = r"\s+".join(re.escape(w) for w in phrase.split())
    if not words:
        return []
    return [
        (m.start(), m.end())
        for m in re.finditer(rf"(?<!\w){words}(?!\w)", text, re.IGNORECASE)
    ]
