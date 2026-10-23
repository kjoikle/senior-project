"""Dev smoke test: run text through a detector preset, mask, and unmask.

Run with: python -m privacy_layer.try_mask [--preset NAME] "Maya Chen works at Acme in Boston"
Presets are defined in adapters/presidio_presets.py.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections.abc import AsyncIterator

from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.presidio_presets import PRESETS
from privacy_layer.core.types import MaskedText
from privacy_layer.core.vault import PLACEHOLDER_PATTERN, Vault
from privacy_layer.steps.masking import mask
from privacy_layer.steps.unmasking import unmask


async def _chunks(text: MaskedText, size: int = 3) -> AsyncIterator[MaskedText]:
    # Small chunks, so placeholders get split the way a streamed reply splits them.
    for i in range(0, len(text), size):
        yield MaskedText(text[i : i + size])


async def _restore(masked: MaskedText, vault: Vault) -> str:
    return "".join([part async for part in unmask(_chunks(masked), vault)])


def _aliases_only(text: str, masked: MaskedText, vault: Vault) -> bool:
    """True if every placeholder in `masked` stands for a known spelling of its
    entity in `text`, so the restored text differs only by alias expansion
    ("Maya" restored as "Maya Chen")."""
    parts = re.split(f"({PLACEHOLDER_PATTERN.pattern})", masked)
    literal = "".join("(.+?)" if i % 2 else re.escape(part) for i, part in enumerate(parts))
    m = re.fullmatch(literal, text, re.S)
    aliases = vault.aliases()
    return m is not None and all(
        aliases.get(" ".join(original.casefold().split())) == placeholder
        for original, placeholder in zip(m.groups(), parts[1::2])
    )


def main(text: str, preset: str) -> int:
    detector = PresidioDetector(PRESETS[preset])

    print(f"preset: {preset}")
    print("spans (before overlap resolution):")
    for span in sorted(detector.detect(text), key=lambda s: s.start):
        print(f"  {span.entity_type:<18} {span.score:.2f}  {text[span.start : span.end]!r}")

    vault = Vault()
    masked = mask(text, detector, vault)
    restored = asyncio.run(_restore(masked, vault))
    print(f"masked:   {masked}")
    print(f"restored: {restored}")
    ok = restored == text or _aliases_only(text, masked, vault)
    if restored == text:
        print("round trip: OK")
    else:
        print("round trip: OK (aliases restored to full form)" if ok else "round trip: MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("text")
    parser.add_argument("--preset", choices=sorted(PRESETS), default="default")
    args = parser.parse_args()
    sys.exit(main(args.text, args.preset))
