"""Execution-chain agents: data, codegen, sandbox execution, statistical analysis."""

from __future__ import annotations

import pytest

from agents.execution_chain import (
    DataEngineeringAgent,
    ExperimentExecutionAgent,
    ResearchCodeAgent,
    StatisticalAnalysisAgent,
)
from agents.protocol import ArtifactRef, TaskEnvelope
from database.models import (
    Dataset,
    EvaluationMetric,
    ExperimentRun,
    ExperimentSpec,
    Finding,
    KGEdge,
    KGNode,
    Observation,
)
from experiments.codegen import spec_hash
from experiments.executor import ExecutionOutcome


def _task(task_type: str, agent: str) -> TaskEnvelope:
    return TaskEnvelope(session_id="s", task_type=task_type, assigned_to=agent, objective="o")


def _variant(label: str = "v1", **config_overrides) -> dict:
    config = {
        "grid_size": 4,
        "obstacle_density": 0.0,
        "observation_noise": 0.0,
        "reward_sparsity": "sparse",
    }
    config.update(config_overrides)
    return {"label": label, "factors": {}, "config": config}


def _spec(**overrides) -> dict:
    spec = {
        "name": "unit-spec",
        "research_question": "does PPO beat random?",
        "algorithms": ["random", "ppo"],
        "env_variants": [_variant()],
        "seeds": [11],
        "training": {"episodes": 2, "eval_episodes": 2, "rollout_steps": 32},
    }
    spec.update(overrides)
    spec["spec_hash"] = spec_hash(spec)
    return spec


# ---------------------------------------------------------------------------
# data engineering
# ---------------------------------------------------------------------------
def test_data_preparation_valid_spec(make_ctx, db):
    state = {"spec": _spec()}
    result = DataEngineeringAgent().execute(_task("data_preparation", "DATA"), make_ctx(state))
    assert result.approved is True
    checks = result.payload["manifest"]["checks"]
    assert checks["schema_ok"] is True
    assert checks["leakage_ok"] is True
    assert checks["duplicate_variants"] == []
    assert db.query(Dataset).count() == 1
    assert state["dataset"]["sha256"] == result.payload["manifest"]["sha256"]
    artifact = db.query(Dataset).one()
    assert artifact.license.startswith("CC0")


def test_data_preparation_detects_duplicates(make_ctx):
    state = {"spec": _spec(env_variants=[_variant("dup"), _variant("dup")])}
    result = DataEngineeringAgent().execute(_task("data_preparation", "DATA"), make_ctx(state))
    assert result.approved is False
    assert result.payload["manifest"]["checks"]["duplicate_variants"] == ["dup"]


def test_data_preparation_detects_leakage(make_ctx):
    state = {"spec": _spec(seeds=[10_000])}
    result = DataEngineeringAgent().execute(_task("data_preparation", "DATA"), make_ctx(state))
    assert result.approved is False
    assert result.payload["manifest"]["checks"]["train_eval_seed_overlap"] == [10_000]


def test_data_preparation_detects_missing_fields(make_ctx):
    variant = _variant()
    del variant["config"]["observation_noise"]
    state = {"spec": _spec(env_variants=[variant])}
    result = DataEngineeringAgent().execute(_task("data_preparation", "DATA"), make_ctx(state))
    assert result.approved is False
    assert "missing field observation_noise" in result.payload["manifest"]["checks"]["schema_issues"][0]


def test_data_preparation_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="DATA does not handle"):
        DataEngineeringAgent().execute(_task("code_generation", "DATA"), make_ctx())


# ---------------------------------------------------------------------------
# code generation
# ---------------------------------------------------------------------------
def test_code_generation(make_ctx):
    spec = _spec()
    state = {"spec": spec}
    result = ResearchCodeAgent().execute(_task("code_generation", "CODEGEN"), make_ctx(state))
    assert result.payload["spec_hash"] == spec["spec_hash"]
    assert "execute_spec" in state["codegen"]["source"]
    assert state["codegen"]["driver_artifact_id"] == result.payload["driver_artifact_id"]
    assert result.output_refs[0].kind == "code"


def test_code_generation_detects_spec_drift(make_ctx):
    spec = _spec()
    spec["seeds"] = [99]  # mutate after registration without re-hashing
    with pytest.raises(ValueError, match="spec hash drift"):
        ResearchCodeAgent().execute(_task("code_generation", "CODEGEN"), make_ctx({"spec": spec}))


