"""Settings for the Citizen QA chat server: env.cfg overlaid with environment variables.

Orchestrate credentials: `wxodemo.config.load_config` reads env.cfg; real environment variables
(WXO_API_KEY, WXO_URL, WXO_ENV_NAME, WXO_ENV_TYPE) override the file values. When the four
values all come from the environment, env.cfg is not needed.

App settings (all optional, read from the environment only):

    CITIZEN_CHAT_AGENT                       agent name, default cqa_citizen
    CITIZEN_CHAT_HOST                        loopback address to bind, default 127.0.0.1
    CITIZEN_CHAT_PORT                        default 8080
    CITIZEN_CHAT_MAX_MESSAGE_CHARS           default 1000
    CITIZEN_CHAT_RATE_LIMIT_MESSAGES         messages allowed per window, default 10
    CITIZEN_CHAT_RATE_LIMIT_WINDOW_SECONDS   default 60
"""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from wxodemo.config import (
    DEFAULT_ENV_TYPE,
    REQUIRED_KEYS,
    Config,
    ConfigError,
    UsageError,
    _is_placeholder,
    env_cfg_path,
    load_config,
    parse_env_text,
)
from wxodemo.logging_setup import register_secret

DEFAULT_AGENT_NAME = "cqa_citizen"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
DEFAULT_MAX_MESSAGE_CHARS = 1000
DEFAULT_RATE_LIMIT_MESSAGES = 10
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60

ENV_AGENT = "CITIZEN_CHAT_AGENT"
ENV_HOST = "CITIZEN_CHAT_HOST"
ENV_PORT = "CITIZEN_CHAT_PORT"
ENV_MAX_MESSAGE_CHARS = "CITIZEN_CHAT_MAX_MESSAGE_CHARS"
ENV_RATE_LIMIT_MESSAGES = "CITIZEN_CHAT_RATE_LIMIT_MESSAGES"
ENV_RATE_LIMIT_WINDOW_SECONDS = "CITIZEN_CHAT_RATE_LIMIT_WINDOW_SECONDS"

_WXO_KEYS = (*REQUIRED_KEYS, "WXO_ENV_TYPE")


class SettingsError(UsageError):
    """A setting is invalid or missing. Maps to exit code 2."""


@dataclass(frozen=True)
class Settings:
    wxo: Config
    agent_name: str = DEFAULT_AGENT_NAME
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    max_message_chars: int = DEFAULT_MAX_MESSAGE_CHARS
    rate_limit_messages: int = DEFAULT_RATE_LIMIT_MESSAGES
    rate_limit_window_seconds: int = DEFAULT_RATE_LIMIT_WINDOW_SECONDS

    def __repr__(self) -> str:
        # The generated repr would include the API key through `wxo`.
        return (
            f"Settings(agent_name={self.agent_name!r}, host={self.host!r}, port={self.port}, "
            f"max_message_chars={self.max_message_chars}, "
            f"rate_limit_messages={self.rate_limit_messages}, "
            f"rate_limit_window_seconds={self.rate_limit_window_seconds})"
        )


def is_loopback_host(host: str) -> bool:
    """True only for 'localhost' and loopback IP addresses (127.0.0.0/8, ::1)."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _int_setting(
    env: Mapping[str, str], name: str, default: int, minimum: int, maximum: int
) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} must be a whole number, got '{raw}'.") from None
    if not minimum <= value <= maximum:
        raise SettingsError(f"{name} must be between {minimum} and {maximum}, got {value}.")
    return value


def load_wxo_config(env: Mapping[str, str] | None = None, env_cfg: Path | None = None) -> Config:
    """env.cfg values with environment variables laid on top (the environment wins).

    env.cfg may be missing or partial as long as the environment supplies the other keys.
    """
    env = os.environ if env is None else env
    overrides = {key: env[key].strip() for key in _WXO_KEYS if env.get(key, "").strip()}

    if all(key in overrides for key in REQUIRED_KEYS):
        values: dict[str, str] = {}  # nothing needed from the file
    else:
        path = env_cfg or env_cfg_path()
        if not path.is_file():
            load_config(path)  # raises the standard "env.cfg not found" ConfigError
        file_values = parse_env_text(path.read_text(encoding="utf-8-sig"))
        values = {k: v for k, v in file_values.items() if v and not _is_placeholder(k, v)}

    merged = {**values, **overrides}
    missing = [key for key in REQUIRED_KEYS if not merged.get(key)]
    if missing:
        raise ConfigError(
            f"Missing values for: {', '.join(missing)}\n"
            f"Set them in env.cfg (see env.cfg.example) or as environment variables."
        )

    cfg = Config(
        api_key=merged["WXO_API_KEY"],
        url=merged["WXO_URL"],
        env_name=merged["WXO_ENV_NAME"],
        env_type=merged.get("WXO_ENV_TYPE") or DEFAULT_ENV_TYPE,
    )
    register_secret(cfg.api_key)
    return cfg


def load_settings(env: Mapping[str, str] | None = None, env_cfg: Path | None = None) -> Settings:
    """Build the server settings. Raises ConfigError / SettingsError with an actionable message."""
    env = os.environ if env is None else env
    wxo = load_wxo_config(env, env_cfg)

    host = env.get(ENV_HOST, "").strip() or DEFAULT_HOST
    if not is_loopback_host(host):
        raise SettingsError(
            f"{ENV_HOST}='{host}' is not a loopback address. This app runs on localhost only; "
            f"use 127.0.0.1, ::1 or localhost."
        )

    return Settings(
        wxo=wxo,
        agent_name=env.get(ENV_AGENT, "").strip() or DEFAULT_AGENT_NAME,
        host=host,
        port=_int_setting(env, ENV_PORT, DEFAULT_PORT, 1, 65535),
        max_message_chars=_int_setting(
            env, ENV_MAX_MESSAGE_CHARS, DEFAULT_MAX_MESSAGE_CHARS, 1, 20000
        ),
        rate_limit_messages=_int_setting(
            env, ENV_RATE_LIMIT_MESSAGES, DEFAULT_RATE_LIMIT_MESSAGES, 1, 10000
        ),
        rate_limit_window_seconds=_int_setting(
            env, ENV_RATE_LIMIT_WINDOW_SECONDS, DEFAULT_RATE_LIMIT_WINDOW_SECONDS, 1, 86400
        ),
    )
