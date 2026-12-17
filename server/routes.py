"""HTTP API routes for projects, sessions, research runs, approvals and controls."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.registry import get_agent, list_agents
from configs import Settings
from database.models import (
    AgentMessage,
    AgentTask,
    ApprovalRequest,
    Artifact,
    ExperimentRun,
    ExperimentSpec,
    Finding,
    ResearchProject,
    ResearchSession,
)
from knowledge_graph.graph import KnowledgeGraph
from memory.retrieval import MemoryRetriever
from memory.store import ResearchMemory
from model_providers.router import build_default_router
from orchestration.orchestrator import ResearchOrchestrator, main_path_states
from safety.approvals import ApprovalError, decide_approval, pending_approvals
from safety.controls import is_emergency_stopped, set_emergency_stop
from server.deps import get_db, get_settings_dep
from server.schemas import (
    ApprovalDecision,
    EmergencyStopRequest,
    ProjectCreate,
    RunRequest,
    SessionCreate,
)

router = APIRouter(prefix="/api")

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings_dep)]


# ---------------------------------------------------------------------------
# serializers
# ---------------------------------------------------------------------------
def _get_or_404(db: Session, model: Any, row_id: str, name: str) -> Any:
    row = db.get(model, row_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{name} not found: {row_id}")
    return row


def _session_dict(session: ResearchSession) -> dict[str, Any]:
    return {
        "id": session.id,
        "project_id": session.project_id,
        "status": session.status,
        "current_state": session.current_state,
        "iteration": session.iteration,
        "max_iterations": session.max_iterations,
        "budget_limit_usd": session.budget_limit_usd,
        "budget_used_usd": session.budget_used_usd,
        "time_limit_seconds": session.time_limit_seconds,
        "model_mode": session.model_mode,
        "started_at": session.started_at,
        "finished_at": session.finished_at,
        "error": session.error,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


def _artifact_dict(artifact: Artifact) -> dict[str, Any]:
    return {
        "id": artifact.id,
        "session_id": artifact.session_id,
        "kind": artifact.kind,
        "path": artifact.path,
        "sha256": artifact.sha256,
        "size_bytes": artifact.size_bytes,
        "metadata": artifact.metadata_,
        "created_at": artifact.created_at,
    }


def _task_dict(task: AgentTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "session_id": task.session_id,
        "agent_id": task.agent_id,
        "task_type": task.task_type,
        "state": task.state,
        "status": task.status,
        "attempts": task.attempts,
        "result": task.result,
        "error": task.error,
        "duration_s": task.duration_s,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
    }


def _message_dict(message: AgentMessage) -> dict[str, Any]:
    return {
        "id": message.id,
        "session_id": message.session_id,
        "task_id": message.task_id,
        "sender": message.sender,
        "recipient": message.recipient,
        "message_type": message.message_type,
        "objective": message.objective,
        "status": message.status,
        "uncertainty": message.uncertainty,
        "output_refs": message.output_refs,
        "evidence_refs": message.evidence_refs,
        "error": message.error,
        "payload": message.payload,
        "created_at": message.created_at,
    }


def _approval_dict(request: ApprovalRequest) -> dict[str, Any]:
    return {
        "id": request.id,
        "session_id": request.session_id,
        "kind": request.kind,
        "title": request.title,
        "payload": request.payload,
        "status": request.status,
        "requested_by": request.requested_by,
        "decided_by": request.decided_by,
        "decision_note": request.decision_note,
        "decided_at": request.decided_at,
        "created_at": request.created_at,
    }


# ---------------------------------------------------------------------------
# system
# ---------------------------------------------------------------------------
@router.get("/health")
def health(db: DbSession, settings: AppSettings) -> dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": "0.1.0",
        "environment": settings.environment,
        "emergency_stop": is_emergency_stopped(db),
    }


@router.get("/settings")
def safe_settings(settings: AppSettings) -> dict[str, Any]:
    return settings.safe_dump()


@router.get("/agents")
def agents() -> list[dict[str, Any]]:
    return list_agents()


@router.get("/agents/{agent_id}")
def agent_detail(agent_id: str) -> dict[str, Any]:
    try:
        return get_agent(agent_id).describe()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/models")
def models(settings: AppSettings) -> dict[str, Any]:
    return build_default_router(settings).stats()


@router.get("/stats")
def stats(db: DbSession) -> dict[str, Any]:
    def count(model: Any) -> int:
        return len(db.scalars(select(model)).all())

    return {
        "projects": count(ResearchProject),
        "sessions": count(ResearchSession),
        "experiment_specs": count(ExperimentSpec),
        "experiment_runs": count(ExperimentRun),
        "findings": count(Finding),
        "artifacts": count(Artifact),
        "pending_approvals": len(pending_approvals(db)),
        "emergency_stop": is_emergency_stopped(db),
    }


# ---------------------------------------------------------------------------
# projects and sessions
# ---------------------------------------------------------------------------
@router.post("/projects", status_code=201)
def create_project(body: ProjectCreate, db: DbSession) -> dict[str, Any]:
    project = ResearchProject(
        name=body.name, objective=body.objective, domain=body.domain
    )
    db.add(project)
    db.flush()
    return {
        "id": project.id,
        "name": project.name,
        "objective": project.objective,
        "domain": project.domain,
        "status": project.status,
    }


@router.get("/projects")
def list_projects(db: DbSession) -> list[dict[str, Any]]:
    rows = db.scalars(select(ResearchProject).order_by(ResearchProject.created_at.desc())).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "objective": r.objective,
            "domain": r.domain,
            "status": r.status,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/projects/{project_id}")
def get_project(project_id: str, db: DbSession) -> dict[str, Any]:
    project = _get_or_404(db, ResearchProject, project_id, "project")
    return {
        "id": project.id,
        "name": project.name,
        "objective": project.objective,
        "domain": project.domain,
        "status": project.status,
        "config": project.config,
    }


@router.post("/projects/{project_id}/sessions", status_code=201)
def create_session(
    project_id: str, body: SessionCreate, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    _get_or_404(db, ResearchProject, project_id, "project")
    session = ResearchSession(
        project_id=project_id,
        status="OBJECTIVE_RECEIVED",
        current_state="OBJECTIVE_RECEIVED",
        max_iterations=body.max_iterations or settings.research.max_iterations,
        budget_limit_usd=body.budget_limit_usd or settings.research.budget_usd,
        time_limit_seconds=body.time_limit_seconds or settings.research.max_runtime_seconds,
        model_mode=body.model_mode or settings.models.mode,
    )
    db.add(session)
    db.flush()
    return _session_dict(session)


@router.get("/sessions")
def list_sessions(
    db: DbSession, project_id: str | None = Query(default=None)
) -> list[dict[str, Any]]:
    stmt = select(ResearchSession).order_by(ResearchSession.created_at.desc())
    if project_id:
        stmt = stmt.where(ResearchSession.project_id == project_id)
    return [_session_dict(s) for s in db.scalars(stmt).all()]


@router.get("/sessions/{session_id}")
def get_session(session_id: str, db: DbSession) -> dict[str, Any]:
    session = _get_or_404(db, ResearchSession, session_id, "session")
    return {
        **_session_dict(session),
        "checkpoint_keys": sorted((session.checkpoint or {}).keys()),
        "lifecycle": main_path_states(),
    }


def _run_session(
    session: ResearchSession, body: RunRequest, db: Session, settings: Settings
) -> dict[str, Any]:
    if session.status in ("completed", "cancelled"):
        raise HTTPException(status_code=409, detail=f"session is {session.status}")
    orchestrator = ResearchOrchestrator(db, settings, session)
    report = orchestrator.run(smoke=body.smoke, max_steps=body.max_steps)
    return {**report.to_dict(), "session": _session_dict(session)}


@router.post("/sessions/{session_id}/run")
def run_session(
    session_id: str, body: RunRequest, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    session = _get_or_404(db, ResearchSession, session_id, "session")
    return _run_session(session, body, db, settings)


@router.post("/sessions/{session_id}/resume")
def resume_session(
    session_id: str, body: RunRequest, db: DbSession, settings: AppSettings
) -> dict[str, Any]:
    session = _get_or_404(db, ResearchSession, session_id, "session")
    if session.status not in ("paused", "awaiting_approval", "budget_exceeded", "running"):
        raise HTTPException(status_code=409, detail=f"session cannot resume from {session.status}")
    return _run_session(session, body, db, settings)


@router.post("/sessions/{session_id}/pause")
def pause_session(session_id: str, db: DbSession, settings: AppSettings) -> dict[str, Any]:
    session = _get_or_404(db, ResearchSession, session_id, "session")
    ResearchOrchestrator(db, settings, session).pause()
    return _session_dict(session)


@router.post("/sessions/{session_id}/cancel")
def cancel_session(session_id: str, db: DbSession, settings: AppSettings) -> dict[str, Any]:
    session = _get_or_404(db, ResearchSession, session_id, "session")
    ResearchOrchestrator(db, settings, session).cancel()
    return _session_dict(session)


@router.get("/sessions/{session_id}/tasks")
def session_tasks(session_id: str, db: DbSession) -> list[dict[str, Any]]:
    _get_or_404(db, ResearchSession, session_id, "session")
    rows = db.scalars(
        select(AgentTask).where(AgentTask.session_id == session_id).order_by(AgentTask.created_at)
    ).all()
    return [_task_dict(t) for t in rows]


@router.get("/sessions/{session_id}/messages")
def session_messages(session_id: str, db: DbSession) -> list[dict[str, Any]]:
    _get_or_404(db, ResearchSession, session_id, "session")
    rows = db.scalars(
        select(AgentMessage)
        .where(AgentMessage.session_id == session_id)
        .order_by(AgentMessage.created_at)
    ).all()
    return [_message_dict(m) for m in rows]


@router.get("/sessions/{session_id}/artifacts")
def session_artifacts(session_id: str, db: DbSession) -> list[dict[str, Any]]:
    _get_or_404(db, ResearchSession, session_id, "session")
    rows = db.scalars(
        select(Artifact).where(Artifact.session_id == session_id).order_by(Artifact.created_at)
    ).all()
    return [_artifact_dict(a) for a in rows]


@router.get("/sessions/{session_id}/graph")
def session_graph(session_id: str, db: DbSession) -> dict[str, Any]:
    _get_or_404(db, ResearchSession, session_id, "session")
    return KnowledgeGraph(db).session_graph(session_id)


@router.get("/sessions/{session_id}/memory")
def session_memory(
    session_id: str,
    db: DbSession,
    q: str | None = Query(default=None, description="optional semantic query"),
    k: int = Query(default=5, ge=1, le=50),
) -> dict[str, Any]:
    _get_or_404(db, ResearchSession, session_id, "session")
    memory = ResearchMemory(db, session_id)
    if q:
        hits = MemoryRetriever(memory).search(q, k=k)
        return {"query": q, "hits": [asdict(hit) for hit in hits]}
    records = memory.list()
    return {
        "query": None,
        "records": [
            {
                "id": r.id,
                "category": r.category,
                "content": r.content,
                "verification_status": r.verification_status,
                "tags": r.tags,
                "provenance": r.provenance,
                "created_at": r.created_at,
            }
            for r in records
        ],
    }


@router.get("/sessions/{session_id}/approvals")
def session_approvals(
    session_id: str, db: DbSession, status: str | None = Query(default=None)
) -> list[dict[str, Any]]:
    _get_or_404(db, ResearchSession, session_id, "session")
    stmt = select(ApprovalRequest).where(ApprovalRequest.session_id == session_id)
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    return [_approval_dict(a) for a in db.scalars(stmt).all()]


# ---------------------------------------------------------------------------
# approvals
# ---------------------------------------------------------------------------
@router.get("/approvals")
def list_approvals(
    db: DbSession, status: str | None = Query(default=None), session_id: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc())
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    if session_id:
        stmt = stmt.where(ApprovalRequest.session_id == session_id)
    return [_approval_dict(a) for a in db.scalars(stmt).all()]


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: str, body: ApprovalDecision, db: DbSession) -> dict[str, Any]:
    try:
        request = decide_approval(
            db,
            approval_id,
            approve=body.approve,
            decided_by=body.decided_by,
            note=body.note,
        )
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _approval_dict(request)


# ---------------------------------------------------------------------------
# artifacts
# ---------------------------------------------------------------------------
@router.get("/artifacts/{artifact_id}")
def artifact_detail(artifact_id: str, db: DbSession) -> dict[str, Any]:
    return _artifact_dict(_get_or_404(db, Artifact, artifact_id, "artifact"))


@router.get("/artifacts/{artifact_id}/content")
def artifact_content(artifact_id: str, db: DbSession):
    artifact = _get_or_404(db, Artifact, artifact_id, "artifact")
    path = Path(artifact.path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="artifact file is missing on disk")
    try:
        return {
            "artifact_id": artifact.id,
            "kind": artifact.kind,
            "sha256": artifact.sha256,
            "content": path.read_text(encoding="utf-8"),
        }
    except UnicodeDecodeError:
        return FileResponse(path, media_type="application/octet-stream", filename=path.name)


# ---------------------------------------------------------------------------
# controls
# ---------------------------------------------------------------------------
@router.get("/controls")
def controls(db: DbSession) -> dict[str, Any]:
    return {"emergency_stop": is_emergency_stopped(db)}


@router.post("/controls/emergency-stop")
def emergency_stop(body: EmergencyStopRequest, db: DbSession) -> dict[str, Any]:
    flag = set_emergency_stop(db, body.engaged, reason=body.reason)
    return {"emergency_stop": flag.value == "engaged", "reason": body.reason}
