"""End-to-end integration: the complete research lifecycle through every agent.

PI -> SAFETY -> LITERATURE -> GAP -> HYPOTHESIS -> DESIGN -> approval ->
DATA -> CODEGEN -> EXECUTION (real sandbox) -> STATS -> CRITIC -> REPLICATION
(real sandbox) -> PI validation -> REPORT -> MEMORY -> META.
"""

from __future__ import annotations

from typing import Any

import pytest

from agents.protocol import TaskEnvelope
from agents.registry import get_agent
from database.models import (
    ApprovalRequest,
    Artifact,
    ExperimentRun,
    ExperimentSpec,
    Finding,
    Hypothesis,
    MemoryRecord,
    ResearchQuestion,
)
from safety.approvals import create_approval, decide_approval


def _task(agent_id: str, task_type: str, objective: str) -> TaskEnvelope:
    return TaskEnvelope(
        session_id="integration",
        task_type=task_type,
        assigned_to=agent_id,
        objective=objective,
    )


@pytest.mark.slow
def test_full_research_pipeline(make_ctx, db, settings, executor, artifacts):
    # two seeds so pooled comparisons have enough samples for inference
    settings.research.smoke_seeds = [11, 23]
    state: dict = {}
    ctx = make_ctx(state, smoke=True, executor=executor)
    results: dict[str, Any] = {}

    def run(agent_id: str, task_type: str):
        agent = get_agent(agent_id)
        result = agent.execute(_task(agent_id, task_type, ctx.objective), ctx)
        results[agent_id] = result
        return result

    # 1. PI interprets the objective
    pi = run("PI", "interpret_objective")
    assert len(pi.payload["research_questions"]) == 3
    assert db.query(ResearchQuestion).count() == 3

    # 2. safety review clears the objective
    safety = run("SAFETY", "safety_review")
    assert safety.approved is True
    assert state["safety_verdict"]["decision"] == "allow"

    # 3. literature review (offline: everything unverified but recorded)
    literature = run("LITERATURE", "literature_review")
    assert literature.payload["summary"]["corpus_size"] == 7

    # 4. gap discovery
    gaps = run("GAP", "gap_discovery")
    assert len(gaps.payload["candidates"]) == 3

    # 5. structured hypotheses
    hypotheses = run("HYPOTHESIS", "hypothesis_generation")
    assert len(hypotheses.payload["accepted"]) == 3
    assert db.query(Hypothesis).count() == 3

    # 6. pre-registered experiment design
    design = run("DESIGN", "experiment_design")
    spec = state["spec"]
    assert design.payload["spec_hash"] == spec["spec_hash"]
    assert spec["seeds"] == [11, 23]
    assert db.query(ExperimentSpec).count() == 1

    # 7. human approval gate
    approval = create_approval(
        db,
        kind="experiment",
        title="Approve the pre-registered experiment",
        session_id=ctx.session_id,
    )
    decide_approval(db, approval.id, approve=True, decided_by="human:tester", note="ok")
    assert db.get(ApprovalRequest, approval.id).status == "approved"

    # 8. dataset validation
    data = run("DATA", "data_preparation")
    assert data.approved is True

    # 9. driver generation with spec-hash pinning
    codegen = run("CODEGEN", "code_generation")
    assert codegen.payload["spec_hash"] == spec["spec_hash"]

    # 10. sandbox execution (real subprocess sandbox)
    execution = run("EXECUTION", "sandbox_execution")
    assert execution.approved is True, execution.payload
    runs = db.query(ExperimentRun).all()
    expected_runs = 4 * len(spec["env_variants"]) * len(spec["seeds"])
    assert len(runs) == expected_runs
    assert all(r.status == "completed" for r in runs), [
        (r.algorithm, r.failure_class) for r in runs if r.status != "completed"
    ]

    # 11. statistical analysis
    stats = run("STATS", "statistical_analysis")
    assert state["analysis"]["n_completed"] == expected_runs
    assert db.query(Finding).count() >= 1
    assert stats.payload["n_completed"] == expected_runs

    # 12. adversarial critic
    critic = run("CRITIC", "critical_review")
    assert critic.payload["verdict"] in {
        "approve_for_replication",
        "challenge",
        "needs_more_evidence",
        "reject",
    }

    # 13. replication with fresh seeds (second real sandbox execution)
    replication = run("REPLICATION", "replication")
    classification = replication.payload["classification"]
    assert classification in {
        "successfully_replicated",
        "partially_replicated",
        "not_replicated",
        "insufficient_evidence",
    }

    # 14. PI validates conclusions and labels claims
    pi_validation = run("PI", "validate_conclusions")
    assert pi_validation.payload["decision"] in {"proceed_to_report", "insufficient_evidence"}
    assert set(pi_validation.payload["claim_labels"].values()) <= {
        "CONFIRMED",
        "INFERRED",
        "UNVERIFIED",
        "FAILED",
    }

    # 15. evidence-linked report
    report = run("REPORT", "report_generation")
    report_artifact = artifacts.get(report.payload["artifact_id"])
    text = artifacts.resolve(report_artifact).read_text()
    assert text.startswith("# NEXUS LAB Research Report:")
    assert "## Reproducibility Appendix" in text
    assert "## Replication Results" in text

    # 16. persistent research memory
    memory = run("MEMORY", "memory_update")
    assert db.query(MemoryRecord).count() >= 1
    assert memory.payload["policy"].startswith("CONFIRMED requires evidence")

    # 17. meta-learning over the recorded workflow
    meta = run("META", "analyze_workflow")
    assert meta.payload["proposals"]
    assert "human approval" in meta.payload["promotion_rule"]

    # global invariants
    assert db.query(Artifact).count() >= 10
    manifest_kinds = {a.kind for a in db.query(Artifact)}
    assert {"plan", "safety", "literature", "gaps", "hypotheses", "design", "dataset",
            "code", "execution", "analysis", "chart", "critique", "replication",
            "conclusions", "report", "memory", "meta"} <= manifest_kinds
    assert results["SAFETY"].approved is True
