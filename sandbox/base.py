"""Sandbox backend interface and shared types."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SandboxLimits:
    wall_timeout_s: int = 300
    cpu_seconds: int = 240
    memory_mb: int = 2048
    max_processes: int = 64
    max_file_size_mb: int = 64
    allow_network: bool = False
    enforce_memory_rlimit: bool = True


@dataclass
class SandboxResult:
    status: str  # completed | failed | timeout | rejected
    backend: str
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    wall_time_s: float = 0.0
    cpu_time_s: float | None = None
    peak_memory_mb: float | None = None
    workdir: str = ""
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class SandboxBackend(abc.ABC):
    name: str = "base"

    @abc.abstractmethod
    def available(self) -> tuple[bool, str]:
        """Return (available, reason)."""

    @abc.abstractmethod
    def run(
        self,
        command: list[str],
        workdir: Path,
        *,
        env: dict[str, str] | None = None,
        limits: SandboxLimits | None = None,
    ) -> SandboxResult: ...
