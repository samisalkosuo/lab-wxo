"""i18n consistency and static-file tests for the agent chat app.

No network, no login, no env.cfg needed.  The served-file tests use the same
FastAPI TestClient approach as test_agent_chat_endpoints.py and are skipped
when FastAPI or httpx is not installed.
"""

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

# Resolve relative to this file so the tests work from any cwd.
_TESTS_DIR = Path(__file__).resolve().parent
_APP_DIR = _TESTS_DIR.parent / "apps" / "agent-chat"
_WEB_DIR = _APP_DIR / "web"
_I18N_DIR = _WEB_DIR / "i18n"
_LANGUAGES = ["en", "fi", "sv"]


# ---------------------------------------------------------------------------
# .properties parser (mirrors the JS parseProperties in web/i18n.js)
#   key=value  (UTF-8, # comments, {name} placeholders, \n for newline)
# ---------------------------------------------------------------------------

def _parse_properties(path: Path) -> dict[str, str]:
    """Parse a .properties file, mirroring web/i18n.js parseProperties()."""
    result: dict[str, str] = {}
    text = path.read_text(encoding="utf-8").lstrip("\ufeff")  # strip BOM
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        eq = line.find("=")
        if eq < 1:
            continue
        key = line[:eq].strip()
        value = line[eq + 1:].strip().replace("\\n", "\n")
        if key:
            result[key] = value
    return result


def _catalogs() -> dict[str, dict[str, str]]:
    return {lang: _parse_properties(_I18N_DIR / f"{lang}.properties") for lang in _LANGUAGES}


def _placeholders(value: str) -> set[str]:
    """Return the set of {name} placeholder tokens in a value string."""
    return set(re.findall(r"\{(\w+)\}", value))


def _newline_count(value: str) -> int:
    """Count actual (unescaped) newlines in a value."""
    return value.count("\n")


# ---------------------------------------------------------------------------
# Property-file consistency tests (no server needed)
# ---------------------------------------------------------------------------


class TestPropertyFileConsistency:
    """The three .properties files must have identical key sets."""

    def setup_method(self):
        self.catalogs = _catalogs()

    def test_property_files_exist(self):
        for lang in _LANGUAGES:
            assert (_I18N_DIR / f"{lang}.properties").is_file(), (
                f"Missing: web/i18n/{lang}.properties"
            )

    def test_key_sets_are_identical_across_languages(self):
        keys = {lang: set(self.catalogs[lang]) for lang in _LANGUAGES}
        ref = keys["en"]
        for lang in ("fi", "sv"):
            missing = ref - keys[lang]
            extra = keys[lang] - ref
            assert not missing, f"{lang}.properties is missing keys: {sorted(missing)}"
            assert not extra, f"{lang}.properties has extra keys not in en: {sorted(extra)}"

    def test_all_languages_have_at_least_one_key(self):
        for lang in _LANGUAGES:
            assert len(self.catalogs[lang]) > 0, f"{lang}.properties is empty"

    def test_placeholder_names_are_identical_per_key(self):
        """Every language must use the same {name} tokens for each key."""
        en = self.catalogs["en"]
        for lang in ("fi", "sv"):
            cat = self.catalogs[lang]
            for key in en:
                en_placeholders = _placeholders(en[key])
                lang_placeholders = _placeholders(cat.get(key, ""))
                assert en_placeholders == lang_placeholders, (
                    f"Placeholder mismatch for key '{key}': "
                    f"en={en_placeholders}, {lang}={lang_placeholders}"
                )

    def test_newline_counts_are_identical_per_key(self):
        """The number of \\n line breaks must be the same in every language."""
        en = self.catalogs["en"]
        for lang in ("fi", "sv"):
            cat = self.catalogs[lang]
            for key in en:
                en_count = _newline_count(en[key])
                lang_count = _newline_count(cat.get(key, ""))
                assert en_count == lang_count, (
                    f"Newline count mismatch for key '{key}': "
                    f"en={en_count}, {lang}={lang_count}"
                )


# ---------------------------------------------------------------------------
# Agent titles: every agent defined in this repo has a translated title
# ---------------------------------------------------------------------------


def _repo_agent_names() -> list[str]:
    names = []
    for yaml_path in sorted((_TESTS_DIR.parent / "agents").glob("*/agent.yaml")):
        match = re.search(r"^name:\s*(\S+)\s*$", yaml_path.read_text(encoding="utf-8"), re.M)
        if match:
            names.append(match.group(1))
    return names


class TestAgentTitles:
    def test_repo_has_agents(self):
        assert _repo_agent_names()

    @pytest.mark.parametrize("lang", _LANGUAGES)
    def test_every_repo_agent_has_a_title_in_every_language(self, lang):
        catalog = _parse_properties(_I18N_DIR / f"{lang}.properties")
        missing = [n for n in _repo_agent_names() if not catalog.get(f"agent.title.{n}")]
        assert not missing, f"{lang}.properties is missing agent.title.* for: {missing}"

    def test_welcome_generic_uses_the_agent_placeholder(self):
        for lang in _LANGUAGES:
            catalog = _parse_properties(_I18N_DIR / f"{lang}.properties")
            assert _placeholders(catalog["welcome.generic"]) == {"agent"}
            assert _placeholders(catalog["announce.agent_changed"]) == {"agent"}


# ---------------------------------------------------------------------------
# HTML usage tests: every data-i18n / data-i18n-attr key must exist in en
# ---------------------------------------------------------------------------


