"""The optional rewrite step in the pipeline: mask() runs on the rewording, not
the draft. FakeRewriter stands in for Ollama."""

from __future__ import annotations

import asyncio

import pytest

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRewriter, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import ChatRequest, Event, MaskedEvent, PreviewRequest, TokenEvent
from privacy_layer.pipeline import Pipeline

DRAFT = "I'm Maya Chen, an ICU nurse at Yale New Haven. Can Maya swap shifts?"
REWRITE = "I'm Maya Chen, a nurse at Yale New Haven. Can Maya swap shifts?"
DETECTOR = {"Maya Chen": "PERSON", "Maya": "PERSON", "Yale New Haven": "ORGANIZATION"}


def make_pipeline(rewriter: FakeRewriter | None, router: EchoRouter | None = None) -> Pipeline:
    return Pipeline(
        detector=FakeDetector(DETECTOR),
        rewriter=rewriter,
        risk=FakeRiskAnalyzer(),
        router=router or EchoRouter(),
        store=InMemoryConversationStore(),
    )


def run_turn(
    pipeline: Pipeline, conversation_id: str, text: str, keep_clear: list[str] | None = None
) -> list[Event]:
    async def run() -> list[Event]:
        request = ChatRequest(conversation_id=conversation_id, text=text, keep_clear=keep_clear or [])
        return [e async for e in pipeline.handle_turn(request)]

    return asyncio.run(run())


def masked_of(events: list[Event]) -> str:
    return next(e.text for e in events if isinstance(e, MaskedEvent))


def test_the_masked_rewrite_is_sent_and_the_reply_restores_it() -> None:
    router = EchoRouter()
    pipeline = make_pipeline(FakeRewriter(REWRITE), router)
    conversation_id = pipeline.create_conversation().id

    events = run_turn(pipeline, conversation_id, DRAFT)

    masked = masked_of(events)
    assert masked == "I'm [PERSON_1], a nurse at [ORGANIZATION_1]. Can [PERSON_1] swap shifts?"
    assert router.received[-1].messages[-1].content == masked
    reply = "".join(e.text for e in events if isinstance(e, TokenEvent))
    assert reply == "I'm Maya Chen, a nurse at Yale New Haven. Can Maya Chen swap shifts?"
    # History keeps what the user typed; the provider only ever saw the rewrite.
    [turn_view] = pipeline.view(conversation_id).turns
    assert turn_view.user.clear == DRAFT


def test_a_failing_rewriter_fails_the_turn_and_commits_nothing() -> None:
    pipeline = make_pipeline(FakeRewriter(fail=True))
    conversation_id = pipeline.create_conversation().id

    with pytest.raises(RuntimeError):
        run_turn(pipeline, conversation_id, DRAFT)

    assert pipeline.view(conversation_id).turns == []


def test_keep_clear_applies_to_spans_in_the_rewrite() -> None:
    pipeline = make_pipeline(FakeRewriter(REWRITE))
    conversation_id = pipeline.create_conversation().id

    events = run_turn(pipeline, conversation_id, DRAFT, keep_clear=["yale new haven"])

    assert masked_of(events) == "I'm [PERSON_1], a nurse at Yale New Haven. Can [PERSON_1] swap shifts?"


def test_preview_shows_the_rewrite_and_the_send_reuses_it() -> None:
    rewriter = FakeRewriter(REWRITE)
    pipeline = make_pipeline(rewriter)
    conversation_id = pipeline.create_conversation().id

    preview = asyncio.run(pipeline.preview(conversation_id, PreviewRequest(text=DRAFT)))

    assert preview.rewritten == REWRITE
    assert [REWRITE[s.start : s.end] for s in preview.spans] == ["Maya Chen", "Yale New Haven", "Maya"]
    events = run_turn(pipeline, conversation_id, DRAFT)
    assert masked_of(events) == preview.masked
    assert rewriter.calls == [DRAFT]  # cached: the send didn't ask again


def test_without_a_rewriter_preview_has_no_rewrite() -> None:
    pipeline = make_pipeline(None)
    conversation_id = pipeline.create_conversation().id

    preview = asyncio.run(pipeline.preview(conversation_id, PreviewRequest(text="Hi Maya")))

    assert preview.rewritten is None and preview.masked == "Hi [PERSON_1]"
