"""Experiment batch runner.

Executes every (algorithm x environment variant x seed) cell of a registered
specification, records success *and failure* per run, and returns a structured
result document with environment metadata and dependency versions.

This module is the code that runs inside the sandbox for generated experiment
drivers; it never fabricates metrics - a failed run is recorded as failed.
"""

from __future__ import annotations

import importlib.metadata
import platform
import resource
import sys
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from experiments.algorithms import TrainingConfig, run_algorithm
from experiments.environments import make_env


def peak_memory_mb() -> float:
    """Process-level peak RSS (cumulative). macOS reports bytes, Linux KiB."""
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mb = rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024
    return round(float(mb), 1)


def dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": platform.python_version()}
    for package in ("numpy", "torch", "gymnasium", "scipy", "scikit-learn", "pandas"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not-installed"
    return versions


def environment_metadata() -> dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "cpu_count": __import__("os").cpu_count(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
    }


def classify_failure(exc: BaseException) -> str:
    if isinstance(exc, (ValueError, KeyError)):
        return "invalid_configuration"
    if isinstance(exc, (MemoryError,)):
        return "resource_exhausted"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, (FileNotFoundError, ImportError, ModuleNotFoundError)):
        return "environment_error"
    if isinstance(exc, RuntimeError):
        return "runtime_error"
    return "unknown_error"


def execute_spec(spec: dict[str, Any], workdir: Path | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    runs: list[dict[str, Any]] = []
    training = spec.get("training", {})
    cfg_template = TrainingConfig(
        episodes=int(training.get("episodes", 120)),
        eval_episodes=int(training.get("eval_episodes", 20)),
        rollout_steps=int(training.get("rollout_steps", 256)),
    )

    for algorithm in spec["algorithms"]:
        for variant in spec["env_variants"]:
            for seed in spec["seeds"]:
                run_started = time.perf_counter()
                record: dict[str, Any] = {
                    "algorithm": algorithm,
                    "variant": variant["label"],
                    "factors": variant.get("factors", {}),
                    "env_config": variant["config"],
                    "seed": seed,
                }
                try:
                    # layout validation up front: a broken env config fails the run,
                    # it is never silently skipped.
                    make_env(variant["config"], seed=seed)
                    cfg = TrainingConfig(
                        episodes=cfg_template.episodes,
                        eval_episodes=cfg_template.eval_episodes,
                        seed=seed,
                        rollout_steps=cfg_template.rollout_steps,
                    )
                    result = run_algorithm(algorithm, variant["config"], cfg)
                    successes = result.eval_successes
                    record.update(
                        {
                            "status": "completed",
                            "failure_class": None,
                            "error": None,
                            "metrics": {
                                "eval_mean_reward": round(
                                    float(sum(result.eval_returns) / max(1, len(result.eval_returns))),
                                    6,
                                ),
                                "eval_success_rate": round(
                                    float(sum(successes) / max(1, len(successes))), 6
                                ),
                                "eval_return_std": round(
                                    float(
                                        __import__("numpy").std(result.eval_returns)
                                        if result.eval_returns
                                        else 0.0
                                    ),
                                    6,
                                ),
                                "train_success_rate": round(
                                    float(
                                        sum(result.train_successes)
                                        / max(1, len(result.train_successes))
                                    ),
                                    6,
                                ),
                                "sample_efficiency_episode": result.sample_efficiency_episode,
                                "episodes": result.episodes,
                                "rolling_success_curve": result.rolling_success_curve,
                            },
                        }
                    )
                except BaseException as exc:  # noqa: BLE001 - failures must be recorded
                    record.update(
                        {
                            "status": "failed",
                            "failure_class": classify_failure(exc),
                            "error": {
                                "type": type(exc).__name__,
                                "message": str(exc)[:1000],
                                "traceback": traceback.format_exc()[-4000:],
                            },
                            "metrics": {},
                        }
                    )
                record["wall_time_s"] = round(time.perf_counter() - run_started, 3)
                record["peak_memory_mb"] = peak_memory_mb()
                runs.append(record)

    completed = [r for r in runs if r["status"] == "completed"]
    failed = [r for r in runs if r["status"] == "failed"]
    return {
        "spec_name": spec.get("name", "unnamed"),
        "spec_hash": spec.get("spec_hash", ""),
        "runs": runs,
        "summary": {
            "total": len(runs),
            "completed": len(completed),
            "failed": len(failed),
            "failure_classes": sorted({r["failure_class"] for r in failed if r["failure_class"]}),
            "runtime_s": round(time.perf_counter() - started, 3),
            "peak_memory_mb": peak_memory_mb(),
        },
        "environment": environment_metadata(),
        "dependency_versions": dependency_versions(),
        "workdir": str(workdir) if workdir else "",
        "generated_at": datetime.now(UTC).isoformat(),
    }
