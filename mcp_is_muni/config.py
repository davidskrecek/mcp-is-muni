"""
Configuration management for IS MU client.
Handles XDG config paths, cookie loading/saving, and permissions/scopes.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("mcp_is_muni.config")

# Scope definitions
SCOPE_READ = "read"
SCOPE_MAIL_READ = "mail_read"
SCOPE_MAIL_SEND = "mail_send"
SCOPE_HOMEWORK_SUBMIT = "homework_submit"

ALL_SCOPES: set[str] = {SCOPE_READ, SCOPE_MAIL_READ, SCOPE_MAIL_SEND, SCOPE_HOMEWORK_SUBMIT}

# Preset profiles mapping name -> list of scopes
PROFILES: dict[str, list[str]] = {
    "read_only": [SCOPE_READ],
    "read_and_mail": [SCOPE_READ, SCOPE_MAIL_READ, SCOPE_MAIL_SEND],
    "full": list(ALL_SCOPES),
}

DEFAULT_PROFILE = "read_only"
DEFAULT_SCOPES = PROFILES[DEFAULT_PROFILE]
ENV_SCOPES_KEY = "IS_MUNI_SCOPES"

BASE_URL = "https://is.muni.cz"


def get_config_dir() -> Path:
    """Return standard platform configuration directory (XDG compliant)."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "mcp-is-muni"
    return Path.home() / ".config" / "mcp-is-muni"


CONFIG_DIR = get_config_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"


@dataclass
class ScopesConfig:
    """Configuration for enabled permission scopes."""
    enabled: list[str] = field(default_factory=lambda: DEFAULT_SCOPES.copy())

    def __post_init__(self) -> None:
        # Normalize and validate scopes
        normalized = []
        for s in self.enabled:
            s_clean = s.strip().lower()
            if s_clean in ALL_SCOPES:
                normalized.append(s_clean)
            else:
                logger.warning(f"Ignoring unknown scope: {s}")
        # Deduplicate while preserving order
        seen: set[str] = set()
        deduped: list[str] = []
        for s in normalized:
            if s not in seen:
                seen.add(s)
                deduped.append(s)
        self.enabled = deduped

    def has_scope(self, scope: str) -> bool:
        return scope in self.enabled

    def require_scope(self, scope: str) -> None:
        if not self.has_scope(scope):
            raise ValueError(f"Operation requires scope '{scope}' which is not enabled. Enabled: {self.enabled}")

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScopesConfig:
        return cls(enabled=data.get("enabled", DEFAULT_SCOPES.copy()))

    @classmethod
    def from_env(cls) -> ScopesConfig:
        """Create from IS_MUNI_SCOPES environment variable."""
        env_val = os.environ.get(ENV_SCOPES_KEY, "").strip()
        if not env_val:
            return cls()
        # Support comma-separated, space-separated, or profile name
        if env_val in PROFILES:
            return cls(enabled=PROFILES[env_val].copy())
        # Parse as list
        scopes = [s.strip().lower() for s in env_val.replace(",", " ").split() if s.strip()]
        return cls(enabled=scopes)

    @classmethod
    def from_profile(cls, profile_name: str) -> ScopesConfig:
        """Create from a named profile."""
        if profile_name not in PROFILES:
            raise ValueError(f"Unknown profile: {profile_name}. Available: {list(PROFILES.keys())}")
        return cls(enabled=PROFILES[profile_name].copy())


@dataclass
class ClientConfig:
    """Full client configuration."""
    cookies: dict[str, str] = field(default_factory=dict)
    scopes: ScopesConfig = field(default_factory=ScopesConfig)
    # Future: base_url, timeouts, rate limits, etc.

    def to_dict(self) -> dict[str, Any]:
        return {
            "cookies": self.cookies,
            "scopes": self.scopes.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ClientConfig:
        return cls(
            cookies=data.get("cookies", {}),
            scopes=ScopesConfig.from_dict(data.get("scopes", {})),
        )


def parse_cookie_input(cookie_input: str) -> dict[str, str]:
    """
    Parse cookie string, JSON array, or plain cookie header into a dict.
    Supports:
    - Raw Cookie header: "name=value; name2=value2"
    - JSON array: '[{"name": "x", "value": "y"}, ...]'
    - JSON object: '{"name": "value", ...}'
    - Single token (treated as __Host-issession)
    """
    cookie_input = cookie_input.strip()
    parsed: dict[str, str] = {}

    if cookie_input.startswith("[") or cookie_input.startswith("{"):
        try:
            data = json.loads(cookie_input)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and "name" in item and "value" in item:
                        parsed[item["name"]] = item["value"]
                return parsed
            elif isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items()}
        except Exception:
            pass  # Fall through to header parsing

    pairs = [p.strip() for p in cookie_input.split(";") if p.strip()]
    for p in pairs:
        if "=" in p:
            k, v = p.split("=", 1)
            parsed[k.strip()] = v.strip()
        else:
            # Single token - assume it's the session cookie
            parsed["__Host-issession"] = p.strip()

    return parsed


def load_config() -> ClientConfig:
    """Load configuration from config file and environment."""
    config = ClientConfig()

    # 1. Load from config file
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                data = json.load(f)
            config = ClientConfig.from_dict(data)
            logger.debug(f"Loaded config from {CONFIG_FILE}")
        except Exception as e:
            logger.warning(f"Failed to read config file {CONFIG_FILE}: {e}")

    # 2. Override cookies from environment
    env_cookie = os.environ.get("IS_MUNI_COOKIE")
    if env_cookie:
        cookies = parse_cookie_input(env_cookie)
        config.cookies.update(cookies)
        logger.debug("Loaded cookies from IS_MUNI_COOKIE environment variable")

    # 3. Override scopes from environment (IS_MUNI_SCOPES)
    env_scopes = ScopesConfig.from_env()
    if env_scopes.enabled != DEFAULT_SCOPES:
        config.scopes = env_scopes
        logger.debug(f"Loaded scopes from {ENV_SCOPES_KEY}: {config.scopes.enabled}")

    return config


def save_config(config: ClientConfig) -> None:
    """Save configuration to config file."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config.to_dict(), f, indent=2)
    logger.debug(f"Saved config to {CONFIG_FILE}")


def get_effective_scopes() -> ScopesConfig:
    """Get effective scopes from config file + environment (no cookies)."""
    # Load only scopes, not cookies
    config = ClientConfig()
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                data = json.load(f)
            config.scopes = ScopesConfig.from_dict(data.get("scopes", {}))
        except Exception:
            pass
    env_scopes = ScopesConfig.from_env()
    if env_scopes.enabled != DEFAULT_SCOPES:
        config.scopes = env_scopes
    return config.scopes
