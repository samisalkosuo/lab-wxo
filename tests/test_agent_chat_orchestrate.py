"""TokenProvider refresh, OrchestrateClient and agent resolution (no network, no login)."""

import base64
import json

import pytest

import agent_chat.orchestrate as orch
from agent_chat.orchestrate import (
    AGENTS_PATH,
    FALLBACK_LIFETIME_SECONDS,
    REFRESH_MARGIN_SECONDS,
    AgentCatalog,
    OrchestrateClient,
    OrchestrateError,
    TokenProvider,
    agent_items,
    list_agents,
    resolve_agent_id,
    token_expiry,
)
from wxodemo.chats import ExportError
from wxodemo.config import Config

CFG = Config(api_key="key-1234", url="https://wxo.example.com/instances/1/", env_name="demo")


def make_jwt(exp: float) -> str:
    def b64(obj) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    return f"{b64({'alg': 'none'})}.{b64({'exp': exp})}.sig"


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class Fetcher:
    """Hands out one token per call and records how often it was asked."""

    def __init__(self, lifetime=3600, clock=None):
        self.calls = 0
        self.lifetime = lifetime
        self.clock = clock

    def __call__(self, cfg):
        self.calls += 1
        assert cfg is CFG
        return make_jwt(self.clock() + self.lifetime) + f"-{self.calls}"


# --- token_expiry ------------------------------------------------------------------------------


def test_token_expiry_reads_the_jwt_exp_claim():
    assert token_expiry(make_jwt(5000), now=1.0) == 5000.0


@pytest.mark.parametrize("token", ["opaque-token", "a.b.c", "a..c", ""])
def test_token_expiry_falls_back_for_tokens_without_exp(token):
    assert token_expiry(token, now=100.0) == 100.0 + FALLBACK_LIFETIME_SECONDS


# --- TokenProvider -----------------------------------------------------------------------------


def test_token_is_cached_until_shortly_before_expiry():
    clock = Clock()
    fetch = Fetcher(lifetime=3600, clock=clock)
    tokens = TokenProvider(CFG, fetch=fetch, clock=clock)
    first = tokens.get()
    clock.now += 3600 - REFRESH_MARGIN_SECONDS - 1  # still outside the refresh margin
    assert tokens.get() == first
    assert fetch.calls == 1


def test_token_is_refreshed_inside_the_refresh_margin():
    clock = Clock()
    fetch = Fetcher(lifetime=3600, clock=clock)
    tokens = TokenProvider(CFG, fetch=fetch, clock=clock)
    first = tokens.get()
    clock.now += 3600 - REFRESH_MARGIN_SECONDS  # exactly at the margin
    second = tokens.get()
    assert second != first
    assert fetch.calls == 2


def test_token_without_exp_uses_the_fallback_lifetime():
    clock = Clock()
    calls = []

    def fetch(cfg):
        calls.append(1)
        return f"opaque-{len(calls)}"

    tokens = TokenProvider(CFG, fetch=fetch, clock=clock)
    tokens.get()
    clock.now += FALLBACK_LIFETIME_SECONDS - REFRESH_MARGIN_SECONDS - 1
    tokens.get()
    assert len(calls) == 1
    clock.now += 2
    assert tokens.get() == "opaque-2"


def test_invalidate_forces_a_new_exchange():
    clock = Clock()
    fetch = Fetcher(clock=clock)
    tokens = TokenProvider(CFG, fetch=fetch, clock=clock)
    tokens.get()
    tokens.invalidate()
    tokens.get()
    assert fetch.calls == 2


def test_failed_exchange_is_not_cached():
    clock = Clock()
    attempts = []

    def fetch(cfg):
        attempts.append(1)
        if len(attempts) == 1:
            raise ExportError("Authentication failed (HTTP 401).")
        return make_jwt(clock() + 3600)

    tokens = TokenProvider(CFG, fetch=fetch, clock=clock)
    with pytest.raises(ExportError):
        tokens.get()
    assert tokens.get()  # the next call tries again
    assert len(attempts) == 2


# --- OrchestrateClient -------------------------------------------------------------------------


def test_client_strips_the_trailing_slash_and_uses_the_token_provider():
    tokens = TokenProvider(CFG, fetch=lambda cfg: "tok-abc", clock=Clock())
    client = OrchestrateClient(CFG, tokens)
    assert client.base_url == "https://wxo.example.com/instances/1"
    assert client.bearer_token() == "tok-abc"


def test_request_json_calls_the_api_with_the_instance_url(monkeypatch):
    seen = {}

    class FakeApi:
        def __init__(self, token):
            seen["token"] = token

        def request(self, url, *, method, body, retries):
            seen.update(url=url, method=method, body=body, retries=retries)
            return {"ok": True}

    monkeypatch.setattr(orch, "Api", FakeApi)
    client = OrchestrateClient(CFG, TokenProvider(CFG, fetch=lambda cfg: "tok-abc", clock=Clock()))
    assert client.request_json("/v1/x", method="POST", body={"a": 1}, retries=2) == {"ok": True}
    assert seen == {
        "token": "tok-abc",
        "url": "https://wxo.example.com/instances/1/v1/x",
        "method": "POST",
        "body": {"a": 1},
        "retries": 2,
    }


# --- agent_items / resolve_agent_id ------------------------------------------------------------


def test_agent_items_accepts_a_list_or_a_data_wrapper_and_skips_junk():
    assert agent_items([{"name": "a"}, "junk", 3]) == [{"name": "a"}]
    assert agent_items({"data": [{"name": "b"}, None]}) == [{"name": "b"}]
    assert agent_items({"data": "nope"}) == []
    assert agent_items(None) == []
    assert agent_items({}) == []


