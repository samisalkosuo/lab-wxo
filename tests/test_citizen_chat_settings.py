"""Settings for the citizen chat app: env.cfg + environment overlay, limits, loopback only.

Every test passes `env` and `env_cfg` explicitly, so the real env.cfg and the real process
environment are never read.
"""

from pathlib import Path

import pytest

from citizen_chat.settings import (
    DEFAULT_AGENT_NAME,
    DEFAULT_HOST,
    DEFAULT_MAX_MESSAGE_CHARS,
    DEFAULT_PORT,
    DEFAULT_RATE_LIMIT_MESSAGES,
    DEFAULT_RATE_LIMIT_WINDOW_SECONDS,
    Settings,
    SettingsError,
    is_loopback_host,
    load_settings,
    load_wxo_config,
)
from wxodemo.config import Config, ConfigError, UsageError

FILE_KEY = "file-key-aaaa"
ENV_KEY = "env-key-bbbb"

FULL_ENV = {
    "WXO_API_KEY": ENV_KEY,
    "WXO_URL": "https://env.example.com/instances/1",
    "WXO_ENV_NAME": "env-name",
}


def write_cfg(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "test-env.cfg"
    path.write_text(text, encoding="utf-8")
    return path


def file_cfg(tmp_path: Path) -> Path:
    return write_cfg(
        tmp_path,
        f"WXO_API_KEY={FILE_KEY}\nWXO_URL=https://file.example.com/instances/2\n"
        "WXO_ENV_NAME=file-name\nWXO_ENV_TYPE=mcsp\n",
    )


# --- credentials overlay ---------------------------------------------------------------------


def test_file_values_are_used_when_the_environment_is_empty(tmp_path):
    cfg = load_wxo_config({}, file_cfg(tmp_path))
    assert cfg == Config(
        api_key=FILE_KEY,
        url="https://file.example.com/instances/2",
        env_name="file-name",
        env_type="mcsp",
    )


def test_environment_overrides_file_values(tmp_path):
    env = {"WXO_API_KEY": ENV_KEY, "WXO_ENV_TYPE": "ibm_iam"}
    cfg = load_wxo_config(env, file_cfg(tmp_path))
    assert cfg.api_key == ENV_KEY  # from the environment
    assert cfg.env_type == "ibm_iam"  # from the environment
    assert cfg.url == "https://file.example.com/instances/2"  # still from the file
    assert cfg.env_name == "file-name"


def test_env_cfg_is_not_needed_when_required_keys_are_in_the_environment(tmp_path):
    missing = tmp_path / "does-not-exist.cfg"
    cfg = load_wxo_config(FULL_ENV, missing)
    assert cfg.api_key == ENV_KEY
    assert cfg.url == FULL_ENV["WXO_URL"]
    assert cfg.env_name == "env-name"
    assert cfg.env_type == "ibm_iam"  # default
    assert not missing.exists()


def test_missing_file_and_incomplete_environment_is_a_config_error(tmp_path):
    with pytest.raises(ConfigError) as err:
        load_wxo_config({"WXO_API_KEY": ENV_KEY}, tmp_path / "nope.cfg")
    assert "env.cfg not found" in str(err.value)


def test_missing_keys_are_named(tmp_path):
    path = write_cfg(tmp_path, "WXO_API_KEY=abcd1234\n")
    with pytest.raises(ConfigError) as err:
        load_wxo_config({}, path)
    assert "WXO_URL" in str(err.value)
    assert "WXO_ENV_NAME" in str(err.value)


def test_placeholder_file_values_do_not_count(tmp_path):
    path = write_cfg(
        tmp_path,
        "WXO_API_KEY=your-api-key-here\nWXO_URL=https://api.<region>.example/instances/<id>\n"
        "WXO_ENV_NAME=demo\n",
    )
    with pytest.raises(ConfigError) as err:
        load_wxo_config({}, path)
    assert "WXO_API_KEY" in str(err.value)
    assert "WXO_URL" in str(err.value)


def test_blank_environment_values_do_not_override_the_file(tmp_path):
    cfg = load_wxo_config({"WXO_API_KEY": "   ", "WXO_URL": ""}, file_cfg(tmp_path))
    assert cfg.api_key == FILE_KEY
    assert cfg.url == "https://file.example.com/instances/2"


# --- app settings ------------------------------------------------------------------------------


def test_defaults(tmp_path):
    settings = load_settings(FULL_ENV, tmp_path / "none.cfg")
    assert settings.agent_name == DEFAULT_AGENT_NAME == "cqa_citizen"
    assert settings.host == DEFAULT_HOST == "127.0.0.1"
    assert settings.port == DEFAULT_PORT
    assert settings.max_message_chars == DEFAULT_MAX_MESSAGE_CHARS
    assert settings.rate_limit_messages == DEFAULT_RATE_LIMIT_MESSAGES
    assert settings.rate_limit_window_seconds == DEFAULT_RATE_LIMIT_WINDOW_SECONDS


def test_overrides_from_the_environment(tmp_path):
    env = {
        **FULL_ENV,
        "CITIZEN_CHAT_AGENT": "other_agent",
        "CITIZEN_CHAT_HOST": "localhost",
        "CITIZEN_CHAT_PORT": "9090",
        "CITIZEN_CHAT_MAX_MESSAGE_CHARS": "250",
        "CITIZEN_CHAT_RATE_LIMIT_MESSAGES": "3",
        "CITIZEN_CHAT_RATE_LIMIT_WINDOW_SECONDS": "30",
    }
    settings = load_settings(env, tmp_path / "none.cfg")
    assert settings.agent_name == "other_agent"
    assert settings.host == "localhost"
    assert settings.port == 9090
    assert settings.max_message_chars == 250
    assert settings.rate_limit_messages == 3
    assert settings.rate_limit_window_seconds == 30


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CITIZEN_CHAT_PORT", "abc"),
        ("CITIZEN_CHAT_PORT", "0"),
        ("CITIZEN_CHAT_PORT", "70000"),
        ("CITIZEN_CHAT_MAX_MESSAGE_CHARS", "0"),
        ("CITIZEN_CHAT_RATE_LIMIT_MESSAGES", "-1"),
        ("CITIZEN_CHAT_RATE_LIMIT_WINDOW_SECONDS", "1.5"),
    ],
)
def test_invalid_numbers_are_rejected_with_the_variable_name(tmp_path, name, value):
    with pytest.raises(SettingsError) as err:
        load_settings({**FULL_ENV, name: value}, tmp_path / "none.cfg")
    assert name in str(err.value)


