"""Placeholder <-> original mapping for one conversation.

Placeholders are stable: the same entity always maps to the same placeholder
for the life of the conversation. The vault lives inside ConversationState and
never leaves the backend.

One entity can be written several ways. Lookups ignore case, whitespace and
entity type ("Maya", "MAYA" and a LOCATION "maya" are one entity), and a
multi-word PERSON also answers to each of its name parts: after "Maya Chen" is
[PERSON_1], a bare "Maya" is [PERSON_1] too. A placeholder restores to the
longest form seen, so that "Maya" restores as "Maya Chen".
"""

from __future__ import annotations

import copy
import re
import string

# Masker and unmasker both depend on this format; change it here only.
PLACEHOLDER_OPEN = "["
PLACEHOLDER_CLOSE = "]"
PLACEHOLDER_PATTERN = re.compile(r"\[[A-Z_]+_\d+\]")
MAX_PLACEHOLDER_LEN = 40

PERSON = "PERSON"
# Name parts that don't identify anyone, so they never become aliases.
_HONORIFICS = frozenset({"mr", "mrs", "ms", "mx", "miss", "dr", "prof", "sir", "jr", "sr"})
_STRIP = string.punctuation + "‘’“”"


def normalize_spelling(text: str) -> str:
    """The form spellings are compared in: case and whitespace insensitive."""
    return " ".join(text.casefold().split())


def _name_parts(name: str) -> frozenset[str]:
    parts = (p.strip(_STRIP) for p in normalize_spelling(name).split())
    return frozenset(p for p in parts if len(p) >= 2 and p not in _HONORIFICS)


class Vault:
    def __init__(self) -> None:
        self._by_alias: dict[str, str] = {}  # normalized spelling -> placeholder
        self._by_placeholder: dict[str, str] = {}  # placeholder -> original it restores to
        self._type_of: dict[str, str] = {}
        self._counters: dict[str, int] = {}

    def placeholder_for(self, original: str, entity_type: str) -> str:
        key = normalize_spelling(original)
        placeholder = self._by_alias.get(key)
        if placeholder is None and entity_type == PERSON:
            placeholder = self._same_person(original)
        if placeholder is None:
            n = self._counters.get(entity_type, 0) + 1
            self._counters[entity_type] = n
            placeholder = f"{PLACEHOLDER_OPEN}{entity_type}_{n}{PLACEHOLDER_CLOSE}"
            self._by_placeholder[placeholder] = original
            self._type_of[placeholder] = entity_type
        self._by_alias.setdefault(key, placeholder)
        if self._type_of[placeholder] == PERSON:
            if len(_name_parts(original)) > len(_name_parts(self._by_placeholder[placeholder])):
                self._by_placeholder[placeholder] = original
            if len(_name_parts(original)) > 1:
                # setdefault: a part shared by two people stays with the first one.
                for part in _name_parts(original):
                    self._by_alias.setdefault(part, placeholder)
        return placeholder

    def _same_person(self, name: str) -> str | None:
        """An existing PERSON whose name parts are a subset or superset of this
        name's ("Maya" and "Maya Chen"), but not one that only shares a part
        ("Maya Chen" and "Maya Patel")."""
        parts = _name_parts(name)
        if not parts:
            return None
        for placeholder, original in self._by_placeholder.items():
            if self._type_of[placeholder] != PERSON:
                continue
            known = _name_parts(original)
            if known and (known <= parts or parts <= known):
                return placeholder
        return None

    def knows(self, spelling: str) -> bool:
        """Whether this spelling (or a name part of a known PERSON) is in the vault."""
        return normalize_spelling(spelling) in self._by_alias

    def copy(self) -> Vault:
        """An independent copy, for dry runs that must not change numbering."""
        return copy.deepcopy(self)

    def original_for(self, placeholder: str) -> str | None:
        return self._by_placeholder.get(placeholder)

    def entity_type_of(self, placeholder: str) -> str | None:
        return self._type_of.get(placeholder)

    def aliases(self) -> dict[str, str]:
        """Every known spelling (normalized) -> its placeholder, for re-masking."""
        return dict(self._by_alias)

    def entity_counts(self) -> dict[str, int]:
        """Entity type -> number of distinct entities masked under it."""
        return dict(self._counters)
