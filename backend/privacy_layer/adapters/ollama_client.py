"""One structured-output chat call to Ollama's REST API, shared by the Ollama
adapters. httpx only, no vendor SDK. Async for the rewriter and risk analyzer,
sync for the detector (Detector.detect is synchronous).

Errors carry no prompt or response text, since either may quote the user.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

OLLAMA_BASE_URL = "http://localhost:11434"

Out = TypeVar("Out", bound=BaseModel)


@dataclass(frozen=True)
class OllamaConfig:
    """A model and its call settings, for the LLM detector and rewriter."""

    model: str
    timeout: float = 60.0  # seconds per call; a cold model load can take a while
    num_ctx: int = 8192


def chat_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/api/chat"


def _body(model: str, system: str, user: str, schema: dict[str, Any], num_ctx: int) -> dict[str, Any]:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "format": schema,
        "options": {"temperature": 0, "num_ctx": num_ctx},
    }


def _parse(response: httpx.Response, schema: type[Out]) -> Out:
    if response.status_code != 200:
        raise RuntimeError(f"Ollama returned HTTP {response.status_code}")
    try:
        content = response.json()["message"]["content"]
        return schema.model_validate_json(content)
    except (ValueError, KeyError, TypeError, ValidationError):
        raise RuntimeError("Ollama returned an unexpected response") from None


async def ollama_chat(
    url: str,
    model: str,
    system: str,
    user: str,
    schema: type[Out],
    *,
    timeout: float,
    num_ctx: int,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Out:
    """Ask for JSON matching `schema` (Ollama structured outputs), at temperature 0."""
    body = _body(model, system, user, schema.model_json_schema(), num_ctx)
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            response = await client.post(url, json=body)
    except httpx.TimeoutException:
        raise RuntimeError("Ollama timed out") from None
    except httpx.HTTPError:
        raise RuntimeError("Ollama is unreachable") from None
    return _parse(response, schema)


def ollama_chat_sync(
    url: str,
    model: str,
    system: str,
    user: str,
    schema: type[Out],
    *,
    timeout: float,
    num_ctx: int,
    transport: httpx.BaseTransport | None = None,
) -> Out:
    """ollama_chat, blocking."""
    body = _body(model, system, user, schema.model_json_schema(), num_ctx)
    return _parse(_post_sync(url, body, timeout, transport), schema)


@dataclass(frozen=True)
class TokenLogprob:
    """One generated token, with the most likely tokens at its position."""

    token: str
    logprob: float
    top: dict[str, float]  # token -> logprob


def ollama_chat_logprobs_sync(
    url: str,
    model: str,
    system: str,
    user: str,
    schema: dict[str, Any],
    *,
    timeout: float,
    num_ctx: int,
    top_logprobs: int,
    think: bool | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[dict[str, Any], list[TokenLogprob]]:
    """A blocking call with a raw JSON schema that also returns per-token logprobs.

    Returns the parsed JSON object and the tokens. The token list is empty when
    the server sends no logprobs (older Ollama), so callers must work without it.
    `think` is sent only when set: False stops a thinking model from reasoning
    before the answer (its tokens would come first in the logprobs).
    """
    body = _body(model, system, user, schema, num_ctx)
    body["logprobs"] = True
    body["top_logprobs"] = top_logprobs
    if think is not None:
        body["think"] = think
    response = _post_sync(url, body, timeout, transport)
    if response.status_code != 200:
        raise RuntimeError(f"Ollama returned HTTP {response.status_code}")
    try:
        data = response.json()
        content = json.loads(data["message"]["content"])
        if not isinstance(content, dict):
            raise TypeError
        tokens = [
            TokenLogprob(
                token=str(t["token"]),
                logprob=float(t["logprob"]),
                top={str(a["token"]): float(a["logprob"]) for a in t.get("top_logprobs") or []},
            )
            for t in data.get("logprobs") or []
        ]
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("Ollama returned an unexpected response") from None
    return content, tokens


def _post_sync(
    url: str, body: dict[str, Any], timeout: float, transport: httpx.BaseTransport | None
) -> httpx.Response:
    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            return client.post(url, json=body)
    except httpx.TimeoutException:
        raise RuntimeError("Ollama timed out") from None
    except httpx.HTTPError:
        raise RuntimeError("Ollama is unreachable") from None
