"""Listing and deleting conversations."""

from __future__ import annotations

import asyncio

import pytest

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import ChatRequest
from privacy_layer.pipeline import ConversationBusyError, Pipeline


def make_pipeline() -> Pipeline:
    return Pipeline(
        detector=FakeDetector({"Alice": "PERSON", "Boston": "LOCATION"}),
        risk=FakeRiskAnalyzer([]),
        router=EchoRouter(),
        store=InMemoryConversationStore(),
    )


def run_turn(pipeline: Pipeline, conversation_id: str, text: str) -> None:
    async def drain() -> None:
        async for _ in pipeline.handle_turn(ChatRequest(conversation_id=conversation_id, text=text)):
            pass

    asyncio.run(drain())


def test_list_skips_empty_conversations_and_orders_by_last_turn() -> None:
    pipeline = make_pipeline()
    first = pipeline.create_conversation().id
    second = pipeline.create_conversation().id
    pipeline.create_conversation()  # never written in
    run_turn(pipeline, first, "Alice moved")
    run_turn(pipeline, second, "Hello")
    run_turn(pipeline, first, "Again")

    summaries = pipeline.list_conversations()

    assert [s.id for s in summaries] == [first, second]
    assert summaries[0].turn_count == 2


def test_list_title_is_the_first_masked_message() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id
    run_turn(pipeline, conversation_id, "Alice moved to Boston.")
    run_turn(pipeline, conversation_id, "Later")

    [summary] = pipeline.list_conversations()

    assert summary.title == "[PERSON_1] moved to [LOCATION_1]."


def test_inferences_do_not_bump_activity() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id
    run_turn(pipeline, conversation_id, "Hello")
    before = pipeline.store.get(conversation_id).updated_at

    asyncio.run(pipeline.inferences(conversation_id))

    assert pipeline.store.get(conversation_id).updated_at == before


def test_delete_removes_the_conversation() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id
    run_turn(pipeline, conversation_id, "Alice")

    pipeline.delete_conversation(conversation_id)

    assert not pipeline.has_conversation(conversation_id)
    assert pipeline.list_conversations() == []
    with pytest.raises(KeyError):
        pipeline.delete_conversation(conversation_id)


def test_delete_is_refused_while_a_turn_runs() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id

    async def delete_mid_turn() -> None:
        events = pipeline.handle_turn(ChatRequest(conversation_id=conversation_id, text="Alice"))
        await anext(events)  # the turn now holds the conversation lock
        with pytest.raises(ConversationBusyError):
            pipeline.delete_conversation(conversation_id)
        async for _ in events:
            pass

    asyncio.run(delete_mid_turn())
    assert pipeline.has_conversation(conversation_id)
