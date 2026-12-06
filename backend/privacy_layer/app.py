"""Composition root: the only file that names concrete implementations.

Swapping a component (Presidio for FakeDetector, a proxy for EchoRouter, a
file-backed store) is an edit here and nowhere else. The endpoints themselves
are in api.py. Serve with:

    uvicorn privacy_layer.app:app --port 8000

Settings come from environment variables. backend/.env (gitignored; copy
.env.example) is loaded first, and anything already set in the shell wins.

PRIVACY_LAYER_CORS_ORIGINS (comma-separated) sets which UI origins may call it.

PRIVACY_LAYER_ROUTER picks where masked prompts go:
    echo    (default) replies with the masked prompt; no network
    openai  direct to an OpenAI-compatible API: OPENAI_API_KEY, OPENAI_MODEL,
            optional OPENAI_BASE_URL (e.g. https://openrouter.ai/api/v1)
    proxy   our hosted proxy (router-lambda/): PRIVACY_LAYER_PROXY_URL,
            PRIVACY_LAYER_PROXY_TOKEN
A missing variable stops startup rather than falling back (fail closed).

PRIVACY_LAYER_RISK picks the risk analyzer:
    ollama  (default) a local model via Ollama: PRIVACY_LAYER_RISK_PRESET
            (standard | small, see adapters/risk_presets.py), optional OLLAMA_BASE_URL
    fake    no findings or inferences; no model needed
Ollama being down doesn't stop startup: risk analysis only degrades.

PRIVACY_LAYER_DETECTOR picks how PII is found:
    decision  (default) Presidio finds spans, then a local model via Ollama
              suggests keeping topic spans clear (adapters/decision_detector.py):
              PRIVACY_LAYER_DECISION_PRESET (standard | small | wald, see
              adapters/decision_presets.py). The Presidio finder alone is the
              fast preview pass and what runs when the user turns decisions
              off in the UI. A model error masks everything (fail closed).
    presidio  Presidio alone: PRIVACY_LAYER_PRESIDIO_PRESET (trf, the
              default, needs en_core_web_trf | default (spaCy lg) | high_recall |
              spacy_small | gliner | gliner_low, see adapters/presidio_presets.py;
              gliner needs the [gliner] extra). Also the decision finder.
    llm       a local model via Ollama lists the values to mask (the LLM
              baseline): PRIVACY_LAYER_DETECTOR_PRESET (standard | small, see
              adapters/llm_presets.py). It only detects; it doesn't reword.

PRIVACY_LAYER_REWRITE picks whether messages are reworded before masking:
    off       (default) the message is masked as typed
    llm       a local model via Ollama generalizes identifying detail first:
              PRIVACY_LAYER_REWRITE_PRESET (standard | small, adapters/llm_presets.py)
Both LLM parts use OLLAMA_BASE_URL. Ollama being down then fails every turn
(fail closed).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv

from privacy_layer.adapters import decision_presets, llm_presets, presidio_presets, risk_presets
from privacy_layer.adapters.decision_detector import DecisionDetector
from privacy_layer.adapters.fakes import EchoRouter, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.adapters.ollama_detector import OllamaDetector
from privacy_layer.adapters.ollama_rewriter import OllamaRewriter
from privacy_layer.adapters.ollama_risk import OLLAMA_BASE_URL, OllamaRiskAnalyzer
from privacy_layer.adapters.openai_router import OPENAI_BASE_URL, OpenAIRouter
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.proxy_router import ProxyRouter
from privacy_layer.api import create_app
from privacy_layer.core.ports import Detector, Rewriter, RiskAnalyzer, Router
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.system_prompt import add_system_prompt

T = TypeVar("T")

DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def build_pipeline() -> Pipeline:
    detector, fast_detector = build_detectors()
    return Pipeline(
        detector=detector,
        fast_detector=fast_detector,
        rewriter=build_rewriter(),
        risk=build_risk(),
        router=build_router(),
        store=InMemoryConversationStore(),
        transforms=[add_system_prompt],
    )


def build_detectors() -> tuple[Detector, Detector | None]:
    """The detector, and its finder alone when it decides (else None)."""
    kind = os.environ.get("PRIVACY_LAYER_DETECTOR", "decision")
    if kind == "decision":
        config = _preset(decision_presets.PRESETS, "PRIVACY_LAYER_DECISION_PRESET", "standard")
        finder = _presidio()
        decider = DecisionDetector(
            finder, config, base_url=os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL)
        )
        return decider, finder
    if kind == "presidio":
        return _presidio(), None
    if kind == "llm":
        return OllamaDetector(
            _preset(llm_presets.PRESETS, "PRIVACY_LAYER_DETECTOR_PRESET", "standard"),
            base_url=os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL),
        ), None
    raise RuntimeError(f"Unknown PRIVACY_LAYER_DETECTOR: {kind!r}")


def _presidio() -> PresidioDetector:
    return PresidioDetector(
        _preset(presidio_presets.PRESETS, "PRIVACY_LAYER_PRESIDIO_PRESET", "trf")
    )


def build_rewriter() -> Rewriter | None:
    kind = os.environ.get("PRIVACY_LAYER_REWRITE", "off")
    if kind == "off":
        return None
    if kind == "llm":
        return OllamaRewriter(
            _preset(llm_presets.PRESETS, "PRIVACY_LAYER_REWRITE_PRESET", "standard"),
            base_url=os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL),
        )
    raise RuntimeError(f"Unknown PRIVACY_LAYER_REWRITE: {kind!r}")


def _preset(presets: Mapping[str, T], variable: str, default: str) -> T:
    """The preset named by `variable`, checked before anything loads a model."""
    name = os.environ.get(variable, default)
    if name not in presets:
        raise RuntimeError(f"Unknown {variable}: {name!r}")
    return presets[name]


def build_router() -> Router:
    kind = os.environ.get("PRIVACY_LAYER_ROUTER", "echo")
    if kind == "echo":
        return EchoRouter()
    if kind == "openai":
        return OpenAIRouter(
            _required("OPENAI_API_KEY"),
            _required("OPENAI_MODEL"),
            base_url=os.environ.get("OPENAI_BASE_URL", OPENAI_BASE_URL),
        )
    if kind == "proxy":
        return ProxyRouter(
            _required("PRIVACY_LAYER_PROXY_URL"), _required("PRIVACY_LAYER_PROXY_TOKEN")
        )
    raise RuntimeError(f"Unknown PRIVACY_LAYER_ROUTER: {kind!r}")


def build_risk() -> RiskAnalyzer:
    kind = os.environ.get("PRIVACY_LAYER_RISK", "ollama")
    if kind == "fake":
        return FakeRiskAnalyzer()
    if kind == "ollama":
        return OllamaRiskAnalyzer(
            _preset(risk_presets.PRESETS, "PRIVACY_LAYER_RISK_PRESET", "standard"),
            base_url=os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL),
        )
    raise RuntimeError(f"Unknown PRIVACY_LAYER_RISK: {kind!r}")


def _required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} must be set for PRIVACY_LAYER_ROUTER")
    return value


def cors_origins() -> list[str]:
    raw = os.environ.get("PRIVACY_LAYER_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app = create_app(build_pipeline(), cors_origins=cors_origins())
