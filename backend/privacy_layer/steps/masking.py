from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from privacy_layer.core.ports import Detector
from privacy_layer.core.text import find_whole_word
from privacy_layer.core.types import MaskedText, Span, SpanDecision
from privacy_layer.core.vault import Vault, normalize_spelling


@dataclass(frozen=True)
class PlannedSpan:
    """One entity found in a message, and what masking will do with it."""

    start: int
    end: int
    entity_type: str
    spelling: str  # normalized, the key keep_clear is matched on
    kept_clear: bool  # sent as is: the user's choice, else the detector's suggestion
    known: bool  # already in the vault from an earlier turn
    suggested_clear: bool = False  # a deciding detector suggests keeping it clear
    undecided: bool = False  # the decision model failed for it, so it is masked


def mask(
    text: str,
    detector: Detector,
    vault: Vault,
    keep_clear: Collection[str] = (),
    mask_anyway: Collection[str] = (),
) -> MaskedText:
    """Replace every detected or already-known entity with its stable placeholder,
    except spellings the user chose to keep clear and ones the detector suggests
    keeping clear (unless listed in mask_anyway). See analyze().

    Detector errors propagate: masking fails closed.
    """
    return apply(text, analyze(text, detector, vault, keep_clear, mask_anyway), vault)


def analyze(
    text: str,
    detector: Detector,
    vault: Vault,
    keep_clear: Collection[str] = (),
    mask_anyway: Collection[str] = (),
) -> list[PlannedSpan]:
    """Decide what to mask without changing the vault.

    keep_clear holds normalized spellings (normalize_spelling). A span stays clear
    only if its whole text matches one, so anything else that is detected, or a
    merged span that is longer than what the user approved, is masked.

    A span the detector suggests keeping clear (`decision == "clear"`) also stays
    clear, unless the user listed it in mask_anyway or it is already in the
    vault: a detector's suggestion never unmasks an entity masked earlier.
    """
    keep = {normalize_spelling(k) for k in keep_clear}
    force_mask = {normalize_spelling(k) for k in mask_anyway}
    planned = []
    for span in _resolve_overlaps(detector.detect(text) + _known_spans(text, vault)):
        original = text[span.start : span.end]
        spelling = normalize_spelling(original)
        known = vault.knows(original)
        suggested = span.decision == "clear" and not known
        planned.append(
            PlannedSpan(
                start=span.start,
                end=span.end,
                entity_type=span.entity_type,
                spelling=spelling,
                kept_clear=spelling in keep or (suggested and spelling not in force_mask),
                known=known,
                suggested_clear=suggested,
                undecided=span.decision == "unavailable",
            )
        )
    return planned


def apply(text: str, spans: list[PlannedSpan], vault: Vault) -> MaskedText:
    """Write placeholders for every span not kept clear. Kept-clear text is left
    as is and never enters the vault."""
    return apply_with_placeholders(text, spans, vault)[0]


def apply_with_placeholders(
    text: str, spans: list[PlannedSpan], vault: Vault
) -> tuple[MaskedText, list[str | None]]:
    """apply(), plus each span's placeholder (None if kept clear), in span order."""
    out: list[str] = []
    placeholders: list[str | None] = []
    cursor = 0
    for span in spans:
        if span.kept_clear:
            placeholders.append(None)
            continue
        placeholder = vault.placeholder_for(text[span.start : span.end], span.entity_type)
        placeholders.append(placeholder)
        out.append(text[cursor : span.start])
        out.append(placeholder)
        cursor = span.end
    out.append(text[cursor:])
    return MaskedText("".join(out)), placeholders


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
        for start, end in find_whole_word(text, alias):
            spans.append(Span(start=start, end=end, entity_type=entity_type))
    return spans


def _resolve_overlaps(spans: list[Span]) -> list[Span]:
    """Merge overlapping spans into one span each, sorted by start.

    A group of transitively overlapping spans becomes one span covering all of
    them, typed by its longest member (then higher score). Dropping a partial
    overlap instead would leave its non-overlapping part in clear text. The
    merged span is suggested clear only if every member is, so a known or
    always-masked span inside the group keeps it masked.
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
                decision=_merged_decision(group),
            )
        )
    return merged


def _merged_decision(group: list[Span]) -> SpanDecision | None:
    decisions = {s.decision for s in group}
    if "unavailable" in decisions:
        return "unavailable"
    if decisions == {"clear"}:
        return "clear"
    if None in decisions:
        return None
    return "mask"
