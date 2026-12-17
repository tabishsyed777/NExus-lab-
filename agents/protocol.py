"""Structured, schema-validated agent communication protocol.

Every agent-to-agent message is a Pydantic-validated ``AgentMessage``. Free-form
text lives only in ``objective``/``payload`` fields; routing, status, evidence
references and uncertainty are typed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

SCHEMA_VERSION: Literal["1.0"] = "1.0"

#: Canonical agent identifiers.
AGENT_IDS = [
    "PI",
    "LITERATURE",
    "GAP",
    "HYPOTHESIS",
    "DESIGN",
    "DATA",
    "CODEGEN",
    "EXECUTION",
    "STATS",
    "CRITIC",
    "REPLICATION",
    "MEMORY",
    "REPORT",
    "SAFETY",
    "META",
]
#: Non-agent recipients.
SPECIAL_RECIPIENTS = ["ORCHESTRATOR", "HUMAN"]


class MessageType(StrEnum):
    TASK_ASSIGNED = "TASK_ASSIGNED"
    TASK_ACK = "TASK_ACK"
    RESULT = "RESULT"
    ERROR = "ERROR"
    APPROVAL_REQUEST = "APPROVAL_REQUEST"
    REVIEW = "REVIEW"
    CONFLICT = "CONFLICT"
    HEARTBEAT = "HEARTBEAT"


class MessageStatus(StrEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    DEAD_LETTERED = "DEAD_LETTERED"


class UncertaintyLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class UncertaintyAssessment(BaseModel):
    level: UncertaintyLevel = UncertaintyLevel.MEDIUM
    rationale: str = ""
    sources_of_risk: list[str] = Field(default_factory=list)


class ArtifactRef(BaseModel):
    kind: str
    ref: str  # artifact id, path or external identifier
    sha256: str | None = None
    description: str = ""


class ErrorInfo(BaseModel):
    code: str
    message: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class AgentMessage(BaseModel):
    """The single wire format between agents, orchestrator and human."""

    message_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    session_id: str
    sender: str
    recipient: str
    task_id: str | None = None
    message_type: MessageType
    objective: str = Field(min_length=1)
    input_artifact_refs: list[ArtifactRef] = Field(default_factory=list)
    output_artifact_refs: list[ArtifactRef] = Field(default_factory=list)
    evidence_refs: list[ArtifactRef] = Field(default_factory=list)
    status: MessageStatus = MessageStatus.PENDING
    uncertainty: UncertaintyAssessment = Field(default_factory=UncertaintyAssessment)
    error: ErrorInfo | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    schema_version: Literal["1.0"] = SCHEMA_VERSION

    @model_validator(mode="after")
    def _validate_routing_and_status(self) -> AgentMessage:
        valid = set(AGENT_IDS) | set(SPECIAL_RECIPIENTS)
        if self.sender not in AGENT_IDS and self.sender not in SPECIAL_RECIPIENTS:
            raise ValueError(f"unknown sender: {self.sender}")
        if self.recipient not in valid:
            raise ValueError(f"unknown recipient: {self.recipient}")
        if self.sender == self.recipient:
            raise ValueError("an agent cannot message itself")
        if self.status in (MessageStatus.FAILED, MessageStatus.DEAD_LETTERED) and self.error is None:
            raise ValueError("failed/dead-lettered messages must carry error information")
        if (
            self.message_type == MessageType.RESULT
            and self.status == MessageStatus.COMPLETED
            and not self.output_artifact_refs
        ):
            raise ValueError("a completed RESULT must reference at least one output artifact")
        return self


class TaskEnvelope(BaseModel):
    """A unit of delegated work with dependencies and retry policy."""

    task_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    session_id: str
    task_type: str
    assigned_to: str
    objective: str
    payload: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    max_attempts: int = 2
    idempotency_key: str | None = None
    deadline: datetime | None = None


def make_message(
    *,
    session_id: str,
    sender: str,
    recipient: str,
    message_type: MessageType,
    objective: str,
    status: MessageStatus = MessageStatus.PENDING,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
    input_refs: list[ArtifactRef] | None = None,
    output_refs: list[ArtifactRef] | None = None,
    evidence_refs: list[ArtifactRef] | None = None,
    uncertainty: UncertaintyAssessment | None = None,
    error: ErrorInfo | None = None,
) -> AgentMessage:
    return AgentMessage(
        session_id=session_id,
        sender=sender,
        recipient=recipient,
        task_id=task_id,
        message_type=message_type,
        objective=objective,
        status=status,
        payload=payload or {},
        input_artifact_refs=input_refs or [],
        output_artifact_refs=output_refs or [],
        evidence_refs=evidence_refs or [],
        uncertainty=uncertainty or UncertaintyAssessment(),
        error=error,
    )
