"""Dev smoke test: run text through a detector preset, mask, and unmask.

Run with: python -m privacy_layer.try_mask [--preset NAME] "Maya Chen works at Acme in Boston"
Presets are defined in adapters/presidio_presets.py.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator

from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.presidio_presets import PRESETS
from privacy_layer.core.types import MaskedText
from privacy_layer.core.vault import Vault
from privacy_layer.steps.masking import mask
from privacy_layer.steps.unmasking import unmask


async def _chunks(text: MaskedText, size: int = 3) -> AsyncIterator[MaskedText]:
    # Small chunks, so placeholders get split the way a streamed reply splits them.
    for i in range(0, len(text), size):
        yield MaskedText(text[i : i + size])


async def _restore(masked: MaskedText, vault: Vault) -> str:
    return "".join([part async for part in unmask(_chunks(masked), vault)])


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
    ok = restored == text
    print("round trip: OK" if ok else "round trip: MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("text")
    parser.add_argument("--preset", choices=sorted(PRESETS), default="default")
    args = parser.parse_args()
    sys.exit(main(args.text, args.preset))
