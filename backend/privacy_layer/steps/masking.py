from __future__ import annotations

from privacy_layer.core.ports import Detector
from privacy_layer.core.types import MaskedText
from privacy_layer.core.vault import Vault


def mask(text: str, detector: Detector, vault: Vault) -> MaskedText:
    """Replace every detected span with its stable placeholder.

    Detector errors propagate: masking fails closed.
    """
    spans = sorted(detector.detect(text), key=lambda s: s.start)
    out: list[str] = []
    cursor = 0
    for span in spans:
        if span.start < cursor:
            continue  # overlapping span; the earlier one already covers it
        out.append(text[cursor : span.start])
        out.append(vault.placeholder_for(text[span.start : span.end], span.entity_type))
        cursor = span.end
    out.append(text[cursor:])
    return MaskedText("".join(out))
