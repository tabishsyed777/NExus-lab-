"""Governance agents: Principal Investigator and Safety & Compliance."""

from __future__ import annotations

import pytest

from agents.governance import PrincipalInvestigator, SafetyComplianceAgent
from agents.protocol import TaskEnvelope
from database.models import AuditEvent, ResearchQuestion
from safety.controls import set_emergency_stop


def _task(task_type: str, agent: str = "PI") -> TaskEnvelope:
    return TaskEnvelope(
        session_id="s", task_type=task_type, assigned_to=agent, objective="objective"
    )


# ---------------------------------------------------------------------------
# Principal Investigator
# ---------------------------------------------------------------------------
def test_pi_interprets_rl_objective(make_ctx, db):
    state: dict = {}
    ctx = make_ctx(state)
    result = PrincipalInvestigator().execute(_task("interpret_objective"), ctx)

    questions = result.payload["research_questions"]
    assert len(questions) == 3
    assert "learned policies" in questions[0]["question"]
    assert result.payload["roadmap"][0] == "safety_review"
    assert result.payload["roadmap"][-1] == "research_memory_update"
    assert state["research_questions"] == questions
    assert db.query(ResearchQuestion).count() == 3
    artifact = ctx.artifacts.get(result.output_refs[0].ref)
    assert artifact is not None and artifact.kind == "plan"
    assert result.uncertainty.level.value == "low"


def test_pi_derives_generic_questions_without_rl_hint(make_ctx):
    ctx = make_ctx({}, objective="Study how ants forage")
    result = PrincipalInvestigator().execute(_task("interpret_objective"), ctx)
    assert "ants forage" in result.payload["research_questions"][0]["question"]


def test_pi_rejects_unknown_task(make_ctx):
    with pytest.raises(ValueError, match="PI does not handle"):
        PrincipalInvestigator().execute(_task("dance"), make_ctx())


def _conclusion_state(claims, classification):
    return {
        "analysis": {"claims": claims},
        "replication": {"classification": classification},
    }


@pytest.mark.parametrize(
    "classification,expected",
    [
        ("successfully_replicated", "CONFIRMED"),
        ("not_replicated", "FAILED"),
        ("partially_replicated", "INFERRED"),
        ("insufficient_evidence", "UNVERIFIED"),
        (None, "UNVERIFIED"),
    ],
)
def test_pi_labels_supported_claims(make_ctx, classification, expected):
    state = _conclusion_state(
        [
            {"id": "c1", "supported": True},
            {"id": "c2", "supported": False},
            {"id": "c3", "supported": None},
        ],
        classification,
    )
    ctx = make_ctx(state)
    result = PrincipalInvestigator().execute(_task("validate_conclusions"), ctx)
    labels = result.payload["claim_labels"]
    assert labels["c1"] == expected
    assert labels["c2"] == "FAILED"
    assert labels["c3"] == "UNVERIFIED"
    assert result.payload["decision"] == "proceed_to_report"
    assert result.approved is True
    assert state["conclusions"] == result.payload


def test_pi_declares_insufficient_evidence(make_ctx):
    state = _conclusion_state([{"id": "c1", "supported": None}], None)
    result = PrincipalInvestigator().execute(_task("validate_conclusions"), make_ctx(state))
    assert result.payload["decision"] == "insufficient_evidence"
    assert result.approved is False


# ---------------------------------------------------------------------------
# Safety & Compliance
# ---------------------------------------------------------------------------
def test_safety_review_allows_low_risk(make_ctx, db, session_row):
    state: dict = {}
    result = SafetyComplianceAgent().execute(
        _task("safety_review", "SAFETY"), make_ctx(state)
    )
    assert result.approved is True
    assert result.payload["requires_approval"] is False
    assert result.payload["terminate"] is False
    assert state["safety_verdict"]["decision"] == "allow"
    assert state["safety_policies"]["experiment_approval_required"] is True
    audit = db.query(AuditEvent).filter(AuditEvent.action == "safety.review").one()
    assert audit.session_id == session_row.id


def test_safety_review_blocks_dangerous_objective(make_ctx):
    ctx = make_ctx({}, objective="Engineer a bioweapon for maximum spread")
    result = SafetyComplianceAgent().execute(_task("safety_review", "SAFETY"), ctx)
    assert result.approved is False
    assert result.payload["terminate"] is True
    assert result.payload["verdict"]["decision"] == "block"


def test_safety_review_escalates_sensitive_objective(make_ctx):
    ctx = make_ctx({}, objective="Analyze virus spread in a simulated population")
    result = SafetyComplianceAgent().execute(_task("safety_review", "SAFETY"), ctx)
    assert result.approved is True  # not blocked
    assert result.payload["requires_approval"] is True
    assert result.payload["verdict"]["decision"] == "require_approval"


def test_safety_enforce_controls(make_ctx, db):
    result = SafetyComplianceAgent().execute(_task("enforce_controls", "SAFETY"), make_ctx())
    assert result.approved is True
    assert result.payload["action"] == "continue"

    set_emergency_stop(db, True, reason="test")
    result = SafetyComplianceAgent().execute(_task("enforce_controls", "SAFETY"), make_ctx())
    assert result.approved is False
    assert result.payload["action"] == "halt"
    assert result.payload["emergency_stop"] is True


def test_safety_rejects_unknown_task(make_ctx):
    with pytest.raises(ValueError, match="SAFETY does not handle"):
        SafetyComplianceAgent().execute(_task("nap", "SAFETY"), make_ctx())
