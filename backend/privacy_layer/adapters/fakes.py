"""Stand-ins for every vendor-backed port. The test suite runs on these alone."""

from __future__ import annotations

from collections.abc import AsyncIterator

from privacy_layer.core.types import Finding, MaskedPrompt, MaskedText, Span


class FakeDetector:
    """Flags every occurrence of the given literal strings."""

    def __init__(self, entities: dict[str, str]) -> None:
        self._entities = entities  # literal text -> entity type

    def detect(self, text: str) -> list[Span]:
        spans = []
        for literal, entity_type in self._entities.items():
            start = text.find(literal)
            while start != -1:
                spans.append(Span(start=start, end=start + len(literal), entity_type=entity_type))
                start = text.find(literal, start + 1)
        return spans


class FakeRiskAnalyzer:
    def __init__(self, findings: list[Finding] | None = None) -> None:
        self._findings = findings or []

    async def analyze(self, prompt: MaskedPrompt) -> list[Finding]:
        return list(self._findings)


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
