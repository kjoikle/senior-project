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

# The challenger from the plan: a Qwen3.5-4B decision tune, 3.4GB at Q4. Rejected: on the first
# 50 PUPA rows it kept most of the user's details clear (27% identifying leaks vs. 6.5% for
# STANDARD), at the same speed. Kept for comparison.
# Pull with: ollama pull hf.co/org2ai/Wald-4B-GGUF
# A thinking model: with thinking on, it writes ~100 tokens of reasoning before the JSON,
# which come first in the logprobs and slow every request. So thinking is off.
WALD = DecisionConfig(model="hf.co/org2ai/Wald-4B-GGUF", think=False)

PRESETS = {
    "standard": STANDARD,
    "small": SMALL,
    "wald": WALD,
}
