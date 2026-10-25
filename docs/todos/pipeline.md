# Pipeline, App and Tests

Granular items for `pipeline.py`, `app.py`, the test suite and dev tooling. Severity levels and
conventions are in [README.md](README.md).

| ID      | Item                                  | Severity |
| ------- | ------------------------------------- | -------- |
| PIPE-5  | Conversations are lost on restart     | High     |
| PIPE-14 | User can't correct a detected span    | High     |
| PIPE-1  | Detection blocks the event loop       | Medium   |
| PIPE-12 | User can't mark extra text to mask    | Medium   |
| PIPE-8  | Proxy secrets and abuse limits        | Medium   |
| PIPE-10 | Full history is resent every turn     | Medium   |
| PIPE-2  | Fakes not type-checked against ports  | Low      |
| PIPE-7  | Routers don't stream                  | Low      |
| PIPE-13 | Masking choices are per spelling only | Low      |

---

## High

### PIPE-5. Conversations are lost on restart

`InMemoryConversationStore` is a dict in the backend process, so every uvicorn restart (including
`--reload` on a code edit) drops all conversations and old URLs return 404. Now that the sidebar
lists conversations, it empties out on every backend code edit, so this is the next thing to build
for multiple chats.
**Direction:** a `FileConversationStore` in `adapters/`, swapped in `app.py`:

- One JSON file per conversation in a per-user data directory (on macOS, e.g.
  `~/Library/Application Support/privacy-layer/conversations/`), path injectable for tests.
- `Vault` needs a serialized form (`to_dict` / `from_dict`) that round-trips its counters, so
  placeholder numbering continues where it left off after a restart.
- `delete()` removes the file, not just a flag: it's the user's way to remove stored PII.
- Persist `created_at` / `updated_at`; the list sorts by `updated_at`.
- Write atomically (temp file + rename) so a crash mid-save can't corrupt a conversation, and
  include a schema version.
- `save()` is called when a turn commits and when the inference cache fills, so fail-closed
  behavior carries over unchanged.
- Add store contract tests (create, get, save, list, delete, unknown id raises `KeyError`) and run
  them against both implementations. There are none yet.

**Open question:** on-disk protection. These files hold clear text and the vault. At minimum
`0600` permissions on files and `0700` on the directory; consider encryption with a key from the
OS keychain. Decide before shipping it beyond development.

### PIPE-14. User can't correct a detected span

The preview only offers all-or-nothing per spelling. When the detector gets the boundary or the
type wrong, the user's only choice is to send the whole span as is or accept the mistake:

- **Range:** "Email Maya Chen" (DET-10). The user should be able to send "Email" as is while
  "Maya Chen" stays masked.
- **Type:** "My name is Merida" comes back as LOCATION (DET-11). The user should be able to say
  it's a PERSON.

**Direction:** one correction mechanism keyed by detected spelling, like `keep_clear`:
`ChatRequest` and `PreviewRequest` carry `corrections: [{spelling, mask: spelling?, entity_type?}]`
(narrow to a sub-spelling, relabel, or both). `analyze()` applies them to detector spans _before_
`apply()` so a bad span never reaches the vault. Otherwise "email" becomes a `[PERSON_1]` alias
for the rest of the chat (MASK-9). They're committed to `ConversationState` on `done`, like
`kept_clear`, so later turns get the same fix. Related: PIPE-12 (mask extra text) can share the
same wire shape. Frontend half: UI-9.

**Open questions:**

- A correction after the wide span was already committed: the vault holds the bad spelling and
  its aliases. Does a correction rewrite the vault entry, or only stop new matches?
- Retyping an entity already sent as `[LOCATION_1]`: give it a new `[PERSON_n]` (the provider
  then sees two placeholders for one entity across turns) or keep the old placeholder?
- Should corrections apply per occurrence or per spelling (PIPE-13)?

## Medium

### PIPE-1. Detection blocks the event loop

`PresidioDetector.detect` is synchronous and CPU-bound, and runs on the event loop from both
`Pipeline.handle_turn` and `Pipeline.preview`, taking roughly 10–100ms per call. The UI now
previews on every pause in typing, so this stalls other open SSE streams far more often than once
per message.
**Direction:** in `preview`, copy the vault on the loop and then run `analyze()` in
`asyncio.to_thread`, because the copy makes that safe. Do the same in `handle_turn` while holding
the conversation lock. Weigh this against keeping the `Detector` port synchronous.

### PIPE-12. User can't mark extra text to mask

The preview only lets the user unmask what was detected. Something the detector missed (DET-9
names, a project codename) can't be masked by hand.
**Direction:** `ChatRequest` and `PreviewRequest` carry `mask_also: [{spelling, entity_type}]`.
`analyze()` adds spans for them, and the vault takes them like any detected entity, so `mask()`'s
known-spelling pass keeps masking them in later turns without more state. Frontend half: UI-6.

### PIPE-8. Proxy secrets and abuse limits

`router-lambda/` keeps the provider key and the proxy token in Lambda environment variables (from
`NoEcho` SAM parameters), and its function URL is public apart from the bearer-token check. Anyone
with the token can spend the provider credits, and nothing caps the request rate.
**Direction:** move both secrets to Secrets Manager or SSM SecureString, read them at cold start,
and make rotation a documented step. Cap spend with a per-token rate limit, or reserved
concurrency once the account quota allows it (new accounts can't reserve any), plus the provider's
own usage limit. Per-user credentials are the anonymous-credentials work (handoff build step 5).

### PIPE-10. Full history is resent every turn

`Pipeline.handle_turn` builds each prompt from the masked side of every earlier turn plus the new
message, with no limit. Cost and latency grow with conversation length. Once the history exceeds
the model's context window, the provider returns 400 and every later turn in that conversation
fails.
**Direction:** a history budget applied when the prompt is built (keep the newest turns that fit,
counted roughly by characters or with a tokenizer), possibly as a `Transform`. Later, summarize
dropped turns with the local model. Decide whether the UI should show that older turns weren't
sent.

## Low

### PIPE-2. Fakes not type-checked against ports

Nothing makes an adapter declare that it implements a port. mypy checks the match only where an
adapter is passed into `Pipeline` (i.e. `app.py`). `tests/test_skeleton.py::make_pipeline` uses
`# type: ignore[arg-type]`, so the fakes are never checked against their ports.
**Direction:** a test module with assignments like `_: type[Detector] = FakeDetector`, one per
adapter.

### PIPE-7. Routers don't stream

`ProxyRouter` and `OpenAIRouter` wait for the whole reply and yield it as one chunk, so the UI shows
the pending indicator for the full generation time. Nothing else depends on this: the `Router`
port, `unmask()` and the SSE events already handle any chunking.
**Direction:** `OpenAIRouter` sends `stream: true` and parses the SSE deltas with
`httpx.AsyncClient.stream`. For the proxy, use Lambda response streaming (`InvokeMode:
RESPONSE_STREAM`). It's native only on Node.js, so a Python handler needs the Lambda Web Adapter.
Both are changes inside the adapter and `router-lambda/`, not the port.

### PIPE-13. Masking choices are per spelling only

`keep_clear` is keyed by normalized spelling, so every occurrence of "Apple" in a conversation is
treated the same. "I work at Apple. Who is the CEO of Apple?" can't keep the question's "Apple"
clear while masking the employer. The UI shows one chip per spelling.
**Direction:** per-occurrence overrides (offsets into the draft) for the current message on top
of the per-spelling default, if testing shows this matters in practice. Unmasking one occurrence
still reveals the spelling to the provider, so the benefit is limited.
