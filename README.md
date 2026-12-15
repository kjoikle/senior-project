# Privacy Layer for Cloud LLM Users

A local service that sits between you and a cloud LLM. It masks PII in your prompt before it
leaves your machine (e.g. `Maya Chen` → `[PERSON_1]`), flags what could still be inferred from
the masked text, sends the masked prompt upstream, and restores the original values in the reply.

```
backend/        Python service: masking, risk analysis, routing (FastAPI on :8000)
frontend/       React chat UI (Vite on :5173)
router-lambda/  Optional AWS Lambda proxy that holds the provider API key
docs/           Architecture (handoff.md), evaluation, todos, devlog
dev.sh          Runs backend + frontend together
```

## Requirements

- Python 3.11+
- Node.js 20+ and npm
- Optional: [Ollama](https://ollama.com) for the local-model features (risk analysis, LLM
  detector, rewriting)

## Setup

**Backend** (from `backend/`):

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev,presidio]'
python -m spacy download en_core_web_trf   # default detector model (~460MB)
python -m spacy download en_core_web_lg    # `default` preset and the Presidio tests
cp .env.example .env                                  # local settings, gitignored
```

By default the application is configured to the settings described in the paper (except for the proxy layer).
You must generate your own OpenAI API token. The proxy must also be set up separately.

**Frontend** (from `frontend/`):

```sh
npm install
cp .env.example .env    # optional; defaults are fine for dev.sh
```

**Ollama** (only if you turn on a local-model option below):

```sh
brew install ollama     # or the installer from ollama.com
ollama serve            # leave running (the desktop app does this for you)
ollama pull qwen2.5:7b  # `standard` presets (~5GB, ~16GB RAM machine)
ollama pull qwen2.5:3b  # `small` presets (~2GB)
```

## Running

From the repo root:

```sh
./dev.sh
```

This starts the backend on :8000 and the frontend on :5173 pointed at it, and starts Ollama if
`PRIVACY_LAYER_RISK=ollama` and it isn't already running. Open http://localhost:5173. Ctrl-C stops
everything. `BACKEND_PORT` / `FRONTEND_PORT` change the ports.

To run the pieces separately:

```sh
# backend/
.venv/bin/uvicorn privacy_layer.app:app --port 8000 --reload

# frontend/
VITE_API_MODE=http npm run dev   # against the real backend
npm run dev                      # UI only, with an in-browser mock backend (demo at /c/demo)
```

## Configuration

### Backend (`backend/.env`)

Variables already set in the shell override `.env`. With the defaults, nothing leaves your
machine: the `echo` router just replies with your masked prompt.

| Variable                                               | Values                                                                           | What it does                                                                              |
| ------------------------------------------------------ | -------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `PRIVACY_LAYER_ROUTER`                                 | `echo` (default), `openai`, `proxy`                                              | Where masked prompts go                                                                   |
| `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`    |                                                                                  | For `openai`: any OpenAI-compatible API (e.g. OpenRouter via the base URL)                |
| `PRIVACY_LAYER_PROXY_URL`, `PRIVACY_LAYER_PROXY_TOKEN` |                                                                                  | For `proxy`: the deployed Lambda (see [router-lambda/README.md](router-lambda/README.md)) |
| `PRIVACY_LAYER_DETECTOR`                               | `presidio` (default), `llm`                                                      | How PII is found: Presidio + NER model, or a local Ollama model                           |
| `PRIVACY_LAYER_PRESIDIO_PRESET`                        | `trf` (default), `default`, `high_recall`, `spacy_small`, `gliner`, `gliner_low` | Presidio's model and thresholds (see below)                                               |
| `PRIVACY_LAYER_DETECTOR_PRESET`                        | `standard` (default), `small`                                                    | Model size for `PRIVACY_LAYER_DETECTOR=llm`                                               |
| `PRIVACY_LAYER_RISK`                                   | `fake` (default), `ollama`                                                       | Inference-risk analysis. `fake` reports nothing                                           |
| `PRIVACY_LAYER_RISK_PRESET`                            | `standard` (default), `small`                                                    | Model size for `ollama` risk                                                              |
| `PRIVACY_LAYER_REWRITE`                                | `off` (default), `llm`                                                           | Reword the prompt to generalize identifying detail before masking                         |
| `PRIVACY_LAYER_REWRITE_PRESET`                         | `standard` (default), `small`                                                    | Model size for the rewriter                                                               |
| `OLLAMA_BASE_URL`                                      | default `http://localhost:11434`                                                 | Ollama server for all local-model options                                                 |
| `PRIVACY_LAYER_CORS_ORIGINS`                           | comma-separated origins                                                          | Frontend origins the API accepts (`dev.sh` sets this)                                     |

Presidio presets:

- `trf`: spaCy transformer model, the chosen default. Needs `en_core_web_trf`.
- `default`: spaCy `lg`. Needs `en_core_web_lg`.
- `high_recall`: lower thresholds, masks more.
- `spacy_small`: fast and less accurate. Needs `python -m spacy download en_core_web_sm`.
- `gliner` / `gliner_low`: GLiNER PII model instead of spaCy NER (`gliner_low` uses a 0.3
  threshold). Needs `pip install -e '.[gliner]'`; the model downloads from Hugging Face on first
  start, then `HF_HUB_OFFLINE=1` keeps it offline.

The detector, risk analyzer and rewriter all see clear text, so they only run locally. `dev.sh`
only starts Ollama for the risk analyzer; if you use the `llm` detector or rewriter alone, run
`ollama serve` yourself.

### Frontend (`frontend/.env`)

| Variable                   | Default                 | What it does                                              |
| -------------------------- | ----------------------- | --------------------------------------------------------- |
| `VITE_API_MODE`            | `mock`                  | `mock` (in-browser fake backend) or `http` (real backend) |
| `VITE_API_BASE_URL`        | `http://127.0.0.1:8000` | Backend URL in `http` mode                                |
| `VITE_SHOW_MASKED_REPLIES` | `false`                 | Debug: show the raw masked reply under each message       |
| `VITE_MOCK_DELAY_MS`       | `30`                    | Mock only: delay between streamed tokens                  |

`dev.sh` sets `VITE_API_MODE=http` and the base URL for you.

## Tests

```sh
# backend/
.venv/bin/pytest
.venv/bin/mypy privacy_layer tests
.venv/bin/lint-imports

# frontend/
npm test
npm run typecheck
```

## More

- [docs/handoff.md](docs/handoff.md): architecture and invariants
- [backend/README.md](backend/README.md): backend details and smoke-test scripts (`try_mask`, `try_risk`)
- [docs/evaluation.md](docs/evaluation.md): running the PUPA leakage/quality eval
- [router-lambda/README.md](router-lambda/README.md): deploying the proxy router
