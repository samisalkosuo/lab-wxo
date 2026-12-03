"""Orchestrate access for the server: bearer token with refresh, JSON helper, agent resolution.

Reuses `get_token` (IAM or MCSP token exchange) and `Api` (retrying JSON requests) from
`wxodemo.chats`. This module adds what a long-running server needs on top: the token is cached
and exchanged again shortly before it expires. Nothing here prints or logs the API key or a
token; `get_token` registers every token with the log masker.

The calls are blocking (urllib). Call them from a worker thread (`run_in_threadpool`) when used
inside an async request handler.
"""

from __future__ import annotations

import base64
import json
import threading
import time
from collections.abc import Callable
from typing import Any

from wxodemo.chats import Api, ExportError, get_token
from wxodemo.config import Config, UsageError
from wxodemo.logging_setup import get_logger

# Exchange again this many seconds before the token expires.
REFRESH_MARGIN_SECONDS = 120
# Used when the token carries no readable `exp` claim (IAM tokens last 60 minutes).
FALLBACK_LIFETIME_SECONDS = 50 * 60
AGENTS_PATH = "/v1/orchestrate/agents"


class OrchestrateError(UsageError):
    """Orchestrate could not be reached or the agent is not available. Exit code 2."""


def token_expiry(token: str, now: float | None = None) -> float:
    """Unix time at which `token` expires, read from the JWT `exp` claim (not verified).

    Falls back to a conservative lifetime when the token is not a JWT or has no `exp`.
    """
    now = time.time() if now is None else now
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        exp = float(claims["exp"])
    except (IndexError, ValueError, KeyError, TypeError):
        return now + FALLBACK_LIFETIME_SECONDS
    return exp


class TokenProvider:
    """Thread-safe cache of the bearer token that refreshes it before it expires."""

    def __init__(
        self,
        cfg: Config,
        *,
        fetch: Callable[[Config], str] = get_token,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._cfg = cfg
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self._token = ""
        self._expires_at = 0.0

    def get(self) -> str:
        """A valid token, exchanging the API key again when the cached one is about to expire."""
        with self._lock:
            now = self._clock()
            if not self._token or now >= self._expires_at - REFRESH_MARGIN_SECONDS:
                self._token = self._fetch(self._cfg)
                self._expires_at = token_expiry(self._token, now)
                get_logger().debug("access token refreshed")
            return self._token

    def invalidate(self) -> None:
        """Drop the cached token, for example after a 401 from Orchestrate."""
        with self._lock:
            self._token = ""
            self._expires_at = 0.0


class OrchestrateClient:
    """Authenticated access to one Orchestrate instance."""

    def __init__(self, cfg: Config, tokens: TokenProvider | None = None) -> None:
        self.base_url = cfg.url.rstrip("/")
        self.tokens = tokens or TokenProvider(cfg)

    def bearer_token(self) -> str:
        return self.tokens.get()

    def request_json(
        self, path: str, *, method: str = "GET", body: dict | None = None, retries: int = 3
    ) -> Any:
        """JSON request to `<instance url><path>` with a fresh token. Raises ExportError."""
        return Api(self.tokens.get()).request(
            f"{self.base_url}{path}", method=method, body=body, retries=retries
        )


def agent_items(result: Any) -> list[dict]:
    """The list of agent records from a catalog response (a list or {"data": [...]})."""
    items = result if isinstance(result, list) else (result or {}).get("data")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def resolve_agent_id(client: OrchestrateClient, agent_name: str) -> str:
    """Agent name to Orchestrate agent ID. Raises OrchestrateError with an actionable message."""
    try:
        result = client.request_json(AGENTS_PATH)
    except ExportError as exc:
        get_logger().debug("agent catalog request failed: %s", exc)
        raise OrchestrateError(
            "Could not read the agent list from watsonx Orchestrate. Check WXO_URL, WXO_API_KEY "
            "and WXO_ENV_TYPE, and that the instance is reachable."
        ) from exc

    items = agent_items(result)
    for item in items:
        if item.get("name") == agent_name and item.get("id"):
            return str(item["id"])

    names = sorted(str(item["name"]) for item in items if item.get("name"))
    available = ", ".join(names) if names else "none"
    raise OrchestrateError(
        f"Agent '{agent_name}' was not found in this watsonx Orchestrate instance "
        f"(available: {available}).\n"
        f"Deploy it first, for example: python wxodemo.py deploy citizen-qa\n"
        f"Or set CITIZEN_CHAT_AGENT to the name of an agent that exists."
    )
