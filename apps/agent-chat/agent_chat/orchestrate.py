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
from dataclasses import dataclass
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

    def patch_message_feedback(
        self, thread_id: str, message_id: str | None, is_positive: bool | None
    ) -> Any:
        """Send feedback for a message in a thread.

        Updates message_state on WXO via PATCH /v1/orchestrate/threads/{thread_id}/messages/{message_id}.
        If message_id is not provided or fails, it targets the most recent assistant message in the thread.
        """
        target_message_id = message_id
        if not target_message_id:
            try:
                messages = self.request_json(f"/v1/orchestrate/threads/{thread_id}/messages")
                if isinstance(messages, list):
                    assistant_msgs = [
                        m for m in messages if isinstance(m, dict) and m.get("role") == "assistant"
                    ]
                    if assistant_msgs:
                        target_message_id = assistant_msgs[-1].get("id")
            except Exception as exc:
                get_logger().debug("Could not list thread messages to resolve message ID: %s", exc)

        if not target_message_id:
            get_logger().debug("No target message found in thread %s for feedback", thread_id)
            return None

        payload = {
            "message_state": {
                "content": {
                    "1": {
                        "feedback": {
                            "is_positive": is_positive,
                        }
                    }
                }
            }
        }
        try:
            return self.request_json(
                f"/v1/orchestrate/threads/{thread_id}/messages/{target_message_id}",
                method="PATCH",
                body=payload,
            )
        except Exception as exc:
            # Fallback to resolving the latest assistant message ID from the thread
            try:
                messages = self.request_json(f"/v1/orchestrate/threads/{thread_id}/messages")
                if isinstance(messages, list):
                    assistant_msgs = [
                        m for m in messages if isinstance(m, dict) and m.get("role") == "assistant"
                    ]
                    if assistant_msgs:
                        latest_id = assistant_msgs[-1].get("id")
                        if latest_id and latest_id != target_message_id:
                            return self.request_json(
                                f"/v1/orchestrate/threads/{thread_id}/messages/{latest_id}",
                                method="PATCH",
                                body=payload,
                            )
            except Exception:
                pass
            raise exc


def agent_items(result: Any) -> list[dict]:
    """The list of agent records from a catalog response (a list or {"data": [...]})."""
    items = result if isinstance(result, list) else (result or {}).get("data")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


@dataclass(frozen=True)
class AgentInfo:
    """One selectable agent: technical name, Orchestrate ID (server side only), display name.

    `live_environment_id` is the ID of the agent's `live` environment ("" when it has none).
    Chats run there so that the Home dashboard counts them and their feedback as live usage.
    """

    name: str
    id: str
    display_name: str = ""
    live_environment_id: str = ""


def _live_environment_id(item: dict) -> str:
    """ID of the `live` environment in an agent record, or "" when there is none."""
    for env in item.get("environments") or []:
        if isinstance(env, dict) and env.get("name") == "live" and env.get("id"):
            return str(env["id"])
    return ""


def list_agents(client: OrchestrateClient) -> list[AgentInfo]:
    """All agents of the instance, sorted alphabetically by name (case-insensitive).

    Raises OrchestrateError when the catalog cannot be read.
    """
    try:
        result = client.request_json(AGENTS_PATH)
    except ExportError as exc:
        get_logger().debug("agent catalog request failed: %s", exc)
        raise OrchestrateError(
            "Could not read the agent list from watsonx Orchestrate. Check WXO_URL, WXO_API_KEY "
            "and WXO_ENV_TYPE, and that the instance is reachable."
        ) from exc

    agents: dict[str, AgentInfo] = {}
    for item in agent_items(result):
        name, agent_id = item.get("name"), item.get("id")
        if not name or not agent_id or item.get("hidden") is True:
            continue
        display = item.get("display_name")
        agents[str(name)] = AgentInfo(
            name=str(name),
            id=str(agent_id),
            display_name=display.strip() if isinstance(display, str) else "",
            live_environment_id=_live_environment_id(item),
        )
    return sorted(agents.values(), key=lambda agent: (agent.name.lower(), agent.name))


class AgentCatalog:
    """Thread-safe, briefly cached list of the instance's agents.

    A newly deployed agent shows up after the cache expires, or at once when it is asked for by
    name (`resolve` refreshes on a miss, at most once per `MISS_REFRESH_SECONDS`).
    """

    MISS_REFRESH_SECONDS = 5

    def __init__(
        self,
        client: OrchestrateClient,
        *,
        ttl_seconds: float = 60,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._client = client
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._agents: list[AgentInfo] = []
        self._loaded_at: float | None = None

    def _refresh_locked(self) -> None:
        self._agents = list_agents(self._client)
        self._loaded_at = self._clock()

    def agents(self) -> list[AgentInfo]:
        """The cached list, reloaded when older than the TTL. Raises OrchestrateError."""
        with self._lock:
            if self._loaded_at is None or self._clock() - self._loaded_at >= self._ttl:
                self._refresh_locked()
            return list(self._agents)

    def resolve(self, name: str) -> AgentInfo | None:
        """The agent called `name`, or None when the instance has no such agent."""
        with self._lock:
            now = self._clock()
            stale = self._loaded_at is None or now - self._loaded_at >= self._ttl
            if stale:
                self._refresh_locked()
            found = next((a for a in self._agents if a.name == name), None)
            if found is None and not stale and now - (self._loaded_at or 0) >= (
                self.MISS_REFRESH_SECONDS
            ):
                self._refresh_locked()
                found = next((a for a in self._agents if a.name == name), None)
            return found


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
        f"Or set agent_chat_AGENT to the name of an agent that exists."
    )
