"""Discovery agents: literature review, gap discovery, hypotheses, design."""

from __future__ import annotations

import pytest

from agents.discovery import (
    ExperimentDesignAgent,
    GapDiscoveryAgent,
    HypothesisGenerationAgent,
    LiteratureReviewAgent,
)
from agents.protocol import TaskEnvelope
from database.models import Citation, ExperimentSpec, Hypothesis
from research.literature_sources import VerificationResult


def _task(task_type: str, agent: str) -> TaskEnvelope:
    return TaskEnvelope(session_id="s", task_type=task_type, assigned_to=agent, objective="o")


# ---------------------------------------------------------------------------
# literature review
# ---------------------------------------------------------------------------
def test_literature_review_offline_marks_unverified(make_ctx, db, session_row):
    state: dict = {}
    result = LiteratureReviewAgent().execute(_task("literature_review", "LITERATURE"), make_ctx(state))
    summary = result.payload["summary"]
    assert summary["corpus_size"] == 7
    assert summary["verified_count"] == 0
    assert summary["unverified_count"] == 7
    assert summary["domain"] == "reinforcement_learning"
    assert db.query(Citation).count() == 7
    assert all(row.verified is False for row in db.query(Citation))
    assert state["literature"] == summary
    assert len(state["citations"]) == 7


def test_literature_review_with_verifying_source(make_ctx):
    class FakeSources:
        def verify(self, candidate):
            return VerificationResult(True, "fake", "matched", {"title": candidate.title})

    state: dict = {}
    ctx = make_ctx(state, academic_sources=FakeSources())
    result = LiteratureReviewAgent().execute(_task("literature_review", "LITERATURE"), ctx)
    assert result.payload["summary"]["verified_count"] == 7
    assert all(c["verified"] for c in state["citations"])


def test_literature_review_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="LITERATURE does not handle"):
        LiteratureReviewAgent().execute(_task("gap_discovery", "LITERATURE"), make_ctx())


# ---------------------------------------------------------------------------
# gap discovery
# ---------------------------------------------------------------------------
def test_gap_discovery_ranks_candidates(make_ctx):
    state: dict = {}
    result = GapDiscoveryAgent().execute(_task("gap_discovery", "GAP"), make_ctx(state))
    candidates = result.payload["candidates"]
    assert len(candidates) == 3
    assert [c["rank"] for c in candidates] == [1, 2, 3]
    scores = [c["score"] for c in candidates]
    assert scores == sorted(scores, reverse=True)
    assert all(c["label"] == "ESTIMATE" for c in candidates)
    assert "not proof" in result.payload["disclaimer"]
    assert state["gaps"] == candidates


def test_gap_discovery_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="GAP does not handle"):
        GapDiscoveryAgent().execute(_task("literature_review", "GAP"), make_ctx())


# ---------------------------------------------------------------------------
# hypotheses
# ---------------------------------------------------------------------------
def _questions() -> list[dict]:
    return [{"id": f"q{i}", "question": f"Question {i}"} for i in range(3)]


def test_hypothesis_generation_persists_rows(make_ctx, db, session_row):
    state = {"research_questions": _questions()}
    result = HypothesisGenerationAgent().execute(
        _task("hypothesis_generation", "HYPOTHESIS"), make_ctx(state)
    )
    accepted = result.payload["accepted"]
    assert len(accepted) == 3
    assert result.payload["rejected"] == []
    assert db.query(Hypothesis).count() == 3
    for item in accepted:
        assert item["hypothesis_id"]
        assert item["falsification_criteria"]
        assert item["null_hypothesis"]
    assert {row.question_id for row in db.query(Hypothesis)} == {"q0", "q1", "q2"}
    row = db.get(Hypothesis, accepted[0]["hypothesis_id"])
    assert row.status == "proposed"
    assert row.payload["key"] == accepted[0]["key"]


def test_hypothesis_generation_without_questions(make_ctx, db):
    state: dict = {}
    result = HypothesisGenerationAgent().execute(
        _task("hypothesis_generation", "HYPOTHESIS"), make_ctx(state)
    )
    assert len(result.payload["accepted"]) == 3
    assert all(row.question_id is None for row in db.query(Hypothesis))


def test_hypothesis_generation_rejects_incomplete(monkeypatch, make_ctx):
    agent = HypothesisGenerationAgent()
    monkeypatch.setattr(agent, "REQUIRED_FIELDS", ("statement", "missing_field"))
    result = agent.execute(
        _task("hypothesis_generation", "HYPOTHESIS"),
        make_ctx({"research_questions": _questions()}),
    )
    assert result.payload["accepted"] == []
    assert len(result.payload["rejected"]) == 3
    assert "missing fields" in result.payload["rejected"][0]["reason"]


def test_hypothesis_generation_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="HYPOTHESIS does not handle"):
        HypothesisGenerationAgent().execute(_task("gap_discovery", "HYPOTHESIS"), make_ctx())


# ---------------------------------------------------------------------------
# experiment design
# ---------------------------------------------------------------------------
def _seed_hypothesis(db, session_row) -> Hypothesis:
    row = Hypothesis(session_id=session_row.id, statement="Learned policies beat random.")
    db.add(row)
    db.flush()
    return row


def _hypothesis_payload(row: Hypothesis) -> dict:
    return {"db_id": row.id, "statement": row.statement, "key": "k"}


def test_experiment_design_smoke(make_ctx, db, session_row):
    row = _seed_hypothesis(db, session_row)
    state: dict = {"hypotheses": [_hypothesis_payload(row)]}
    ctx = make_ctx(state, smoke=True)
    result = ExperimentDesignAgent().execute(_task("experiment_design", "DESIGN"), ctx)

    spec = state["spec"]
    assert spec["env_variants"][0]["label"] == "n6-noise0.0-sparse"
    assert spec["seeds"] == [11]
    assert spec["training"]["episodes"] == 2
    assert spec["training"]["eval_episodes"] == 10
    assert spec["spec_hash"]
    assert result.payload["spec_hash"] == spec["spec_hash"]
    assert db.query(ExperimentSpec).count() == 1
    assert db.get(Hypothesis, row.id).status == "approved"
    assert result.payload["cost_estimate"]["estimated_cost_usd"] == 0.0
    assert result.payload["statistical_plan"]["multiplicity"].startswith("Holm")
    assert state["statistical_plan"] == result.payload["statistical_plan"]
    assert state["selected_hypothesis"]["db_id"] == row.id


def test_experiment_design_full(make_ctx, db, session_row):
    row = _seed_hypothesis(db, session_row)
    state: dict = {"hypotheses": [_hypothesis_payload(row)]}
    ExperimentDesignAgent().execute(_task("experiment_design", "DESIGN"), make_ctx(state))
    assert len(state["spec"]["env_variants"]) == 8
    assert state["spec"]["training"]["eval_episodes"] == 20


def test_experiment_design_requires_hypotheses(make_ctx):
    with pytest.raises(ValueError, match="no hypotheses"):
        ExperimentDesignAgent().execute(_task("experiment_design", "DESIGN"), make_ctx({"hypotheses": []}))


def test_experiment_design_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="DESIGN does not handle"):
        ExperimentDesignAgent().execute(_task("hypothesis_generation", "DESIGN"), make_ctx())
