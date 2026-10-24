# Frontend

Granular items for `frontend/`. Severity levels and conventions are in [README.md](README.md).

| ID   | Item                                      | Severity |
| ---- | ----------------------------------------- | -------- |
| UI-7 | Masking preview UX is rough               | Medium   |
| UI-6 | Can't select text in the draft to mask    | Medium   |
| UI-3 | No way to see or switch conversations     | Medium   |
| UI-2 | Improve the UI styling                    | Low      |
| UI-4 | New chat creates two conversations in dev | Low      |

---

## Medium

### UI-7. Masking preview UX is rough

The live preview works (`components/chat/PreviewStrip.tsx`), but it isn't pleasant to use. Known
problems:

- **Chips are disconnected from the text.** They sit above the text box, so the user has to map
  "Apple · ORGANIZATION" back to where it appears in the draft.
- **Jargon.** Raw Presidio types (`NRP`, `ORGANIZATION`) and the label "sent as is" don't explain
  themselves.
- **Hidden explanations.** The "click to send as is" hint, the placeholder it will be sent as, and
  the "masked earlier in this chat" warning are only in `title` tooltips, so they're
  undiscoverable on hover and invisible on touch.
- **Jumpy.** The strip appears, fades and reflows as the user types (`pending`), and a chip can
  vanish mid-sentence when detection changes.
- **No conversation-level view.** Once the user has unmasked something, the only way to see or
  undo it is to type that word again. `kept_clear` isn't shown anywhere outside the draft.
- **Unclear consequences.** Nothing says the choice lasts for the whole conversation, or that it
  applies to every occurrence of the spelling (PIPE-13).

**Direction (to explore):**
- highlight detected spans inline in the composer (an overlay behind the textarea) and click
  them in place;
- plain-language type labels ("company", "nationality or language");
- a small popover per item with the explanation, the placeholder and the toggle, instead of
  tooltips;
- a "Sent as is in this chat" list (in the findings panel or the composer) to review and undo
  choices;
- keep chips stable while typing (don't drop one until the next settled preview);
- a first-use hint.

Add your own observations from using it here.

### UI-6. Can't select text in the draft to mask

Frontend half of PIPE-12.
**Direction:** select text in the composer (or type it in the preview strip) and choose an entity
type. It then appears as a chip like any detected entity.

### UI-3. No way to see or switch conversations

The only record of a conversation in the UI is its URL (`/c/{id}`). Opening `/` starts a new one,
and there's no way to get back to an earlier chat.
**Direction:** a conversation sidebar in `components/AppShell.tsx`, fed by a new
`ChatClient.listConversations()` (implemented in both `mockClient.ts` and `httpClient.ts`),
highlighting the current `:id`, with "New chat" linking to `/`. Refresh the list after a turn
completes. Delete per conversation once PIPE-6 exists. Blocked on PIPE-4.

## Low

### UI-2. Improve the UI styling

The chat, findings panel and report page are functional but plain.
**Direction:** a styling pass on layout, spacing, typography and color across `src/components/`.
Keep the clear/masked toggles and the placeholder highlighting (`lib/placeholders.ts`) easy to
spot, since they're how the user sees what masking did.

### UI-4. New chat creates two conversations in dev

React StrictMode runs `routes/NewChat.tsx`'s effect twice in development, so each new chat also
creates an orphan empty conversation in the backend. Harmless while nothing lists them, but it
will show up in the sidebar (UI-3) and on disk (PIPE-5).
**Direction:** create the conversation lazily on the first message, or have the backend's list
skip conversations with no turns.
