"""Human approval workflow: experiments, integrations, publications, policies."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import ApprovalRequest, AuditEvent

APPROVAL_KINDS = {
    "experiment",
    "integration",
    "publication",
    "policy",
    "budget",
    "agent_deployment",
}


class ApprovalError(ValueError):
    pass


def create_approval(
    db: Session,
    *,
    kind: str,
    title: str,
    payload: dict[str, Any] | None = None,
    session_id: str | None = None,
    requested_by: str = "system",
) -> ApprovalRequest:
    if kind not in APPROVAL_KINDS:
        raise ApprovalError(f"unknown approval kind: {kind}")
    request = ApprovalRequest(
        session_id=session_id,
        kind=kind,
        title=title,
        payload=payload or {},
        status="pending",
        requested_by=requested_by,
    )
    db.add(request)
    db.flush()
    return request


def decide_approval(
    db: Session,
    approval_id: str,
    *,
    approve: bool,
    decided_by: str,
    note: str = "",
) -> ApprovalRequest:
    request = db.get(ApprovalRequest, approval_id)
    if request is None:
        raise ApprovalError(f"unknown approval request: {approval_id}")
    if request.status != "pending":
        raise ApprovalError(f"approval {approval_id} already decided ({request.status})")
    request.status = "approved" if approve else "rejected"
    request.decided_by = decided_by
    request.decision_note = note
    request.decided_at = datetime.now(UTC)
    db.add(
        AuditEvent(
            session_id=request.session_id,
            actor=decided_by,
            action="approval.approved" if approve else "approval.rejected",
            object_type="approval_request",
            object_id=request.id,
            detail={"kind": request.kind, "title": request.title, "note": note},
        )
    )
    db.flush()
    return request


def pending_approvals(db: Session, session_id: str | None = None) -> list[ApprovalRequest]:
    stmt = select(ApprovalRequest).where(ApprovalRequest.status == "pending")
    if session_id:
        stmt = stmt.where(ApprovalRequest.session_id == session_id)
    return list(db.scalars(stmt.order_by(ApprovalRequest.created_at.asc())))


def latest_pending(db: Session, session_id: str, kind: str) -> ApprovalRequest | None:
    stmt = (
        select(ApprovalRequest)
        .where(
            ApprovalRequest.session_id == session_id,
            ApprovalRequest.kind == kind,
            ApprovalRequest.status == "pending",
        )
        .order_by(ApprovalRequest.created_at.desc())
    )
    return db.scalars(stmt).first()
