"""HTTP transport for the pipeline: the endpoints the frontend talks to.

    GET  /health             -> 200
    GET  /conversations      -> list[ConversationSummary]  (non-empty ones, newest first)
    POST /conversations      -> ConversationCreated
    GET  /conversations/{id} -> ConversationView   (404 if unknown)
    DELETE /conversations/{id} -> 204  (404 if unknown, 409 while a turn runs)
    POST /conversations/{id}/preview  PreviewRequest -> MaskPreview  (404 if unknown)
    GET  /conversations/{id}/inferences -> InferenceReport  (404 if unknown, 503 if the
                                           risk model fails)
    POST /chat  ChatRequest  -> SSE stream of Event (404 if unknown)

Takes a built Pipeline and never names an adapter, so tests can serve it on
fakes. app.py composes the real one.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from privacy_layer.core.types import (
    AppSettings,
    ChatRequest,
    ConversationCreated,
    ConversationSummary,
    ConversationView,
    ErrorEvent,
    InferenceReport,
    MaskPreview,
    OutboundModel,
    PreviewRequest,
)
from privacy_layer.pipeline import ConversationBusyError, Pipeline

logger = logging.getLogger(__name__)


def create_app(pipeline: Pipeline, *, cors_origins: Sequence[str] = ()) -> FastAPI:
    app = FastAPI(title="privacy-layer")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cors_origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["content-type"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/settings")
    def settings() -> AppSettings:
        return AppSettings(decision_available=pipeline.decision_available)

    @app.get("/conversations")
    def list_conversations() -> list[ConversationSummary]:
        return pipeline.list_conversations()

    @app.post("/conversations")
    def create_conversation() -> ConversationCreated:
        return pipeline.create_conversation()

    @app.delete("/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: str) -> Response:
        try:
            pipeline.delete_conversation(conversation_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown conversation") from None
        except ConversationBusyError:
            raise HTTPException(status_code=409, detail="A reply is still streaming") from None
        return Response(status_code=204)

    @app.get("/conversations/{conversation_id}")
    def get_conversation(conversation_id: str) -> ConversationView:
        try:
            return pipeline.view(conversation_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown conversation") from None

    # Called on every pause in typing. Dry run only, and the draft is never logged.
    @app.post("/conversations/{conversation_id}/preview")
    async def preview(conversation_id: str, request: PreviewRequest) -> MaskPreview:
        try:
            return await pipeline.preview(conversation_id, request)
        except KeyError:
            raise HTTPException(status_code=404, detail="Unknown conversation") from None
        except Exception as e:
            # A rewriter failure. Type only: its message could quote the draft.
            logger.warning("preview failed: %s", type(e).__name__)
            raise HTTPException(status_code=503, detail="Masking preview unavailable") from None

    # On demand (the report page) and cached until the next turn.
    @app.get("/conversations/{conversation_id}/inferences")
    async def inferences(conversation_id: str) -> InferenceReport:
        if not pipeline.has_conversation(conversation_id):
            raise HTTPException(status_code=404, detail="Unknown conversation")
        try:
            return await pipeline.inferences(conversation_id)
        except Exception as e:
            # Generic detail and type-only log: an analyzer error could quote the conversation.
            logger.warning("inference failed for conversation %s: %s", conversation_id, type(e).__name__)
            raise HTTPException(status_code=503, detail="Risk analysis unavailable") from None

    @app.post("/chat")
    async def chat(request: ChatRequest) -> StreamingResponse:
        if not pipeline.has_conversation(request.conversation_id):
            raise HTTPException(status_code=404, detail="Unknown conversation")
        return StreamingResponse(
            _turn_events(pipeline, request),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    return app


async def _turn_events(pipeline: Pipeline, request: ChatRequest) -> AsyncIterator[str]:
    # aclosing: if the client disconnects, close the turn right away so it
    # releases the conversation lock instead of waiting for garbage collection.
    try:
        async with aclosing(pipeline.handle_turn(request)) as events:
            async for event in events:
                yield _sse(event)
    except Exception as e:
        # Fail closed: the pipeline committed nothing. Tell the UI and stop.
        logger.exception("turn failed for conversation %s", request.conversation_id)
        yield _sse(ErrorEvent(message=str(e) or type(e).__name__))


def _sse(event: OutboundModel) -> str:
    return f"data: {event.model_dump_json()}\n\n"
