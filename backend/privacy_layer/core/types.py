"""Data models for every boundary in the pipeline.

Two kinds of types live here:

- Wire types (pydantic): cross a boundary and may be serialized. Anything that
  goes to the UI or the router is one of these.
- Backend state (dataclass): ConversationState holds PII and the vault. It is
  never serialized to the UI or handed to the router.

MaskedText vs. str is the load-bearing distinction. The router only accepts
MaskedPrompt, which only holds MaskedText, and the only producer of MaskedText
is the masking step (plus the fixed constant in steps/system_prompt.py, which
holds no user input). Under mypy, sending clear text upstream is a type error.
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


class ChatRequest(BaseModel):
    conversation_id: str
    text: str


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


class ConversationView(OutboundModel):
    id: str
    turns: list[TurnView]
    entity_counts: dict[str, int]  # entity type -> distinct entities masked
    inferences: list[Inference]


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


@dataclass
class ConversationState:
    id: str
    turns: list[TurnRecord] = field(default_factory=list)
    vault: Vault = field(default_factory=Vault)
