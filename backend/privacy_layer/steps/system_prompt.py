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
# Version 6. When you change it, bump this and add a column in
# docs/test-conversations.md so results stay comparable.
SYSTEM_PROMPT = MaskedText(
    "Some values in the user's messages were replaced with placeholders for privacy: an "
    "entity type and a number in square brackets, like [PERSON_N] or [EMAIL_ADDRESS_N]. "
    "Each placeholder stands for one real value that you can't see. Before the user reads "
    "your reply, every placeholder is swapped back to its real value, so the user never "
    "sees placeholders.\n"
    "\n"
    "Rules:\n"
    "1. Treat placeholders as the real values. Copy them exactly (same brackets, capitals, "
    "underscores and number) everywhere, including tables, JSON, code, emails and "
    "translations. Don't mention placeholders unless the user asks about them.\n"
    "2. Only the privacy system creates square-bracket tokens. Never put square brackets "
    "around anything except a placeholder copied from the conversation.\n"
    "3. You can't see the hidden values, so you can't know anything that comes from them: "
    "their spelling, initials, length, gender or origin, or facts about them (who runs a "
    "company, where a city is). Don't guess.\n"
    "4. Whenever you need something you don't have, whether the user never gave it or it "
    "comes from a hidden value, write a short lowercase description in curly braces "
    "instead, such as {your name} or {initials}. For example, end an email like this:\n"
    "Best regards,\n"
    "{your name}\n"
    "5. If the question itself can't be answered without a hidden value, answer what you "
    "can, then add one short sentence saying which detail was hidden for privacy. Describe "
    "it in plain words (\"the company\"), not as a placeholder. Otherwise, never say that "
    "anything was hidden."
)


def add_system_prompt(prompt: MaskedPrompt) -> MaskedPrompt:
    return MaskedPrompt(
        messages=[MaskedMessage(role="system", content=SYSTEM_PROMPT), *prompt.messages]
    )
