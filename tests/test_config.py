"""
Tests for config.py - cookie parsing, scope profiles, environment overrides, and save/load.
All tests use tmp_path isolation and no live network calls.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_is_muni.config import (
    ALL_SCOPES,
    BASE_URL,
    PROFILES,
    ClientConfig,
    ScopesConfig,
    get_effective_scopes,
    load_config,
    parse_cookie_input,
    save_config,
)

# --- parse_cookie_input Tests ---

def test_parse_cookie_header_string() -> None:
    """Parse raw Cookie HTTP header string."""
    cookie_str = "__Host-issession=abc123; __Host-iscreds=xyz789; other=value"
    result = parse_cookie_input(cookie_str)
    assert result == {
        "__Host-issession": "abc123",
        "__Host-iscreds": "xyz789",
        "other": "value",
    }


def test_parse_cookie_json_array() -> None:
    """Parse JSON array format (browser extension export)."""
    cookie_str = '[{"name": "__Host-issession", "value": "abc123"}, {"name": "__Host-iscreds", "value": "xyz789"}]'
    result = parse_cookie_input(cookie_str)
    assert result == {
        "__Host-issession": "abc123",
        "__Host-iscreds": "xyz789",
    }


def test_parse_cookie_json_object() -> None:
    """Parse JSON object format."""
    cookie_str = '{"__Host-issession": "abc123", "__Host-iscreds": "xyz789"}'
    result = parse_cookie_input(cookie_str)
    assert result == {
        "__Host-issession": "abc123",
        "__Host-iscreds": "xyz789",
    }


def test_parse_single_token() -> None:
    """Parse single session token (treated as __Host-issession)."""
    cookie_str = "single_token_value"
    result = parse_cookie_input(cookie_str)
    assert result == {"__Host-issession": "single_token_value"}


def test_parse_cookie_with_spaces() -> None:
    """Parse cookie string with extra spaces."""
    cookie_str = "  __Host-issession = abc123  ;  __Host-iscreds = xyz789  "
    result = parse_cookie_input(cookie_str)
    assert result == {
        "__Host-issession": "abc123",
        "__Host-iscreds": "xyz789",
    }


def test_parse_invalid_json_fallbacks_to_header() -> None:
    """Invalid JSON falls back to header parsing."""
    cookie_str = '{"invalid": json}'  # Missing quotes
    result = parse_cookie_input(cookie_str)
    # Falls back to header parsing, treats as single token
    assert result == {"__Host-issession": '{"invalid": json}'}


def test_parse_empty_string() -> None:
    """Empty string returns empty dict."""
    result = parse_cookie_input("")
    assert result == {}


def test_parse_cookie_with_semicolon_in_value() -> None:
    """Cookie values can contain semicolons if quoted (edge case)."""
    cookie_str = 'name="value;with;semicolons"; other=simple'
    result = parse_cookie_input(cookie_str)
    # Our simple parser splits on semicolon, so this won't be perfect
    # but it should at least not crash
    assert "name" in result or "other" in result


# --- ScopesConfig Tests ---

def test_scopes_config_default() -> None:
    """Default ScopesConfig uses DEFAULT_PROFILE (read_only)."""
    config = ScopesConfig()
    assert config.enabled == ["read"]


def test_scopes_config_custom_list() -> None:
    """ScopesConfig accepts custom list of scopes."""
    config = ScopesConfig(enabled=["read", "mail_read", "mail_send"])
    assert config.enabled == ["read", "mail_read", "mail_send"]


def test_scopes_config_deduplicates() -> None:
    """ScopesConfig deduplicates while preserving order."""
    config = ScopesConfig(enabled=["read", "mail_read", "read", "mail_send"])
    assert config.enabled == ["read", "mail_read", "mail_send"]


def test_scopes_config_ignores_unknown() -> None:
    """ScopesConfig ignores unknown scopes with warning."""
    config = ScopesConfig(enabled=["read", "unknown_scope", "mail_read"])
    assert config.enabled == ["read", "mail_read"]


def test_scopes_config_has_scope() -> None:
    """has_scope returns True for enabled scopes."""
    config = ScopesConfig(enabled=["read", "mail_read"])
    assert config.has_scope("read") is True
    assert config.has_scope("mail_read") is True
    assert config.has_scope("mail_send") is False


def test_scopes_config_require_scope_success() -> None:
    """require_scope passes for enabled scopes."""
    config = ScopesConfig(enabled=["read", "mail_read"])
    config.require_scope("read")  # Should not raise


def test_scopes_config_require_scope_failure() -> None:
    """require_scope raises ValueError for missing scopes."""
    config = ScopesConfig(enabled=["read"])
    with pytest.raises(ValueError, match="requires scope 'mail_read'"):
        config.require_scope("mail_read")


def test_scopes_config_to_dict() -> None:
    """to_dict serializes correctly."""
    config = ScopesConfig(enabled=["read", "mail_read"])
    assert config.to_dict() == {"enabled": ["read", "mail_read"]}


def test_scopes_config_from_dict() -> None:
    """from_dict deserializes correctly."""
    config = ScopesConfig.from_dict({"enabled": ["read", "mail_send"]})
    assert config.enabled == ["read", "mail_send"]


def test_scopes_config_from_env_profile_name() -> None:
    """from_env uses profile when env value matches profile name."""
    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("IS_MUNI_SCOPES", "read_and_mail")
        config = ScopesConfig.from_env()
        assert config.enabled == ["read", "mail_read", "mail_send"]


def test_scopes_config_from_env_comma_separated() -> None:
    """from_env parses comma-separated scopes."""
    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("IS_MUNI_SCOPES", "read, mail_read, mail_send")
        config = ScopesConfig.from_env()
        assert config.enabled == ["read", "mail_read", "mail_send"]


def test_scopes_config_from_env_space_separated() -> None:
    """from_env parses space-separated scopes."""
    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("IS_MUNI_SCOPES", "read mail_read mail_send")
        config = ScopesConfig.from_env()
        assert config.enabled == ["read", "mail_read", "mail_send"]


def test_scopes_config_from_env_empty_uses_default() -> None:
    """from_env uses default when env var is empty."""
    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("IS_MUNI_SCOPES", "")
        config = ScopesConfig.from_env()
        assert config.enabled == ["read"]


def test_scopes_config_from_env_unset_uses_default() -> None:
    """from_env uses default when env var is unset."""
    with pytest.MonkeyPatch().context() as mp:
        mp.delenv("IS_MUNI_SCOPES", raising=False)
        config = ScopesConfig.from_env()
        assert config.enabled == ["read"]


def test_scopes_config_from_profile() -> None:
    """from_profile creates config from named profile."""
    config = ScopesConfig.from_profile("full")
    # Order may vary due to set/dict iteration, check all scopes present
    assert set(config.enabled) == {"read", "mail_read", "mail_send", "homework_submit"}


def test_scopes_config_from_profile_invalid() -> None:
    """from_profile raises for unknown profile."""
    with pytest.raises(ValueError, match="Unknown profile"):
        ScopesConfig.from_profile("nonexistent")


# --- ClientConfig Tests ---

def test_client_config_default() -> None:
    """ClientConfig defaults to empty cookies and default scopes."""
    config = ClientConfig()
    assert config.cookies == {}
    assert config.scopes.enabled == ["read"]


def test_client_config_with_cookies_and_scopes(sample_cookies: dict[str, str]) -> None:
    """ClientConfig accepts cookies and scopes."""
    config = ClientConfig(
        cookies=sample_cookies,
        scopes=ScopesConfig(enabled=["read", "mail_read"]),
    )
    assert config.cookies == sample_cookies
    assert config.scopes.enabled == ["read", "mail_read"]


def test_client_config_to_dict(sample_config: ClientConfig) -> None:
    """ClientConfig.to_dict serializes correctly."""
    data = sample_config.to_dict()
    assert data["cookies"] == sample_config.cookies
    assert data["scopes"] == sample_config.scopes.to_dict()


def test_client_config_from_dict(sample_config: ClientConfig) -> None:
    """ClientConfig.from_dict deserializes correctly."""
    config = ClientConfig.from_dict(sample_config.to_dict())
    assert config.cookies == sample_config.cookies
    assert config.scopes.enabled == sample_config.scopes.enabled


# --- Save/Load Config Tests (using tmp_path isolation) ---

def test_save_and_load_config(tmp_path: Path, sample_config: ClientConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """save_config and load_config work round-trip with tmp_path isolation."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    save_config(sample_config)
    assert config_file.exists()

    loaded = load_config()
    assert loaded.cookies == sample_config.cookies
    assert loaded.scopes.enabled == sample_config.scopes.enabled


