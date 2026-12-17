"""Sandbox subsystem: static validation, subprocess backend, manager, docker fallback."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from sandbox.base import SandboxLimits
from sandbox.docker_backend import DockerSandbox
from sandbox.manager import SandboxManager
from sandbox.subprocess_backend import SubprocessSandbox
from sandbox.validator import validate_source

# ---------------------------------------------------------------------------
# static validation
# ---------------------------------------------------------------------------
PY = sys.executable


def test_valid_source_passes():
    report = validate_source("import json\nimport math\nprint(math.pi)", ["json", "math"])
    assert report.ok
    assert report.imports == ["json", "math"]
    assert report.to_dict()["issues"] == []


def test_forbidden_module_rejected():
    report = validate_source("import os\nprint(1)", ["os"])
    assert not report.ok
    issue = report.issues[0]
    assert issue.code == "forbidden_import"
    assert "os" in issue.message


def test_import_not_allowlisted():
    report = validate_source("import pandas as pd", ["json"])
    assert not report.ok
    assert report.issues[0].code == "import_not_allowlisted"


def test_from_import_checks_module():
    report = validate_source("from subprocess import run", ["json"])
    assert not report.ok
    assert report.issues[0].code == "forbidden_import"


def test_forbidden_calls():
    for source in ("eval('1')", "exec('x=1')", "getattr(object(), 'x')", "__import__('os')"):
        report = validate_source(source, ["json"])
        assert not report.ok, source
        assert any(i.code == "forbidden_call" for i in report.issues), source


def test_dunder_attribute_access_rejected():
    report = validate_source("x = (1).__class__", ["json"])
    assert not report.ok
    assert report.issues[0].code == "dunder_access"


def test_syntax_error_reported():
    report = validate_source("def broken(:", ["json"])
    assert not report.ok
    assert report.issues[0].code == "syntax_error"
    assert report.issues[0].line is not None


def test_oversized_source_rejected():
    report = validate_source("x = 1\n" * 40_000, ["json"])
    assert not report.ok
    assert report.issues[0].code == "too_large"


def test_normal_attribute_access_allowed():
    report = validate_source("import json\ndata = {}\nprint(json.dumps(data))", ["json"])
    assert report.ok


# ---------------------------------------------------------------------------
# subprocess backend
# ---------------------------------------------------------------------------
@pytest.fixture()
def backend() -> SubprocessSandbox:
    return SubprocessSandbox()


def test_backend_available(backend):
    ok, reason = backend.available()
    assert ok is True
    assert reason


def test_backend_runs_command(backend, tmp_path):
    result = backend.run([PY, "-c", "print('hello sandbox')"], tmp_path)
    assert result.status == "completed"
    assert result.exit_code == 0
    assert result.stdout.strip() == "hello sandbox"
    assert result.backend == "subprocess"
    assert result.wall_time_s >= 0
    assert result.cpu_time_s is not None
    assert result.peak_memory_mb is not None
    assert result.workdir == str(tmp_path.resolve())


def test_backend_scrubs_environment(backend, tmp_path):
    code = (
        "import os\n"
        "print(os.environ.get('LD_PRELOAD', '<unset>'))\n"
        "print(os.environ.get('CUSTOM_VAR', '<unset>'))\n"
        "print(os.environ.get('HOME'))\n"
    )
    result = backend.run(
        [PY, "-c", code],
        tmp_path,
        env={"LD_PRELOAD": "/evil.so", "CUSTOM_VAR": "yes"},
    )
    lines = result.stdout.strip().splitlines()
    assert lines == ["<unset>", "yes", str(tmp_path.resolve())]


def test_backend_reports_nonzero_exit(backend, tmp_path):
    result = backend.run([PY, "-c", "raise SystemExit(3)"], tmp_path)
    assert result.status == "failed"
    assert result.exit_code == 3


def test_backend_enforces_wall_timeout(backend, tmp_path):
    limits = SandboxLimits(wall_timeout_s=1)
    result = backend.run([PY, "-c", "import time; time.sleep(5)"], tmp_path, limits=limits)
    assert result.status == "timeout"
    assert result.error


def test_backend_truncates_huge_output(backend, tmp_path):
    result = backend.run([PY, "-c", "print('x' * 2_000_000)"], tmp_path)
    assert result.status == "completed"
    assert result.stdout.endswith("...[truncated]")
    assert len(result.stdout.encode()) < 1_100_000


# ---------------------------------------------------------------------------
# manager
# ---------------------------------------------------------------------------
def test_manager_runs_valid_python(manager, tmp_path):
    execution = manager.run_python(
        "import json\nprint(json.dumps({'answer': 42}))", tmp_path / "work"
    )
    assert execution.status == "completed"
    assert execution.validation.ok
    assert len(execution.source_hash) == 64
    assert execution.result.stdout.strip() == '{"answer": 42}'
    assert Path(execution.stdout_path).read_text() == execution.result.stdout
    assert Path(execution.stderr_path).exists()
    assert execution.to_dict()["metadata"]["backend"] == "subprocess"


def test_manager_rejects_unsafe_python(manager, tmp_path):
    execution = manager.run_python("import os\nos.system('echo pwned')", tmp_path / "work")
    assert execution.status == "rejected"
    assert execution.result is None
    assert not execution.validation.ok
    codes = {i.code for i in execution.validation.issues}
    assert "forbidden_import" in codes
    assert execution.to_dict()["metadata"]["reason"] == "static validation failed"


def test_manager_writes_auxiliary_files(manager, tmp_path):
    execution = manager.run_python(
        "from pathlib import Path\nprint(Path('data/input.txt').read_text())",
        tmp_path / "work",
        files={"data/input.txt": "payload", "blob.bin": b"\x00\x01"},
    )
    assert execution.status == "completed"
    assert execution.result.stdout.strip() == "payload"
    assert (tmp_path / "work" / "blob.bin").read_bytes() == b"\x00\x01"


def test_manager_rejects_file_escape(manager, tmp_path):
    with pytest.raises(ValueError, match="escapes the experiment workdir"):
        manager.run_python("print(1)", tmp_path / "work", files={"../escape.txt": "x"})


def test_manager_limits_follow_settings(manager, settings):
    limits = manager.limits()
    assert limits.wall_timeout_s == settings.sandbox.timeout_seconds
    assert limits.memory_mb == settings.sandbox.max_memory_mb
    assert limits.allow_network == settings.sandbox.allow_network


@pytest.fixture()
def manager(settings) -> SandboxManager:
    from tests.conftest import PROJECT_ROOT

    return SandboxManager(settings, PROJECT_ROOT)


# ---------------------------------------------------------------------------
# docker backend
# ---------------------------------------------------------------------------
def test_docker_available_returns_tuple():
    ok, reason = DockerSandbox().available()
    assert isinstance(ok, bool)
    assert isinstance(reason, str)


def test_docker_run_when_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(DockerSandbox, "available", lambda self: (False, "no daemon"))
    result = DockerSandbox().run([PY, "-c", "print(1)"], tmp_path)
    assert result.status == "failed"
    assert result.error == "no daemon"
    assert result.backend == "docker"


def test_manager_falls_back_to_subprocess_when_docker_unavailable(monkeypatch, settings, tmp_path):
    from tests.conftest import PROJECT_ROOT

    monkeypatch.setattr(DockerSandbox, "available", lambda self: (False, "no daemon"))
    settings.sandbox.backend = "docker"
    manager = SandboxManager(settings, PROJECT_ROOT)
    backend, note = manager._backend()
    assert backend.name == "subprocess"
    assert "fell back" in note
    assert "no daemon" in note
