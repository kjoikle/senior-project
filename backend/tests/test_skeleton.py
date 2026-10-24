"""Definition of done for the skeleton: the whole turn runs on fakes alone."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import (
    ChatRequest,
    DoneEvent,
    Event,
    Finding,
    FindingEvent,
    Inference,
    MaskedEvent,
    MaskedMessage,
    MaskedPrompt,
    MaskedReplyEvent,
    RiskUnavailableEvent,
    MaskedText,
    Span,
    TokenEvent,
)
from privacy_layer.pipeline import Pipeline

PII = {"Alice": "PERSON", "Boston": "LOCATION"}


def make_pipeline(**overrides: object) -> Pipeline:
    parts: dict[str, object] = {
        "detector": FakeDetector(PII),
        "risk": FakeRiskAnalyzer([Finding(category="routine_location", description="city named")]),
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


def test_turn_keeps_clear_and_masked_side_by_side() -> None:
    pipeline = make_pipeline()
    conversation = pipeline.store.create()

    run_turn(pipeline, conversation.id, "Alice moved to Boston.")

    [turn] = pipeline.store.get(conversation.id).turns
    assert turn.user.clear == "Alice moved to Boston."
    assert "Alice" not in turn.user.masked
    assert turn.assistant.clear == "Alice moved to Boston."
    assert turn.findings == [Finding(category="routine_location", description="city named")]


def test_event_order_masked_first_masked_reply_last() -> None:
    pipeline = make_pipeline()
    conversation = pipeline.store.create()

    events = run_turn(pipeline, conversation.id, "Alice moved to Boston.")

    first, *_, masked_reply, done = events
    assert isinstance(first, MaskedEvent)
    assert first.text == "[PERSON_1] moved to [LOCATION_1]."
    assert isinstance(masked_reply, MaskedReplyEvent)
    assert masked_reply.text == "[PERSON_1] moved to [LOCATION_1]."
    assert isinstance(done, DoneEvent)
    [turn] = pipeline.store.get(conversation.id).turns
    assert turn.id == first.turn_id


def test_view_reports_turns_and_entity_counts() -> None:
    pipeline = make_pipeline()
    conversation = pipeline.create_conversation()

    run_turn(pipeline, conversation.id, "Alice moved to Boston.")
    run_turn(pipeline, conversation.id, "Alice likes it.")

    view = pipeline.view(conversation.id)
    assert [t.user.clear for t in view.turns] == ["Alice moved to Boston.", "Alice likes it."]
    assert view.turns[1].user.masked == "[PERSON_1] likes it."
    assert view.entity_counts == {"PERSON": 1, "LOCATION": 1}


def test_view_of_unknown_conversation_raises() -> None:
    pipeline = make_pipeline()

    assert not pipeline.has_conversation("nope")
    with pytest.raises(KeyError):
        pipeline.view("nope")


def test_failed_turn_is_not_recorded() -> None:
    class BrokenDetector:
        def detect(self, text: str) -> list[Span]:
            raise RuntimeError("detector down")

    pipeline = make_pipeline(detector=BrokenDetector())
    conversation = pipeline.store.create()

    with pytest.raises(RuntimeError):
        run_turn(pipeline, conversation.id, "Alice")

    assert pipeline.store.get(conversation.id).turns == []


def test_router_failure_mid_stream_is_not_recorded() -> None:
    class BrokenRouter:
        async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
            yield MaskedText("partial ")
            raise RuntimeError("provider down")

    pipeline = make_pipeline(router=BrokenRouter())
    conversation = pipeline.store.create()

    with pytest.raises(RuntimeError):
        run_turn(pipeline, conversation.id, "Alice")

    assert pipeline.store.get(conversation.id).turns == []


def test_risk_analyzer_sees_only_the_new_masked_message() -> None:
    risk = FakeRiskAnalyzer()
    pipeline = make_pipeline(risk=risk)
    conversation = pipeline.store.create()

    run_turn(pipeline, conversation.id, "Alice moved to Boston.")
    run_turn(pipeline, conversation.id, "Does Alice like it?")

    assert risk.analyzed == ["[PERSON_1] moved to [LOCATION_1].", "Does [PERSON_1] like it?"]


def test_risk_analyzer_never_sees_pii_when_inferring() -> None:
    class RecordingRisk(FakeRiskAnalyzer):
        async def infer(self, messages: list[MaskedMessage]) -> list[Inference]:
            self.seen = " ".join(m.content for m in messages)
            return []

    risk = RecordingRisk()
    pipeline = make_pipeline(risk=risk)
    conversation = pipeline.store.create()
    run_turn(pipeline, conversation.id, "Alice moved to Boston.")

    asyncio.run(pipeline.inferences(conversation.id))

    assert "[PERSON_1]" in risk.seen
    assert "Alice" not in risk.seen and "Boston" not in risk.seen


def test_failed_risk_analysis_still_commits_the_turn() -> None:
    pipeline = make_pipeline(risk=FakeRiskAnalyzer(fail=True))
    conversation = pipeline.store.create()

    events = run_turn(pipeline, conversation.id, "Alice moved to Boston.")

    assert isinstance(events[-1], DoneEvent)
    assert RiskUnavailableEvent() in events
    assert not any(isinstance(e, FindingEvent) for e in events)
    [turn] = pipeline.store.get(conversation.id).turns
    assert turn.risk_unavailable and turn.findings == []
