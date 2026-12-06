# Frontend

Granular items for `frontend/`. Severity levels and conventions are in [README.md](README.md).

| ID   | Item                                      | Severity |
| ---- | ----------------------------------------- | -------- |
| UI-9 | Can't fix a detected span's range or type | High     |
| UI-7 | Masking preview UX is rough               | Medium   |
| UI-6 | Can't select text in the draft to mask    | Medium   |
| UI-2 | Improve the UI styling                    | Low      |
| UI-4 | New chat creates two conversations in dev | Low      |
| UI-8 | Sidebar is hidden on small screens        | Low      |

---

## High

### UI-9. Can't fix a detected span's range or type

Frontend half of PIPE-14. The only action on a preview chip is "send as is".
**Direction:** in each chip's popover (UI-7):
- a word-level range control: toggle the words at either end of the span, or select the part to
  keep masked in the inline highlight;
- a type picker with plain-language labels ("person", "place", "company").

The chip then shows the corrected span and placeholder from the next preview. Make it clear that
the fix applies to that spelling for the rest of the chat.

## Medium

### UI-7. Masking preview UX is rough

The live preview works (`components/chat/PreviewStrip.tsx`), but it isn't pleasant to use. Known
problems:

Done (2026-11-26): plain-language type labels (`lib/maskChoice.ts`), a visible hint that a click
switches the item and lasts for the chat, and chips for the decision model's "topic" items, which start
out sent as is. Still open:

- **Chips are disconnected from the text.** They sit above the text box, so the user has to map
  "Apple · ORGANIZATION" back to where it appears in the draft.
- **Hidden explanations.** The "click to send as is" hint, the placeholder it will be sent as, and
  the "masked earlier in this chat" warning are only in `title` tooltips, so they're
  undiscoverable on hover and invisible on touch.
- **Jumpy.** The strip appears, fades and reflows as the user types (`pending`), and a chip can
  vanish mid-sentence when detection changes. With smart masking, topic chips also flip from masked
  (fast pass) to sent as is (decided) about a second later.
- **No conversation-level view.** Once the user has unmasked something, the only way to see or
  undo it is to type that word again. `kept_clear` isn't shown anywhere outside the draft.
- **Unclear consequences.** Nothing says a choice applies to every occurrence of the spelling (PIPE-13).
- **Send during the check.** Sending before the decided preview arrives masks everything detected
  (so the send never differs from what was shown), which the UI doesn't say.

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

## Low

### UI-2. Improve the UI styling

The chat, findings panel and report page are functional but plain.
**Direction:** a styling pass on layout, spacing, typography and color across `src/components/`.
Keep the clear/masked toggles and the placeholder highlighting (`lib/placeholders.ts`) easy to
spot, since they're how the user sees what masking did.

### UI-4. New chat creates two conversations in dev

React StrictMode runs `routes/NewChat.tsx`'s effect twice in development, so each new chat also
creates an orphan empty conversation in the backend. Every "New chat" click that's never written in
leaves one too. `GET /conversations` skips conversations with no turns, so they don't show in the
sidebar, but they pile up in memory and will pile up on disk once PIPE-5 lands.
**Direction:** create the conversation lazily on the first message (the masking preview then needs
to work without an id, on an empty vault), or have the file store prune empty conversations.

### UI-8. Sidebar is hidden on small screens

The conversation sidebar in `components/AppShell.tsx` is `hidden lg:flex`, so below the `lg`
breakpoint the only way to switch chats is the URL. "New chat" in the header still works.
**Direction:** put `ConversationSidebar` in the existing `components/ui/sheet.tsx` behind a menu
button below `lg`, the way `ChatPage` already does for the findings panel.
