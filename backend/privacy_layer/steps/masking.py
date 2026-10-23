from __future__ import annotations

import re

from privacy_layer.core.ports import Detector
from privacy_layer.core.types import MaskedText, Span
from privacy_layer.core.vault import Vault


def mask(text: str, detector: Detector, vault: Vault) -> MaskedText:
    """Replace every detected or already-known entity with its stable placeholder.

    Detector errors propagate: masking fails closed.
    """
    spans = _resolve_overlaps(detector.detect(text) + _known_spans(text, vault))
    out: list[str] = []
    cursor = 0
    for span in spans:
        out.append(text[cursor : span.start])
        out.append(vault.placeholder_for(text[span.start : span.end], span.entity_type))
        cursor = span.end
    out.append(text[cursor:])
    return MaskedText("".join(out))


def _known_spans(text: str, vault: Vault) -> list[Span]:
    """Every whole-word, any-case occurrence of a spelling already in the vault.

    Detection is per message, so a name caught in one turn can be missed in a
    later one ("tell priya"); the vault doubles as a deny list.
    """
    spans: list[Span] = []
    for alias, placeholder in vault.aliases().items():
        entity_type = vault.entity_type_of(placeholder)
        if entity_type is None:
            continue
        words = r"\s+".join(re.escape(w) for w in alias.split())
        for m in re.finditer(rf"(?<!\w){words}(?!\w)", text, re.IGNORECASE):
            spans.append(Span(start=m.start(), end=m.end(), entity_type=entity_type))
    return spans


def _resolve_overlaps(spans: list[Span]) -> list[Span]:
    """Merge overlapping spans into one span each, sorted by start.

    A group of transitively overlapping spans becomes one span covering all of
    them, typed by its longest member (then higher score). Dropping a partial
    overlap instead would leave its non-overlapping part in clear text.
    """
    groups: list[list[Span]] = []
    for span in sorted(spans, key=lambda s: s.start):
        if groups and span.start < max(s.end for s in groups[-1]):
            groups[-1].append(span)
        else:
            groups.append([span])
    merged: list[Span] = []
    for group in groups:
        top = max(group, key=lambda s: (s.end - s.start, s.score))
        merged.append(
            Span(
                start=group[0].start,
                end=max(s.end for s in group),
                entity_type=top.entity_type,
                score=top.score,
            )
        )
    return merged
