"""Dev smoke test: run text through a detector preset, mask, and unmask.

Run with: python -m privacy_layer.try_mask [--preset NAME] "Maya Chen works at Acme in Boston"
Presets are defined in adapters/presidio_presets.py.

Both options below need Ollama, with presets from adapters/llm_presets.py:
  --llm [--llm-preset NAME]          a local model detects the values to mask instead of Presidio
  --rewrite [--rewrite-preset NAME]  a local model rewords the text first; the rest runs on that
  --decide [--decide-preset NAME]    Presidio (--preset) finds spans, then a local model decides
                                     which to mask (presets from adapters/decision_presets.py)
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections.abc import AsyncIterator

from privacy_layer.adapters import decision_presets, llm_presets
from privacy_layer.adapters.decision_detector import DecisionDetector
from privacy_layer.adapters.ollama_detector import OllamaDetector
from privacy_layer.adapters.ollama_rewriter import OllamaRewriter
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.presidio_presets import PRESETS
from privacy_layer.core.ports import Detector
from privacy_layer.core.types import MaskedText, Span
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


class _Fixed:
    def __init__(self, spans: list[Span]) -> None:
        self._spans = spans

    def detect(self, text: str) -> list[Span]:
        return self._spans


def main(
    text: str, preset: str, llm: str | None = None, rewrite: str | None = None, decide: str | None = None
) -> int:
    if rewrite is not None:
        text = asyncio.run(OllamaRewriter(llm_presets.PRESETS[rewrite]).rewrite(text))
        print(f"rewrite preset: {rewrite}")
        print(f"rewrite:  {text}")
    detector: Detector
    if llm is not None:
        detector = OllamaDetector(llm_presets.PRESETS[llm])
        print(f"llm preset: {llm}")
    elif decide is not None:
        decider = DecisionDetector(PresidioDetector(PRESETS[preset]), decision_presets.PRESETS[decide])
        decision = decider.decide(text)
        print(f"preset: {preset}, decision preset: {decide}")
        print("fell back: masking every candidate" if decision.fell_back else "p(mask) per spelling asked:")
        for spelling, p in decision.p_mask.items():
            verdict = "mask" if p >= decider.config.threshold else "keep clear"
            print(f"  {p:.2f}  {verdict:<10}  {spelling!r}")
        detector = _Fixed(decision.spans)
    else:
        detector = PresidioDetector(PRESETS[preset])
        print(f"preset: {preset}")
    spans = detector.detect(text)
    print("spans (before overlap resolution):")
    for span in sorted(spans, key=lambda s: s.start):
        print(f"  {span.entity_type:<18} {span.score:.2f}  {text[span.start : span.end]!r}")

    vault = Vault()
    masked = mask(text, _Fixed(spans), vault)  # the spans above, without a second model call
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
    parser.add_argument("--preset", choices=sorted(PRESETS), default="trf")
    parser.add_argument("--llm", action="store_true", help="detect with a local model instead of Presidio")
    parser.add_argument("--llm-preset", choices=sorted(llm_presets.PRESETS), default="standard")
    parser.add_argument("--decide", action="store_true", help="let a local model decide which Presidio spans to mask")
    parser.add_argument("--decide-preset", choices=sorted(decision_presets.PRESETS), default="standard")
    parser.add_argument("--rewrite", action="store_true", help="reword with a local model before masking")
    parser.add_argument("--rewrite-preset", choices=sorted(llm_presets.PRESETS), default="standard")
    args = parser.parse_args()
    sys.exit(
        main(
            args.text,
            args.preset,
            args.llm_preset if args.llm else None,
            args.rewrite_preset if args.rewrite else None,
            args.decide_preset if args.decide else None,
        )
    )
