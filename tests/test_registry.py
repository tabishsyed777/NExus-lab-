"""Agent registry: completeness, lookup, capability discovery and seeding."""

from __future__ import annotations

import pytest

from agents.protocol import AGENT_IDS
from agents.registry import (
    AGENT_CLASSES,
    AGENT_REGISTRY,
    by_capability,
    ensure_agent_rows,
    get_agent,
    list_agents,
)
from database.models import Agent


def test_registry_contains_all_agents():
    assert len(AGENT_CLASSES) == 15
    assert len(AGENT_REGISTRY) == 15
    assert set(AGENT_REGISTRY) == set(AGENT_IDS)
    assert len({cls.__name__ for cls in AGENT_CLASSES}) == 15


def test_every_agent_declares_identity():
    for agent_id, agent in AGENT_REGISTRY.items():
        assert agent.agent_id == agent_id
        assert agent.name
        assert agent.role
        assert isinstance(agent.capabilities, tuple)
        described = agent.describe()
        assert described["agent_id"] == agent_id
        assert described["capabilities"] == list(agent.capabilities)


def test_get_agent_and_unknown():
    assert get_agent("PI").agent_id == "PI"
    with pytest.raises(KeyError, match="unknown agent"):
        get_agent("NOPE")


def test_list_agents():
    agents = list_agents()
    assert len(agents) == 15
    assert {a["agent_id"] for a in agents} == set(AGENT_IDS)


def test_by_capability():
    planners = by_capability("planning")
    assert [a.agent_id for a in planners] == ["PI"]
    assert by_capability("does-not-exist") == []


def test_ensure_agent_rows_is_idempotent(db):
    ensure_agent_rows(db)
    db.commit()
    assert db.query(Agent).count() == 15
    ensure_agent_rows(db)
    db.commit()
    assert db.query(Agent).count() == 15
    row = db.get(Agent, "PI")
    assert row.status == "available"
    assert "planning" in row.capabilities
