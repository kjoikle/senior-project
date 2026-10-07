"""Composition root: the only file that names concrete implementations.

Swapping a component (Presidio for FakeDetector, a proxy for EchoRouter, a
file-backed store) is an edit here and nowhere else. The endpoints themselves
are in api.py. Serve with:

    uvicorn privacy_layer.app:app --port 8000

PRIVACY_LAYER_CORS_ORIGINS (comma-separated) sets which UI origins may call it.
"""

from __future__ import annotations

import os

from privacy_layer.adapters import presidio_presets
from privacy_layer.adapters.fakes import EchoRouter, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.api import create_app
from privacy_layer.pipeline import Pipeline

DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def build_pipeline() -> Pipeline:
    return Pipeline(
        detector=PresidioDetector(presidio_presets.DEFAULT),
        risk=FakeRiskAnalyzer(),
        router=EchoRouter(),
        store=InMemoryConversationStore(),
        transforms=[],
    )


def cors_origins() -> list[str]:
    raw = os.environ.get("PRIVACY_LAYER_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app = create_app(build_pipeline(), cors_origins=cors_origins())
