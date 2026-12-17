"""Experiment executor: generated code -> sandbox -> persisted results.

This is the only path through which experiment code is executed. It never runs
code on the host outside the sandbox manager.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from configs import Settings
from research.artifacts import ArtifactStore, sha256_bytes
from sandbox.manager import SandboxManager


@dataclass
class ExecutionOutcome:
    status: str  # completed | failed | rejected | timeout
    spec_hash: str
    source_hash: str
    driver_artifact_id: str | None = None
    spec_artifact_id: str | None = None
    results_artifact_id: str | None = None
    stdout_artifact_id: str | None = None
    stderr_artifact_id: str | None = None
    results: dict[str, Any] | None = None
    failure_class: str | None = None
    error: str | None = None
    sandbox: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "spec_hash": self.spec_hash,
            "source_hash": self.source_hash,
            "driver_artifact_id": self.driver_artifact_id,
            "spec_artifact_id": self.spec_artifact_id,
            "results_artifact_id": self.results_artifact_id,
            "stdout_artifact_id": self.stdout_artifact_id,
            "stderr_artifact_id": self.stderr_artifact_id,
            "failure_class": self.failure_class,
            "error": self.error,
            "sandbox": self.sandbox,
        }


class ExperimentExecutor:
    def __init__(
        self,
        db: Any,
        sandbox: SandboxManager,
        artifacts: ArtifactStore,
        settings: Settings,
    ) -> None:
        self.db = db
        self.sandbox = sandbox
        self.artifacts = artifacts
        self.settings = settings

    def execute(
        self,
        spec: dict[str, Any],
        driver_source: str,
        *,
        purpose: str = "experiment",
    ) -> ExecutionOutcome:
        spec_hash = spec.get("spec_hash", "")
        source_hash = sha256_bytes(driver_source.encode("utf-8"))
        short = source_hash[:8]

        driver_artifact = self.artifacts.save_text(
            "code", f"driver-{short}.py", driver_source, metadata={"purpose": purpose}
        )
        spec_artifact = self.artifacts.save_json(
            "spec", f"spec-{short}.json", spec, metadata={"purpose": purpose}
        )

        workdir = (
            Path(self.artifacts.root) / (self.artifacts.session_id or "shared") / "sandbox"
            / f"{purpose}-{short}"
        )
        outcome = self.sandbox.run_python(
            driver_source,
            workdir,
            files={"spec.json": json.dumps(spec, indent=2, sort_keys=True)},
            purpose=purpose,
        )

        stdout_artifact = self.artifacts.save_text(
            "log", f"stdout-{short}.log", outcome.result.stdout if outcome.result else ""
        )
        stderr_artifact = self.artifacts.save_text(
            "log", f"stderr-{short}.log", outcome.result.stderr if outcome.result else ""
        )

        base = {
            "spec_hash": spec_hash,
            "source_hash": source_hash,
            "driver_artifact_id": driver_artifact.id,
            "spec_artifact_id": spec_artifact.id,
            "stdout_artifact_id": stdout_artifact.id,
            "stderr_artifact_id": stderr_artifact.id,
            "sandbox": {
                "status": outcome.status,
                "backend": outcome.metadata.get("backend"),
                "backend_note": outcome.metadata.get("backend_note"),
                "wall_time_s": outcome.result.wall_time_s if outcome.result else None,
                "cpu_time_s": outcome.result.cpu_time_s if outcome.result else None,
                "peak_memory_mb": outcome.result.peak_memory_mb if outcome.result else None,
                "exit_code": outcome.result.exit_code if outcome.result else None,
                "workdir": outcome.workdir,
            },
        }

        if outcome.status == "rejected":
            issues = [i.message for i in outcome.validation.issues]
            return ExecutionOutcome(
                status="rejected",
                failure_class="static_validation_failed",
                error="; ".join(issues) or "static validation failed",
                **base,
            )
        if outcome.status != "completed":
            detail = outcome.result.error if outcome.result else None
            if not detail and outcome.result is not None:
                tail = (outcome.result.stderr or "").strip().splitlines()
                detail = f"sandbox exited with code {outcome.result.exit_code}"
                if tail:
                    detail += f": {tail[-1]}"
            return ExecutionOutcome(
                status=outcome.status,
                failure_class="timeout" if outcome.status == "timeout" else "sandbox_failure",
                error=detail or "sandbox execution failed",
                **base,
            )

        results_path = Path(outcome.workdir) / "results.json"
        if not results_path.exists():
            return ExecutionOutcome(
                status="failed",
                failure_class="missing_results",
                error="sandbox completed but produced no results.json",
                **base,
            )
        results = json.loads(results_path.read_text(encoding="utf-8"))
        results_artifact = self.artifacts.save_json(
            "results", f"results-{short}.json", results, metadata={"purpose": purpose}
        )
        return ExecutionOutcome(
            status="completed",
            results=results,
            results_artifact_id=results_artifact.id,
            **base,
        )
