"""Command line interface: commands, JSON output and exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nexus.cli import main


@pytest.fixture()
def cli_env(monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_DATABASE_URL", f"sqlite:///{tmp_path / 'cli.db'}")
    monkeypatch.setenv("NEXUS_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("NEXUS_CONFIG_FILE", str(tmp_path / "none.yaml"))
    return tmp_path


def _json(capsys):
    return json.loads(capsys.readouterr().out)


def test_agents_command(cli_env, capsys):
    assert main(["agents"]) == 0
    agents = _json(capsys)
    assert len(agents) == 15
    assert {a["agent_id"] for a in agents} >= {"PI", "SAFETY", "REPORT"}


def test_init_db_command(cli_env, capsys):
    assert main(["init-db"]) == 0
    out = _json(capsys)
    assert out["status"] == "initialized"
    assert Path(cli_env / "cli.db").exists()


def test_research_run_status_and_resume(cli_env, capsys):
    assert main(
        ["research", "run", "--objective", "Study RL robustness", "--max-steps", "2"]
    ) == 0
    out = _json(capsys)
    session_id = out["session"]["id"]
    assert out["report"]["status"] == "paused"
    assert out["report"]["steps"] == 2

    assert main(["status", "--session-id", session_id]) == 0
    status = _json(capsys)
    assert status["current_state"] == "LITERATURE_REVIEW"
    assert status["agent_tasks"] == 2
    assert status["checkpoint_keys"]

    assert main(
        ["research", "resume", "--session-id", session_id, "--max-steps", "1"]
    ) == 0
    resumed = _json(capsys)
    assert resumed["report"]["current_state"] == "GAP_DISCOVERY"


def test_controls_and_approvals(cli_env, capsys):
    assert main(["controls", "status"]) == 0
    assert _json(capsys) == {"emergency_stop": False}

    assert main(["controls", "stop", "--reason", "drill"]) == 0
    assert _json(capsys) == {"emergency_stop": True}

    assert main(["research", "run", "--objective", "Study RL", "--max-steps", "1"]) == 0
    out = _json(capsys)
    assert out["report"]["status"] == "paused"
    assert "emergency" in out["report"]["reason"]

    assert main(["controls", "clear"]) == 0
    assert _json(capsys) == {"emergency_stop": False}

    assert main(["approvals", "list"]) == 0
    assert _json(capsys) == []


def test_approval_decide_through_cli(cli_env, capsys):
    assert main(
        ["research", "run", "--objective", "Study RL robustness", "--max-steps", "6"]
    ) == 0
    session_id = _json(capsys)["session"]["id"]
    # next run reaches the approval gate and pauses
    assert main(["research", "resume", "--session-id", session_id]) == 0
    _json(capsys)

    assert main(["approvals", "list", "--status", "pending"]) == 0
    approvals = _json(capsys)
    assert len(approvals) == 1
    approval_id = approvals[0]["id"]

    assert main(
        ["approvals", "decide", approval_id, "--approve", "--by", "human:test", "--note", "ok"]
    ) == 0
    assert _json(capsys)["status"] == "approved"

    assert main(
        ["research", "resume", "--session-id", session_id, "--max-steps", "1"]
    ) == 0
    resumed = _json(capsys)
    assert resumed["report"]["current_state"] == "CODE_GENERATION"


def test_approval_errors_through_cli(cli_env, capsys):
    assert main(["init-db"]) == 0
    capsys.readouterr()
    assert main(["approvals", "decide", "missing", "--approve"]) == 1
    assert "unknown approval request" in _json(capsys)["error"]


def test_status_unknown_session(cli_env, capsys):
    assert main(["init-db"]) == 0
    capsys.readouterr()
    assert main(["status", "--session-id", "nope"]) == 1
    assert "unknown session" in _json(capsys)["error"]


def test_invalid_arguments():
    with pytest.raises(SystemExit) as excinfo:
        main(["research"])
    assert excinfo.value.code == 2


def test_serve_help(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["serve", "--help"])
    assert excinfo.value.code == 0
    assert "usage: nexus serve" in capsys.readouterr().out
