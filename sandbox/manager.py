"""Sandbox manager: validation -> isolated workdir -> backend execution -> logs."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from configs import Settings
from research.artifacts import sha256_bytes
from sandbox.base import SandboxBackend, SandboxLimits, SandboxResult
from sandbox.docker_backend import DockerSandbox
from sandbox.subprocess_backend import SubprocessSandbox
from sandbox.validator import ValidationReport, validate_source


@dataclass
class SandboxExecution:
    status: str
    source_hash: str
    workdir: str
    validation: ValidationReport
    result: SandboxResult | None = None
    stdout_path: str | None = None
    stderr_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source_hash": self.source_hash,
            "workdir": self.workdir,
            "validation": self.validation.to_dict(),
            "result": {
                "status": self.result.status if self.result else None,
                "exit_code": self.result.exit_code if self.result else None,
                "wall_time_s": self.result.wall_time_s if self.result else None,
                "cpu_time_s": self.result.cpu_time_s if self.result else None,
                "peak_memory_mb": self.result.peak_memory_mb if self.result else None,
                "backend": self.result.backend if self.result else None,
                "error": self.result.error if self.result else None,
            }
            if self.result
            else None,
            "stdout_path": self.stdout_path,
            "stderr_path": self.stderr_path,
            "metadata": self.metadata,
        }


class SandboxManager:
    def __init__(self, settings: Settings, project_root: Path) -> None:
        self.settings = settings
        self.project_root = project_root

    def _backend(self) -> tuple[SandboxBackend, str]:
        configured = self.settings.sandbox.backend
        docker = DockerSandbox(
            image=self.settings.sandbox.docker_image, project_root=self.project_root
        )
        if configured == "docker":
            ok, reason = docker.available()
            if ok:
                return docker, reason
            sub = SubprocessSandbox()
            return sub, f"docker unavailable ({reason}); fell back to subprocess backend"
        return SubprocessSandbox(), "subprocess backend (host user privileges)"

    def limits(self) -> SandboxLimits:
        sb = self.settings.sandbox
        return SandboxLimits(
            wall_timeout_s=sb.timeout_seconds,
            cpu_seconds=sb.max_cpu_seconds,
            memory_mb=sb.max_memory_mb,
            max_processes=sb.max_processes,
            max_file_size_mb=sb.max_file_size_mb,
            allow_network=sb.allow_network,
        )

    def run_python(
        self,
        source: str,
        workdir: Path,
        *,
        files: dict[str, str | bytes] | None = None,
        script_name: str = "experiment.py",
        extra_env: dict[str, str] | None = None,
        purpose: str = "",
    ) -> SandboxExecution:
        allowed = self.settings.sandbox.allowed_imports
        report = validate_source(source, allowed)
        workdir = Path(workdir).resolve()
        workdir.mkdir(parents=True, exist_ok=True)
        source_hash = sha256_bytes(source.encode("utf-8"))
        script_path = workdir / script_name
        script_path.write_text(source, encoding="utf-8")
        for name, content in (files or {}).items():
            target = (workdir / name).resolve()
            if not str(target).startswith(str(workdir)):
                raise ValueError(f"file '{name}' escapes the experiment workdir")
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")

        if not report.ok:
            return SandboxExecution(
                status="rejected",
                source_hash=source_hash,
                workdir=str(workdir),
                validation=report,
                metadata={"purpose": purpose, "reason": "static validation failed"},
            )

        backend, backend_note = self._backend()
        env = {
            "PYTHONPATH": str(self.project_root),
            "PYTHONUNBUFFERED": "1",
            **(extra_env or {}),
        }
        command = [sys.executable, script_name]
        result = backend.run(command, workdir, env=env, limits=self.limits())

        stdout_path = workdir / "stdout.log"
        stderr_path = workdir / "stderr.log"
        stdout_path.write_text(result.stdout, encoding="utf-8")
        stderr_path.write_text(result.stderr, encoding="utf-8")
        return SandboxExecution(
            status=result.status,
            source_hash=source_hash,
            workdir=str(workdir),
            validation=report,
            result=result,
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            metadata={
                "purpose": purpose,
                "backend_note": backend_note,
                "backend": result.backend,
                "limits": {
                    "wall_timeout_s": self.limits().wall_timeout_s,
                    "cpu_seconds": self.limits().cpu_seconds,
                    "memory_mb": self.limits().memory_mb,
                },
            },
        )
