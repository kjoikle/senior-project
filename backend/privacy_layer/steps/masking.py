from __future__ import annotations

from privacy_layer.core.ports import Detector
from privacy_layer.core.types import MaskedText, Span
from privacy_layer.core.vault import Vault


def mask(text: str, detector: Detector, vault: Vault) -> MaskedText:
    """Replace every detected span with its stable placeholder.

    Detector errors propagate: masking fails closed.
    """
    spans = _resolve_overlaps(detector.detect(text))
    out: list[str] = []
    cursor = 0
    for span in spans:
        out.append(text[cursor : span.start])
        out.append(vault.placeholder_for(text[span.start : span.end], span.entity_type))
        cursor = span.end
    out.append(text[cursor:])
    return MaskedText("".join(out))


def _resolve_overlaps(spans: list[Span]) -> list[Span]:
    """Keep a non-overlapping subset, sorted by start.

    Longest span wins, then higher score: a shorter span inside a longer one
    (a URL inside an email address) would leave the rest of the longer one in
    clear text.
    """
    kept: list[Span] = []
    for span in sorted(spans, key=lambda s: (-(s.end - s.start), -s.score)):
        if all(span.end <= k.start or span.start >= k.end for k in kept):
            kept.append(span)
    return sorted(kept, key=lambda s: s.start)
