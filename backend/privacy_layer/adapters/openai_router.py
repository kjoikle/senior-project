"""Router that calls an OpenAI-compatible Chat Completions API directly.

For local development: the provider key lives in this backend. Pointing
`base_url` at OpenRouter (https://openrouter.ai/api/v1) works unchanged.

Non-streaming for now: the whole reply is yielded as one chunk.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx

from privacy_layer.core.types import MaskedPrompt, MaskedText

OPENAI_BASE_URL = "https://api.openai.com/v1"


class OpenAIRouter:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = OPENAI_BASE_URL,
        timeout: float = 90.0,
        temperature: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key or not model:
            raise ValueError("OpenAIRouter needs an API key and a model")
        self._api_key = api_key
        self._model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout
        self._temperature = temperature  # None: the provider's default
        self._transport = transport

    async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
        body = {
            "model": self._model,
            "messages": prompt.model_dump()["messages"],
            "stream": False,
        }
        if self._temperature is not None:
            body["temperature"] = self._temperature
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.post(
                self._url, json=body, headers={"Authorization": f"Bearer {self._api_key}"}
            )
        # Errors carry the status only: the body may echo the prompt.
        if response.status_code != 200:
            raise RuntimeError(f"Provider returned HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise RuntimeError("Provider returned an unexpected response") from None
        if not isinstance(content, str):
            raise RuntimeError("Provider returned no content")
        yield MaskedText(content)
