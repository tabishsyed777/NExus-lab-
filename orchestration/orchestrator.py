"""Research orchestrator: drives a session through the lifecycle state machine.

The orchestrator owns the loop around the specialized agents:

- it selects the next agent from ``orchestration.lifecycle.STEP_PLAN``,
- builds the per-step ``AgentContext`` (state, db, model router, memory,
  knowledge graph, artifacts, sandbox executor),
- persists an ``AgentTask`` and an ``AgentMessage`` for every step,
- enforces safety controls (emergency stop, budget, time limit),
- pauses at the human approval gate and resumes after a decision,
- checkpoints the shared research state after every step so a session can be
  resumed exactly where it stopped.

It never fabricates evidence: a failed step fails the session instead of being
skipped silently.
"""

from __future__ import annotations

import json
import time
import traceback
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.base import AgentContext, AgentResult
from agents.protocol import (
    ErrorInfo,
    MessageStatus,
    MessageType,
    TaskEnvelope,
    make_message,
)
from agents.registry import get_agent
from configs import Settings
from configs.settings import PROJECT_ROOT
from database.models import AgentMessage as AgentMessageRow
from database.models import AgentTask, ApprovalRequest, ResearchSession
from knowledge_graph.graph import KnowledgeGraph
from memory.store import ResearchMemory
from model_providers.router import ModelRouter, build_default_router
from orchestration.lifecycle import MAIN_PATH, STEP_PLAN, ResearchState, is_terminal, next_state
from research.artifacts import ArtifactStore
from safety.approvals import create_approval, latest_pending
from safety.controls import BudgetExceededError, BudgetGuard, is_emergency_stopped

#: states whose agents can veto the pipeline
VETO_STATES = {
    ResearchState.SAFETY_REVIEW,
    ResearchState.DATA_PREPARATION,
    ResearchState.SANDBOX_EXECUTION,
}

#: states that pause the session for a human instead of failing it
PAUSE_STATES = {ResearchState.CRITICAL_REVIEW}

APPROVAL_KIND = "experiment"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _jsonable(value: Any) -> Any:
    """Round-trip through JSON so the checkpoint column always accepts it."""
    return json.loads(json.dumps(value, default=str))


@dataclass
class OrchestrationReport:
    session_id: str
    status: str
    current_state: str
    steps: int = 0
    completed_states: list[str] = field(default_factory=list)
    error: str | None = None
    awaiting_approval_id: str | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "status": self.status,
            "current_state": self.current_state,
            "steps": self.steps,
            "completed_states": self.completed_states,
            "error": self.error,
            "awaiting_approval_id": self.awaiting_approval_id,
            "reason": self.reason,
        }


