# Pipeline, App and Tests

Granular items for `pipeline.py`, `app.py`, the test suite and dev tooling. Severity levels and
conventions are in [README.md](README.md).

| ID     | Item                                 | Severity |
| ------ | ------------------------------------ | -------- |
| PIPE-3 | No direct-to-provider `Router`       | Medium   |
| PIPE-4 | No endpoint to list conversations    | Medium   |
| PIPE-5 | Conversations are lost on restart    | Medium   |
| PIPE-6 | Conversations can't be deleted       | Medium   |
| PIPE-1 | `analyze()` blocks the event loop    | Low      |
| PIPE-2 | Fakes not type-checked against ports | Low      |

---

## Medium

### PIPE-3. No direct-to-provider `Router`

`app.py` still wires `EchoRouter`, which replies with the masked prompt. The HTTP layer and UI work
end to end, but nothing reaches a real model. Handoff build step 2.
**Direction:** an adapter in `adapters/` implementing `Router.stream` over a provider SDK's
streaming API, with the credential read from the environment (fail closed if it's missing), and a
one-line swap in `app.py`.

### PIPE-4. No endpoint to list conversations

The API can create and fetch a conversation by id, but not list them, so the UI can't show a
conversation history (UI-3).
**Direction:** a `ConversationSummary` wire type in `core/types.py` (id, a title, updated time),
`GET /conversations` in `api.py`, `Pipeline.list_conversations()`, and a `list()` method on the
`ConversationStore` port. The title should come from masked text (e.g. the first masked user
message) or be a neutral label, so a list response never needs to carry more PII than the chat
view already does. `ConversationState` needs `created_at` / `updated_at` for ordering.

### PIPE-5. Conversations are lost on restart

`InMemoryConversationStore` is a dict in the backend process, so every uvicorn restart (including
`--reload` on a code edit) drops all conversations and old URLs return 404.
**Direction:** a `FileConversationStore` in `adapters/`, swapped in `app.py`:

- One JSON file per conversation in a per-user data directory (on macOS, e.g.
  `~/Library/Application Support/privacy-layer/conversations/`), path injectable for tests.
- `Vault` needs a serialized form (`to_dict` / `from_dict`) that round-trips its counters, so
  placeholder numbering continues where it left off after a restart.
- Write atomically (temp file + rename) so a crash mid-save can't corrupt a conversation, and
  include a schema version.
- `save()` is only called when a turn commits, so fail-closed behavior carries over unchanged.
- Add store contract tests (create, get, save, unknown id raises `KeyError`) and run them against
  both implementations. There are none yet.

**Open question:** on-disk protection. These files hold clear text and the vault. At minimum
`0600` permissions on files and `0700` on the directory; consider encryption with a key from the
OS keychain. Decide before shipping it beyond development.

### PIPE-6. Conversations can't be deleted

There's no way to remove a conversation. That's mostly cosmetic in memory, but once PIPE-5 lands,
deleting is the only way for a user to remove PII the layer has stored.
**Direction:** `DELETE /conversations/{id}` → `Pipeline.delete_conversation()` → a `delete()`
method on the store port. The file store should delete the file, not just mark it.

## Low

### PIPE-1. `analyze()` blocks the event loop

`PresidioDetector.detect` is synchronous and CPU-bound, and is called from the async
`Pipeline.handle_turn`. That blocks the loop for roughly 10–100ms per message. This is fine for a
single local user, but it stalls every other open SSE stream (`api.py`) while it runs.
**Direction:** `await asyncio.to_thread(...)` in the pipeline. Weigh this against keeping the
`Detector` port synchronous.

### PIPE-2. Fakes not type-checked against ports

Nothing makes an adapter declare that it implements a port. mypy checks the match only where an
adapter is passed into `Pipeline` (i.e. `app.py`). `tests/test_skeleton.py::make_pipeline` uses
`# type: ignore[arg-type]`, so the fakes are never checked against their ports.
**Direction:** a test module with assignments like `_: type[Detector] = FakeDetector`, one per
adapter.
