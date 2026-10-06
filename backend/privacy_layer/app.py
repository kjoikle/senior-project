"""Composition root: the only file that names concrete implementations.

Swapping a component (Presidio for FakeDetector, a proxy for EchoRouter, a
file-backed store) is an edit here and nowhere else. The HTTP layer will also
live here (not implemented yet; the frontend mocks it):

    POST /conversations      -> ConversationCreated
    POST /chat  ChatRequest  -> SSE stream of Event
    GET  /conversations/{id} -> ConversationView   (404 if unknown)
    GET  /health             -> 200
"""

from __future__ import annotations

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.pipeline import Pipeline


def build_pipeline() -> Pipeline:
    return Pipeline(
        detector=FakeDetector({}),
        risk=FakeRiskAnalyzer(),
        router=EchoRouter(),
        store=InMemoryConversationStore(),
        transforms=[],
    )
