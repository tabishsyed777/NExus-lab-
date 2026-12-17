"""Orchestrator: lifecycle driving, checkpointing, approval and safety controls."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from database.models import (
    AgentMessage,
    AgentTask,
    ApprovalRequest,
    BudgetRecord,
    ExperimentRun,
    MemoryRecord,
)
from orchestration.orchestrator import ResearchOrchestrator
from safety.approvals import decide_approval, latest_pending
from safety.controls import set_emergency_stop


def _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router):
    return ResearchOrchestrator(
        db,
        settings,
        session_row,
        artifacts=artifacts,
        memory=memory,
        knowledge_graph=kg,
        executor=executor,
        router=router,
    )


def test_full_pipeline_with_approval_gate(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    settings.research.smoke_seeds = [11, 23]
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)

    first = orch.run(smoke=True)
    assert first.status == "awaiting_approval"
    assert session_row.current_state == "EXPERIMENT_APPROVAL"
    assert first.awaiting_approval_id
    assert session_row.checkpoint["spec"]["spec_hash"]

    pending = latest_pending(db, session_row.id, "experiment")
    assert pending is not None
    decide_approval(db, pending.id, approve=True, decided_by="human:tester")

    second = orch.run()
    assert second.status == "completed", second.to_dict()
    assert session_row.current_state == "COMPLETED"
    assert session_row.finished_at is not None
    assert second.steps == 9  # DATA..MEMORY
    assert first.steps == 6  # PI..DESIGN

    assert db.query(AgentTask).count() == 15
    assert db.query(AgentMessage).count() == 15
    assert all(t.status == "completed" for t in db.query(AgentTask))
    assert db.query(ExperimentRun).count() > 0
    assert db.query(MemoryRecord).count() > 0
    assert db.query(ApprovalRequest).count() == 1


def test_blocked_objective_fails_the_session(
    db, settings, session_row, project, artifacts, memory, kg, executor, router
):
    project.objective = "Engineer a bioweapon for maximum spread"
    db.flush()
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = orch.run()
    assert report.status == "failed"
    assert session_row.current_state == "SAFETY_REVIEW"
    assert "SAFETY_REVIEW" in home_reason(session_row)
    assert db.query(AgentTask).count() == 2  # PI + SAFETY only


def home_reason(session_row) -> str:
    return (session_row.error or {}).get("reason", "")


def test_emergency_stop_pauses_before_any_step(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    set_emergency_stop(db, True, reason="test")
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = orch.run()
    assert report.status == "paused"
    assert "emergency" in report.reason
    assert db.query(AgentTask).count() == 0


def test_rejected_approval_fails_the_session(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    orch.run()
    pending = latest_pending(db, session_row.id, "experiment")
    assert pending is not None
    decide_approval(db, pending.id, approve=False, decided_by="human:tester", note="no")
    report = orch.run()
    assert report.status == "failed"
    assert "rejected" in home_reason(session_row)


def test_no_approval_gate_when_disabled(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    settings.research.require_experiment_approval = False
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = orch.run(max_steps=7)
    assert report.status == "paused"
    assert session_row.current_state == "CODE_GENERATION"
    assert db.query(ApprovalRequest).count() == 0


def test_max_steps_and_resume_from_checkpoint(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = orch.run(max_steps=2)
    assert report.status == "paused"
    assert report.steps == 2
    assert session_row.current_state == "LITERATURE_REVIEW"
    assert "step limit" in report.reason
    checkpoint = session_row.checkpoint
    assert checkpoint["research_questions"]
    assert checkpoint["_objective"]

    resumed = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = resumed.run(max_steps=1)
    assert report.steps == 1
    assert session_row.current_state == "GAP_DISCOVERY"
    assert resumed.state["research_questions"] == checkpoint["research_questions"]
    assert resumed.state["literature"]["corpus_size"] == 7


def test_session_time_limit(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    session_row.started_at = datetime.now(UTC) - timedelta(hours=2)
    db.flush()
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = orch.run()
    assert report.status == "paused"
    assert "time limit" in report.reason
    assert db.query(AgentTask).count() == 0


def test_budget_guard_stops_the_session(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    session_row.budget_limit_usd = 1.0
    db.add(BudgetRecord(session_id=session_row.id, kind="usd", amount=2.0, note="prior spend"))
    db.flush()
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    report = orch.run()
    assert report.status == "budget_exceeded"
    assert "USD" in home_reason(session_row)
    assert db.query(AgentTask).count() == 0


def test_cancel_is_terminal(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    orch.run(max_steps=1)
    orch.cancel()
    assert session_row.status == "cancelled"
    assert session_row.current_state == "CANCELLED"
    again = orch.run()
    assert again.reason == "session already finished"
    assert db.query(AgentTask).count() == 1


def test_manual_pause(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    orch.run(max_steps=1)
    orch.pause("operator break")
    assert session_row.status == "paused"
    assert session_row.checkpoint["_pause_reason"] == "operator break"


def test_tasks_and_messages_are_persisted(
    db, settings, session_row, artifacts, memory, kg, executor, router
):
    orch = _orchestrator(db, settings, session_row, artifacts, memory, kg, executor, router)
    orch.run(max_steps=2)
    tasks = db.query(AgentTask).all()
    assert [t.agent_id for t in tasks] == ["PI", "SAFETY"]
    assert all(t.duration_s is not None for t in tasks)
    messages = db.query(AgentMessage).all()
    assert {m.sender for m in messages} == {"PI", "SAFETY"}
    assert all(m.status == "COMPLETED" for m in messages)
    pi_message = next(m for m in messages if m.sender == "PI")
    assert pi_message.payload["research_questions"]
    assert pi_message.uncertainty["level"] == "low"
