"""Detector on a local model served by Ollama: the LLM baseline for detection,
one for one with Presidio behind the Detector port.

The model lists the personal values in the text, copied verbatim, and each one
becomes a span at every whole-word match. A value the model paraphrased (so it
isn't in the text) is skipped. The model reads the user's clear message, so it
must run on the user's machine (never a hosted API).
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel

from privacy_layer.adapters.ollama_client import (
    OLLAMA_BASE_URL,
    OllamaConfig,
    chat_url,
    ollama_chat_sync,
)
from privacy_layer.core.text import find_whole_word
from privacy_layer.core.types import Span

# Presidio's names, so placeholders look the same whichever detector ran.
ENTITY_TYPES = (
    "PERSON",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "LOCATION",
    "ORGANIZATION",
    "DATE_TIME",
    "URL",
    "IP_ADDRESS",
    "ID",
)

DETECT_PROMPT = f"""\
You find personal information in a user's message before it is sent to a cloud AI assistant. \
Each value you list is replaced with a placeholder, and restored in the assistant's reply.

List every personal value in the message: names of people, email addresses, phone numbers, \
street addresses and specific places, organizations, specific dates, URLs, IP addresses, and \
account or ID numbers. However, you should NOT include values that provide necessary context \
to adequately respond to the prompt. That is, only list non-essential personal values. For each give:
- text: the value copied character for character from the message. If a value appears in \
more than one form (a full name, then the first name alone), list each form.
- entity_type: one of {", ".join(ENTITY_TYPES)}.

Do not list generic words ("my doctor", "the city"), or public figures, places and \
organizations that are the topic of the question rather than about the user. Do not rewrite \
or answer the message. If there are no personal values, return an empty list."""


class _Entity(BaseModel):
    text: str
    entity_type: str


class _DetectOut(BaseModel):
    entities: list[_Entity]


class OllamaDetector:
    def __init__(
        self,
        config: OllamaConfig,
        *,
        base_url: str = OLLAMA_BASE_URL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._url = chat_url(base_url)
        self._transport = transport

    def detect(self, text: str) -> list[Span]:
        out = ollama_chat_sync(
            self._url,
            self.config.model,
            DETECT_PROMPT,
            text,
            _DetectOut,
            timeout=self.config.timeout,
            num_ctx=self.config.num_ctx,
            transport=self._transport,
        )
        # Overlaps (a full name and its first name) are resolved in mask().
        return [
            Span(start=start, end=end, entity_type=entity.entity_type)
            for entity in out.entities
            if entity.text.strip()
            for start, end in find_whole_word(text, entity.text)
        ]
