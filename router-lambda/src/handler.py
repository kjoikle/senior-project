"""Hosted router proxy: holds the provider key so the local backend doesn't.

Runs as an AWS Lambda behind a Function URL. Standard library only.

    POST  Authorization: Bearer <PROXY_TOKEN>
      {"messages": [{"role": "system"|"user"|"assistant", "content": str}, ...]}
    200 {"content": "<reply>"}
    400 malformed body / 401 bad token / 502 provider failed

Environment: PROXY_TOKEN, OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL.

Request and response bodies are never logged or echoed in errors. They are
masked, but they are still the user's conversation.
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

logger = logging.getLogger()
logger.setLevel(logging.INFO)

ROLES = {"system", "user", "assistant"}
UPSTREAM_TIMEOUT_SECONDS = 50  # under the function's 60s timeout

Upstream = Callable[[list[dict[str, str]]], str]


class UpstreamError(Exception):
    pass


def lambda_handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    return handle(event, os.environ, call_openai)


def handle(event: dict[str, Any], env: Mapping[str, str], upstream: Upstream) -> dict[str, Any]:
    if event.get("requestContext", {}).get("http", {}).get("method", "POST") != "POST":
        return _response(405, {"error": "method not allowed"})

    expected = env.get("PROXY_TOKEN", "")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    given = headers.get("authorization", "")
    if not expected or not hmac.compare_digest(given.encode(), f"Bearer {expected}".encode()):
        return _response(401, {"error": "unauthorized"})

    messages = _parse_messages(event)
    if messages is None:
        return _response(400, {"error": "body must be {messages: [{role, content}, ...]}"})

    try:
        content = upstream(messages)
    except UpstreamError as e:
        logger.warning("upstream failed: %s", e)  # status only, never bodies
        return _response(502, {"error": "provider request failed"})
    return _response(200, {"content": content})


def call_openai(messages: list[dict[str, str]]) -> str:
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    body = json.dumps(
        {"model": os.environ["OPENAI_MODEL"], "messages": messages, "stream": False}
    ).encode()
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=UPSTREAM_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as e:
        raise UpstreamError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise UpstreamError(type(e).__name__) from None
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise UpstreamError("unexpected response shape") from None
    if not isinstance(content, str):
        raise UpstreamError("no content")
    return content


def _parse_messages(event: dict[str, Any]) -> list[dict[str, str]] | None:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw).decode()
        except ValueError:
            return None
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    messages = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(messages, list) or not messages:
        return None
    parsed = []
    for m in messages:
        if not isinstance(m, dict):
            return None
        role, content = m.get("role"), m.get("content")
        if role not in ROLES or not isinstance(content, str):
            return None
        parsed.append({"role": role, "content": content})
    return parsed


def _response(status: int, body: dict[str, str]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }
