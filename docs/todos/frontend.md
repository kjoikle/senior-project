# Frontend

Granular items for `frontend/`. Severity levels and conventions are in [README.md](README.md).

| ID   | Item                                      | Severity |
| ---- | ----------------------------------------- | -------- |
| UI-5 | No masked preview before sending          | Medium   |
| UI-3 | No way to see or switch conversations     | Medium   |
| UI-2 | Improve the UI styling                    | Low      |
| UI-4 | New chat creates two conversations in dev | Low      |

---

## Medium

### UI-5. No masked preview before sending

Frontend half of the high-priority [User-controlled masking](README.md#user-controlled-masking)
initiative (backend: PIPE-11).
**Direction:** in the composer, show the backend's preview of the message with each detected span
highlighted, and let the user click a span to send it in clear text (or mark extra text to mask).
Then send the message with the overrides. The UI only collects the choice; masking stays in the
backend.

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
