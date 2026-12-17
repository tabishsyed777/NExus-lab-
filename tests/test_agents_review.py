"""Review agents: critic, replication, memory and report."""

from __future__ import annotations

import pytest

from agents.protocol import TaskEnvelope
from agents.review import (
    REPORT_SECTIONS,
    ReplicationAgent,
    ResearchMemoryAgent,
    ScientificCriticAgent,
    ScientificReportAgent,
)
from database.models import ExperimentRun, Finding, KGNode
from database.models import MemoryRecord as MemoryRecordModel


def _task(task_type: str, agent: str) -> TaskEnvelope:
    return TaskEnvelope(session_id="s", task_type=task_type, assigned_to=agent, objective="o")


# ---------------------------------------------------------------------------
# critic
# ---------------------------------------------------------------------------
def _clean_analysis() -> dict:
    return {
        "cells": [{"n": 10, "algorithm": "ppo", "success_ci95": (0.1, 0.2)}],
        "comparisons_vs_random": {
            "ppo": {"mann_whitney": {"p_value": 0.01}, "cohens_d": 1.0, "cliffs_delta": 0.9}
        },
        "holm_adjusted_p": {"ppo": 0.01},
        "claims": [
            {"id": "c1", "supported": True, "statistics": {"holm_adjusted_p": 0.01, "cliffs_delta": 0.9}}
        ],
        "n_failed": 0,
        "noise_degradation": {},
        "pooled": {"ppo": {"n": 10, "mean": 0.5, "std": 0.1}},
        "learning_curves": {},
        "limitations": [],
    }


def _clean_state() -> dict:
    return {
        "analysis": _clean_analysis(),
        "spec": {"training": {"eval_episodes": 30}},
        "dataset": {"checks": {"leakage_ok": True}},
    }


def test_critic_approves_clean_analysis(make_ctx):
    state = _clean_state()
    result = ScientificCriticAgent().execute(_task("critical_review", "CRITIC"), make_ctx(state))
    assert result.payload["verdict"] == "approve_for_replication"
    assert result.approved is True
    codes = {i["code"] for i in result.payload["issues"]}
    assert "external_validity" in codes
    assert "weak_baseline" in codes
    assert result.payload["issue_counts"]["high"] == 0
    assert state["critique"] == result.payload


def test_critic_rejects_leakage_and_multiplicity(make_ctx):
    analysis = _clean_analysis()
    analysis.update(
        {
            "cells": [{"n": 3, "algorithm": "ppo"}],
            "holm_adjusted_p": {},
            "claims": [
                {"id": "c1", "supported": True, "statistics": {"holm_adjusted_p": 0.2}}
            ],
            "n_failed": 1,
            "noise_degradation": {"ppo": {"delta": 0.3}},
        }
    )
    state = {
        "analysis": analysis,
        "spec": {"training": {"eval_episodes": 5}},
        "dataset": {"checks": {"leakage_ok": False}},
    }
    result = ScientificCriticAgent().execute(_task("critical_review", "CRITIC"), make_ctx(state))
    assert result.payload["verdict"] == "reject"
    assert result.approved is False
    codes = {i["code"] for i in result.payload["issues"]}
    assert {
        "low_power",
        "no_multiplicity_control",
        "unsupported_claim",
        "failed_runs_excluded",
        "confounded_noise_estimate",
        "data_leakage",
        "noisy_evaluation",
    } <= codes


def test_critic_challenges_unsupported_high_issue(make_ctx):
    analysis = _clean_analysis()
    analysis["holm_adjusted_p"] = {"ppo": 0.2}
    analysis["claims"] = [
        {"id": "c1", "supported": True, "statistics": {"holm_adjusted_p": 0.2}}
    ]
    state = {
        "analysis": analysis,
        "spec": {"training": {"eval_episodes": 30}},
        "dataset": {"checks": {"leakage_ok": True}},
    }
    result = ScientificCriticAgent().execute(_task("critical_review", "CRITIC"), make_ctx(state))
    assert result.payload["verdict"] == "challenge"
    assert result.approved is True


def test_critic_needs_more_evidence_without_supported_claims(make_ctx):
    analysis = _clean_analysis()
    analysis.update({"comparisons_vs_random": {}, "holm_adjusted_p": {}, "claims": []})
    state = {
        "analysis": analysis,
        "spec": {"training": {"eval_episodes": 30}},
        "dataset": {"checks": {"leakage_ok": True}},
    }
    result = ScientificCriticAgent().execute(_task("critical_review", "CRITIC"), make_ctx(state))
    assert result.payload["verdict"] == "needs_more_evidence"


def test_critic_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="CRITIC does not handle"):
        ScientificCriticAgent().execute(_task("replication", "CRITIC"), make_ctx())


