from __future__ import annotations

import uuid

from privacy_layer.core.types import ConversationState


class InMemoryConversationStore:
    """v1 store: lives as long as the backend process. A file-backed store is a
    second implementation of the same port."""

    def __init__(self) -> None:
        self._states: dict[str, ConversationState] = {}

    def create(self) -> ConversationState:
        state = ConversationState(id=uuid.uuid4().hex)
        self._states[state.id] = state
        return state

    def get(self, conversation_id: str) -> ConversationState:
        return self._states[conversation_id]

    def save(self, state: ConversationState) -> None:
        self._states[state.id] = state

    def list(self) -> list[ConversationState]:
        return list(self._states.values())

    def delete(self, conversation_id: str) -> None:
        del self._states[conversation_id]
