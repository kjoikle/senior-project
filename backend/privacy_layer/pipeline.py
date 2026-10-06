"""The fixed shape of a turn.

    ChatRequest
      -> mask (Detector + Vault)          -> MaskedPrompt
      -> transforms*                      -> MaskedPrompt
      |-> RiskAnalyzer (concurrent)       -> Finding*
      -> Router                           -> MaskedText chunks
      -> unmask (Vault)                   -> clear text chunks
      -> Event stream to the UI

The shape is straight-line code on purpose. Implementations behind each port
are swapped in app.py; new same-type steps go in `transforms`.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

from privacy_layer.core.ports import ConversationStore, Detector, RiskAnalyzer, Router, Transform
from privacy_layer.core.types import (
    ChatRequest,
    DoneEvent,
    Event,
    FindingEvent,
    HistoryEntry,
    MaskedMessage,
    MaskedPrompt,
    MaskedText,
    TokenEvent,
)
from privacy_layer.steps.masking import mask
from privacy_layer.steps.unmasking import unmask


@dataclass
class Pipeline:
    detector: Detector
    risk: RiskAnalyzer
    router: Router
    store: ConversationStore
    transforms: Sequence[Transform] = ()
    _locks: dict[str, asyncio.Lock] = field(default_factory=dict, init=False)

    async def handle_turn(self, request: ChatRequest) -> AsyncIterator[Event]:
        """Run one turn. Raises on any failure; the turn is then not recorded."""
        lock = self._locks.setdefault(request.conversation_id, asyncio.Lock())
        async with lock:
            state = self.store.get(request.conversation_id)

            masked_user = mask(request.text, self.detector, state.vault)
            prompt = MaskedPrompt(
                messages=[MaskedMessage(role=e.role, content=e.masked) for e in state.history]
                + [MaskedMessage(role="user", content=masked_user)]
            )
            for transform in self.transforms:
                prompt = transform(prompt)

            risk_task = asyncio.create_task(self.risk.analyze(prompt))
            masked_reply: list[str] = []
            clear_reply: list[str] = []

            async def recorded(chunks: AsyncIterator[MaskedText]) -> AsyncIterator[MaskedText]:
                async for chunk in chunks:
                    masked_reply.append(chunk)
                    yield chunk

            # Risk never blocks tokens: findings go out as soon as they're ready.
            findings_sent = False
            try:
                async for text in unmask(recorded(self.router.stream(prompt)), state.vault):
                    clear_reply.append(text)
                    yield TokenEvent(text=text)
                    if risk_task.done() and not findings_sent:
                        findings_sent = True
                        for finding in risk_task.result():
                            yield FindingEvent(finding=finding)
                if not findings_sent:
                    for finding in await risk_task:
                        yield FindingEvent(finding=finding)
            finally:
                risk_task.cancel()

            # Commit only after the whole turn succeeded.
            state.history += [
                HistoryEntry(role="user", clear=request.text, masked=masked_user),
                HistoryEntry(
                    role="assistant",
                    clear="".join(clear_reply),
                    masked=MaskedText("".join(masked_reply)),
                ),
            ]
            self.store.save(state)
            yield DoneEvent()