def test_code_generation_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="CODEGEN does not handle"):
        ResearchCodeAgent().execute(_task("sandbox_execution", "CODEGEN"), make_ctx())


# ---------------------------------------------------------------------------
# sandbox execution
# ---------------------------------------------------------------------------
class StubExecutor:
    def __init__(self, outcome: ExecutionOutcome):
        self.outcome = outcome
        self.calls: list[tuple] = []

    def execute(self, spec, source, purpose="experiment"):
        self.calls.append((spec, source, purpose))
        return self.outcome


def _outcome(runs: list[dict], status: str = "completed", **overrides) -> ExecutionOutcome:
    base: dict = dict(
        status=status,
        spec_hash="h",
        source_hash="s",
        results={"runs": runs, "environment": {"python": "3.12"}, "dependency_versions": {"numpy": "2"}}
        if status == "completed"
        else None,
        results_artifact_id="results-art" if status == "completed" else None,
        stdout_artifact_id="stdout-art",
        stderr_artifact_id="stderr-art",
        sandbox={"workdir": "/tmp/work", "backend": "subprocess"},
        failure_class=None if status == "completed" else "sandbox_failure",
        error=None if status == "completed" else "boom",
    )
    base.update(overrides)
    return ExecutionOutcome(**base)


def _completed_run(seed: int = 11, success: float = 0.5) -> dict:
    return {
        "algorithm": "ppo",
        "variant": "v1",
        "seed": seed,
        "status": "completed",
        "failure_class": None,
        "error": None,
        "metrics": {"eval_success_rate": success, "eval_mean_reward": 1.0},
        "wall_time_s": 1.5,
        "peak_memory_mb": 42.0,
        "env_config": {"grid_size": 4},
    }


def _failed_run(seed: int = 12) -> dict:
    return {
        "algorithm": "dqn",
        "variant": "v1",
        "seed": seed,
        "status": "failed",
        "failure_class": "invalid_configuration",
        "error": {"type": "ValueError", "message": "bad"},
        "metrics": {},
        "wall_time_s": 0.1,
        "peak_memory_mb": 10.0,
        "env_config": {"grid_size": 4},
    }


def _execution_state(db, session_row, spec, runs, outcome, **extra) -> tuple[dict, StubExecutor, ExperimentSpec]:
    spec_row = ExperimentSpec(
        session_id=session_row.id, name=spec["name"], spec=spec, spec_hash=spec["spec_hash"]
    )
    db.add(spec_row)
    db.flush()
    state = {
        "spec": spec,
        "spec_id": spec_row.id,
        "codegen": {"source": "print('driver')"},
        "dataset": {"sha256": "dataset-hash"},
        **extra,
    }
    stub = StubExecutor(outcome)
    return state, stub, spec_row


def test_execution_records_runs(make_ctx, db, session_row):
    spec = _spec()
    outcome = _outcome([_completed_run(), _failed_run()])
    state, stub, spec_row = _execution_state(db, session_row, spec, None, outcome)
    ctx = make_ctx(state, executor=stub)
    result = ExperimentExecutionAgent().execute(_task("sandbox_execution", "EXECUTION"), ctx)

    assert stub.calls[0][0] == spec
    assert stub.calls[0][2] == "experiment"
    assert result.approved is True
    assert result.payload["experiment_failed"] is False
    runs = db.query(ExperimentRun).all()
    assert len(runs) == 2
    completed = next(r for r in runs if r.status == "completed")
    failed = next(r for r in runs if r.status == "failed")
    assert completed.algorithm == "ppo"
    assert completed.seed == 11
    assert completed.metrics["eval_success_rate"] == 0.5
    assert completed.dataset_hash == "dataset-hash"
    assert completed.environment == {"python": "3.12"}
    assert failed.failure_class == "invalid_configuration"
    assert failed.exit_code == 1
    assert db.query(Observation).count() == 2
    assert db.query(EvaluationMetric).count() == 1
    assert spec_row.status == "executed"
    assert state["execution"]["runs_recorded"] == 2
    assert state["execution"]["completed"] == 1
    assert state["execution"]["failed"] == 1
    assert len(state["execution"]["run_ids"]) == 2
    assert result.output_refs[0].kind == "execution"


