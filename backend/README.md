# Backend

Local privacy layer service (Python). Architecture and invariants are in
[`docs/handoff.md`](../docs/handoff.md); Presidio notes are in
[`docs/presidio-reference.md`](../docs/presidio-reference.md).

## Setup

Requires Python 3.11+. Run from `backend/`:

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev,presidio]'

# The spaCy NER model is not a pip dependency; download it separately (~560MB).
.venv/bin/python -m spacy download en_core_web_lg
```

The `spacy_small` preset also needs `en_core_web_sm`:

```sh
.venv/bin/python -m spacy download en_core_web_sm
```

Presidio is optional for the test suite. Installing only `.[dev]` skips the
Presidio tests, which is the "tests run without vendor libraries" check from
the handoff doc. `app.py` does need it.

## Running the server

```sh
.venv/bin/uvicorn privacy_layer.app:app --port 8000 --reload
```

Endpoints are in `privacy_layer/api.py`. The router is still `EchoRouter`, which replies with the
masked prompt, so each reply is your own message with the placeholders restored. To use it from
the UI, run `VITE_API_MODE=http npm run dev` in `frontend/`. Allowed UI origins default to
`http://localhost:5173` and `http://127.0.0.1:5173`; override them with
`PRIVACY_LAYER_CORS_ORIGINS` (comma-separated). State is in memory and lost on restart.

## Checks

```sh
.venv/bin/pytest
.venv/bin/mypy privacy_layer tests
.venv/bin/lint-imports
```

## Trying the masking layer

Runs text through a detector preset, masks it, and restores it from small
streamed chunks:

```sh
.venv/bin/python -m privacy_layer.try_mask "I'm Maya Chen, I work at Microsoft. Email maya.chen@gmail.com"
.venv/bin/python -m privacy_layer.try_mask --preset high_recall "Call me at 212-555-0199 tomorrow"
```

To run about 50 examples and edge cases through the same CLI and write a report (original → masked,
plus the detected spans) to `scripts/mask_examples.out.txt`:

```sh
.venv/bin/python scripts/mask_examples.py
```

Presets (entity types, score thresholds, spaCy model) live in
`privacy_layer/adapters/presidio_presets.py`. `app.py` picks which one the
pipeline uses.
