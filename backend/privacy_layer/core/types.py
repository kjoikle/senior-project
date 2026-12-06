"""Data models for every boundary in the pipeline.

Two kinds of types live here:

- Wire types (pydantic): cross a boundary and may be serialized. Anything that
  goes to the UI or the router is one of these.
- Backend state (dataclass): ConversationState holds PII and the vault. It is
  never serialized to the UI or handed to the router.

MaskedText vs. str is the load-bearing distinction. MaskedText means "approved
for upstream by the masking step": every detected entity is a placeholder,
except spellings the user explicitly chose to send as is (keep_clear). The
router only accepts MaskedPrompt, which only holds MaskedText, and the only
producer of MaskedText is the masking step (plus the fixed constant in
steps/system_prompt.py, which holds no user input). Under mypy, sending clear
text upstream is a type error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Literal, NewType, Union

from pydantic import BaseModel, ConfigDict, Field

from privacy_layer.core.vault import Vault

MaskedText = NewType("MaskedText", str)
Role = Literal["system", "user", "assistant"]
Level = Literal["low", "medium", "high"]
SpanDecision = Literal["mask", "clear", "unavailable"]


class OutboundModel(BaseModel):
    """Base for models the UI receives. Defaulted fields (event `type` tags,
    severity) are always serialized, so the generated TS marks them required and
    the event union narrows on `type`."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


# --- UI -> backend -----------------------------------------------------------


# The user's masking choice: normalized spellings to send as is. The backend
# applies it inside mask(); anything detected that isn't listed is masked.
KeepClear = Annotated[list[str], Field(max_length=200)]


class ChatRequest(BaseModel):
    conversation_id: str
    text: str
    # The full set for the conversation, committed with the turn.
    keep_clear: KeepClear = []
    # Spellings to mask although the detector suggested keeping them clear.
    # Not stored: once masked, a spelling is in the vault and stays masked.
    mask_anyway: KeepClear = []
    # Run the decision detector (when the app has one). False: every detected
    # span is masked, except keep_clear.
    decide: bool = True


class PreviewRequest(BaseModel):
    """A draft to dry-run through masking. Nothing is committed."""

    text: str
    keep_clear: KeepClear = []
    mask_anyway: KeepClear = []
    # False: the fast pass (the finder only), also used when the user turned decisions off.
    decide: bool = True


# --- Detector -> masking -----------------------------------------------------


class Span(BaseModel):
    start: int
    end: int
    entity_type: str
    score: float = 1.0
    # A deciding detector's suggestion. None: the detector doesn't decide this
    # span (it is masked). "unavailable": the model failed, so it is masked.
    decision: SpanDecision | None = None


# --- masking -> transforms -> router / risk ----------------------------------


class MaskedMessage(BaseModel):
    role: Role
    content: MaskedText


class MaskedPrompt(BaseModel):
    messages: list[MaskedMessage]


# --- masking -> UI (POST /conversations/{id}/preview) -------------------------
#
# What masking would do with a draft. Offsets index into the draft the UI sent;
# placeholders are the ones the next send would use. No originals beyond the
# draft itself are included, so the vault still never reaches the UI.


class PreviewSpan(OutboundModel):
    start: int
    end: int
    entity_type: str
    spelling: str  # normalized; what keep_clear matches on
    placeholder: str | None  # None when kept clear
    kept_clear: bool  # the effective state: the user's choice, else the suggestion
    # The decision detector suggests sending it as is (it looks like the topic).
    suggested_clear: bool
    # Masked in an earlier turn: sending it as is now lets the provider link
    # the old placeholder to the clear text.
    previously_masked: bool


class MaskPreview(OutboundModel):
    spans: list[PreviewSpan]
    masked: MaskedText
    # The rephrased draft when a rewriter ran; spans then index into it, not the draft.
    rewritten: str | None = None
    # Whether the decision detector ran (false for the fast pass or when it's off).
    decided: bool = False
    # The decision model failed, so everything detected is masked.
    decision_unavailable: bool = False


class AppSettings(OutboundModel):
    """What the backend was started with, for the UI's settings."""

    decision_available: bool  # a decision detector is wired, so the toggle applies


# --- risk -> UI --------------------------------------------------------------


FindingCategory = Literal["quasi_identifier", "sensitive", "missed_pii", "routine_location"]


class Finding(OutboundModel):
    """Something in one user message, as the provider saw it, that still says
    something about the user after masking."""

    category: FindingCategory
    description: str
    severity: Level = "low"
    # Verbatim text from the masked message the finding is about, when there is
    # one. steps/risk.py drops quotes that don't appear in the message.
    quote: str | None = None
    # A safer phrasing for next time ("a healthcare worker" for "ICU nurse").
    suggestion: str | None = None


