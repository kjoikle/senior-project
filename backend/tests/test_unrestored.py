"""Placeholder-like tokens left in a reply after unmasking are reported, not hidden."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from privacy_layer.adapters.fakes import FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import (
    ChatRequest,
    Event,
    MaskedPrompt,
    MaskedReplyEvent,
    MaskedText,
    UnrestoredEvent,
)
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.unmasking import unrestored_tokens


def test_finds_made_up_and_unknown_placeholders_once_each() -> None:
    reply = "Dear Maya, from [CEO_NAME]. Initials: [INIT_1], [INIT_2], [INIT_1]. Also [PERSON_9]."

    assert unrestored_tokens(reply) == ["[CEO_NAME]", "[INIT_1]", "[INIT_2]", "[PERSON_9]"]


def test_ignores_ordinary_brackets() -> None:
    reply = "See [1], tick [x], choose [A], or read the [API](https://example.com) docs [sic]."

    assert unrestored_tokens(reply) == []


class ScriptedRouter:
    def __init__(self, reply: str) -> None:
        self.reply = reply

    async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
        yield MaskedText(self.reply)


def run(reply: str) -> tuple[list[Event], Pipeline, str]:
    pipeline = Pipeline(
        detector=FakeDetector({"Alice": "PERSON"}),
        risk=FakeRiskAnalyzer(),
        router=ScriptedRouter(reply),
        store=InMemoryConversationStore(),
    )
    conversation = pipeline.create_conversation()

    async def collect() -> list[Event]:
        request = ChatRequest(conversation_id=conversation.id, text="Write Alice a note.")
        return [e async for e in pipeline.handle_turn(request)]

    return asyncio.run(collect()), pipeline, conversation.id


def test_turn_reports_and_stores_unrestored_tokens() -> None:
    events, pipeline, conversation_id = run("Dear [PERSON_1], best, [CEO_NAME]")

    unrestored = [e for e in events if isinstance(e, UnrestoredEvent)]
    assert [e.tokens for e in unrestored] == [["[CEO_NAME]"]]
    # Sent before masked_reply, so the `masked ... masked_reply, done` shape holds.
    assert isinstance(events[events.index(unrestored[0]) + 1], MaskedReplyEvent)
    [turn] = pipeline.view(conversation_id).turns
    assert turn.unrestored == ["[CEO_NAME]"]
    assert turn.assistant.clear == "Dear Alice, best, [CEO_NAME]"


def test_clean_reply_sends_no_unrestored_event() -> None:
    events, pipeline, conversation_id = run("Dear [PERSON_1], best wishes")

    assert not any(isinstance(e, UnrestoredEvent) for e in events)
    assert pipeline.view(conversation_id).turns[0].unrestored == []


def test_fill_in_blanks_are_not_flagged() -> None:
    # The system prompt's notation for details the user must add (v4).
    assert unrestored_tokens("Call me at {your phone number} on {meeting date}.") == []
