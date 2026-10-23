"""Router that sends the masked prompt to our hosted proxy (router-lambda/).

The proxy holds the provider key, so this backend only ever has a proxy token.
Contract (see router-lambda/README.md):

    POST <url>  Authorization: Bearer <token>
      {"messages": [{"role": ..., "content": ...}, ...]}
    200 {"content": "<reply>"}

Non-streaming for now: the whole reply is yielded as one chunk, which the
pipeline and unmask() handle like any other.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx

from privacy_layer.core.types import MaskedPrompt, MaskedText


class ProxyRouter:
    def __init__(
        self,
        url: str,
        token: str,
        *,
        timeout: float = 90.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not url or not token:
            raise ValueError("ProxyRouter needs a proxy URL and token")
        self._url = url
        self._token = token
        self._timeout = timeout
        self._transport = transport

    async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.post(
                self._url,
                json=prompt.model_dump(),
                headers={"Authorization": f"Bearer {self._token}"},
            )
        # Errors carry the status only: the body may echo the prompt.
        if response.status_code != 200:
            raise RuntimeError(f"Router proxy returned HTTP {response.status_code}")
        try:
            content = response.json()["content"]
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Router proxy returned an unexpected response") from None
        if not isinstance(content, str):
            raise RuntimeError("Router proxy returned no content")
        yield MaskedText(content)