class Inference(OutboundModel):
    """Something a model could infer about the user from the whole (masked)
    conversation, beyond what masking removes (occupation, age range, health...)."""

    attribute: str
    value: str
    confidence: Level
    rationale: str


class InferenceReport(OutboundModel):
    """The conversation-level profile, computed on demand and cached until the
    next turn (GET /conversations/{id}/inferences)."""

    inferences: list[Inference]
    turn_count: int  # number of committed turns the report covers


# --- backend -> UI (GET /conversations/{id}) ---------------------------------
#
# The read model the UI rehydrates from and the report page renders. It carries
# masked text by design, so the user can see what the provider saw. It never
# carries the vault: placeholders appear, the originals they map to do not.


class ConversationCreated(OutboundModel):
    id: str


class MessageView(OutboundModel):
    role: Role
    clear: str
    masked: MaskedText


class TurnView(OutboundModel):
    id: str
    user: MessageView
    assistant: MessageView
    findings: list[Finding]
    unrestored: list[str]  # placeholder-like tokens left in the clear reply
    kept_clear: list[str]  # spellings the user chose to send as is in this message
    risk_unavailable: bool  # the risk analyzer failed for this turn; findings are missing
    decision_unavailable: bool  # the decision model failed; everything detected was masked


class ConversationSummary(OutboundModel):
    """One row of the conversation list. The title is masked text, so the list
    carries no more PII than what went upstream."""

    id: str
    title: MaskedText  # the first user message as sent
    updated_at: datetime  # when the last turn committed
    turn_count: int


class ConversationView(OutboundModel):
    id: str
    turns: list[TurnView]
    entity_counts: dict[str, int]  # entity type -> distinct entities masked
    kept_clear: list[str]  # the conversation's committed keep_clear set


# --- backend -> UI (SSE) -----------------------------------------------------


class MaskedEvent(OutboundModel):
    """The user message as sent upstream. First event of every turn."""

    type: Literal["masked"] = "masked"
    turn_id: str
    text: MaskedText


class TokenEvent(OutboundModel):
    type: Literal["token"] = "token"
    text: str


class FindingEvent(OutboundModel):
    type: Literal["finding"] = "finding"
    finding: Finding


class StatusEvent(OutboundModel):
    type: Literal["status"] = "status"
    message: str


class RiskUnavailableEvent(OutboundModel):
    """The risk analyzer failed for this turn. The turn still completes (risk
    analysis protects nothing), but its findings are missing."""

    type: Literal["risk_unavailable"] = "risk_unavailable"


class DecisionUnavailableEvent(OutboundModel):
    """The decision model failed for this message, so every detected span was
    masked (fail closed). Sent right after `masked`."""

    type: Literal["decision_unavailable"] = "decision_unavailable"


class ErrorEvent(OutboundModel):
    type: Literal["error"] = "error"
    message: str


class UnrestoredEvent(OutboundModel):
    """Placeholder-like tokens still in the clear reply after unmasking: ones
    the model made up ([CEO_NAME]) or rewrote so the vault didn't recognize
    them. Sent once, before `masked_reply`, only when there are any."""

    type: Literal["unrestored"] = "unrestored"
    tokens: list[str]


class MaskedReplyEvent(OutboundModel):
    """The whole reply as the provider sent it, before unmasking. Debug view;
    sent just before `done`."""

    type: Literal["masked_reply"] = "masked_reply"
    text: MaskedText


class DoneEvent(OutboundModel):
    type: Literal["done"] = "done"


Event = Annotated[
    Union[
        MaskedEvent,
        TokenEvent,
        FindingEvent,
        StatusEvent,
        RiskUnavailableEvent,
        DecisionUnavailableEvent,
        ErrorEvent,
        UnrestoredEvent,
        MaskedReplyEvent,
        DoneEvent,
    ],
    Field(discriminator="type"),
]


# --- backend-only state ------------------------------------------------------


@dataclass
class HistoryEntry:
    """One message, both as the user saw it and as the provider saw it."""

    role: Role
    clear: str
    masked: MaskedText


@dataclass
class TurnRecord:
    """One committed turn: the user message, the reply, and the risk findings."""

    id: str
    user: HistoryEntry
    assistant: HistoryEntry
    findings: list[Finding] = field(default_factory=list)
    unrestored: list[str] = field(default_factory=list)
    kept_clear: list[str] = field(default_factory=list)
    risk_unavailable: bool = False
    decision_unavailable: bool = False


@dataclass
class ConversationState:
    id: str
    turns: list[TurnRecord] = field(default_factory=list)
    vault: Vault = field(default_factory=Vault)
    # Normalized spellings the user chose to send as is; replaced on each commit.
    kept_clear: set[str] = field(default_factory=set)
    # Last on-demand inference report; stale once turn_count != len(turns).
    inference_cache: InferenceReport | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # Bumped only when a turn commits, so the list orders by conversation activity.
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
