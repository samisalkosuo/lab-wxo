"""FastAPI application factory and the localhost-only entry point.

Run from `apps/citizen-chat`:

    python -m citizen_chat

The server binds to a loopback address only. Provides:
- POST /api/chat (SSE streaming with session rate limit and thread persistence)
- POST /api/session/reset (resets thread ID for a session)
- GET /api/config (exposes public limits such as max_message_chars)
- GET /health and GET /api/health (reports ok status without sensitive details)
- Static files from `apps/citizen-chat/web/`
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from citizen_chat.orchestrate import OrchestrateClient, OrchestrateError, resolve_agent_id
from citizen_chat.session import SessionStore
from citizen_chat.settings import Settings, SettingsError, is_loopback_host, load_settings
from citizen_chat.stream import ChatStreamParser, format_sse, iter_orchestrate_stream
from wxodemo.config import UsageError
from wxodemo.logging_setup import get_logger

_WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class ChatRequestBody(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1)


class ResetRequestBody(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)


def create_app(
    settings: Settings,
    client: OrchestrateClient,
    agent_id: str,
    store: SessionStore | None = None,
) -> FastAPI:
    """Application with settings, Orchestrate client, agent ID, and session store in `app.state`.

    The agent ID comes only from server configuration, never from a request.
    """
    app = FastAPI(
        title="Citizen QA chat",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    session_store = store or SessionStore()
    app.state.settings = settings
    app.state.client = client
    app.state.agent_id = agent_id
    app.state.store = session_store

    @app.get("/health")
    @app.get("/api/health")
    async def health() -> dict[str, str]:
        """Health check endpoint: reports ok status without exposing internal config or secrets."""
        return {"status": "ok"}

    @app.get("/api/config")
    async def config() -> dict[str, int]:
        """Public configuration endpoint: exposes non-sensitive limits (e.g. max_message_chars)."""
        return {"max_message_chars": settings.max_message_chars}

    @app.post("/api/session/reset")
    async def reset_session(body: ResetRequestBody) -> dict[str, str]:
        """Reset the conversation thread for a given session ID."""
        session_id = body.session_id.strip()
        if not session_id:
            raise HTTPException(status_code=400, detail="Invalid session_id.")
        session_store.reset(session_id)
        return {"status": "ok"}

    @app.post("/api/chat")
    async def chat(request: Request, body: ChatRequestBody) -> Any:
        """Stream chat completions from watsonx Orchestrate to the client using SSE."""
        session_id = body.session_id.strip()
        if not session_id:
            raise HTTPException(status_code=400, detail="session_id cannot be empty.")

        message = body.message.strip()
        if not message:
            raise HTTPException(status_code=400, detail="message cannot be empty.")

        if len(message) > settings.max_message_chars:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"message exceeds maximum allowed length of "
                    f"{settings.max_message_chars} characters."
                ),
            )

        # Rate limit check
        allowed, retry_after = session_store.check_rate_limit(
            session_id,
            settings.rate_limit_messages,
            settings.rate_limit_window_seconds,
        )
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait before trying again."},
                headers={"Retry-After": str(retry_after)},
            )

        thread_id = session_store.get_thread_id(session_id)

        def event_generator():
            parser = ChatStreamParser(session_id)
            try:
                for line in iter_orchestrate_stream(
                    base_url=client.base_url,
                    agent_id=agent_id,
                    token=client.bearer_token(),
                    message=message,
                    thread_id=thread_id,
                ):
                    for event in parser.feed_line(line):
                        yield event
                    if parser.thread_id:
                        session_store.set_thread_id(session_id, parser.thread_id)

                for event in parser.finish():
                    yield event

                if parser.flow_blocked:
                    # A flow is paused waiting for input this app cannot give: forget the thread
                    # so the next message starts a fresh one instead of feeding the paused flow.
                    session_store.reset(session_id)
                elif parser.thread_id:
                    session_store.set_thread_id(session_id, parser.thread_id)
            except Exception as exc:  # noqa: BLE001
                get_logger().error("Chat streaming error: %s", exc, exc_info=True)
                yield format_sse(
                    "error",
                    {
                        "code": "generic_error",
                        "message": "An error occurred while processing your request.",
                    },
                )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    # Mount static web directory at `/`
    if _WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(_WEB_DIR), html=True), name="web")

    return app


def run_server(settings: Settings) -> None:
    """Resolve the agent, then serve on the configured loopback host and port."""
    import uvicorn

    if not is_loopback_host(settings.host):  # defence in depth; load_settings checks it too
        raise SettingsError(f"Refusing to bind to non-loopback host '{settings.host}'.")

    client = OrchestrateClient(settings.wxo)
    agent_id = resolve_agent_id(client, settings.agent_name)
    app = create_app(settings, client, agent_id)
    print(f"Citizen QA chat: agent '{settings.agent_name}' resolved.")
    print(f"Listening on http://{settings.host}:{settings.port} (localhost only). Ctrl+C stops.")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning")


def main() -> int:
    try:
        run_server(load_settings())
    except (UsageError, OrchestrateError, SettingsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001 - never show a traceback that could hold secrets
        get_logger().debug("server stopped unexpectedly", exc_info=True)
        print(f"Error: the server stopped unexpectedly ({type(exc).__name__}).", file=sys.stderr)
        return 1
    return 0
