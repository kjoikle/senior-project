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
from typing import Annotated, Literal, NewType, Union

from pydantic import BaseModel, ConfigDict, Field

from privacy_layer.core.vault import Vault

MaskedText = NewType("MaskedText", str)
Role = Literal["system", "user", "assistant"]
Level = Literal["low", "medium", "high"]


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


class PreviewRequest(BaseModel):
    """A draft to dry-run through masking. Nothing is committed."""

    text: str
    keep_clear: KeepClear = []


# --- Detector -> masking -----------------------------------------------------


class Span(BaseModel):
    start: int
    end: int
    entity_type: str
    score: float = 1.0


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
    kept_clear: bool
    # Masked in an earlier turn: sending it as is now lets the provider link
    # the old placeholder to the clear text.
    previously_masked: bool


class MaskPreview(OutboundModel):
    spans: list[PreviewSpan]
    masked: MaskedText


# --- risk -> UI --------------------------------------------------------------


class Finding(OutboundModel):
    category: str
    description: str
    severity: Level = "low"


class Inference(OutboundModel):
    """Something a model could infer about the user from the whole conversation,
    beyond what masking removes (occupation, age range, health...). Not produced
    yet; the UI renders mock data."""

    attribute: str
    value: str
    confidence: Level
    rationale: str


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


class ConversationView(OutboundModel):
    id: str
    turns: list[TurnView]
    entity_counts: dict[str, int]  # entity type -> distinct entities masked
    inferences: list[Inference]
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


@dataclass
class ConversationState:
    id: str
    turns: list[TurnRecord] = field(default_factory=list)
    vault: Vault = field(default_factory=Vault)
    # Normalized spellings the user chose to send as is; replaced on each commit.
    kept_clear: set[str] = field(default_factory=set)
