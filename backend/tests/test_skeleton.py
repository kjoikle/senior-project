"""Definition of done for the skeleton: the whole turn runs on fakes alone."""

from __future__ import annotations

import asyncio

import pytest

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import (
    ChatRequest,
    DoneEvent,
    Event,
    Finding,
    FindingEvent,
    Span,
    TokenEvent,
)
from privacy_layer.pipeline import Pipeline

PII = {"Alice": "PERSON", "Boston": "LOCATION"}


def make_pipeline(**overrides: object) -> Pipeline:
    parts: dict[str, object] = {
        "detector": FakeDetector(PII),
        "risk": FakeRiskAnalyzer([Finding(category="location", description="city named")]),
        "router": EchoRouter(chunk_size=3),
        "store": InMemoryConversationStore(),
    }
    parts.update(overrides)
    return Pipeline(**parts)  # type: ignore[arg-type]


def run_turn(pipeline: Pipeline, conversation_id: str, text: str) -> list[Event]:
    async def collect() -> list[Event]:
        request = ChatRequest(conversation_id=conversation_id, text=text)
        return [event async for event in pipeline.handle_turn(request)]

    return asyncio.run(collect())


def reply_text(events: list[Event]) -> str:
    return "".join(e.text for e in events if isinstance(e, TokenEvent))


def test_round_trip_restores_originals_across_split_chunks() -> None:
    pipeline = make_pipeline()
    conversation = pipeline.store.create()

    events = run_turn(pipeline, conversation.id, "Alice moved to Boston.")

    assert reply_text(events) == "Alice moved to Boston."
    assert isinstance(events[-1], DoneEvent)
    assert any(isinstance(e, FindingEvent) for e in events)


def test_router_never_sees_pii() -> None:
    router = EchoRouter()
    pipeline = make_pipeline(router=router)
    conversation = pipeline.store.create()

    run_turn(pipeline, conversation.id, "Alice moved to Boston.")
    run_turn(pipeline, conversation.id, "Does Alice like Boston?")

    sent = " ".join(m.content for p in router.received for m in p.messages)
    assert "Alice" not in sent and "Boston" not in sent


def test_placeholders_are_stable_across_turns() -> None:
    router = EchoRouter()
    pipeline = make_pipeline(router=router)
    conversation = pipeline.store.create()

    run_turn(pipeline, conversation.id, "Alice")
    run_turn(pipeline, conversation.id, "Alice again")

    first, second = (p.messages[-1].content for p in router.received)
    assert second.startswith(first)


def test_history_keeps_clear_and_masked_side_by_side() -> None:
    pipeline = make_pipeline()
    conversation = pipeline.store.create()

    run_turn(pipeline, conversation.id, "Alice moved to Boston.")

    history = pipeline.store.get(conversation.id).history
    assert [e.role for e in history] == ["user", "assistant"]
    assert history[0].clear == "Alice moved to Boston."
    assert "Alice" not in history[0].masked
    assert history[1].clear == "Alice moved to Boston."


def test_failed_turn_is_not_recorded() -> None:
    class BrokenDetector:
        def detect(self, text: str) -> list[Span]:
            raise RuntimeError("detector down")

    pipeline = make_pipeline(detector=BrokenDetector())
    conversation = pipeline.store.create()

    with pytest.raises(RuntimeError):
        run_turn(pipeline, conversation.id, "Alice")

    assert pipeline.store.get(conversation.id).history == []
