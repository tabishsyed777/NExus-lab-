"""Experiment executor: generated driver -> sandbox -> registered artifacts."""

from __future__ import annotations

from pathlib import Path

from experiments.codegen import generate_driver, spec_hash
from experiments.executor import ExperimentExecutor


def _spec() -> dict:
    spec = {
        "name": "executor-spec",
        "algorithms": ["random"],
        "env_variants": [
            {
                "label": "v1",
                "factors": {},
                "config": {
                    "grid_size": 4,
                    "obstacle_density": 0.0,
                    "observation_noise": 0.0,
                    "reward_sparsity": "sparse",
                },
            }
        ],
        "seeds": [1],
        "training": {"episodes": 1, "eval_episodes": 1, "rollout_steps": 32},
    }
    spec["spec_hash"] = spec_hash(spec)
    return spec


def test_execute_completes_and_registers_artifacts(executor: ExperimentExecutor, artifacts):
    spec = _spec()
    source, digest = generate_driver(spec)
    assert digest == spec["spec_hash"]

    outcome = executor.execute(spec, source)
    assert outcome.status == "completed"
    assert outcome.failure_class is None
    assert outcome.error is None
    assert outcome.results is not None
    assert outcome.results["summary"]["completed"] == 1
    assert outcome.results["summary"]["failed"] == 0
    assert outcome.results_artifact_id
    assert outcome.sandbox["backend"] == "subprocess"

    driver = artifacts.get(outcome.driver_artifact_id)
    spec_artifact = artifacts.get(outcome.spec_artifact_id)
    stdout = artifacts.get(outcome.stdout_artifact_id)
    stderr = artifacts.get(outcome.stderr_artifact_id)
    assert driver.kind == "code"
    assert spec_artifact.kind == "spec"
    assert stdout.kind == "log"
    assert stderr.kind == "log"
    assert artifacts.exists(outcome.results_artifact_id)
    assert "EXPERIMENT_BATCH_COMPLETE completed=1 failed=0" in Path(stdout.path).read_text()
    assert artifacts.read_json(outcome.results_artifact_id)["summary"]["completed"] == 1

    data = outcome.to_dict()
    assert data["status"] == "completed"
    assert data["results_artifact_id"] == outcome.results_artifact_id
    assert "results" not in data  # results are referenced, not duplicated


def test_execute_rejects_unsafe_driver(executor: ExperimentExecutor):
    outcome = executor.execute(_spec(), "import os\nos.system('echo pwned')")
    assert outcome.status == "rejected"
    assert outcome.failure_class == "static_validation_failed"
    assert outcome.error is not None and "not allowed" in outcome.error
    assert outcome.results is None


def test_execute_records_missing_results(executor: ExperimentExecutor):
    outcome = executor.execute(_spec(), "import json\nprint(json.dumps({'ok': True}))")
    assert outcome.status == "failed"
    assert outcome.failure_class == "missing_results"
    assert outcome.error is not None and "no results.json" in outcome.error


def test_execute_records_sandbox_failure(executor: ExperimentExecutor):
    outcome = executor.execute(_spec(), "raise RuntimeError('boom')")
    assert outcome.status == "failed"
    assert outcome.failure_class == "sandbox_failure"
    assert outcome.error is not None and "boom" in outcome.error
