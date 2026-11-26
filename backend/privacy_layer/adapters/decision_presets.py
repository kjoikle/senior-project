"""Named decision-model setups for DecisionDetector. scripts/eval_pupa.py
(--decision-preset) and try_mask (--decide-preset) compare them.

Pull a preset's model first: ollama pull qwen2.5:7b
"""

from __future__ import annotations

from privacy_layer.adapters.decision_detector import DecisionConfig

# 7-8B at Q4: about 5GB. The default: no identifying leaks on the probe prompts (its errors
# mask a topic), ~1s per message warm.
STANDARD = DecisionConfig(model="qwen2.5:7b")

# 1-4B: faster, but on the probe prompts it called nearly every topic the user's own (masks
# almost everything). Kept for comparison.
SMALL = DecisionConfig(model="qwen2.5:3b")

# The challenger from the plan: a Qwen3.5-4B decision tune, ~3GB at Q4. Unverified;
# pull with: ollama pull hf.co/org2ai/Wald-4B-GGUF
WALD = DecisionConfig(model="hf.co/org2ai/Wald-4B-GGUF")

PRESETS = {
    "standard": STANDARD,
    "small": SMALL,
    "wald": WALD,
}