class FakeClient:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.paths = []

    def request_json(self, path, **kwargs):
        self.paths.append(path)
        if self.error:
            raise self.error
        return self.result


def test_resolve_agent_id_found():
    client = FakeClient([{"name": "other", "id": "o-1"}, {"name": "cqa_citizen", "id": "c-42"}])
    assert resolve_agent_id(client, "cqa_citizen") == "c-42"
    assert client.paths == [AGENTS_PATH]


def test_resolve_agent_id_accepts_the_data_wrapper():
    client = FakeClient({"data": [{"name": "cqa_citizen", "id": 7}]})
    assert resolve_agent_id(client, "cqa_citizen") == "7"


def test_resolve_agent_id_not_found_lists_available_agents_and_how_to_fix_it():
    client = FakeClient([{"name": "zeta", "id": "z"}, {"name": "alpha", "id": "a"}, {"id": "x"}])
    with pytest.raises(OrchestrateError) as err:
        resolve_agent_id(client, "cqa_citizen")
    message = str(err.value)
    assert "'cqa_citizen' was not found" in message
    assert "available: alpha, zeta" in message
    assert "deploy citizen-qa" in message
    assert "agent_chat_AGENT" in message


def test_resolve_agent_id_ignores_a_match_without_an_id():
    with pytest.raises(OrchestrateError):
        resolve_agent_id(FakeClient([{"name": "cqa_citizen"}]), "cqa_citizen")


def test_resolve_agent_id_with_an_empty_catalog_says_none_available():
    with pytest.raises(OrchestrateError) as err:
        resolve_agent_id(FakeClient([]), "cqa_citizen")
    assert "available: none" in str(err.value)


def test_resolve_agent_id_hides_upstream_details_when_the_catalog_call_fails():
    client = FakeClient(error=ExportError("HTTP 500 on https://x: secret-upstream-detail"))
    with pytest.raises(OrchestrateError) as err:
        resolve_agent_id(client, "cqa_citizen")
    assert "secret-upstream-detail" not in str(err.value)
    assert "WXO_URL" in str(err.value)


# --- list_agents / AgentCatalog ----------------------------------------------------------------


def test_list_agents_sorts_case_insensitively_and_skips_hidden_and_incomplete_items():
    client = FakeClient(
        [
            {"name": "b_agent", "id": "2", "display_name": " Bee "},
            {"name": "Alpha", "id": "1"},
            {"name": "a_second", "id": "3", "display_name": 5},
            {"name": "hidden", "id": "4", "hidden": True},
            {"name": "no_id"},
            {"id": "5"},
        ]
    )
    agents = list_agents(client)
    assert [a.name for a in agents] == ["a_second", "Alpha", "b_agent"]
    assert [a.display_name for a in agents] == ["", "", "Bee"]
    assert [a.id for a in agents] == ["3", "1", "2"]


def test_list_agents_reads_the_live_environment_id():
    client = FakeClient(
        [
            {
                "name": "with_live",
                "id": "1",
                "environments": [
                    {"name": "draft", "id": "env-d"},
                    {"name": "live", "id": "env-l"},
                ],
            },
            {"name": "draft_only", "id": "2", "environments": [{"name": "draft", "id": "env-d2"}]},
            {"name": "no_envs", "id": "3"},
            {"name": "junk_envs", "id": "4", "environments": ["live", {"name": "live"}, None]},
        ]
    )
    live = {a.name: a.live_environment_id for a in list_agents(client)}
    assert live == {"with_live": "env-l", "draft_only": "", "no_envs": "", "junk_envs": ""}


def test_list_agents_hides_upstream_details_when_the_catalog_call_fails():
    client = FakeClient(error=ExportError("HTTP 500: secret-upstream-detail"))
    with pytest.raises(OrchestrateError) as err:
        list_agents(client)
    assert "secret-upstream-detail" not in str(err.value)


def test_catalog_caches_the_list_until_the_ttl_expires():
    client = FakeClient([{"name": "a", "id": "1"}])
    clock = Clock()
    catalog = AgentCatalog(client, ttl_seconds=60, clock=clock)
    catalog.agents()
    clock.now += 59
    catalog.agents()
    assert len(client.paths) == 1
    clock.now += 2
    catalog.agents()
    assert len(client.paths) == 2


def test_catalog_resolve_finds_a_cached_agent_without_another_call():
    client = FakeClient([{"name": "a", "id": "1"}])
    catalog = AgentCatalog(client, clock=Clock())
    assert catalog.resolve("a").id == "1"
    assert catalog.resolve("a").id == "1"
    assert len(client.paths) == 1


def test_catalog_resolve_refreshes_on_a_miss_but_not_more_than_every_few_seconds():
    client = FakeClient([{"name": "a", "id": "1"}])
    clock = Clock()
    catalog = AgentCatalog(client, ttl_seconds=600, clock=clock)
    assert catalog.resolve("new") is None  # first call loads the list
    assert len(client.paths) == 1

    client.result = [{"name": "a", "id": "1"}, {"name": "new", "id": "9"}]
    assert catalog.resolve("new") is None  # a miss right after a load does not refetch
    assert len(client.paths) == 1

    clock.now += AgentCatalog.MISS_REFRESH_SECONDS
    assert catalog.resolve("new").id == "9"  # later, a miss refreshes the list
    assert len(client.paths) == 2
