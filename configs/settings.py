"""Application settings with YAML profile support.

Never stores API keys in source code: secrets come from the environment only.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class SandboxSettings(BaseModel):
    backend: str = "subprocess"  # subprocess | docker
    timeout_seconds: int = 300
    max_memory_mb: int = 2048
    max_cpu_seconds: int = 240
    max_processes: int = 64
    max_file_size_mb: int = 64
    allow_network: bool = False
    docker_image: str = "python:3.12-slim"
    allowed_imports: list[str] = Field(
        default_factory=lambda: [
            "json",
            "math",
            "random",
            "statistics",
            "time",
            "pathlib",
            "dataclasses",
            "typing",
            "collections",
            "itertools",
            "numpy",
            "experiments",
            "research",
        ]
    )


class ModelSettings(BaseModel):
    mode: str = "mock"  # mock | local | cloud | hybrid
    default_provider: str = "mock"
    fallback_chain: list[str] = Field(default_factory=lambda: ["mock"])
    temperature: float = 0.2
    max_tokens: int = 2048
    timeout_seconds: int = 60
    max_retries: int = 2
    cache_enabled: bool = True
    token_budget_per_session: int = 200_000
    cost_budget_usd_per_session: float = 5.0
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_model: str = "claude-3-5-haiku-latest"
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    gemini_model: str = "gemini-1.5-flash"


class ResearchSettings(BaseModel):
    max_iterations: int = 6
    max_runtime_seconds: int = 3600
    budget_usd: float = 5.0
    require_experiment_approval: bool = True
    require_publication_approval: bool = True
    replication_enabled: bool = True
    demo_seeds: list[int] = Field(default_factory=lambda: [11, 23, 37])
    smoke_seeds: list[int] = Field(default_factory=lambda: [11, 23])
    demo_episodes: int = 120
    smoke_episodes: int = 40
    max_concurrent_experiments: int = 1


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NEXUS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app_name: str = "NEXUS LAB"
    environment: str = "development"
    profile: str = "default"

    database_url: str = f"sqlite:///{PROJECT_ROOT / 'nexus_lab.db'}"
    artifacts_dir: str = str(PROJECT_ROOT / "artifacts")
    frontend_dist: str = str(PROJECT_ROOT / "frontend" / "dist")

    # API
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_key: str | None = None  # when set, Bearer auth is required
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    rate_limit_per_minute: int = 240

    # Nested configuration
    sandbox: SandboxSettings = Field(default_factory=SandboxSettings)
    models: ModelSettings = Field(default_factory=ModelSettings)
    research: ResearchSettings = Field(default_factory=ResearchSettings)

    # Secrets: environment only, never serialized to the frontend.
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None

    def safe_dump(self) -> dict[str, Any]:
        """Settings that are safe to expose through the API (no secrets)."""
        data = self.model_dump()
        for key in ("openai_api_key", "anthropic_api_key", "gemini_api_key", "api_key"):
            data.pop(key, None)
        return data


def _load_yaml_profile(profile: str) -> dict[str, Any]:
    path = Path(os.environ.get("NEXUS_CONFIG_FILE", PROJECT_ROOT / "configs" / f"{profile}.yaml"))
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@lru_cache
def get_settings() -> Settings:
    profile = os.environ.get("NEXUS_PROFILE", "default")
    overrides = _load_yaml_profile(profile)
    return Settings(profile=profile, **overrides)
