"""The fixed shape of a turn.

    ChatRequest
      -> rewrite (optional Rewriter)      -> reworded clear text
      -> mask (Detector + Vault)          -> MaskedPrompt
      -> transforms*                      -> MaskedPrompt
      |-> RiskAnalyzer (concurrent)       -> Finding*   (new user message only)
      -> Router                           -> MaskedText chunks
      -> unmask (Vault)                   -> clear text chunks
      -> Event stream to the UI

The shape is straight-line code on purpose. Implementations behind each port
are swapped in app.py; new same-type steps go in `transforms`.

Risk analysis is not a privacy step: masking already decided what goes
upstream. So unlike every other failure, a failed analyzer doesn't fail the
turn; the turn is marked `risk_unavailable` and the UI says so.

With `fast_detector` set, `detector` is a deciding detector (one that suggests
keeping some spans clear) and `fast_detector` is its finder alone: the fast
preview pass, and what runs when the user turns decisions off (`decide=False`).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import OrderedDict
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from privacy_layer.core.ports import (
    ConversationStore,
    Detector,
    Rewriter,
    RiskAnalyzer,
    Router,
    Transform,
)
from privacy_layer.core.types import (
    ChatRequest,
    ConversationCreated,
    ConversationSummary,
    ConversationView,
    DecisionUnavailableEvent,
    DoneEvent,
    Event,
    Finding,
    FindingEvent,
    HistoryEntry,
    InferenceReport,
    MaskedEvent,
    MaskedMessage,
    MaskedPrompt,
    MaskedReplyEvent,
    MaskedText,
    MaskPreview,
    MessageView,
    PreviewRequest,
    PreviewSpan,
    RiskUnavailableEvent,
    TokenEvent,
    TurnRecord,
    TurnView,
    UnrestoredEvent,
)
from privacy_layer.core.vault import normalize_spelling
from privacy_layer.steps.masking import analyze, apply, apply_with_placeholders
from privacy_layer.steps.risk import check_quotes
from privacy_layer.steps.unmasking import unmask, unrestored_tokens

logger = logging.getLogger(__name__)

REWRITE_CACHE_SIZE = 32


class ConversationBusyError(Exception):
    """A turn is in progress for this conversation."""


@dataclass
class Pipeline:
    detector: Detector
    risk: RiskAnalyzer
    router: Router
    store: ConversationStore
    transforms: Sequence[Transform] = ()
    # Optional: rewords the clear message before masking.
    rewriter: Rewriter | None = None
    # Optional: the finder alone, for the fast preview and requests with decide=False.
    fast_detector: Detector | None = None
    _locks: dict[str, asyncio.Lock] = field(default_factory=dict, init=False)
    # Keyed by clear text, so a send reuses the exact rewrite its preview showed.
    _rewrites: OrderedDict[str, str] = field(default_factory=OrderedDict, init=False)

    def create_conversation(self) -> ConversationCreated:
        return ConversationCreated(id=self.store.create().id)

    def has_conversation(self, conversation_id: str) -> bool:
        try:
            self.store.get(conversation_id)
        except KeyError:
            return False
        return True

    def list_conversations(self) -> list[ConversationSummary]:
        """Conversations with at least one turn, most recently active first.
        Empty ones (a new chat nobody wrote in) are left out."""
        states = sorted((s for s in self.store.list() if s.turns), key=lambda s: s.updated_at, reverse=True)
        return [
            ConversationSummary(id=s.id, title=s.turns[0].user.masked, updated_at=s.updated_at, turn_count=len(s.turns))
            for s in states
        ]

    def delete_conversation(self, conversation_id: str) -> None:
        """Remove a conversation and its vault. Raises KeyError for an unknown id
        and ConversationBusyError while a turn runs, since that turn's commit
        would save the conversation again."""
        lock = self._locks.get(conversation_id)
        if lock is not None and lock.locked():
            raise ConversationBusyError(conversation_id)
        self.store.delete(conversation_id)
        self._locks.pop(conversation_id, None)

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
                    risk_unavailable=t.risk_unavailable,
                    decision_unavailable=t.decision_unavailable,
                )
                for t in state.turns
            ],
            entity_counts=state.vault.entity_counts(),
            kept_clear=sorted(state.kept_clear),
        )

    async def preview(self, conversation_id: str, request: PreviewRequest) -> MaskPreview:
        """What masking would do with a draft, without committing anything: it runs
        on a copy of the vault, so numbering is unchanged and the placeholders
        match what the next send would use. Raises KeyError for an unknown id,
        and whatever the rewriter or detector raises."""
        vault = self.store.get(conversation_id).vault.copy()
        text = await self._prepare(request.text)
        detector, decided = self._detector_for(request.decide)
        # Off the event loop: a detector may be a slow local model (or spaCy).
        spans = await asyncio.to_thread(
            analyze, text, detector, vault, request.keep_clear, request.mask_anyway
        )
        masked, placeholders = apply_with_placeholders(text, spans, vault)
        return MaskPreview(
            spans=[
                PreviewSpan(
                    start=span.start,
                    end=span.end,
                    entity_type=span.entity_type,
                    spelling=span.spelling,
                    placeholder=placeholder,
                    kept_clear=span.kept_clear,
                    suggested_clear=span.suggested_clear,
                    previously_masked=span.known,
                )
                for span, placeholder in zip(spans, placeholders, strict=True)
            ],
            masked=masked,
            rewritten=text if self.rewriter is not None else None,
            decided=decided,
            decision_unavailable=any(s.undecided for s in spans),
        )

    @property
    def decision_available(self) -> bool:
        """Whether a deciding detector is wired, so `decide` changes anything."""
        return self.fast_detector is not None

    def _detector_for(self, decide: bool) -> tuple[Detector, bool]:
        """The detector for a request, and whether it decides."""
        if self.fast_detector is None:
            return self.detector, False
        return (self.detector, True) if decide else (self.fast_detector, False)

    async def _prepare(self, text: str) -> str:
        """The text to mask: the rewriter's rewording, or the text itself without
        one. Rewriter errors propagate: like detection, rewriting fails closed."""
        if self.rewriter is None:
            return text
        rewrite = self._rewrites.get(text)
        if rewrite is None:
            rewrite = await self.rewriter.rewrite(text)
            self._rewrites[text] = rewrite
            while len(self._rewrites) > REWRITE_CACHE_SIZE:
                self._rewrites.popitem(last=False)
        else:
            self._rewrites.move_to_end(text)
        return rewrite

    async def inferences(self, conversation_id: str) -> InferenceReport:
        """What could be inferred about the user from the whole masked
        conversation. Computed on demand and cached until the next turn. Raises
        KeyError for an unknown id, and whatever the analyzer raises."""
        state = self.store.get(conversation_id)
        turns = list(state.turns)  # a turn may commit while the model runs
        cache = state.inference_cache
        if cache is not None and cache.turn_count == len(turns):
            return cache
        messages = [
            MaskedMessage(role=entry.role, content=entry.masked)
            for t in turns
            for entry in (t.user, t.assistant)
        ]
        inferences = await self.risk.infer(messages) if messages else []
        report = InferenceReport(inferences=inferences, turn_count=len(turns))
        state.inference_cache = report
        self.store.save(state)
        return report

    async def _findings(self, message: MaskedText) -> list[Finding] | None:
        """The risk branch. None means the analyzer failed."""
        try:
            return check_quotes(await self.risk.analyze(message), message)
        except Exception as e:
            # Type only: an adapter's message could quote the prompt.
            logger.warning("risk analysis failed: %s", type(e).__name__)
            return None

    async def handle_turn(self, request: ChatRequest) -> AsyncGenerator[Event, None]:
        """Run one turn. Raises on any failure; the turn is then not recorded."""
        lock = self._locks.setdefault(request.conversation_id, asyncio.Lock())
        async with lock:
            state = self.store.get(request.conversation_id)
            turn_id = uuid.uuid4().hex

            keep_clear = {normalize_spelling(k) for k in request.keep_clear}
            text = await self._prepare(request.text)
            detector, _ = self._detector_for(request.decide)
            # Off the event loop; analyze() doesn't change the vault, and the lock is held.
            spans = await asyncio.to_thread(
                analyze, text, detector, state.vault, keep_clear, request.mask_anyway
            )
            masked_user = apply(text, spans, state.vault)
            yield MaskedEvent(turn_id=turn_id, text=masked_user)
            decision_unavailable = any(s.undecided for s in spans)
            if decision_unavailable:
                yield DecisionUnavailableEvent()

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

            risk_task = asyncio.create_task(self._findings(masked_user))
            masked_reply: list[str] = []
            clear_reply: list[str] = []
            findings: list[Finding] | None = []  # set once the risk branch finishes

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
                        for event in _risk_events(findings):
                            yield event
                if not findings_sent:
                    findings = await risk_task
                    for event in _risk_events(findings):
                        yield event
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
                    findings=findings or [],
                    unrestored=unrestored,
                    kept_clear=list(dict.fromkeys(s.spelling for s in spans if s.kept_clear)),
                    risk_unavailable=findings is None,
                    decision_unavailable=decision_unavailable,
                )
            )
            # Only the user's own choices: a suggestion is made again for each message.
            state.kept_clear = keep_clear
            state.updated_at = datetime.now(UTC)
            self.store.save(state)
            yield DoneEvent()


def _risk_events(findings: list[Finding] | None) -> list[Event]:
    if findings is None:
        return [RiskUnavailableEvent()]
    return [FindingEvent(finding=f) for f in findings]


def _message_view(entry: HistoryEntry) -> MessageView:
    return MessageView(role=entry.role, clear=entry.clear, masked=entry.masked)
