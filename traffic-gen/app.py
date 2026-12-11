"""WXO Traffic Generator.

Periodically calls watsonx Orchestrate agents via the REST API to generate usage data.
One call fires per CALL_INTERVAL_MINUTES window, at a random second within that window.
Each call uses a randomly chosen user (API key): WXO_API_KEY (user 'default') plus the
users listed in the optional WXO_API_KEYS_FILE CSV.

Environment variables:
  WXO_API_KEY            required  IBM Cloud or MCSP API key (always in the pool, as user 'default')
  WXO_API_KEYS_FILE      optional  CSV with header 'user,api_key' adding more users to the pool
                                   (blank lines and '#' comment lines ignored; blank user -> user-N).
                                   If missing or unreadable, only WXO_API_KEY is used.
  WXO_URL                required  https://api.<region>.watson-orchestrate.cloud.ibm.com/instances/<id>
  WXO_ENV_TYPE           optional  ibm_iam (default) or mcsp
  CALL_INTERVAL_MINUTES  optional  window size in minutes, default 1
  AGENT_FILTER           optional  comma-separated agent names to restrict the pool
  WXO_ENVIRONMENT        optional  live (default) or draft; runs are sent to this agent environment.
                                   The Home dashboard counts live usage only.
  FEEDBACK_ENABLED       optional  true (default) or false; send synthetic thumbs up/down after
                                   completed runs.
  FEEDBACK_RATE_PERCENT  optional  share of completed runs that get feedback, 0-100, default 35.
                                   The thumbs-up share per agent comes from traffic-gen/feedback.yaml.

Stdlib only — no third-party packages required.
"""

from __future__ import annotations

import csv
import http.client
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

IAM_URL = "https://iam.cloud.ibm.com/identity/token"
MCSP_URL = "https://iam.platform.saas.ibm.com/saas/v1/auth/token"
USER_AGENT = "wxo-traffic-gen/1.0"
TOKEN_TTL = 50 * 60        # re-fetch token after 50 minutes (expires at ~60 min)
POLL_TIMEOUT = 180         # seconds the run stream may stay open for a non-flow run
# Run-stream events that end a run, and the status logged for each.
RUN_END_EVENTS = {
    "run.completed": "completed",
    "run.failed": "failed",
    "run.cancelled": "cancelled",
    "run.expired": "expired",
}
DEFAULT_FEEDBACK_RATE_PERCENT = 62.3 #35.0
DEFAULT_POSITIVE_PERCENT = 73.5   # thumbs-up share for agents not listed in feedback.yaml


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class AgentSpec:
    """Agent discovered from local YAML manifests."""
    name: str
    flow_triggering: bool
    prompts: list[str]


@dataclass
class CatalogEntry:
    """Agent as registered in WXO: its ID and its environment IDs by name."""
    agent_id: str
    environments: dict[str, str]


@dataclass
class PoolEntry:
    """Agent that is both locally discovered and confirmed deployed in WXO."""
    name: str
    agent_id: str
    flow_triggering: bool
    prompts: list[str]
    environment_id: str | None = None  # None = omit from the run (WXO targets the draft agent)