def test_settings_error_is_a_usage_error():
    assert issubclass(SettingsError, UsageError)  # maps to exit code 2


def test_repr_hides_the_api_key():
    settings = Settings(wxo=Config(api_key="super-secret-key", url="u", env_name="n"))
    assert "super-secret-key" not in repr(settings)
    assert "super-secret-key" not in str(settings)


# --- loopback only -----------------------------------------------------------------------------


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost", "LOCALHOST"])
def test_loopback_hosts_are_accepted(host):
    assert is_loopback_host(host)


@pytest.mark.parametrize(
    "host", ["0.0.0.0", "::", "192.168.1.10", "10.0.0.1", "example.com", "127.0.0.1.evil.com", ""]
)
def test_other_hosts_are_not_loopback(host):
    assert not is_loopback_host(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com", "::"])
def test_load_settings_refuses_non_loopback_hosts(tmp_path, host):
    with pytest.raises(SettingsError) as err:
        load_settings({**FULL_ENV, "CITIZEN_CHAT_HOST": host}, tmp_path / "none.cfg")
    assert "loopback" in str(err.value)
    assert "CITIZEN_CHAT_HOST" in str(err.value)


def test_blank_host_falls_back_to_the_default(tmp_path):
    settings = load_settings({**FULL_ENV, "CITIZEN_CHAT_HOST": "  "}, tmp_path / "none.cfg")
    assert settings.host == "127.0.0.1"
