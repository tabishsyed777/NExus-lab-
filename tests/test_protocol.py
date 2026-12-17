"""Agent communication protocol: message and task envelope validation."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from agents.protocol import (
    AGENT_IDS,
    SPECIAL_RECIPIENTS,
    AgentMessage,
    ArtifactRef,
    ErrorInfo,
    MessageStatus,
    MessageType,
    TaskEnvelope,
    UncertaintyAssessment,
    UncertaintyLevel,
    make_message,
)


def _msg(**overrides) -> AgentMessage:
    base: dict[str, Any] = dict(
        session_id="s1",
        sender="PI",
        recipient="ORCHESTRATOR",
        message_type=MessageType.TASK_ASSIGNED,
        objective="plan the work",
    )
    base.update(overrides)
    return AgentMessage(**base)


def test_agent_roster_is_complete():
    assert len(AGENT_IDS) == 15
    assert len(set(AGENT_IDS)) == 15
    assert "ORCHESTRATOR" in SPECIAL_RECIPIENTS
    assert "HUMAN" in SPECIAL_RECIPIENTS


def test_valid_message_defaults():
    message = _msg()
    assert message.status == MessageStatus.PENDING
    assert message.schema_version == "1.0"
    assert message.message_id
    assert message.timestamp.tzinfo is not None
    assert message.uncertainty.level == UncertaintyLevel.MEDIUM


def test_message_ids_are_unique():
    assert _msg().message_id != _msg().message_id


def test_unknown_sender_rejected():
    with pytest.raises(ValidationError, match="unknown sender"):
        _msg(sender="NOBODY")


def test_unknown_recipient_rejected():
    with pytest.raises(ValidationError, match="unknown recipient"):
        _msg(recipient="NOBODY")


def test_self_messaging_rejected():
    with pytest.raises(ValidationError, match="cannot message itself"):
        _msg(sender="PI", recipient="PI")


def test_human_recipient_allowed():
    assert _msg(recipient="HUMAN").recipient == "HUMAN"


def test_empty_objective_rejected():
    with pytest.raises(ValidationError):
        _msg(objective="")


def test_failed_message_requires_error():
    with pytest.raises(ValidationError, match="error information"):
        _msg(status=MessageStatus.FAILED)
    message = _msg(
        status=MessageStatus.FAILED,
        error=ErrorInfo(code="boom", message="failed", retryable=True),
    )
    assert message.error is not None
    assert message.error.retryable


def test_completed_result_requires_output_artifact():
    with pytest.raises(ValidationError, match="output artifact"):
        _msg(message_type=MessageType.RESULT, status=MessageStatus.COMPLETED)
    message = _msg(
        message_type=MessageType.RESULT,
        status=MessageStatus.COMPLETED,
        output_artifact_refs=[ArtifactRef(kind="report", ref="a1")],
    )
    assert message.output_artifact_refs[0].ref == "a1"


def test_invalid_schema_version_rejected():
    with pytest.raises(ValidationError):
        _msg(schema_version="2.0")


def test_make_message_helper():
    message = make_message(
        session_id="s1",
        sender="LITERATURE",
        recipient="PI",
        message_type=MessageType.RESULT,
        objective="literature done",
        status=MessageStatus.COMPLETED,
        output_refs=[ArtifactRef(kind="literature", ref="x")],
        uncertainty=UncertaintyAssessment(
            level=UncertaintyLevel.LOW, rationale="ok"
        ),
        payload={"n": 3},
    )
    assert message.payload == {"n": 3}
    assert message.sender == "LITERATURE"


def test_task_envelope_roundtrip():
    task = TaskEnvelope(
        session_id="s1",
        task_type="literature_review",
        assigned_to="LITERATURE",
        objective="review",
        depends_on=["t0"],
        max_attempts=3,
    )
    clone = TaskEnvelope.model_validate(task.model_dump())
    assert clone.task_id == task.task_id
    assert clone.depends_on == ["t0"]
    assert clone.max_attempts == 3