@dataclass
class FeedbackConfig:
    """When to rate a completed run and how often the rating is a thumbs-up."""
    rate_percent: float = DEFAULT_FEEDBACK_RATE_PERCENT
    positive_percent: dict[str, float] = field(default_factory=dict)  # per agent name
    default_positive_percent: float = DEFAULT_POSITIVE_PERCENT

    def decide(self, agent_name: str) -> bool | None:
        """None = no feedback for this run, True = thumbs-up, False = thumbs-down."""
        if random.random() * 100 >= self.rate_percent:
            return None
        positive = self.positive_percent.get(agent_name, self.default_positive_percent)
        return random.random() * 100 < positive


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def _fetch_token(api_key: str, env_type: str) -> tuple[str, float]:
    """Exchange API key for an access token. Returns (token, fetched_at)."""
    url = MCSP_URL if env_type.lower() == "mcsp" else IAM_URL
    payload = urllib.parse.urlencode(
        {"grant_type": "urn:ibm:params:oauth:grant-type:apikey", "apikey": api_key}
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            token = json.loads(resp.read().decode("utf-8")).get("access_token", "")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Token exchange failed HTTP {exc.code}: {body}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise RuntimeError(f"Token exchange failed: {exc}") from exc
    if not token:
        raise RuntimeError("Token response contained no access_token.")
    return token, time.monotonic()


class TokenManager:
    """Holds a Bearer token and refreshes it proactively or on 401."""

    def __init__(self, api_key: str, env_type: str) -> None:
        self._api_key = api_key
        self._env_type = env_type
        self._token = ""
        self._fetched_at = 0.0

    def get(self) -> str:
        if not self._token or (time.monotonic() - self._fetched_at) >= TOKEN_TTL:
            self._token, self._fetched_at = _fetch_token(self._api_key, self._env_type)
        return self._token

    def refresh(self) -> str:
        self._token, self._fetched_at = _fetch_token(self._api_key, self._env_type)
        return self._token


DEFAULT_USER = "default"


def load_api_keys_csv(path: Path) -> list[tuple[str, str]]:
    """Read a 'user,api_key' CSV. Returns [(user, api_key)].

    Tolerates a BOM, blank lines and '#' comment lines. Rows with an empty key are skipped;
    a blank user becomes 'user-N' (N = 1-based data row number). Never logs key values.
    """
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [
            row for row in csv.reader(fh)
            if row and any(c.strip() for c in row) and not row[0].strip().startswith("#")
        ]
    if not rows:
        return []
    header = [c.strip().lower() for c in rows[0]]
    if "api_key" not in header:
        _warn(f"{path}: header must contain 'user,api_key'; ignoring file.")
        return []
    key_idx = header.index("api_key")
    user_idx = header.index("user") if "user" in header else None
    result: list[tuple[str, str]] = []
    for n, row in enumerate(rows[1:], start=1):
        key = row[key_idx].strip() if key_idx < len(row) else ""
        user = row[user_idx].strip() if user_idx is not None and user_idx < len(row) else ""
        if not key:
            _warn(f"{path}: data row {n} has no api_key, skipping.")
            continue
        result.append((user or f"user-{n}", key))
    return result


def build_user_keys(default_key: str, csv_keys: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Pool of (user, key): env.cfg key first as 'default', then CSV users.

    CSV rows whose key is already in the pool are dropped; duplicate user labels get a suffix.
    """
    pool: list[tuple[str, str]] = [(DEFAULT_USER, default_key)]
    seen_keys = {default_key}
    seen_users = {DEFAULT_USER}
    for user, key in csv_keys:
        if key in seen_keys:
            _warn(f"User '{user}' has a duplicate api_key; skipping.")
            continue
        label, i = user, 2
        while label in seen_users:
            label = f"{user}-{i}"
            i += 1
        seen_keys.add(key)
        seen_users.add(label)
        pool.append((label, key))
    return pool


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------

class Api:
    """Thin authenticated HTTP client for the WXO REST API."""

    def __init__(self, tokens: TokenManager) -> None:
        self._tokens = tokens

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._tokens.get()}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }

    def request(
        self,
        url: str,
        *,
        method: str = "GET",
        body: dict | None = None,
        retries: int = 3,
    ) -> Any:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        last_exc: Exception | None = None
        for attempt in range(retries):
            req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
                    content = resp.read().decode("utf-8")
                    return json.loads(content) if content else {}
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    # Token expired mid-flight — refresh once and retry immediately.
                    self._tokens.refresh()
                    continue
                if exc.code == 429 and attempt < retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                detail = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"HTTP {exc.code} {method} {url}: {detail}") from exc
            except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
                last_exc = exc
                if attempt < retries - 1:
                    time.sleep(attempt + 1)
        raise RuntimeError(f"Request failed after {retries} attempts ({url}): {last_exc}")

    def stream(self, url: str, body: dict, *, timeout: float = POLL_TIMEOUT + 10) -> list[dict]:
        """POST and read a whole server-sent-event stream; return its JSON events in order.

        The POST is never retried (it would start a second run), except once after a 401.
        """
        data = json.dumps(body).encode("utf-8")
        for attempt in range(2):
            headers = self._headers()
            headers["Accept"] = "text/event-stream"
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                    raw = resp.read().decode("utf-8", errors="replace")
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    self._tokens.refresh()
                    continue
                detail = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"HTTP {exc.code} POST {url}: {detail}") from exc
            except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
                raise RuntimeError(f"Stream request failed ({url}): {exc}") from exc
        events: list[dict] = []
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                line = line[5:].strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
        return events


# ---------------------------------------------------------------------------
# Minimal YAML reader (stdlib only)
# ---------------------------------------------------------------------------

def _read_yaml_simple(path: Path) -> dict[str, Any]:
    """Parse only the top-level scalar and list fields we need from agent/scenario YAMLs.

    Handles:
      key: scalar_value
      key:
        - item1
        - item2
      key: []
    Does NOT handle nested mappings beyond what is needed here.
    """
    result: dict[str, Any] = {}
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        # Skip comments and blank lines.
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        # Top-level key: value  (no leading spaces)
        if not line.startswith(" ") and not line.startswith("\t") and ":" in stripped:
            key, _, rest = stripped.partition(":")
            key = key.strip()
            rest = rest.strip()
            if rest == "":
                # Might be a list block — look ahead.
                items: list[str] = []
                j = i + 1
                while j < len(lines):
                    next_line = lines[j]
                    next_stripped = next_line.strip()
                    if not next_stripped or next_stripped.startswith("#"):
                        j += 1
                        continue
                    if next_stripped.startswith("- "):
                        items.append(next_stripped[2:].strip().strip("'\""))
                        j += 1
                    else:
                        break
                result[key] = items
                i = j
            elif rest == "[]":
                result[key] = []
                i += 1
            else:
                # Strip inline comments and quotes.
                value = rest.split(" #")[0].strip().strip("'\"")
                result[key] = value
                i += 1
        else:
            i += 1
    return result


# ---------------------------------------------------------------------------
# Agent discovery from repo manifests
# ---------------------------------------------------------------------------

def _find_repo_root(app_file: Path) -> Path:
    """Locate repo root by probing for the scenarios/ directory."""
    # Inside container: app.py lives at /app/app.py; scenarios/ is at /app/scenarios/.
    candidate = app_file.parent
    if (candidate / "scenarios").is_dir():
        return candidate
    # Local dev: app.py lives at traffic-gen/app.py; scenarios/ is one level up.
    candidate = app_file.parent.parent
    if (candidate / "scenarios").is_dir():
        return candidate
    raise RuntimeError(
        f"Cannot find scenarios/ relative to {app_file}. "
        "Set REPO_ROOT env var to the repository root directory."
    )


def _load_standalone_prompts(repo_root: Path) -> dict[str, list[str]]:
    """Read traffic-gen/prompts.yaml.  Returns {agent_name: [prompt, ...]}."""
    # prompts.yaml lives alongside app.py inside the container, or in traffic-gen/ locally.
    for candidate in (
        Path(__file__).parent / "prompts.yaml",
        repo_root / "traffic-gen" / "prompts.yaml",
    ):
        if candidate.is_file():
            prompts_file = candidate
            break
    else:
        _warn("prompts.yaml not found; standalone agents will be skipped.")
        return {}

    result: dict[str, list[str]] = {}
    current_key: str | None = None
    for raw_line in prompts_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith(" ") and not line.startswith("\t") and line.endswith(":"):
            current_key = line[:-1].strip()
            result[current_key] = []
        elif stripped.startswith("- ") and current_key is not None:
            prompt = stripped[2:].strip()
            # Strip wrapping quotes added by YAML.
            if len(prompt) >= 2 and prompt[0] == prompt[-1] and prompt[0] in ('"', "'"):
                prompt = prompt[1:-1]
            result[current_key].append(prompt)
    return result


def _percent(value: Any, label: str) -> float | None:
    """Parse a 0-100 percentage; warn and return None when it is not valid."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = -1.0
    if not 0.0 <= number <= 100.0:
        _warn(f"{label}: '{value}' is not a number between 0 and 100; ignoring.")
        return None
    return number


def load_feedback_config(repo_root: Path, rate_percent: float) -> FeedbackConfig:
    """Read traffic-gen/feedback.yaml ('agent: thumbs-up percent', plus 'default')."""
    config = FeedbackConfig(rate_percent=rate_percent)
    for candidate in (
        Path(__file__).parent / "feedback.yaml",
        repo_root / "traffic-gen" / "feedback.yaml",
    ):
        if candidate.is_file():
            feedback_file = candidate
            break
    else:
        _warn(f"feedback.yaml not found; every agent uses {DEFAULT_POSITIVE_PERCENT:g}% thumbs-up.")
        return config

    for name, value in _read_yaml_simple(feedback_file).items():
        percent = _percent(value, f"{feedback_file.name} '{name}'")
        if percent is None:
            continue
        if name == "default":
            config.default_positive_percent = percent
        else:
            config.positive_percent[name] = percent
    return config


def discover_agents(repo_root: Path, agent_filter: list[str]) -> list[AgentSpec]:
    """Build the list of callable agents from local manifests.

    Scenario agents: scenarios/*/scenario.yaml
    Standalone agents: standalone/*/agent.yaml + traffic-gen/prompts.yaml
    """
    specs: list[AgentSpec] = []

    # --- Scenario agents ---------------------------------------------------
    scenarios_dir = repo_root / "scenarios"
    evaluation_dir = repo_root / "evaluation"
    for scenario_dir in sorted(scenarios_dir.iterdir()):
        manifest = scenario_dir / "scenario.yaml"
        if not manifest.is_file():
            continue
        try:
            data = _read_yaml_simple(manifest)
        except Exception as exc:  # noqa: BLE001
            _warn(f"Skipping {manifest}: {exc}")
            continue

        agents_list = data.get("agents", [])
        smoke_agent = data.get("smoke_agent", "")
        flows = data.get("flows", [])
        scenario_id = scenario_dir.name

        # Determine callable agent name.
        if smoke_agent:
            callable_name = smoke_agent
        elif agents_list:
            # First item is the callable entry point.
            first = agents_list[0]
            # Items are "name: agent_name  path: ..." collapsed by simple parser; extract name.
            # The simple parser returns list items as raw stripped strings like "name: foo".
            callable_name = _extract_field(first, "name") or first
        else:
            _warn(f"Scenario {scenario_id}: no agents listed, skipping.")
            continue

        # Load smoke prompts from ground_truth.json.
        gt_path = evaluation_dir / scenario_id / "ground_truth.json"
        if not gt_path.is_file():
            _warn(f"Scenario {scenario_id}: {gt_path} not found, skipping agent '{callable_name}'.")
            continue
        try:
            gt = json.loads(gt_path.read_text(encoding="utf-8-sig"))
            prompts = [p["prompt"] for p in gt.get("smoke_prompts", []) if p.get("prompt")]
        except Exception as exc:  # noqa: BLE001
            _warn(f"Scenario {scenario_id}: failed to read ground_truth.json: {exc}")
            continue
        if not prompts:
            _warn(f"Scenario {scenario_id}: no smoke_prompts in ground_truth.json, skipping.")
            continue

        flow_triggering = bool(flows)  # non-empty flows list means fire-and-forget
        specs.append(AgentSpec(name=callable_name, flow_triggering=flow_triggering, prompts=prompts))

    # --- Standalone agents -------------------------------------------------
    standalone_prompts = _load_standalone_prompts(repo_root)
    standalone_dir = repo_root / "standalone"
    for agent_dir in sorted(standalone_dir.iterdir()):
        agent_yaml = agent_dir / "agent.yaml"
        if not agent_yaml.is_file():
            continue
        try:
            data = _read_yaml_simple(agent_yaml)
        except Exception as exc:  # noqa: BLE001
            _warn(f"Skipping {agent_yaml}: {exc}")
            continue
        name = data.get("name", "")
        if not name:
            _warn(f"{agent_yaml}: no 'name' field, skipping.")
            continue
        prompts = standalone_prompts.get(name, [])
        if not prompts:
            _warn(f"Standalone agent '{name}': no prompts in prompts.yaml, skipping.")
            continue
        specs.append(AgentSpec(name=name, flow_triggering=False, prompts=prompts))

    # --- Apply filter ------------------------------------------------------
    if agent_filter:
        filtered = [s for s in specs if s.name in agent_filter]
        removed = [s.name for s in specs if s.name not in agent_filter]
        if removed:
            _log(f"AGENT_FILTER active — excluded: {', '.join(removed)}")
        specs = filtered

    return specs


def _extract_field(item: str, field: str) -> str:
    """Extract 'field: value' from a YAML list item string like 'name: foo  path: bar'."""
    for part in item.replace("\t", " ").split("  "):
        part = part.strip()
        if part.startswith(f"{field}:"):
            return part[len(field) + 1:].strip().strip("'\"")
    return ""


# ---------------------------------------------------------------------------
# WXO catalog and pool resolution
# ---------------------------------------------------------------------------

def load_catalog(api: Api, base_url: str) -> dict[str, CatalogEntry]:
    """GET /v1/orchestrate/agents → {name: CatalogEntry(agent_id, {env_name: env_id})}."""
    url = f"{base_url.rstrip('/')}/v1/orchestrate/agents"
    try:
        result = api.request(url)
    except RuntimeError as exc:
        raise RuntimeError(f"Failed to list agents: {exc}") from exc
    items = result if isinstance(result, list) else (result or {}).get("data", [])
    if not isinstance(items, list):
        raise RuntimeError(f"Unexpected agent list response: {type(result)}")
    catalog: dict[str, CatalogEntry] = {}
    for item in items:
        if isinstance(item, dict) and item.get("id") and item.get("name"):
            envs = {
                e["name"]: e["id"]
                for e in (item.get("environments") or [])
                if isinstance(e, dict) and e.get("name") and e.get("id")
            }
            catalog[item["name"]] = CatalogEntry(agent_id=item["id"], environments=envs)
    return catalog


def resolve_pool(
    specs: list[AgentSpec], catalog: dict[str, CatalogEntry], environment: str
) -> list[PoolEntry]:
    """Match discovered specs against WXO agents. Warn about any not found or lacking the environment.

    environment 'draft' sends no environment_id; any other name must exist on the agent.
    """
    pool: list[PoolEntry] = []
    for spec in specs:
        found = catalog.get(spec.name)
        if not found:
            _warn(f"Agent '{spec.name}' not found in WXO (not deployed?), skipping.")
            continue
        environment_id: str | None = None
        if environment != "draft":
            environment_id = found.environments.get(environment)
            if not environment_id:
                _warn(
                    f"Agent '{spec.name}' has no '{environment}' environment "
                    f"(has: {', '.join(sorted(found.environments)) or 'none'}); skipping."
                )
                continue
        pool.append(
            PoolEntry(
                name=spec.name,
                agent_id=found.agent_id,
                flow_triggering=spec.flow_triggering,
                prompts=spec.prompts,
                environment_id=environment_id,
            )
        )
    return pool


# ---------------------------------------------------------------------------
# Sending a prompt
# ---------------------------------------------------------------------------

def send_feedback(api: Api, base_url: str, thread_id: str, is_positive: bool) -> str:
    """Rate the last assistant message of a thread. Returns '+thumbs-up' / '+thumbs-down' or an error note.

    Same call as apps/agent-chat (OrchestrateClient.patch_message_feedback): the last assistant
    message of the thread is looked up and rated.
    Never raises: a failed rating must not disturb the scheduler.
    """
    thread_url = f"{base_url.rstrip('/')}/v1/orchestrate/threads/{thread_id}/messages"
    try:
        messages = api.request(thread_url)
        if isinstance(messages, dict):
            messages = messages.get("data", [])
        assistant = [m for m in messages if isinstance(m, dict) and m.get("role") == "assistant"]
        if not assistant or not assistant[-1].get("id"):
            return " (feedback skipped: no assistant message)"
        message = assistant[-1]
        content = message.get("content")
        first = content[0] if isinstance(content, list) and content and isinstance(content[0], dict) else {}
        content_key = str(first.get("id") or "1")
        payload = {"message_state": {"content": {content_key: {"feedback": {"is_positive": is_positive}}}}}
        api.request(f"{thread_url}/{message['id']}", method="PATCH", body=payload)
    except Exception as exc:  # noqa: BLE001
        return f" (feedback failed: {exc})"
    return "  +thumbs-up" if is_positive else "  +thumbs-down"


def send_prompt(
    api: Api,
    base_url: str,
    entry: PoolEntry,
    user: str | None = None,
    feedback: FeedbackConfig | None = None,
) -> None:
    prompt = random.choice(entry.prompts)
    short = prompt[:80] + ("..." if len(prompt) > 80 else "")
    label = f"{entry.name:<30}  \"{short}\""
    if user:
        label = f"[{user}] {label}"

    body: dict[str, Any] = {
        "message": {"role": "user", "content": prompt},
        "agent_id": entry.agent_id,
    }
    if entry.environment_id:
        body["environment_id"] = entry.environment_id

    if entry.flow_triggering:
        # Fire-and-forget: the run blocks on a human approval form, so do not wait for it.
        try:
            api.request(f"{base_url.rstrip('/')}/v1/orchestrate/runs", method="POST", body=body)
        except RuntimeError as exc:
            _log(f"{label}  → ERROR: {exc}")
            return
        _log(f"{label}  → sent (fire-and-forget)")
        return

    # Run stream: it accepts the live environment, saves a trace with the answer (the Home
    # dashboard needs it to count feedback) and ends when the run ends.
    stream_url = f"{base_url.rstrip('/')}/v1/orchestrate/runs/stream?stream_timeout={POLL_TIMEOUT * 1000}"
    start = time.monotonic()
    try:
        events = api.stream(stream_url, body)
    except RuntimeError as exc:
        _log(f"{label}  → ERROR: {exc}")
        return
    elapsed_total = int(time.monotonic() - start)

    status = "incomplete"
    thread_id = None
    for event in events:
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        thread_id = thread_id or data.get("thread_id")
        status = RUN_END_EVENTS.get(event.get("event"), status)

    suffix = ""
    if status == "completed" and feedback is not None:
        is_positive = feedback.decide(entry.name)
        if is_positive is not None and thread_id:
            suffix = send_feedback(api, base_url, thread_id, is_positive)
    _log(f"{label}  → {status} ({elapsed_total}s){suffix}")


# ---------------------------------------------------------------------------
# Logging helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log(msg: str) -> None:
    print(f"[{_now_iso()}] {msg}", flush=True)


def _warn(msg: str) -> None:
    print(f"[{_now_iso()}] WARNING: {msg}", flush=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    api_key = os.environ.get("WXO_API_KEY", "")
    base_url = os.environ.get("WXO_URL", "").rstrip("/")
    env_type = os.environ.get("WXO_ENV_TYPE", "ibm_iam")
    interval_minutes = int(os.environ.get("CALL_INTERVAL_MINUTES", "1"))
    environment = os.environ.get("WXO_ENVIRONMENT", "live").strip().lower() or "live"
    agent_filter_raw = os.environ.get("AGENT_FILTER", "")
    agent_filter = [n.strip() for n in agent_filter_raw.split(",") if n.strip()] if agent_filter_raw else []
    feedback_enabled = os.environ.get("FEEDBACK_ENABLED", "true").strip().lower() not in (
        "false", "0", "no", "off"
    )
    feedback_rate = DEFAULT_FEEDBACK_RATE_PERCENT
    rate_raw = os.environ.get("FEEDBACK_RATE_PERCENT", "").strip()
    if rate_raw:
        parsed_rate = _percent(rate_raw, "FEEDBACK_RATE_PERCENT")
        feedback_rate = parsed_rate if parsed_rate is not None else DEFAULT_FEEDBACK_RATE_PERCENT

    keys_file = os.environ.get("WXO_API_KEYS_FILE", "").strip()

    if not api_key:
        print("ERROR: WXO_API_KEY is not set.", file=sys.stderr)
        sys.exit(1)
    if not base_url:
        print("ERROR: WXO_URL is not set.", file=sys.stderr)
        sys.exit(1)

    window_seconds = interval_minutes * 60

    # Locate repo root and discover agents.
    repo_root_env = os.environ.get("REPO_ROOT", "")
    if repo_root_env:
        repo_root = Path(repo_root_env)
    else:
        repo_root = _find_repo_root(Path(__file__).resolve())

    _log(f"Repo root: {repo_root}")
    _log(f"WXO URL:   {base_url}")
    _log(f"Interval:  {interval_minutes} min/window (random offset each window)")
    _log(f"Target environment: {environment}")

    feedback: FeedbackConfig | None = None
    if feedback_enabled:
        feedback = load_feedback_config(repo_root, feedback_rate)
        _log(
            f"Feedback: on, {feedback.rate_percent:g}% of completed runs; thumbs-up share "
            f"default {feedback.default_positive_percent:g}%"
            + "".join(f", {n} {p:g}%" for n, p in sorted(feedback.positive_percent.items()))
        )
    else:
        _log("Feedback: off")

    specs = discover_agents(repo_root, agent_filter)
    if not specs:
        print("ERROR: No agents discovered. Check manifests and prompts.yaml.", file=sys.stderr)
        sys.exit(1)

    _log(f"Discovered {len(specs)} agent(s) from manifests.")

    # Load users: env.cfg key ('default') plus optional CSV users.
    csv_keys: list[tuple[str, str]] = []
    if keys_file:
        try:
            csv_keys = load_api_keys_csv(Path(keys_file))
        except (OSError, csv.Error, UnicodeDecodeError) as exc:
            _warn(f"Cannot read WXO_API_KEYS_FILE ({keys_file}): {exc}. Using WXO_API_KEY only.")
    user_keys = build_user_keys(api_key, csv_keys)

    # Authenticate every user; drop those whose key fails the token exchange.
    _log(f"Authenticating {len(user_keys)} user(s)…")
    apis: dict[str, Api] = {}
    for user, key in user_keys:
        tokens = TokenManager(key, env_type)
        try:
            tokens.get()
        except RuntimeError as exc:
            _warn(f"User '{user}': authentication failed, dropping from pool: {exc}")
            continue
        apis[user] = Api(tokens)
    if not apis:
        print("ERROR: No valid API keys (all token exchanges failed).", file=sys.stderr)
        sys.exit(1)
    users = list(apis)
    multi_user = bool(csv_keys)  # label log lines only when a CSV contributed users
    _log(f"Token obtained. Users in pool ({len(users)}): {', '.join(users)}")

    # Catalog lookup uses 'default' if valid, otherwise the first valid user.
    api = apis.get(DEFAULT_USER) or apis[users[0]]

    # Resolve against live WXO agents.
    _log("Loading agent catalog from WXO…")
    try:
        catalog = load_catalog(api, base_url)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    _log(f"WXO catalog: {len(catalog)} agent(s) found.")

    pool = resolve_pool(specs, catalog, environment)
    if not pool:
        print(
            f"ERROR: No agents matched between manifests and WXO for environment '{environment}'. "
            "Check deployments.",
            file=sys.stderr,
        )
        sys.exit(1)

    _log(f"Active pool ({len(pool)} agent(s)):")
    for entry in pool:
        flag = " [fire-and-forget]" if entry.flow_triggering else ""
        _log(f"  {entry.name:<30}  id={entry.agent_id}{flag}  prompts={len(entry.prompts)}")

    _log("Starting scheduler loop.")

    # Scheduler loop: one call per window, fired at a random second within the window.
    while True:
        window_start = time.monotonic()
        offset = random.randint(0, max(0, window_seconds - 1))
        time.sleep(offset)

        entry = random.choice(pool)
        user = random.choice(users)
        try:
            send_prompt(apis[user], base_url, entry, user if multi_user else None, feedback)
        except Exception as exc:  # noqa: BLE001
            _log(f"Unexpected error: {exc}")

        elapsed = time.monotonic() - window_start
        remainder = window_seconds - elapsed
        if remainder > 0:
            time.sleep(remainder)


if __name__ == "__main__":
    main()
