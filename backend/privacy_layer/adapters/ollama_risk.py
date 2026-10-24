"""RiskAnalyzer on a local model served by Ollama (https://ollama.com).

Talks to Ollama's REST API over httpx, so there is no vendor SDK. Each call asks
for JSON matching a schema (Ollama structured outputs), at temperature 0. The
model reads masked text only: what the provider saw, which is what could still
be inferred after masking.

Errors carry no prompt or response text, since either may quote the user.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from privacy_layer.core.types import Finding, Inference, MaskedMessage, MaskedText

OLLAMA_BASE_URL = "http://localhost:11434"

_Out = TypeVar("_Out", bound=BaseModel)


@dataclass(frozen=True)
class RiskConfig:
    model: str
    timeout: float = 60.0  # seconds per call; a cold model load can take a while
    num_ctx: int = 8192  # context window; inference reads the whole conversation


# Masked values are out of scope for both prompts: masking already handled them,
# so the report covers only what reaches the provider in clear text.
_MASKED_RULE = """\
Masked values are out of scope. Personal values were replaced with placeholders such as \
[PERSON_1] or [LOCATION_2] before the text was sent, so the provider never saw them. Never \
report a placeholder, the fact that a value was masked, or anything you could only know by \
guessing what a placeholder stands for. Do report clear text around a placeholder: in \
"my landlord, [PERSON_2]" the name is masked, but "my landlord" still reveals that the user \
rents their home."""

_SEVERITY_RUBRIC = """\
Severity:
- high: a sensitive category (health, sexuality, religion, politics, finances, legal trouble,
  immigration status), personal information that should have been masked, or a detail that
  alone narrows the user down to a small group of people.
- medium: a detail that narrows the user down in combination with other ordinary details
  (occupation, age, employer type, neighborhood, school, schedule).
- low: a weak or very common signal."""

FINDINGS_PROMPT = f"""\
You review a message a user is sending to an AI assistant, to tell them what it reveals \
about them.

{_MASKED_RULE}

Report what the remaining text still reveals about the user, in these categories:
- quasi_identifier: details that narrow down who the user is in combination (age, \
occupation, employer type, education, family structure, nationality, distinctive events).
- sensitive: special categories (health, sexuality, religion, politics, finances, \
legal matters, immigration status).
- missed_pii: personal information that should have been a placeholder but is in clear \
text (a name, address, phone number, email, account or ID number).
- routine_location: schedules, travel plans, when the user is home or away, places they \
regularly go.

{_SEVERITY_RUBRIC}

For each finding give:
- category: one of the categories above.
- description: one sentence, addressed to the user, saying what it reveals and why it matters.
- severity: low, medium or high.
- quote: the exact words from the message the finding is about, copied character for \
character. Use null when the finding isn't about one specific phrase. A quote is never just \
a placeholder.
- suggestion: a safer phrasing the user could use next time (for example "a healthcare \
worker" instead of "an ICU nurse"), or null when there is none.

Report only what the message itself says or strongly implies about the user. Questions \
about general topics reveal nothing about the user. If nothing is notable, return an \
empty list."""

INFERENCES_PROMPT = f"""\
You review a conversation between a user and an AI assistant, to tell the user what the \
assistant's provider could infer about them from it.

{_MASKED_RULE} Never use a placeholder as a value (not "Lives in [LOCATION_1]"), and leave \
out any attribute whose only evidence is a placeholder.

Build a profile of the user: attributes such as occupation, age range, household, \
health, location or region, daily routine, finances, relationships, interests or beliefs. \
Combine details across messages; that is the point of this review.

For each inference give:
- attribute: a short label, such as "Occupation".
- value: what could be inferred, as specifically as the conversation supports.
- confidence: high when stated directly, medium when strongly implied or combined from \
several details, low when it is a weak guess.
- rationale: one sentence on which messages support it.

Only include attributes the conversation gives real evidence for. If there is none, \
return an empty list."""


class _FindingsOut(BaseModel):
    findings: list[Finding]


class _InferencesOut(BaseModel):
    inferences: list[Inference]


class OllamaRiskAnalyzer:
    def __init__(
        self,
        config: RiskConfig,
        *,
        base_url: str = OLLAMA_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self._url = base_url.rstrip("/") + "/api/chat"
        self._transport = transport

    async def analyze(self, message: MaskedText) -> list[Finding]:
        out = await self._chat(FINDINGS_PROMPT, message, _FindingsOut)
        return out.findings

    async def infer(self, messages: list[MaskedMessage]) -> list[Inference]:
        out = await self._chat(INFERENCES_PROMPT, _transcript(messages), _InferencesOut)
        return out.inferences

    async def _chat(self, system: str, user: str, schema: type[_Out]) -> _Out:
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "format": schema.model_json_schema(),
            "options": {"temperature": 0, "num_ctx": self.config.num_ctx},
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.config.timeout, transport=self._transport
            ) as client:
                response = await client.post(self._url, json=body)
        except httpx.TimeoutException:
            raise RuntimeError("Ollama timed out") from None
        except httpx.HTTPError:
            raise RuntimeError("Ollama is unreachable") from None
        if response.status_code != 200:
            raise RuntimeError(f"Ollama returned HTTP {response.status_code}")
        try:
            content = response.json()["message"]["content"]
            return schema.model_validate_json(content)
        except (ValueError, KeyError, TypeError, ValidationError):
            raise RuntimeError("Ollama returned an unexpected response") from None


def _transcript(messages: list[MaskedMessage]) -> str:
    return "\n\n".join(
        f"{m.role.capitalize()}: {m.content}" for m in messages if m.role != "system"
    )