class ResearchOrchestrator:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        session: ResearchSession,
        *,
        project_root: Path = PROJECT_ROOT,
        router: ModelRouter | None = None,
        artifacts: ArtifactStore | None = None,
        memory: ResearchMemory | None = None,
        knowledge_graph: KnowledgeGraph | None = None,
        executor: Any = None,
        academic_sources: Any = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.session = session
        self.project_root = project_root
        self.router = router or build_default_router(settings, db, session.id)
        self.artifacts = artifacts or ArtifactStore(db, settings.artifacts_dir, session.id)
        self.memory = memory or ResearchMemory(db, session.id)
        self.knowledge_graph = knowledge_graph or KnowledgeGraph(db)
        self.academic_sources = academic_sources
        if executor is None:
            from experiments.executor import ExperimentExecutor
            from sandbox.manager import SandboxManager

            executor = ExperimentExecutor(
                db, SandboxManager(settings, project_root), self.artifacts, settings
            )
        self.executor = executor
        self.state: dict[str, Any] = dict(session.checkpoint or {})

    # -- public API ---------------------------------------------------------
    def run(
        self, *, smoke: bool | None = None, max_steps: int | None = None
    ) -> OrchestrationReport:
        if self.session.status in ("completed", "cancelled"):
            return self._report(reason="session already finished")
        if smoke is not None:
            self.state["_smoke"] = smoke
        smoke = bool(self.state.get("_smoke", True))
        self.state.setdefault("_objective", self._objective())

        if self.session.started_at is None:
            self.session.started_at = _utcnow()
        self.session.status = "running"
        self.db.flush()

        report = self._report()
        guard = BudgetGuard(self.db)
        started_at = self.session.started_at
        if started_at is not None and started_at.tzinfo is None:
            # SQLite returns naive datetimes; the value is always stored in UTC
            started_at = started_at.replace(tzinfo=UTC)
        deadline = (
            started_at.timestamp() + self.session.time_limit_seconds
            if started_at is not None and self.session.time_limit_seconds
            else None
        )

        for _ in range(200):  # hard loop guard
            state = ResearchState(self.session.current_state)
            if is_terminal(state):
                self.session.status = (
                    "completed" if state == ResearchState.COMPLETED else state.value.lower()
                )
                if state == ResearchState.COMPLETED:
                    self.session.finished_at = _utcnow()
                self.db.flush()
                break

            if is_emergency_stopped(self.db):
                self._pause("emergency stop engaged")
                break
            if deadline is not None and time.time() > deadline:
                self._pause("session time limit exceeded")
                break
            try:
                guard.check(self.session)
            except BudgetExceededError as exc:
                self.session.status = "budget_exceeded"
                self.session.error = {"reason": str(exc)}
                self.db.flush()
                break

            if state == ResearchState.EXPERIMENT_APPROVAL:
                outcome = self._handle_approval()
                if outcome == "pause":
                    break
                continue  # approval resolved: state advanced

            step = STEP_PLAN.get(state)
            if step is None:
                self._fail(f"no agent step defined for state {state.value}")
                break
            agent_id, task_type = step
            result = self._execute_step(agent_id, task_type, state, smoke=smoke)
            if result is None:
                break  # _execute_step already failed/paused the session
            report.completed_states.append(state.value)

            action, reason = self._apply_result(state, result)
            if action == "fail":
                self._fail(reason)
                break
            if action == "pause":
                self._pause(reason)
                break

            following = next_state(state)
            self.session.current_state = (
                following.value if following is not None else ResearchState.COMPLETED.value
            )
            self.db.flush()

            report.steps += 1
            if max_steps is not None and report.steps >= max_steps:
                self._pause(f"step limit reached ({max_steps})")
                break

        report.status = self.session.status
        report.current_state = self.session.current_state
        report.error = (self.session.error or {}).get("reason") if self.session.error else None
        report.reason = self.state.get("_pause_reason", "")
        approval = latest_pending(self.db, self.session.id, APPROVAL_KIND)
        report.awaiting_approval_id = approval.id if approval else None
        return report

    def pause(self, reason: str = "paused by operator") -> None:
        self._pause(reason)
        self.db.flush()

    def cancel(self, reason: str = "cancelled by operator") -> None:
        self.session.status = "cancelled"
        self.session.current_state = ResearchState.CANCELLED.value
        self.session.error = {"reason": reason}
        self.session.finished_at = _utcnow()
        self.db.flush()

    # -- internals ----------------------------------------------------------
    def _report(self, reason: str = "") -> OrchestrationReport:
        return OrchestrationReport(
            session_id=self.session.id,
            status=self.session.status,
            current_state=self.session.current_state,
            reason=reason,
        )

    def _context(self, smoke: bool) -> AgentContext:
        services: dict[str, Any] = {"state": self.state, "smoke": smoke, "executor": self.executor}
        if self.academic_sources is not None:
            services["academic_sources"] = self.academic_sources
        return AgentContext(
            session_id=self.session.id,
            objective=self.state.get("_objective") or self._objective(),
            db=self.db,
            settings=self.settings,
            router=self.router,
            memory=self.memory,
            knowledge_graph=self.knowledge_graph,
            artifacts=self.artifacts,
            services=services,
        )

    def _objective(self) -> str:
        from database.models import ResearchProject

        project = self.db.get(ResearchProject, self.session.project_id)
        return project.objective if project is not None else "research objective"

    def _execute_step(
        self, agent_id: str, task_type: str, state: ResearchState, *, smoke: bool
    ) -> AgentResult | None:
        agent = get_agent(agent_id)
        objective = self.state.get("_objective") or self._objective()
        task = TaskEnvelope(
            session_id=self.session.id,
            task_type=task_type,
            assigned_to=agent_id,
            objective=objective,
        )
        row = AgentTask(
            id=task.task_id,
            session_id=self.session.id,
            agent_id=agent_id,
            task_type=task_type,
            state=state.value,
            payload={"objective": objective},
            status="running",
            attempts=1,
            started_at=_utcnow(),
        )
        self.db.add(row)
        self.db.flush()
        started = time.perf_counter()
        try:
            result = agent.execute(task, self._context(smoke))
        except Exception as exc:  # noqa: BLE001 - a failed step fails the session
            elapsed = round(time.perf_counter() - started, 3)
            row.status = "failed"
            row.finished_at = _utcnow()
            row.duration_s = elapsed
            row.error = {
                "type": type(exc).__name__,
                "message": str(exc)[:1000],
                "traceback": traceback.format_exc()[-4000:],
            }
            self._persist_message(
                task.task_id,
                agent_id,
                objective,
                MessageType.ERROR,
                MessageStatus.FAILED,
                payload={"agent": agent_id, "state": state.value},
                error=ErrorInfo(code=type(exc).__name__, message=str(exc)[:1000]),
            )
            self._fail(f"{agent_id} failed in {state.value}: {exc}")
            return None

        elapsed = round(time.perf_counter() - started, 3)
        row.status = "completed"
        row.finished_at = _utcnow()
        row.duration_s = elapsed
        row.result = {
            "summary": result.summary,
            "approved": result.approved,
            "decision": result.decision_summary,
            "uncertainty": result.uncertainty.model_dump(mode="json"),
        }
        self._persist_message(
            task.task_id,
            agent_id,
            objective,
            MessageType.RESULT if result.output_refs else MessageType.REVIEW,
            MessageStatus.COMPLETED,
            payload=result.payload,
            output_refs=result.output_refs,
            evidence_refs=result.evidence_refs,
            uncertainty=result.uncertainty,
        )
        self.db.flush()
        return result

    def _persist_message(
        self,
        task_id: str,
        sender: str,
        objective: str,
        message_type: MessageType,
        status: MessageStatus,
        *,
        payload: dict[str, Any] | None = None,
        output_refs: list | None = None,
        evidence_refs: list | None = None,
        uncertainty: Any = None,
        error: ErrorInfo | None = None,
    ) -> None:
        message = make_message(
            session_id=self.session.id,
            sender=sender,
            recipient="ORCHESTRATOR",
            message_type=message_type,
            objective=objective,
            status=status,
            task_id=task_id,
            payload=_jsonable(payload or {}),
            output_refs=output_refs,
            evidence_refs=evidence_refs,
            uncertainty=uncertainty,
            error=error,
        )
        self.db.add(
            AgentMessageRow(
                id=message.message_id,
                session_id=self.session.id,
                task_id=task_id,
                sender=message.sender,
                recipient=message.recipient,
                message_type=message.message_type.value,
                objective=message.objective,
                status=message.status.value,
                uncertainty=message.uncertainty.model_dump(mode="json"),
                input_refs=[r.model_dump() for r in message.input_artifact_refs],
                output_refs=[r.model_dump() for r in message.output_artifact_refs],
                evidence_refs=[r.model_dump() for r in message.evidence_refs],
                error=message.error.model_dump() if message.error else None,
                payload=message.payload,
            )
        )

    def _apply_result(self, state: ResearchState, result: AgentResult) -> tuple[str, str]:
        if state in VETO_STATES and not result.approved:
            return "fail", f"{state.value}: agent rejected the step ({result.decision_summary})"
        if state == ResearchState.SAFETY_REVIEW and result.payload.get("terminate"):
            return "fail", "objective blocked by the safety review"
        if state in PAUSE_STATES and result.payload.get("verdict") == "reject":
            return "pause", "scientific critic rejected the analysis; human review required"
        return "continue", ""

    def _handle_approval(self) -> str:
        requests = list(
            self.db.scalars(
                select(ApprovalRequest)
                .where(
                    ApprovalRequest.session_id == self.session.id,
                    ApprovalRequest.kind == APPROVAL_KIND,
                )
                .order_by(ApprovalRequest.created_at.desc())
            )
        )
        if any(r.status == "approved" for r in requests):
            following = next_state(ResearchState.EXPERIMENT_APPROVAL)
            self.session.current_state = (
                following.value if following else ResearchState.COMPLETED.value
            )
            self.db.flush()
            return "continue"
        if any(r.status == "rejected" for r in requests) and not any(
            r.status == "pending" for r in requests
        ):
            self._fail("experiment approval was rejected")
            return "pause"
        if not self.settings.research.require_experiment_approval:
            following = next_state(ResearchState.EXPERIMENT_APPROVAL)
            self.session.current_state = (
                following.value if following else ResearchState.COMPLETED.value
            )
            self.db.flush()
            return "continue"
        pending = latest_pending(self.db, self.session.id, APPROVAL_KIND)
        if pending is None:
            pending = create_approval(
                self.db,
                kind=APPROVAL_KIND,
                title="Approve the pre-registered experiment",
                payload={"spec_hash": self.state.get("spec", {}).get("spec_hash")},
                session_id=self.session.id,
                requested_by="ORCHESTRATOR",
            )
        self.session.status = "awaiting_approval"
        self.state["_pause_reason"] = f"waiting for approval {pending.id}"
        self._checkpoint()
        return "pause"

    def _pause(self, reason: str) -> None:
        self.session.status = "paused"
        self.state["_pause_reason"] = reason
        self._checkpoint()

    def _fail(self, reason: str) -> None:
        self.session.status = "failed"
        self.session.error = {"reason": reason}
        self.state["_pause_reason"] = reason
        self._checkpoint()

    def _checkpoint(self) -> None:
        self.session.checkpoint = _jsonable(self.state)
        self.db.flush()


def main_path_states() -> list[str]:
    """All states a session passes through (used for progress reporting)."""
    return [s.value for s in MAIN_PATH]