# ---------------------------------------------------------------------------
# replication
# ---------------------------------------------------------------------------
def test_replication_disabled_by_configuration(make_ctx):
    ctx = make_ctx({})
    ctx.settings = ctx.settings.model_copy(deep=True)
    ctx.settings.research.replication_enabled = False
    state = ctx.services["state"]
    result = ReplicationAgent().execute(_task("replication", "REPLICATION"), ctx)
    assert result.payload["classification"] == "insufficient_evidence"
    assert result.approved is True
    assert "disabled" in result.payload["detail"]["reason"]
    assert state["replication"] == result.payload
    assert ctx.artifacts.get(result.output_refs[0].ref).kind == "replication"


def test_replication_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="REPLICATION does not handle"):
        ReplicationAgent().execute(_task("report_generation", "REPLICATION"), make_ctx())


# ---------------------------------------------------------------------------
# research memory
# ---------------------------------------------------------------------------
def _finding(db, session_row, claim_id: str, status: str = "INFERRED") -> Finding:
    row = Finding(
        session_id=session_row.id,
        statement=f"statement for {claim_id}",
        status=status,
        evidence_refs=[{"kind": "analysis", "ref": "an-1"}],
        payload={"id": claim_id},
    )
    db.add(row)
    db.flush()
    return row


def _failed_run(db, session_row) -> ExperimentRun:
    row = ExperimentRun(
        spec_id="spec-x",
        session_id=session_row.id,
        algorithm="dqn",
        seed=3,
        status="failed",
        failure_class="timeout",
        error={"type": "TimeoutError", "message": "too slow"},
    )
    db.add(row)
    db.flush()
    return row


@pytest.mark.parametrize(
    "classification,initial_status,expected_outcome,expected_status",
    [
        ("successfully_replicated", "INFERRED", "promoted_to_confirmed", "CONFIRMED"),
        ("not_replicated", "INFERRED", "refuted", "FAILED"),
        ("partially_replicated", "INFERRED", "supported_partial", "INFERRED"),
        ("insufficient_evidence", "INFERRED", "recorded_unverified", "INFERRED"),
        ("successfully_replicated", "UNVERIFIED", "recorded_unverified", "UNVERIFIED"),
    ],
)
def test_memory_agent_policies(
    make_ctx, db, session_row, classification, initial_status, expected_outcome, expected_status
):
    finding = _finding(db, session_row, "claim-ppo-vs-random", initial_status)
    state = {
        "finding_ids": [finding.id],
        "replication": {"classification": classification, "results_artifact_id": "rep-1"},
        "execution": {"run_ids": []},
        "analysis": {"claims": []},
    }
    result = ResearchMemoryAgent().execute(_task("memory_update", "MEMORY"), make_ctx(state))
    recorded = result.payload["findings_recorded"][0]
    assert recorded["outcome"] == expected_outcome
    assert recorded["finding_id"] == finding.id
    assert db.get(Finding, finding.id).status == expected_status


def test_memory_agent_records_failures_and_open_questions(make_ctx, db, session_row):
    finding = _finding(db, session_row, "claim-ppo-vs-random")
    failed_run = _failed_run(db, session_row)
    state = {
        "finding_ids": [finding.id],
        "replication": {"classification": "successfully_replicated", "results_artifact_id": "rep-1"},
        "execution": {"run_ids": [failed_run.id]},
        "analysis": {
            "claims": [
                {"statement": "no significant difference", "supported": None},
                {"statement": "supported claim", "supported": True},
            ]
        },
    }
    result = ResearchMemoryAgent().execute(_task("memory_update", "MEMORY"), make_ctx(state))
    payload = result.payload
    assert len(payload["failed_experiments_recorded"]) == 1
    assert payload["failed_experiments_recorded"][0]["run_id"] == failed_run.id
    assert payload["open_questions"] == 1
    records = db.query(MemoryRecordModel).all()
    categories = sorted(r.category for r in records)
    assert categories.count("long_term_research") == 2  # confirmed finding + open question
    assert categories.count("failed_experiment") == 1
    assert state["memory_update"] == payload


