"""Agent registry and discovery."""

from __future__ import annotations

from sqlalchemy.orm import Session

from agents.base import BaseAgent
from agents.discovery import (
    ExperimentDesignAgent,
    GapDiscoveryAgent,
    HypothesisGenerationAgent,
    LiteratureReviewAgent,
)
from agents.execution_chain import (
    DataEngineeringAgent,
    ExperimentExecutionAgent,
    ResearchCodeAgent,
    StatisticalAnalysisAgent,
)
from agents.governance import PrincipalInvestigator, SafetyComplianceAgent
from agents.meta import MetaLearningAgent
from agents.review import (
    ReplicationAgent,
    ResearchMemoryAgent,
    ScientificCriticAgent,
    ScientificReportAgent,
)

AGENT_CLASSES: list[type[BaseAgent]] = [
    PrincipalInvestigator,
    LiteratureReviewAgent,
    GapDiscoveryAgent,
    HypothesisGenerationAgent,
    ExperimentDesignAgent,
    DataEngineeringAgent,
    ResearchCodeAgent,
    ExperimentExecutionAgent,
    StatisticalAnalysisAgent,
    ScientificCriticAgent,
    ReplicationAgent,
    ResearchMemoryAgent,
    ScientificReportAgent,
    SafetyComplianceAgent,
    MetaLearningAgent,
]

AGENT_REGISTRY: dict[str, BaseAgent] = {cls().agent_id: cls() for cls in AGENT_CLASSES}


def get_agent(agent_id: str) -> BaseAgent:
    if agent_id not in AGENT_REGISTRY:
        raise KeyError(f"unknown agent: {agent_id}")
    return AGENT_REGISTRY[agent_id]


def list_agents() -> list[dict]:
    return [agent.describe() for agent in AGENT_REGISTRY.values()]


def by_capability(capability: str) -> list[BaseAgent]:
    return [a for a in AGENT_REGISTRY.values() if capability in a.capabilities]


def ensure_agent_rows(db: Session) -> None:
    """Seed the agents table from the registry (idempotent)."""
    from database.models import Agent

    for agent in AGENT_REGISTRY.values():
        row = db.get(Agent, agent.agent_id)
        if row is None:
            db.add(
                Agent(
                    id=agent.agent_id,
                    name=agent.name,
                    role=agent.role,
                    capabilities=list(agent.capabilities),
                    status="available",
                )
            )
        else:
            row.name = agent.name
            row.role = agent.role
            row.capabilities = list(agent.capabilities)
    db.flush()