class TestHtmlKeyCoverage:
    """Every i18n key referenced in index.html must exist in en.properties."""

    def setup_method(self):
        self.en = _parse_properties(_I18N_DIR / "en.properties")
        self.html = (_WEB_DIR / "index.html").read_text(encoding="utf-8")

    def _html_i18n_keys(self) -> set[str]:
        """Extract keys from data-i18n="key" attributes."""
        return set(re.findall(r'data-i18n="([^"]+)"', self.html))

    def _html_i18n_attr_keys(self) -> set[str]:
        """Extract keys from data-i18n-attr="attr:key;attr2:key2" attributes."""
        keys: set[str] = set()
        for spec in re.findall(r'data-i18n-attr="([^"]+)"', self.html):
            for pair in spec.split(";"):
                pair = pair.strip()
                colon = pair.find(":")
                if colon >= 1:
                    keys.add(pair[colon + 1:].strip())
        return keys

    def test_data_i18n_keys_exist_in_en(self):
        for key in self._html_i18n_keys():
            assert key in self.en, f"data-i18n key '{key}' missing from en.properties"

    def test_data_i18n_attr_keys_exist_in_en(self):
        for key in self._html_i18n_attr_keys():
            assert key in self.en, f"data-i18n-attr key '{key}' missing from en.properties"

    def test_index_html_has_agent_select_before_language_select(self):
        agent_pos = self.html.find('id="agent-select"')
        language_pos = self.html.find('id="language-select"')
        assert agent_pos != -1, "index.html is missing the agent select (id='agent-select')"
        assert agent_pos < language_pos, "the agent select must be left of the language select"

    def test_index_html_has_language_select(self):
        assert 'id="language-select"' in self.html, (
            "index.html is missing the language select element (id='language-select')"
        )

    def test_index_html_loads_i18n_js_before_app_js(self):
        i18n_pos = self.html.find('src="/i18n.js"')
        app_pos = self.html.find('src="/app.js"')
        assert i18n_pos != -1, "index.html does not load /i18n.js"
        assert app_pos != -1, "index.html does not load /app.js"
        assert i18n_pos < app_pos, "/i18n.js must appear before /app.js in index.html"

    def test_index_html_has_supported_language_options(self):
        """The dropdown has options for all three supported languages."""
        for lang in _LANGUAGES:
            assert f'value="{lang}"' in self.html, (
                f"index.html is missing <option value=\"{lang}\"> in the language select"
            )


# ---------------------------------------------------------------------------
# app.js key coverage: literal keys passed to t() / tn() must exist in en
# ---------------------------------------------------------------------------


class TestAppJsKeyCoverage:
    """Every literal key in t()/tn() calls in app.js must exist in en.properties."""

    def setup_method(self):
        self.en = _parse_properties(_I18N_DIR / "en.properties")
        self.js = (_WEB_DIR / "app.js").read_text(encoding="utf-8")

    def _t_keys(self) -> set[str]:
        """Extract literal string keys from t('key', ...) and i18n.t('key', ...) calls.

        Only matches a bare `t(` or `i18n.t(` — never `someObj.get(` etc.
        """
        # (?<!\w) prevents matching the `t` at the end of `.get`, `.set`, etc.
        return set(re.findall(r"""(?<!\w)(?:i18n\.)?t\s*\(\s*['"]([^'"]+)['"]""", self.js))

    def _tn_keys(self) -> set[str]:
        """Extract literal string keys from tn('key', ...) and i18n.tn('key', ...) calls."""
        return set(re.findall(r"""(?<!\w)(?:i18n\.)?tn\s*\(\s*['"]([^'"]+)['"]""", self.js))

    def test_t_keys_exist_in_en(self):
        for key in self._t_keys():
            assert key in self.en, f"t('{key}') in app.js missing from en.properties"

    def test_tn_keys_have_one_and_other_variants_in_en(self):
        """tn('base.key', ...) requires base.key.one and base.key.other in en."""
        for base_key in self._tn_keys():
            one_key = f"{base_key}.one"
            other_key = f"{base_key}.other"
            assert one_key in self.en, (
                f"tn('{base_key}', ...) in app.js: missing '{one_key}' in en.properties"
            )
            assert other_key in self.en, (
                f"tn('{base_key}', ...) in app.js: missing '{other_key}' in en.properties"
            )


# ---------------------------------------------------------------------------
# Served-file tests (require FastAPI + httpx)
# ---------------------------------------------------------------------------

pytest.importorskip("fastapi", reason="install apps/requirements.txt to run the app tests")
pytest.importorskip("httpx", reason="TestClient needs httpx (see apps/requirements.txt)")

from fastapi.testclient import TestClient  # noqa: E402

import agent_chat.server as server  # noqa: E402
from agent_chat.orchestrate import AgentCatalog, OrchestrateClient  # noqa: E402
from agent_chat.settings import Settings  # noqa: E402
from wxodemo.config import Config  # noqa: E402


@pytest.fixture()
def _settings():
    cfg = Config(api_key="key-1234", url="https://wxo.example.com", env_name="demo")
    return Settings(
        wxo=cfg,
        max_message_chars=100,
        rate_limit_messages=2,
        rate_limit_window_seconds=60,
    )


@pytest.fixture()
def _orchestrate():
    client = MagicMock(spec=OrchestrateClient)
    client.base_url = "https://wxo.example.com"
    client.bearer_token.return_value = "fake-token"
    return client


@pytest.fixture()
def client(_settings, _orchestrate):
    app = server.create_app(_settings, _orchestrate, AgentCatalog(_orchestrate))
    return TestClient(app)


class TestStaticFilesServed:
    """i18n static files must be served with HTTP 200."""

    def test_i18n_js_is_served(self, client):
        response = client.get("/i18n.js")
        assert response.status_code == 200

    @pytest.mark.parametrize("lang", _LANGUAGES)
    def test_properties_file_is_served(self, client, lang):
        response = client.get(f"/i18n/{lang}.properties")
        assert response.status_code == 200