def test_memory_agent_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="MEMORY does not handle"):
        ResearchMemoryAgent().execute(_task("critical_review", "MEMORY"), make_ctx())


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def _report_state(artifacts, results_artifact_id: str | None) -> dict:
    return {
        "spec": {
            "name": "report-spec",
            "research_question": "does PPO beat random?",
            "spec_hash": "abc123",
            "seeds": [11],
            "training": {"episodes": 2, "eval_episodes": 2},
            "env_variants": [{}],
            "algorithms": ["ppo", "random"],
        },
        "analysis": {
            "n_completed": 2,
            "n_runs_total": 2,
            "pooled": {"ppo": {"n": 2, "mean": 0.5, "std": 0.1}},
            "cells": [{"algorithm": "ppo", "success_ci95": (0.1, 0.2)}],
            "comparisons_vs_random": {
                "ppo": {"mann_whitney": {"p_value": 0.01}, "cohens_d": 1.0, "cliffs_delta": 0.9}
            },
            "holm_adjusted_p": {"ppo": 0.01},
            "claims": [
                {
                    "id": "claim-ppo-vs-random",
                    "statement": "PPO beat random",
                    "label": "INFERRED",
                    "supported": True,
                    "statistics": {"cliffs_delta": 0.9},
                }
            ],
            "limitations": ["small sample"],
        },
        "analysis_artifact_id": "an-1",
        "replication": {
            "classification": "successfully_replicated",
            "detail": {
                "original_cliffs_delta": 0.5,
                "replication_cliffs_delta": 0.3,
                "reason": "same direction",
            },
            "replication_seeds": [101],
            "results_artifact_id": "rep-1",
        },
        "conclusions": {"claim_labels": {"claim-ppo-vs-random": "CONFIRMED"}},
        "citations": [
            {
                "title": "A Verified Paper",
                "year": 2020,
                "authors": ["Ada", "Bob"],
                "venue": "Journal",
                "url": "https://example.org",
                "verified": True,
            },
            {"title": "An Unverified Paper", "verified": False},
        ],
        "execution": {"results_artifact_id": results_artifact_id, "sandbox": {"backend": "subprocess"}},
        "dataset": {"sha256": "dataset-sha"},
        "critique": {
            "issues": [
                {"severity": "low", "message": "issue message", "recommendation": "do better"}
            ]
        },
        "hypotheses": [
            {
                "key": "h1",
                "statement": "S",
                "null_hypothesis": "N",
                "alternative_hypothesis": "A",
                "falsification_criteria": "F",
            }
        ],
        "selected_hypothesis": {"db_id": "hyp-1"},
        "codegen": {"source_hash": "driver-hash"},
    }


def test_report_is_complete_and_evidence_linked(make_ctx, db, artifacts):
    results_artifact = artifacts.save_json(
        "results",
        "results.json",
        {"environment": {"python": "3.12", "platform": "macOS"}, "dependency_versions": {"numpy": "2"}},
    )
    state = _report_state(artifacts, results_artifact.id)
    ctx = make_ctx(state)
    result = ScientificReportAgent().execute(_task("report_generation", "REPORT"), ctx)

    report = ctx.artifacts.resolve(ctx.artifacts.get(result.payload["artifact_id"]))
    text = report.read_text()
    for section in REPORT_SECTIONS:
        assert f"## {section}" in text, section
    assert "# NEXUS LAB Research Report: report-spec" in text
    assert "https://example.org" in text
    assert "An Unverified Paper" not in text
    assert "Excluded unverified references: 1" in text
    assert "spec_hash: abc123" in text
    assert "eval_seed_base: 10000" in text
    assert "Definition of Done".lower() not in text.lower()
    assert "issue message" in text
    assert result.payload["claims_confirmed"] == 1
    assert result.payload["claims_inferred"] == 1
    assert state["report"]["artifact_id"] == result.payload["artifact_id"]
    assert db.query(KGNode).filter(KGNode.node_type == "conclusion").count() == 1


def test_report_without_evidence_is_honest(make_ctx, artifacts):
    state = {
        "spec": {
            "name": "empty-spec",
            "research_question": "q",
            "spec_hash": "h",
            "seeds": [],
            "training": {},
            "env_variants": [],
            "algorithms": [],
        },
        "analysis": {"pooled": {}, "cells": [], "comparisons_vs_random": {}, "holm_adjusted_p": {},
                     "claims": [], "limitations": []},
        "citations": [],
        "execution": {},
    }
    ctx = make_ctx(state)
    result = ScientificReportAgent().execute(_task("report_generation", "REPORT"), ctx)
    text = ctx.artifacts.resolve(ctx.artifacts.get(result.payload["artifact_id"])).read_text()
    assert "No external references could be verified" in text
    assert "INSUFFICIENT EVIDENCE" in text
    assert "not run" in text
    assert result.payload["claims_confirmed"] == 0


def test_report_tolerates_missing_results_artifact(make_ctx, artifacts):
    state = _report_state(artifacts, "missing-artifact")
    ctx = make_ctx(state)
    result = ScientificReportAgent().execute(_task("report_generation", "REPORT"), ctx)
    assert result.payload["artifact_id"]


def test_report_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="REPORT does not handle"):
        ScientificReportAgent().execute(_task("memory_update", "REPORT"), make_ctx())
