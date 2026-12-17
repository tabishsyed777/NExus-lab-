"""Meta-learning agent: workflow analysis and candidate policy proposals."""

from __future__ import annotations

import pytest

from agents.meta import MetaLearningAgent
from agents.protocol import TaskEnvelope
from database.models import AgentTask, OptimizationPolicy


def _task(task_type: str = "analyze_workflow") -> TaskEnvelope:
    return TaskEnvelope(session_id="s", task_type=task_type, assigned_to="META", objective="o")


def _add_task(db, session_row, agent_id: str, status: str = "completed", duration: float = 1.0) -> None:
    db.add(
        AgentTask(
            session_id=session_row.id,
            agent_id=agent_id,
            task_type="t",
            status=status,
            duration_s=duration,
        )
    )
    db.flush()


def test_empty_history_produces_no_change_proposal(make_ctx, db):
    result = MetaLearningAgent().execute(_task(), make_ctx())
    proposals = result.payload["proposals"]
    assert len(proposals) == 1
    assert "No workflow change" in proposals[0]["proposal"]
    assert len(result.payload["candidate_policy_ids"]) == 1
    assert db.query(OptimizationPolicy).count() == 1
    assert db.query(OptimizationPolicy).one().status == "candidate"


def test_slow_and_flaky_agents_get_proposals(make_ctx, db, session_row):
    for duration in (10.0, 12.0, 8.0):
        _add_task(db, session_row, "PI", status="completed", duration=duration)
    _add_task(db, session_row, "PI", status="failed", duration=10.0)
    _add_task(db, session_row, "CODEGEN", status="completed", duration=0.5)

    result = MetaLearningAgent().execute(_task(), make_ctx())
    proposals = result.payload["proposals"]
    texts = [p["proposal"] for p in proposals]
    assert any("Cap PI" in t for t in texts)
    assert any("retry/dead-letter" in t and "PI" in t for t in texts)
    assert result.payload["agent_performance"]["PI"]["tasks"] == 4
    assert result.payload["agent_performance"]["PI"]["failure_rate"] == 0.25
    assert len(result.payload["candidate_policy_ids"]) == len(proposals)
    policies = db.query(OptimizationPolicy).all()
    assert len(policies) == len(proposals)
    assert all(p.status == "candidate" for p in policies)
    assert "human approval" in result.payload["promotion_rule"]


def test_meta_agent_never_mutates_production_state(make_ctx, db):
    result = MetaLearningAgent().execute(_task(), make_ctx())
    assert result.decision_summary.startswith("Proposals stored as candidates only")
    assert db.query(OptimizationPolicy).filter(OptimizationPolicy.status != "candidate").count() == 0


def test_meta_agent_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="META does not handle"):
        MetaLearningAgent().execute(_task("critical_review"), make_ctx())
