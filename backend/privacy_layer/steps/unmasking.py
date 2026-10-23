from __future__ import annotations

import re
from collections.abc import AsyncIterator

from privacy_layer.core.types import MaskedText
from privacy_layer.core.vault import (
    MAX_PLACEHOLDER_LEN,
    PLACEHOLDER_CLOSE,
    PLACEHOLDER_OPEN,
    PLACEHOLDER_PATTERN,
    Vault,
)

# Bracketed all-caps tokens: a placeholder the vault didn't recognize, or a
# template blank the model made up ([CEO_NAME], [INIT_1]). Not markdown link
# text ("[API](...)").
_UNRESTORED_PATTERN = re.compile(r"\[[A-Z][A-Z0-9_]+\](?!\()")


def unrestored_tokens(clear_reply: str) -> list[str]:
    """Placeholder-like tokens left in a reply after unmasking, first occurrence
    order, without duplicates. Known placeholders are already restored by then,
    so anything left over will be shown to the user as-is."""
    return list(dict.fromkeys(_UNRESTORED_PATTERN.findall(clear_reply)))


async def unmask(chunks: AsyncIterator[MaskedText], vault: Vault) -> AsyncIterator[str]:
    """Restore originals in a streamed response.

    A placeholder can be split across chunks ("[PER" + "SON_1]"), so any text
    from an unclosed "[" onward is withheld until it closes or grows too long
    to be a placeholder. The buffer is local to this call, so concurrent turns
    never share it.

    TODO: tolerate placeholders the model rewrote (PERSON_1, [Person_1], **[PERSON_1]**).
    """
    buffer = ""
    async for chunk in chunks:
        buffer += chunk
        hold_from = _pending_start(buffer)
        ready, buffer = buffer[:hold_from], buffer[hold_from:]
        if ready:
            yield _restore(ready, vault)
    if buffer:
        yield _restore(buffer, vault)


def _pending_start(text: str) -> int:
    """Index of a trailing, possibly incomplete placeholder, or len(text)."""
    start = text.rfind(PLACEHOLDER_OPEN)
    if start == -1 or PLACEHOLDER_CLOSE in text[start:]:
        return len(text)
    if len(text) - start > MAX_PLACEHOLDER_LEN:
        return len(text)
    return start


def _restore(text: str, vault: Vault) -> str:
    return PLACEHOLDER_PATTERN.sub(lambda m: vault.original_for(m.group(0)) or m.group(0), text)
