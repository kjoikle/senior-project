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
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import dataclass, field

from privacy_layer.core.ports import ConversationStore, Detector, RiskAnalyzer, Router, Transform
from privacy_layer.core.types import (
    ChatRequest,
    ConversationCreated,
    ConversationView,
    DoneEvent,
    Event,
    Finding,
    FindingEvent,
    HistoryEntry,
    MaskedEvent,
    MaskedMessage,
    MaskedPrompt,
    MaskedReplyEvent,
    MaskedText,
    MaskPreview,
    MessageView,
    PreviewRequest,
    PreviewSpan,
    TokenEvent,
    TurnRecord,
    TurnView,
    UnrestoredEvent,
)
from privacy_layer.core.vault import normalize_spelling
from privacy_layer.steps.masking import analyze, apply, apply_with_placeholders
from privacy_layer.steps.unmasking import unmask, unrestored_tokens


@dataclass
class Pipeline:
    detector: Detector
    risk: RiskAnalyzer
    router: Router
    store: ConversationStore
    transforms: Sequence[Transform] = ()
    _locks: dict[str, asyncio.Lock] = field(default_factory=dict, init=False)

    def create_conversation(self) -> ConversationCreated:
        return ConversationCreated(id=self.store.create().id)

    def has_conversation(self, conversation_id: str) -> bool:
        try:
            self.store.get(conversation_id)
        except KeyError:
            return False
        return True

    def view(self, conversation_id: str) -> ConversationView:
        """The read model for the UI. Raises KeyError for an unknown id."""
        state = self.store.get(conversation_id)
        return ConversationView(
            id=state.id,
            turns=[
                TurnView(
                    id=t.id,
                    user=_message_view(t.user),
                    assistant=_message_view(t.assistant),
                    findings=list(t.findings),
                    unrestored=list(t.unrestored),
                    kept_clear=list(t.kept_clear),
                )
                for t in state.turns
            ],
            entity_counts=state.vault.entity_counts(),
            inferences=[],
            kept_clear=sorted(state.kept_clear),
        )

    def preview(self, conversation_id: str, request: PreviewRequest) -> MaskPreview:
        """What masking would do with a draft, without committing anything: it runs
        on a copy of the vault, so numbering is unchanged and the placeholders
        match what the next send would use. Raises KeyError for an unknown id."""
        vault = self.store.get(conversation_id).vault.copy()
        spans = analyze(request.text, self.detector, vault, request.keep_clear)
        masked, placeholders = apply_with_placeholders(request.text, spans, vault)
        return MaskPreview(
            spans=[
                PreviewSpan(
                    start=span.start,
                    end=span.end,
                    entity_type=span.entity_type,
                    spelling=span.spelling,
                    placeholder=placeholder,
                    kept_clear=span.kept_clear,
                    previously_masked=span.known,
                )
                for span, placeholder in zip(spans, placeholders, strict=True)
            ],
            masked=masked,
        )

    async def handle_turn(self, request: ChatRequest) -> AsyncGenerator[Event, None]:
        """Run one turn. Raises on any failure; the turn is then not recorded."""
        lock = self._locks.setdefault(request.conversation_id, asyncio.Lock())
        async with lock:
            state = self.store.get(request.conversation_id)
            turn_id = uuid.uuid4().hex

            keep_clear = {normalize_spelling(k) for k in request.keep_clear}
            spans = analyze(request.text, self.detector, state.vault, keep_clear)
            masked_user = apply(request.text, spans, state.vault)
            yield MaskedEvent(turn_id=turn_id, text=masked_user)

            prompt = MaskedPrompt(
                messages=[
                    MaskedMessage(role=entry.role, content=entry.masked)
                    for t in state.turns
                    for entry in (t.user, t.assistant)
                ]
                + [MaskedMessage(role="user", content=masked_user)]
            )
            for transform in self.transforms:
                prompt = transform(prompt)

            risk_task = asyncio.create_task(self.risk.analyze(prompt))
            masked_reply: list[str] = []
            clear_reply: list[str] = []
            findings: list[Finding] = []  # set once the risk branch finishes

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
                        findings = risk_task.result()
                        for finding in findings:
                            yield FindingEvent(finding=finding)
                if not findings_sent:
                    findings = await risk_task
                    for finding in findings:
                        yield FindingEvent(finding=finding)
            finally:
                risk_task.cancel()

            # Tokens unmasking couldn't restore would otherwise reach the user unexplained.
            unrestored = unrestored_tokens("".join(clear_reply))
            if unrestored:
                yield UnrestoredEvent(tokens=unrestored)

            yield MaskedReplyEvent(text=MaskedText("".join(masked_reply)))

            # Commit only after the whole turn succeeded.
            state.turns.append(
                TurnRecord(
                    id=turn_id,
                    user=HistoryEntry(role="user", clear=request.text, masked=masked_user),
                    assistant=HistoryEntry(
                        role="assistant",
                        clear="".join(clear_reply),
                        masked=MaskedText("".join(masked_reply)),
                    ),
                    findings=findings,
                    unrestored=unrestored,
                    kept_clear=list(dict.fromkeys(s.spelling for s in spans if s.kept_clear)),
                )
            )
            state.kept_clear = keep_clear
            self.store.save(state)
            yield DoneEvent()


def _message_view(entry: HistoryEntry) -> MessageView:
    return MessageView(role=entry.role, clear=entry.clear, masked=entry.masked)