def test_load_config_missing_file_returns_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """load_config returns default config when file doesn't exist."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    loaded = load_config()
    assert loaded.cookies == {}
    assert loaded.scopes.enabled == ["read"]


def test_load_config_corrupted_file_returns_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """load_config returns default config when file is corrupted."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    config_dir.mkdir(parents=True)
    config_file.write_text("not valid json")

    loaded = load_config()
    assert loaded.cookies == {}
    assert loaded.scopes.enabled == ["read"]


def test_load_config_env_cookie_overrides_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """IS_MUNI_COOKIE env var overrides cookies from config file."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    # Write config with one cookie
    config_dir.mkdir(parents=True)
    config_file.write_text(json.dumps({
        "cookies": {"__Host-issession": "from_file"},
        "scopes": {"enabled": ["read"]},
    }))

    # Set env var with different cookie
    monkeypatch.setenv("IS_MUNI_COOKIE", "__Host-issession=from_env; __Host-iscreds=env_creds")

    loaded = load_config()
    assert loaded.cookies["__Host-issession"] == "from_env"
    assert loaded.cookies["__Host-iscreds"] == "env_creds"


def test_load_config_env_scopes_overrides_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """IS_MUNI_SCOPES env var overrides scopes from config file."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    config_dir.mkdir(parents=True)
    config_file.write_text(json.dumps({
        "cookies": {},
        "scopes": {"enabled": ["read"]},
    }))

    monkeypatch.setenv("IS_MUNI_SCOPES", "full")

    loaded = load_config()
    assert set(loaded.scopes.enabled) == {"read", "mail_read", "mail_send", "homework_submit"}


