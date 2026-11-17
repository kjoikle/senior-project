"""Interfaces for every replaceable capability.

Steps and the pipeline depend on these; vendor code lives only in adapters that
implement them.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Protocol

from privacy_layer.core.types import (
    ConversationState,
    Finding,
    Inference,
    MaskedMessage,
    MaskedPrompt,
    MaskedText,
    Span,
)


class Detector(Protocol):
    def detect(self, text: str) -> list[Span]: ...


class Rewriter(Protocol):
    async def rewrite(self, text: str) -> str:
        """Rephrase clear text to drop identifying detail the answer doesn't need,
        keeping the values masking will replace. Runs before masking, so it sees
        clear text: implementations must stay on the user's machine."""
        ...


class RiskAnalyzer(Protocol):
    async def analyze(self, message: MaskedText) -> list[Finding]:
        """Findings about one user message, as the provider saw it."""
        ...

    async def infer(self, messages: list[MaskedMessage]) -> list[Inference]:
        """What could be inferred about the user from a whole masked conversation."""
        ...


class Router(Protocol):
    def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]: ...


class ConversationStore(Protocol):
    def create(self) -> ConversationState: ...

    def get(self, conversation_id: str) -> ConversationState:
        """Raises KeyError if the conversation does not exist."""
        ...

    def save(self, state: ConversationState) -> None: ...

    def list(self) -> list[ConversationState]: ...

    def delete(self, conversation_id: str) -> None:
        """Raises KeyError if the conversation does not exist."""
        ...


# Future compress / noise / stylometric steps: same type in, same type out.
Transform = Callable[[MaskedPrompt], MaskedPrompt]
