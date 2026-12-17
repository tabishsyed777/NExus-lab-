"""Agent base interface and execution context.

An agent receives a ``TaskEnvelope`` and returns an ``AgentResult``. The
orchestrator converts results into persistent ``AgentMessage`` records and
verifies that every referenced output artifact actually exists before the task
is marked complete.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from agents.protocol import (
    ArtifactRef,
    TaskEnvelope,
    UncertaintyAssessment,
    UncertaintyLevel,
)
from configs import Settings


@dataclass
class AgentContext:
    """Everything an agent may use during one task execution."""

    session_id: str
    objective: str
    db: Session
    settings: Settings
    router: Any = None  # ModelRouter (duck-typed to avoid a circular import)
    memory: Any = None  # ResearchMemory
    knowledge_graph: Any = None  # KnowledgeGraph
    artifacts: Any = None  # ArtifactStore
    services: dict[str, Any] = field(default_factory=dict)

    def service(self, name: str) -> Any:
        if name not in self.services:
            raise KeyError(f"service not available in this context: {name}")
        return self.services[name]


@dataclass
class AgentResult:
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)
    output_refs: list[ArtifactRef] = field(default_factory=list)
    evidence_refs: list[ArtifactRef] = field(default_factory=list)
    uncertainty: UncertaintyAssessment = field(default_factory=UncertaintyAssessment)
    approved: bool = True
    decision_summary: str = ""


class BaseAgent(abc.ABC):
    """Common interface for all 15 specialized agents."""

    agent_id: str
    name: str
    role: str
    capabilities: tuple[str, ...] = ()

    def __init__(self) -> None:
        if not getattr(self, "agent_id", None):
            raise ValueError("agents must declare an agent_id")

    @abc.abstractmethod
    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        """Perform the task. Must not fabricate evidence."""

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def uncertainty(
        level: UncertaintyLevel, rationale: str, risks: list[str] | None = None
    ) -> UncertaintyAssessment:
        return UncertaintyAssessment(
            level=level, rationale=rationale, sources_of_risk=risks or []
        )

    def describe(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "role": self.role,
            "capabilities": list(self.capabilities),
        }


def narrative(ctx: AgentContext, prompt: str, fallback: str) -> str:
    """Use a real model when configured; never inject mock text into reports."""
    if ctx.router is None or ctx.settings.models.mode == "mock":
        return fallback
    from model_providers.base import ChatMessage, ModelRequest, ModelRole

    try:
        response = ctx.router.complete(
            ModelRequest(
                messages=[ChatMessage(role="user", content=prompt)],
                temperature=ctx.settings.models.temperature,
                max_tokens=min(400, ctx.settings.models.max_tokens),
            ),
            role=ModelRole.SUMMARY,
        )
        text = response.text.strip()
        return text or fallback
    except Exception:
        return fallback
