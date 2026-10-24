"""Named OllamaRiskAnalyzer setups. app.py picks one (PRIVACY_LAYER_RISK_PRESET);
try_risk and scripts/eval_risk.py compare them.

Pull a preset's model first: ollama pull qwen2.5:7b
"""

from __future__ import annotations

from privacy_layer.adapters.ollama_risk import RiskConfig

# 7-8B at Q4: about 5GB, fits a 16GB Apple Silicon machine alongside the app.
STANDARD = RiskConfig(model="qwen2.5:7b")

# 1-4B: runs on anything, at some cost in quality.
SMALL = RiskConfig(model="qwen2.5:3b")

PRESETS = {
    "standard": STANDARD,
    "small": SMALL,
}
