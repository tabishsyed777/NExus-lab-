"""Persistent research memory with provenance and verification status.

Six memory categories are maintained separately. Unverified statements can
never be promoted to established knowledge without evidence references.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import AuditEvent, MemoryRecord


class MemoryCategory(StrEnum):
    SHORT_TERM_SESSION = "short_term_session"
    LONG_TERM_RESEARCH = "long_term_research"
    EXPERIMENTAL = "experimental"
    SCIENTIFIC_LITERATURE = "scientific_literature"
    AGENT_PERFORMANCE = "agent_performance"
    FAILED_EXPERIMENT = "failed_experiment"


class VerificationStatus(StrEnum):
    UNVERIFIED = "UNVERIFIED"
    SUPPORTED = "SUPPORTED"
    CONFIRMED = "CONFIRMED"
    REFUTED = "REFUTED"
    SUPERSEDED = "SUPERSEDED"


#: Allowed promotion transitions. UNVERIFIED -> CONFIRMED is deliberately absent.
_ALLOWED_TRANSITIONS: dict[VerificationStatus, set[VerificationStatus]] = {
    VerificationStatus.UNVERIFIED: {VerificationStatus.SUPPORTED, VerificationStatus.REFUTED},
    VerificationStatus.SUPPORTED: {
        VerificationStatus.CONFIRMED,
        VerificationStatus.REFUTED,
        VerificationStatus.SUPERSEDED,
    },
    VerificationStatus.CONFIRMED: {VerificationStatus.SUPERSEDED, VerificationStatus.REFUTED},
    VerificationStatus.REFUTED: {VerificationStatus.SUPERSEDED},
    VerificationStatus.SUPERSEDED: set(),
}

#: Statuses that count as "established knowledge".
ESTABLISHED = {VerificationStatus.CONFIRMED}


class MemoryError_(ValueError):
    pass


class ResearchMemory:
    def __init__(self, db: Session, session_id: str | None = None) -> None:
        self.db = db
        self.session_id = session_id

    def record(
        self,
        category: MemoryCategory,
        content: str,
        *,
        provenance: dict[str, Any] | None = None,
        verification_status: VerificationStatus = VerificationStatus.UNVERIFIED,
        tags: list[str] | None = None,
        session_id: str | None = None,
    ) -> MemoryRecord:
        if not content.strip():
            raise MemoryError_("memory content must not be empty")
        record = MemoryRecord(
            session_id=session_id if session_id is not None else self.session_id,
            category=category.value,
            content=content.strip(),
            provenance=provenance or {},
            verification_status=verification_status.value,
            tags=tags or [],
        )
        self.db.add(record)
        self.db.flush()
        return record

    def get(self, record_id: str) -> MemoryRecord | None:
        return self.db.get(MemoryRecord, record_id)

    def promote(
        self,
        record_id: str,
        target: VerificationStatus,
        *,
        evidence_refs: list[dict[str, Any]] | None = None,
        reason: str = "",
    ) -> MemoryRecord:
        record = self.get(record_id)
        if record is None:
            raise MemoryError_(f"unknown memory record: {record_id}")
        current = VerificationStatus(record.verification_status)
        if target not in _ALLOWED_TRANSITIONS[current]:
            raise MemoryError_(f"illegal promotion {current.value} -> {target.value}")
        if target in ESTABLISHED and not (evidence_refs or record.provenance.get("evidence_refs")):
            raise MemoryError_("cannot promote to CONFIRMED without evidence references")
        record.verification_status = target.value
        provenance = dict(record.provenance or {})
        if evidence_refs:
            provenance["evidence_refs"] = evidence_refs
        provenance.setdefault("promotion_history", []).append(
            {"from": current.value, "to": target.value, "reason": reason}
        )
        record.provenance = provenance
        self.db.add(
            AuditEvent(
                session_id=record.session_id,
                actor="MEMORY",
                action="memory.promote",
                object_type="memory_record",
                object_id=record.id,
                detail={"from": current.value, "to": target.value, "reason": reason},
            )
        )
        self.db.flush()
        return record

    def list(
        self,
        category: MemoryCategory | None = None,
        verification: VerificationStatus | None = None,
        session_id: str | None = None,
    ) -> list[MemoryRecord]:
        sid = session_id if session_id is not None else self.session_id
        stmt = select(MemoryRecord)
        if sid:
            stmt = stmt.where(MemoryRecord.session_id == sid)
        if category:
            stmt = stmt.where(MemoryRecord.category == category.value)
        if verification:
            stmt = stmt.where(MemoryRecord.verification_status == verification.value)
        return list(self.db.scalars(stmt.order_by(MemoryRecord.created_at.desc())))
