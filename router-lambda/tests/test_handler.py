"""The proxy handler, with the provider call stubbed. Standard library + pytest only."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from handler import UpstreamError, handle  # noqa: E402

ENV = {"PROXY_TOKEN": "proxy-secret"}
MESSAGES = [{"role": "user", "content": "Hi, I'm [PERSON_1]."}]


def event(body: object, token: str = "proxy-secret", *, b64: bool = False) -> dict[str, Any]:
    raw = body if isinstance(body, str) else json.dumps(body)
    return {
        "requestContext": {"http": {"method": "POST"}},
        "headers": {"authorization": f"Bearer {token}"},
        "body": base64.b64encode(raw.encode()).decode() if b64 else raw,
        "isBase64Encoded": b64,
    }


def reply(messages: list[dict[str, str]]) -> str:
    return f"echo: {messages[-1]['content']}"


def test_forwards_messages_and_returns_content() -> None:
    seen: list[list[dict[str, str]]] = []

    def upstream(messages: list[dict[str, str]]) -> str:
        seen.append(messages)
        return reply(messages)

    response = handle(event({"messages": MESSAGES}), ENV, upstream)

    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"content": "echo: Hi, I'm [PERSON_1]."}
    assert seen == [MESSAGES]


def test_accepts_base64_body() -> None:
    response = handle(event({"messages": MESSAGES}, b64=True), ENV, reply)
    assert response["statusCode"] == 200


def test_rejects_wrong_or_missing_token() -> None:
    assert handle(event({"messages": MESSAGES}, "wrong"), ENV, reply)["statusCode"] == 401
    no_header = event({"messages": MESSAGES})
    no_header["headers"] = {}
    assert handle(no_header, ENV, reply)["statusCode"] == 401


def test_rejects_everything_when_token_unset() -> None:
    assert handle(event({"messages": MESSAGES}, ""), {}, reply)["statusCode"] == 401


def test_rejects_malformed_bodies() -> None:
    for body in [
        "not json",
        {"nope": 1},
        {"messages": []},
        {"messages": [{"role": "tool", "content": "x"}]},
        {"messages": [{"role": "user", "content": 3}]},
    ]:
        assert handle(event(body), ENV, reply)["statusCode"] == 400, body


def test_upstream_failure_is_502_without_echoing_the_prompt() -> None:
    def broken(messages: list[dict[str, str]]) -> str:
        raise UpstreamError("HTTP 500")

    response = handle(event({"messages": MESSAGES}), ENV, broken)

    assert response["statusCode"] == 502
    assert "PERSON_1" not in response["body"]
