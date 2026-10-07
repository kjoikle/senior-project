"""Placeholder <-> original mapping for one conversation.

Placeholders are stable: the same original always maps to the same placeholder
for the life of the conversation. The vault lives inside ConversationState and
never leaves the backend.
"""

from __future__ import annotations

import re

# Masker and unmasker both depend on this format; change it here only.
PLACEHOLDER_OPEN = "["
PLACEHOLDER_CLOSE = "]"
PLACEHOLDER_PATTERN = re.compile(r"\[[A-Z_]+_\d+\]")
MAX_PLACEHOLDER_LEN = 40


class Vault:
    def __init__(self) -> None:
        self._by_original: dict[tuple[str, str], str] = {}
        self._by_placeholder: dict[str, str] = {}
        self._counters: dict[str, int] = {}

    def placeholder_for(self, original: str, entity_type: str) -> str:
        key = (entity_type, original)
        if key not in self._by_original:
            n = self._counters.get(entity_type, 0) + 1
            self._counters[entity_type] = n
            placeholder = f"{PLACEHOLDER_OPEN}{entity_type}_{n}{PLACEHOLDER_CLOSE}"
            self._by_original[key] = placeholder
            self._by_placeholder[placeholder] = original
        return self._by_original[key]

    def original_for(self, placeholder: str) -> str | None:
        return self._by_placeholder.get(placeholder)

    def entity_counts(self) -> dict[str, int]:
        """Entity type -> number of distinct originals masked under it."""
        return dict(self._counters)
