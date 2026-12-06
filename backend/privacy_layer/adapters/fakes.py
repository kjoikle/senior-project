"""Stand-ins for every vendor-backed port. The test suite runs on these alone."""

from __future__ import annotations

from collections.abc import AsyncIterator

from privacy_layer.core.types import (
    Finding,
    Inference,
    MaskedMessage,
    MaskedPrompt,
    MaskedText,
    Span,
    SpanDecision,
)


class FakeDetector:
    """Flags every occurrence of the given literal strings. With `decisions`, it
    tags spans the way a deciding detector does (literal text -> Span.decision)."""

    def __init__(
        self, entities: dict[str, str], decisions: dict[str, SpanDecision] | None = None
    ) -> None:
        self._entities = entities  # literal text -> entity type
        self._decisions = decisions or {}

    def detect(self, text: str) -> list[Span]:
        spans = []
        for literal, entity_type in self._entities.items():
            start = text.find(literal)
            while start != -1:
                spans.append(
                    Span(
                        start=start,
                        end=start + len(literal),
                        entity_type=entity_type,
                        decision=self._decisions.get(literal),
                    )
                )
                start = text.find(literal, start + 1)
        return spans


class FakeRewriter:
    """Returns a fixed rewrite (or the text unchanged), or raises when `fail` is
    set. Keeps every text it was asked to rewrite for assertions."""

    def __init__(self, rewrite: str | None = None, *, fail: bool = False) -> None:
        self._rewrite = rewrite
        self.fail = fail
        self.calls: list[str] = []

    async def rewrite(self, text: str) -> str:
        self.calls.append(text)
        if self.fail:
            raise RuntimeError("rewrite model down")
        return self._rewrite if self._rewrite is not None else text


class FakeRiskAnalyzer:
    """Returns fixed findings and inferences, or raises when `fail` is set.
    Keeps what it was asked to analyze for assertions."""

    def __init__(
        self,
        findings: list[Finding] | None = None,
        inferences: list[Inference] | None = None,
        *,
        fail: bool = False,
    ) -> None:
        self._findings = findings or []
        self._inferences = inferences or []
        self.fail = fail
        self.analyzed: list[MaskedText] = []
        self.infer_calls = 0

    async def analyze(self, message: MaskedText) -> list[Finding]:
        self.analyzed.append(message)
        if self.fail:
            raise RuntimeError("risk model down")
        return list(self._findings)

    async def infer(self, messages: list[MaskedMessage]) -> list[Inference]:
        self.infer_calls += 1
        if self.fail:
            raise RuntimeError("risk model down")
        return list(self._inferences)


class EchoRouter:
    """Echoes the last message back in small chunks, so placeholders get split.
    Keeps every prompt it received for assertions."""

    def __init__(self, chunk_size: int = 3) -> None:
        self.chunk_size = chunk_size
        self.received: list[MaskedPrompt] = []

    async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
        self.received.append(prompt)
        reply = prompt.messages[-1].content
        for i in range(0, len(reply), self.chunk_size):
            yield MaskedText(reply[i : i + self.chunk_size])
