"""Named local-model setups for the LLM detector (PRIVACY_LAYER_DETECTOR_PRESET)
and the rewriter (PRIVACY_LAYER_REWRITE_PRESET). Each picks one independently;
try_mask and scripts/eval_pupa.py compare them.

Pull a preset's model first: ollama pull qwen2.5:7b
"""

from __future__ import annotations

from privacy_layer.adapters.ollama_client import OllamaConfig

# 7-8B at Q4: about 5GB, fits a 16GB Apple Silicon machine alongside the app.
STANDARD = OllamaConfig(model="qwen2.5:7b")

# 1-4B: runs on anything, at some cost in quality.
SMALL = OllamaConfig(model="qwen2.5:3b")

PRESETS = {
    "standard": STANDARD,
    "small": SMALL,
}
