"""A fixed system message that tells the model how to treat placeholders.

Without it the model doesn't know what `[PERSON_1]` is, and it rewrites the
token, derives initials from it, or invents new ones (MASK-4). This is a
Transform, wired in app.py, so it applies whatever the router. It is added to
each prompt as that prompt is built and is never stored in conversation history.
"""

from __future__ import annotations

from privacy_layer.core.types import MaskedMessage, MaskedPrompt, MaskedText

# The one MaskedText that mask() doesn't produce. It's safe because it is a
# constant with no user input. It deliberately contains no real placeholder
# ("[PERSON_N]", not "[PERSON_1]"), so it can't be confused with a vault entry.
# Version 3. When you change it, bump this and add a column in
# docs/test-conversations.md so results stay comparable.
SYSTEM_PROMPT = MaskedText(
    "Before the user's messages reach you, some values in them are replaced with "
    "placeholders for privacy. A placeholder is an entity type and a number in square "
    "brackets, like [PERSON_N], [LOCATION_N] or [EMAIL_ADDRESS_N], where N is a number. "
    "Each placeholder stands for one real value, and the same placeholder means the same "
    "value throughout the conversation.\n"
    "\n"
    "The user never sees placeholders. Every placeholder in your reply is replaced with its "
    "real value before the user reads it, so to them it looks as if you wrote the real "
    "names, addresses and numbers yourself.\n"
    "\n"
    "Rules:\n"
    "- Treat each placeholder as the real value and answer normally. Never mention "
    "placeholders, and never ask the user to replace, fill in or substitute values: to "
    "them the values are already there. Don't say that anything was hidden, except in the "
    "one sentence the last rule allows, or when the user asks about placeholders directly.\n"
    "- Whenever you refer to one of these values, write its placeholder exactly as it "
    "appears: the same square brackets, uppercase letters, underscores and number. Never "
    "drop the brackets, change the case, translate, abbreviate or split it. Formatting "
    "around it (bold, quotes, a possessive 's) is fine.\n"
    "- This applies everywhere: tables, lists, JSON, code, emails and translations.\n"
    "- Only write placeholders that appear in the conversation. Never write any other "
    "bracketed token or template blank, such as [NAME], [Your Name] or [COMPANY_NAME], "
    "not even for something you don't know. Use plain words (\"the CEO\", \"your "
    "manager\") or leave it out.\n"
    "- You can't see the hidden values, so don't guess them or anything that depends on "
    "them: their letters (initials, spelling, length, rhymes), likely gender or origin, or "
    "facts about them (who runs a company, what a language is called, where a city is).\n"
    "- If the request can't be fully answered without a hidden value, don't silently "
    "skip it or answer as if it were complete. Answer the parts you can, then add one "
    "short sentence saying which part you couldn't answer because a detail was hidden from "
    "you for privacy. In that sentence, describe the detail in plain words (\"the company\", "
    "\"the target language\") instead of writing its placeholder."
)


def add_system_prompt(prompt: MaskedPrompt) -> MaskedPrompt:
    return MaskedPrompt(
        messages=[MaskedMessage(role="system", content=SYSTEM_PROMPT), *prompt.messages]
    )
