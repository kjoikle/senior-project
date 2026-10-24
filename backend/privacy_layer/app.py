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
    fake    (default) no findings or inferences; no model needed
    ollama  a local model via Ollama: PRIVACY_LAYER_RISK_PRESET (standard |
            small, see adapters/risk_presets.py), optional OLLAMA_BASE_URL
Ollama being down doesn't stop startup: risk analysis only degrades.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from privacy_layer.adapters import presidio_presets, risk_presets
from privacy_layer.adapters.fakes import EchoRouter, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.adapters.ollama_risk import OLLAMA_BASE_URL, OllamaRiskAnalyzer
from privacy_layer.adapters.openai_router import OPENAI_BASE_URL, OpenAIRouter
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.proxy_router import ProxyRouter
from privacy_layer.api import create_app
from privacy_layer.core.ports import RiskAnalyzer, Router
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.system_prompt import add_system_prompt

DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def build_pipeline() -> Pipeline:
    return Pipeline(
        detector=PresidioDetector(presidio_presets.DEFAULT),
        risk=build_risk(),
        router=build_router(),
        store=InMemoryConversationStore(),
        transforms=[add_system_prompt],
    )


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
    kind = os.environ.get("PRIVACY_LAYER_RISK", "fake")
    if kind == "fake":
        return FakeRiskAnalyzer()
    if kind == "ollama":
        preset = os.environ.get("PRIVACY_LAYER_RISK_PRESET", "standard")
        if preset not in risk_presets.PRESETS:
            raise RuntimeError(f"Unknown PRIVACY_LAYER_RISK_PRESET: {preset!r}")
        return OllamaRiskAnalyzer(
            risk_presets.PRESETS[preset],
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