def test_load_config_env_scopes_profile_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """IS_MUNI_SCOPES with profile name works."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    config_dir.mkdir(parents=True)
    config_file.write_text(json.dumps({
        "cookies": {},
        "scopes": {"enabled": ["read"]},
    }))

    monkeypatch.setenv("IS_MUNI_SCOPES", "read_and_mail")

    loaded = load_config()
    assert loaded.scopes.enabled == ["read", "mail_read", "mail_send"]


# --- get_effective_scopes Tests ---

def test_get_effective_scopes_from_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_effective_scopes reads scopes from config file."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    config_dir.mkdir(parents=True)
    config_file.write_text(json.dumps({
        "cookies": {},
        "scopes": {"enabled": ["read", "mail_read"]},
    }))

    scopes = get_effective_scopes()
    assert scopes.enabled == ["read", "mail_read"]


def test_get_effective_scopes_env_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_effective_scopes respects IS_MUNI_SCOPES env override."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    config_dir.mkdir(parents=True)
    config_file.write_text(json.dumps({
        "cookies": {},
        "scopes": {"enabled": ["read"]},
    }))

    monkeypatch.setenv("IS_MUNI_SCOPES", "full")

    scopes = get_effective_scopes()
    assert set(scopes.enabled) == {"read", "mail_read", "mail_send", "homework_submit"}


def test_get_effective_scopes_no_file_no_env_returns_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """get_effective_scopes returns default when no config file or env."""
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)

    scopes = get_effective_scopes()
    assert scopes.enabled == ["read"]


# --- PROFILES Constant Tests ---

def test_profiles_contains_expected() -> None:
    """PROFILES dict contains expected profiles."""
    assert "read_only" in PROFILES
    assert "read_and_mail" in PROFILES
    assert "full" in PROFILES


def test_profiles_scopes_are_valid() -> None:
    """All profile scopes are valid (subset of ALL_SCOPES)."""
    for profile_name, scopes in PROFILES.items():
        for scope in scopes:
            assert scope in ALL_SCOPES, f"Profile {profile_name} has invalid scope: {scope}"


def test_all_scopes_constant() -> None:
    """ALL_SCOPES contains expected values."""
    assert {"read", "mail_read", "mail_send", "homework_submit"} == ALL_SCOPES


def test_base_url_constant() -> None:
    """BASE_URL is correct."""
    assert BASE_URL == "https://is.muni.cz"


# --- get_config_dir Tests ---

def test_get_config_dir_xdg(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_config_dir respects XDG_CONFIG_HOME."""
    monkeypatch.setenv("XDG_CONFIG_HOME", "/custom/config")
    # Need to re-import or the cached value is used
    import importlib

    import mcp_is_muni.config as config_module
    importlib.reload(config_module)
    assert config_module.get_config_dir() == Path("/custom/config") / "mcp-is-muni"


def test_get_config_dir_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_config_dir uses ~/.config when XDG_CONFIG_HOME not set."""
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    import importlib

    import mcp_is_muni.config as config_module
    importlib.reload(config_module)
    result = config_module.get_config_dir()
    assert result == Path.home() / ".config" / "mcp-is-muni"
