"""The placeholder system prompt: prepended to every prompt, never stored."""

from __future__ import annotations

import asyncio

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import ChatRequest, MaskedMessage, MaskedPrompt, MaskedText
from privacy_layer.core.vault import PLACEHOLDER_PATTERN
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.system_prompt import SYSTEM_PROMPT, add_system_prompt


def test_prepends_one_system_message_and_keeps_the_rest() -> None:
    messages = [
        MaskedMessage(role="user", content=MaskedText("Hi [PERSON_1]")),
        MaskedMessage(role="assistant", content=MaskedText("Hello")),
    ]

    prompt = add_system_prompt(MaskedPrompt(messages=messages))

    assert prompt.messages[0] == MaskedMessage(role="system", content=SYSTEM_PROMPT)
    assert prompt.messages[1:] == messages


def test_contains_no_real_placeholder() -> None:
    # A literal like [PERSON_1] would read as a vault entry to the model.
    assert PLACEHOLDER_PATTERN.search(SYSTEM_PROMPT) is None


def test_pipeline_sends_it_every_turn_but_never_stores_it() -> None:
    router = EchoRouter()
    pipeline = Pipeline(
        detector=FakeDetector({"Alice": "PERSON"}),
        risk=FakeRiskAnalyzer(),
        router=router,
        store=InMemoryConversationStore(),
        transforms=[add_system_prompt],
    )
    conversation = pipeline.create_conversation()

    async def turn(text: str) -> None:
        request = ChatRequest(conversation_id=conversation.id, text=text)
        async for _ in pipeline.handle_turn(request):
            pass

    asyncio.run(turn("Alice"))
    asyncio.run(turn("Alice again"))

    for prompt in router.received:
        assert [m.role for m in prompt.messages].count("system") == 1
        assert prompt.messages[0].role == "system"
    # Turn 2's history is turn 1 alone: the system message wasn't stored with it.
    assert [m.role for m in router.received[1].messages] == ["system", "user", "assistant", "user"]
