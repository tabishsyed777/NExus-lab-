"""Code generation and the batch runner (no sandbox involved)."""

from __future__ import annotations

import ast
import platform

from experiments.codegen import generate_driver, spec_hash
from experiments.runner import (
    classify_failure,
    dependency_versions,
    environment_metadata,
    execute_spec,
    peak_memory_mb,
)


def _spec(**overrides) -> dict:
    spec = {
        "name": "unit-spec",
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
        "training": {"episodes": 2, "eval_episodes": 2, "rollout_steps": 32},
    }
    spec.update(overrides)
    return spec


# ---------------------------------------------------------------------------
# codegen
# ---------------------------------------------------------------------------
def test_spec_hash_is_stable_and_ignores_stored_hash():
    spec = _spec()
    digest = spec_hash(spec)
    assert digest == spec_hash(dict(reversed(list(spec.items()))))
    spec["spec_hash"] = "stale"
    assert spec_hash(spec) == digest


def test_generated_driver_is_valid_python():
    source, digest = generate_driver(_spec())
    assert digest == spec_hash(_spec())
    ast.parse(source)
    assert "unit-spec" in source
    assert digest in source
    assert "execute_spec" in source
    assert "results.json" in source


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------
def test_execute_spec_completes():
    result = execute_spec(_spec())
    summary = result["summary"]
    assert summary["total"] == 1
    assert summary["completed"] == 1
    assert summary["failed"] == 0
    assert summary["failure_classes"] == []
    run = result["runs"][0]
    assert run["status"] == "completed"
    assert run["algorithm"] == "random"
    assert run["seed"] == 1
    metrics = run["metrics"]
    assert 0.0 <= metrics["eval_success_rate"] <= 1.0
    assert metrics["episodes"] == 2
    assert run["peak_memory_mb"] > 0
    assert result["environment"]["python"]
    assert result["dependency_versions"]["python"] == platform.python_version()


def test_execute_spec_records_failures_without_raising():
    spec = _spec()
    spec["env_variants"][0]["config"]["grid_size"] = 2  # make_env rejects this
    result = execute_spec(spec)
    assert result["summary"]["failed"] == 1
    assert result["summary"]["completed"] == 0
    assert result["summary"]["failure_classes"] == ["invalid_configuration"]
    run = result["runs"][0]
    assert run["status"] == "failed"
    assert run["error"]["type"] == "ValueError"
    assert run["error"]["traceback"]
    assert run["metrics"] == {}


def test_execute_spec_multiple_cells():
    import copy

    spec = _spec(seeds=[1, 2])
    second = copy.deepcopy(spec["env_variants"][0])
    second["label"] = "v2"
    spec["env_variants"] = [spec["env_variants"][0], second]
    result = execute_spec(spec)
    assert result["summary"]["total"] == 4
    assert result["summary"]["completed"] == 4
    assert len({(r["algorithm"], r["variant"], r["seed"]) for r in result["runs"]}) == 4


def test_classify_failure():
    assert classify_failure(ValueError()) == "invalid_configuration"
    assert classify_failure(KeyError()) == "invalid_configuration"
    assert classify_failure(TimeoutError()) == "timeout"
    assert classify_failure(MemoryError()) == "resource_exhausted"
    assert classify_failure(ImportError()) == "environment_error"
    assert classify_failure(ModuleNotFoundError()) == "environment_error"
    assert classify_failure(FileNotFoundError()) == "environment_error"
    assert classify_failure(RuntimeError()) == "runtime_error"
    assert classify_failure(ZeroDivisionError()) == "unknown_error"


def test_metadata_helpers():
    meta = environment_metadata()
    assert {"python", "platform", "machine", "cpu_count", "timestamp_utc"} <= set(meta)
    versions = dependency_versions()
    assert "numpy" in versions
    assert "torch" in versions
    assert peak_memory_mb() > 0
