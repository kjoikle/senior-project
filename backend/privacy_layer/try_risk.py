"""Dev tool: mask text with Presidio, then run it through risk presets side by side.

Run with: python -m privacy_layer.try_risk [--preset NAME ...] [--model NAME ...] [--infer] "text"
Presets are defined in adapters/risk_presets.py; --model tries any pulled Ollama
model with default settings. --infer treats each text argument as one user message
of a conversation and prints the inference profile instead of findings.
Needs a running Ollama (ollama serve) and the presets' models pulled.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

from privacy_layer.adapters import presidio_presets
from privacy_layer.adapters.ollama_risk import OllamaRiskAnalyzer, RiskConfig
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.risk_presets import PRESETS
from privacy_layer.core.types import MaskedMessage, MaskedText
from privacy_layer.core.vault import Vault
from privacy_layer.steps.masking import mask
from privacy_layer.steps.risk import check_quotes


async def _run(name: str, risk: OllamaRiskAnalyzer, masked: list[MaskedText], infer: bool) -> None:
    print(f"\n=== {name} ({risk.config.model}) ===")
    start = time.perf_counter()
    try:
        if infer:
            messages = [MaskedMessage(role="user", content=m) for m in masked]
            for i in await risk.infer(messages):
                print(f"  [{i.confidence:<6}] {i.attribute}: {i.value}")
                print(f"           {i.rationale}")
        else:
            [message] = masked
            raw = await risk.analyze(message)
            checked = check_quotes(raw, message)
            for f, before in zip(checked, raw, strict=True):
                print(f"  [{f.severity:<6}] {f.category}: {f.description}")
                if before.quote is not None:
                    flag = "" if f.quote is not None else "  (not in message, dropped)"
                    print(f"           quote: {before.quote!r}{flag}")
                if f.suggestion:
                    print(f"           safer: {f.suggestion}")
            if not raw:
                print("  (no findings)")
    except RuntimeError as e:
        print(f"  ERROR: {e}")
    print(f"  {time.perf_counter() - start:.1f}s")


def main(texts: list[str], presets: list[str], models: list[str], infer: bool) -> int:
    if not infer and len(texts) != 1:
        print("give exactly one text, or use --infer for a conversation", file=sys.stderr)
        return 2
    detector = PresidioDetector(presidio_presets.DEFAULT)
    vault = Vault()
    masked = [mask(text, detector, vault) for text in texts]
    for m in masked:
        print(f"masked: {m}")

    analyzers = [(name, OllamaRiskAnalyzer(PRESETS[name])) for name in presets]
    analyzers += [(model, OllamaRiskAnalyzer(RiskConfig(model=model))) for model in models]
    for name, risk in analyzers:
        asyncio.run(_run(name, risk, masked, infer))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("texts", nargs="+")
    parser.add_argument("--preset", choices=sorted(PRESETS), action="append", default=[])
    parser.add_argument("--model", action="append", default=[])
    parser.add_argument("--infer", action="store_true")
    args = parser.parse_args()
    presets = args.preset or ([] if args.model else ["standard"])
    sys.exit(main(args.texts, presets, args.model, args.infer))
