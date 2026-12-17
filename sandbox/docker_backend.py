"""Docker sandbox backend (stronger isolation when a daemon is available).

The container runs with no network, a read-only root filesystem, dropped
capabilities, no-new-privileges, a non-root user, and CPU/memory/PID limits.
Requires an image with the experiment dependencies installed (see Dockerfile).
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from sandbox.base import SandboxBackend, SandboxLimits, SandboxResult


class DockerSandbox(SandboxBackend):
    name = "docker"

    def __init__(
        self,
        image: str = "python:3.12-slim",
        project_root: Path | None = None,
    ) -> None:
        self.image = image
        self.project_root = project_root

    def available(self) -> tuple[bool, str]:
        if shutil.which("docker") is None:
            return False, "docker CLI not installed"
        try:
            proc = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=8,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return False, f"docker daemon unreachable: {exc}"
        if proc.returncode != 0:
            return False, f"docker daemon not running: {proc.stderr.strip()[:200]}"
        return True, f"docker {proc.stdout.strip()}"

    def run(
        self,
        command: list[str],
        workdir: Path,
        *,
        env: dict[str, str] | None = None,
        limits: SandboxLimits | None = None,
    ) -> SandboxResult:
        limits = limits or SandboxLimits()
        ok, reason = self.available()
        if not ok:
            return SandboxResult(status="failed", backend=self.name, error=reason)
        workdir = Path(workdir).resolve()
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none" if not limits.allow_network else "bridge",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "65534:65534",
            "-v",
            f"{workdir}:/workspace:rw",
            "-w",
            "/workspace",
            "--memory",
            f"{limits.memory_mb}m",
            "--cpus",
            "1",
            "--pids-limit",
            str(limits.max_processes),
            "--ulimit",
            f"fsize={limits.max_file_size_mb * 1024 * 1024}:"
            f"{limits.max_file_size_mb * 1024 * 1024}",
        ]
        if self.project_root is not None:
            docker_cmd += ["-v", f"{self.project_root}:/project:ro"]
        for key, value in (env or {}).items():
            docker_cmd += ["-e", f"{key}={value}"]
        docker_cmd += [self.image, *command]

        started = time.perf_counter()
        try:
            proc = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=limits.wall_timeout_s + 30,
            )
        except subprocess.TimeoutExpired as exc:
            return SandboxResult(
                status="timeout",
                backend=self.name,
                stdout=(exc.stdout or b"").decode("utf-8", "replace")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or ""),
                stderr="docker run timed out",
                wall_time_s=round(time.perf_counter() - started, 3),
                workdir=str(workdir),
                error="wall-clock timeout exceeded",
            )
        wall = time.perf_counter() - started
        status = "completed" if proc.returncode == 0 else "failed"
        return SandboxResult(
            status=status,
            backend=self.name,
            exit_code=proc.returncode,
            stdout=proc.stdout[-1_000_000:],
            stderr=proc.stderr[-1_000_000:],
            wall_time_s=round(wall, 3),
            workdir=str(workdir),
        )
