"""Rewriter on a local model served by Ollama: rewords a message to drop
identifying detail the answer doesn't need.

It only rewords. Names, emails and other values are kept verbatim so the
detector and mask() turn them into placeholders, which the reply then restores.
The model reads the user's clear message, so it must run on the user's machine
(never a hosted API).
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel

from privacy_layer.adapters.ollama_client import (
    OLLAMA_BASE_URL,
    OllamaConfig,
    chat_url,
    ollama_chat,
)

REWRITE_PROMPT = """\
You rewrite a user's message before it goes to a cloud AI assistant. Your only job is to make \
descriptive personal detail vaguer. You are NOT the anonymizer: a later step automatically \
replaces names, emails, phone numbers, addresses, places, organizations, dates, IDs and URLs \
with placeholders.

Copy these values into your output exactly as written, in the same place:
- names of people, including the user's own and those of family, friends and coworkers ("I'm \
Maya Chen" stays "I'm Maya Chen", "my wife Priya" stays "my wife Priya")
- email addresses, phone numbers, street addresses, cities and other places
- organizations (employers, hospitals, schools), dates, ID numbers, URLs
Deleting, shortening or changing the case of any of them is a mistake.

Make vaguer only descriptive detail the question doesn't need:
- job titles and specialties: "ICU nurse" -> "nurse", "senior staff engineer" -> "engineer"
- exact ages: "I'm 34" -> "I'm in my 30s"
- health, family or other distinctive personal detail the answer doesn't depend on

Keep everything else word for word: greetings, introductions, who it is addressed to, the \
question, every constraint, and any code or text to work on, with its formatting unchanged \
(never add markdown or reformat code). Never add facts or answer the question. Keep first \
person. If nothing needs to be made vaguer, return the message unchanged."""


class _RewriteOut(BaseModel):
    rewrite: str


class OllamaRewriter:
    def __init__(
        self,
        config: OllamaConfig,
        *,
        base_url: str = OLLAMA_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self._url = chat_url(base_url)
        self._transport = transport

    async def rewrite(self, text: str) -> str:
        out = await ollama_chat(
            self._url,
            self.config.model,
            REWRITE_PROMPT,
            text,
            _RewriteOut,
            timeout=self.config.timeout,
            num_ctx=self.config.num_ctx,
            transport=self._transport,
        )
        # An empty rewrite would silently drop the message; send the original through mask().
        return out.rewrite if out.rewrite.strip() else text
