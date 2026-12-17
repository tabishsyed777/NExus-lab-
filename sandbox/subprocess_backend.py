"""Subprocess sandbox backend.

Provides resource limits (CPU, memory, file size, open files), a scrubbed
environment, an isolated working directory and wall-clock timeouts.

Known limitations (documented in SECURITY.md): the subprocess backend runs as
the current (non-root) user and cannot guarantee network isolation on macOS;
the Docker backend provides stronger isolation when a daemon is available.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from sandbox.base import SandboxBackend, SandboxLimits, SandboxResult

MAX_CAPTURE_BYTES = 1_000_000


def _preexec(limits: SandboxLimits) -> None:
    """Runs in the child process before exec."""
    import resource

    os.setsid()
    resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_seconds, limits.cpu_seconds + 5))
    resource.setrlimit(
        resource.RLIMIT_FSIZE,
        (limits.max_file_size_mb * 1024 * 1024, limits.max_file_size_mb * 1024 * 1024),
    )
    resource.setrlimit(resource.RLIMIT_NOFILE, (512, 512))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if limits.enforce_memory_rlimit:
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(
                resource.RLIMIT_AS,
                (limits.memory_mb * 1024 * 1024, limits.memory_mb * 1024 * 1024),
            )
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_NPROC, (limits.max_processes, limits.max_processes))


def _truncate(text: str) -> str:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= MAX_CAPTURE_BYTES:
        return text
    return encoded[:MAX_CAPTURE_BYTES].decode("utf-8", errors="ignore") + "\n...[truncated]"


class SubprocessSandbox(SandboxBackend):
    name = "subprocess"

    def available(self) -> tuple[bool, str]:
        return True, "always available"

    def run(
        self,
        command: list[str],
        workdir: Path,
        *,
        env: dict[str, str] | None = None,
        limits: SandboxLimits | None = None,
    ) -> SandboxResult:
        limits = limits or SandboxLimits()
        workdir = Path(workdir).resolve()
        workdir.mkdir(parents=True, exist_ok=True)
        tmp_dir = workdir / "tmp"
        tmp_dir.mkdir(exist_ok=True)

        # Scrubbed environment: never inherit the parent environment.
        clean_env = {
            "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(workdir),
            "TMPDIR": str(tmp_dir),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "TOKENIZERS_PARALLELISM": "false",
        }
        if env:
            for key, value in env.items():
                if key in ("LD_PRELOAD", "DYLD_INSERT_LIBRARIES"):
                    continue  # never allow loader injection
                clean_env[key] = value

        usage_before = self._rusage_children()
        started = time.perf_counter()
        proc = subprocess.Popen(
            command,
            cwd=workdir,
            env=clean_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            preexec_fn=lambda: _preexec(limits),
        )
        timed_out = False
        try:
            stdout, stderr = proc.communicate(timeout=limits.wall_timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                proc.kill()
            stdout, stderr = proc.communicate()
        wall = time.perf_counter() - started
        usage_after = self._rusage_children()
        cpu = (usage_after.ru_utime - usage_before.ru_utime) + (
            usage_after.ru_stime - usage_before.ru_stime
        )
        # ru_maxrss is a high-water mark across all children of this process.
        rss = usage_after.ru_maxrss
        peak_mb = rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024

        status = "timeout" if timed_out else ("completed" if proc.returncode == 0 else "failed")
        return SandboxResult(
            status=status,
            backend=self.name,
            exit_code=proc.returncode,
            stdout=_truncate(stdout or ""),
            stderr=_truncate(stderr or ""),
            wall_time_s=round(wall, 3),
            cpu_time_s=round(cpu, 3),
            peak_memory_mb=round(peak_mb, 1),
            workdir=str(workdir),
            error="wall-clock timeout exceeded" if timed_out else None,
            metadata={"memory_rlimit_enforced": limits.enforce_memory_rlimit},
        )

    @staticmethod
    def _rusage_children():
        import resource

        return resource.getrusage(resource.RUSAGE_CHILDREN)
