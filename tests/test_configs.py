"""Configuration loading: defaults, YAML profiles, env overrides, secret hygiene."""

from __future__ import annotations

import pytest

from configs import get_settings
from configs.settings import Settings


def test_builtin_defaults(monkeypatch):
    monkeypatch.delenv("NEXUS_PROFILE", raising=False)
    settings = get_settings()
    assert settings.app_name == "NEXUS LAB"
    assert settings.profile == "default"
    assert settings.models.mode == "mock"
    assert settings.sandbox.backend == "subprocess"
    assert settings.database_url.endswith("nexus_lab.db")
    assert settings.api_port == 8000


def test_yaml_profile_is_loaded(monkeypatch, tmp_path):
    profile = tmp_path / "custom.yaml"
    profile.write_text(
        "environment: staging\n"
        "models:\n"
        "  mode: local\n"
        "  fallback_chain: [ollama]\n"
        "research:\n"
        "  demo_episodes: 7\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("NEXUS_CONFIG_FILE", str(profile))
    monkeypatch.setenv("NEXUS_PROFILE", "custom")
    settings = get_settings()
    assert settings.profile == "custom"
    assert settings.environment == "staging"
    assert settings.models.mode == "local"
    assert settings.models.fallback_chain == ["ollama"]
    assert settings.research.demo_episodes == 7
    # untouched nested defaults survive merging
    assert settings.research.demo_seeds == [11, 23, 37]


def test_missing_yaml_profile_falls_back_to_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_CONFIG_FILE", str(tmp_path / "does-not-exist.yaml"))
    settings = get_settings()
    assert settings.models.mode == "mock"


def test_environment_variable_overrides(monkeypatch, tmp_path):
    # no YAML profile: init kwargs from a profile outrank environment variables
    monkeypatch.setenv("NEXUS_CONFIG_FILE", str(tmp_path / "none.yaml"))
    monkeypatch.setenv("NEXUS_API_PORT", "9999")
    monkeypatch.setenv("NEXUS_MODELS__MODE", "hybrid")
    settings = get_settings()
    assert settings.api_port == 9999
    assert settings.models.mode == "hybrid"


def test_settings_are_cached(monkeypatch):
    first = get_settings()
    second = get_settings()
    assert first is second
    get_settings.cache_clear()
    assert get_settings() is not first


def test_safe_dump_strips_secrets():
    settings = Settings(
        api_key="server-secret",
        openai_api_key="sk-openai",
        anthropic_api_key="sk-anthropic",
        gemini_api_key="sk-gemini",
    )
    dumped = settings.safe_dump()
    for key in ("api_key", "openai_api_key", "anthropic_api_key", "gemini_api_key"):
        assert key not in dumped
    assert dumped["app_name"] == "NEXUS LAB"


def test_unknown_environment_variables_are_ignored(monkeypatch):
    monkeypatch.setenv("NEXUS_TOTALLY_UNKNOWN_SETTING", "x")
    settings = get_settings()
    assert not hasattr(settings, "totally_unknown_setting")


@pytest.mark.parametrize("profile", ["default", "production"])
def test_shipped_profiles_parse(profile):
    from configs.settings import _load_yaml_profile

    data = _load_yaml_profile(profile)
    assert isinstance(data, dict)
    assert data  # both shipped profiles have content
    Settings(profile=profile, **data)