def test_execution_all_runs_failed(make_ctx, db, session_row):
    outcome = _outcome([_failed_run(1), _failed_run(2)])
    state, stub, spec_row = _execution_state(db, session_row, _spec(), None, outcome)
    result = ExperimentExecutionAgent().execute(
        _task("sandbox_execution", "EXECUTION"), make_ctx(state, executor=stub)
    )
    assert result.approved is False
    assert result.payload["experiment_failed"] is True
    assert result.payload["failure_class"] == "all_runs_failed"


def test_execution_sandbox_failure(make_ctx, db, session_row):
    outcome = _outcome([], status="failed", results=None)
    state, stub, spec_row = _execution_state(db, session_row, _spec(), None, outcome)
    result = ExperimentExecutionAgent().execute(
        _task("sandbox_execution", "EXECUTION"), make_ctx(state, executor=stub)
    )
    assert result.approved is False
    assert db.query(ExperimentRun).count() == 0
    assert spec_row.status == "execution_failed"
    assert result.payload["failure_class"] == "sandbox_failure"


def test_execution_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="EXECUTION does not handle"):
        ExperimentExecutionAgent().execute(_task("statistical_analysis", "EXECUTION"), make_ctx())


# ---------------------------------------------------------------------------
# statistical analysis
# ---------------------------------------------------------------------------
def _results_doc() -> dict:
    def run(algorithm: str, success: float, seed: int) -> dict:
        return {
            "algorithm": algorithm,
            "variant": "v1",
            "seed": seed,
            "status": "completed",
            "factors": {},
            "env_config": {"grid_size": 6, "observation_noise": 0.0},
            "metrics": {
                "eval_success_rate": success,
                "eval_mean_reward": success,
                "sample_efficiency_episode": 10,
                "rolling_success_curve": [
                    {"episode": 20, "success_rate": success},
                    {"episode": 21, "success_rate": success},
                ],
            },
        }

    runs = [run("random", v, i) for i, v in enumerate([0.0, 0.05, 0.1, 0.0, 0.05])]
    runs += [run("ppo", v, 10 + i) for i, v in enumerate([0.8, 0.9, 0.6, 0.5, 0.55])]
    return {"runs": runs}


def _stats_state(artifacts) -> dict:
    results = _results_doc()
    artifact = artifacts.save_json("results", "results.json", results)
    return {
        "execution": {"results_artifact_id": artifact.id},
        "spec": {"name": "unit-spec"},
        "spec_id": "spec-1",
        "selected_hypothesis": {"db_id": "hyp-1", "statement": "PPO beats random"},
    }


def test_statistical_analysis_end_to_end(make_ctx, db, artifacts):
    state = _stats_state(artifacts)
    ctx = make_ctx(state)
    result = StatisticalAnalysisAgent().execute(_task("statistical_analysis", "STATS"), ctx)

    analysis = state["analysis"]
    assert analysis["n_completed"] == 10
    assert analysis["comparisons_vs_random"]["ppo"]["cliffs_delta"] == 1.0
    assert db.query(Finding).count() == len(analysis["claims"]) >= 1
    findings = db.query(Finding).all()
    supported = [f for f in findings if f.status == "INFERRED"]
    assert supported
    assert all(f.evidence_refs for f in findings)
    assert all(isinstance(f.confidence, float) for f in findings)

    # knowledge graph wiring
    assert db.query(KGNode).count() >= 4
    assert db.query(KGEdge).count() >= 2
    node_types = {n.node_type for n in db.query(KGNode)}
    assert {"hypothesis", "experiment", "finding", "observation"} <= node_types

    # charts
    assert len(state["chart_artifact_ids"]) == 2
    for chart_id in state["chart_artifact_ids"]:
        chart = ctx.artifacts.get(chart_id)
        assert chart is not None and chart.kind == "chart"

    # all declared output refs are typed ArtifactRefs
    assert all(isinstance(ref, ArtifactRef) for ref in result.output_refs)
    assert state["analysis_artifact_id"]
    assert result.payload["n_completed"] == 10
    assert result.uncertainty.sources_of_risk == analysis["limitations"]


def test_statistical_analysis_requires_results(make_ctx):
    with pytest.raises(ValueError, match="no results artifact"):
        StatisticalAnalysisAgent().execute(
            _task("statistical_analysis", "STATS"),
            make_ctx({"execution": {}}),
        )


def test_statistical_analysis_wrong_task(make_ctx):
    with pytest.raises(ValueError, match="STATS does not handle"):
        StatisticalAnalysisAgent().execute(_task("critical_review", "STATS"), make_ctx())
