"""Shared test fixtures for the NEXUS LAB test suite.

Every fixture is isolated: a fresh SQLite file per test, a fresh artifact
directory, and explicit settings objects (never the cached global settings).
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from agents.base import AgentContext
from configs import get_settings
from configs.settings import ModelSettings, ResearchSettings, SandboxSettings, Settings
from database import db as db_module
from database.migrations import run_migrations
from database.models import ResearchProject, ResearchSession
from experiments.executor import ExperimentExecutor
from knowledge_graph.graph import KnowledgeGraph
from memory.store import ResearchMemory
from model_providers.mock import MockProvider
from model_providers.router import ModelRouter
from research.artifacts import ArtifactStore
from sandbox.manager import SandboxManager

PROJECT_ROOT = Path(__file__).resolve().parents[1]

OBJECTIVE = (
    "Investigate the robustness and sample efficiency of reinforcement learning "
    "algorithms on grid-navigation tasks under observation noise."
)


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    db_module.reset_engine()
    yield
    get_settings.cache_clear()
    db_module.reset_engine()


@pytest.fixture()
def engine(tmp_path) -> Generator[Engine, None, None]:
    eng = create_engine(
        f"sqlite:///{tmp_path / 'nexus_test.db'}",
        connect_args={"check_same_thread": False},
    )
    run_migrations(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine) -> Generator[Session, None, None]:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    yield session
    session.rollback()
    session.close()


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        models=ModelSettings(mode="mock"),
        research=ResearchSettings(
            demo_seeds=[11],
            smoke_seeds=[11],
            demo_episodes=2,
            smoke_episodes=2,
            replication_enabled=True,
            require_experiment_approval=True,
            max_runtime_seconds=600,
            budget_usd=5.0,
        ),
        sandbox=SandboxSettings(
            backend="subprocess",
            timeout_seconds=180,
            max_cpu_seconds=120,
            max_memory_mb=2048,
        ),
    )


@pytest.fixture()
def project(db) -> ResearchProject:
    row = ResearchProject(name="test-project", objective=OBJECTIVE)
    db.add(row)
    db.flush()
    return row


@pytest.fixture()
def session_row(db, project) -> ResearchSession:
    row = ResearchSession(project_id=project.id, status="OBJECTIVE_RECEIVED")
    db.add(row)
    db.flush()
    return row


@pytest.fixture()
def router(settings, db, session_row) -> ModelRouter:
    return ModelRouter(settings, {"mock": MockProvider()}, db=db, session_id=session_row.id)


@pytest.fixture()
def artifacts(db, tmp_path, session_row) -> ArtifactStore:
    return ArtifactStore(db, tmp_path / "artifacts", session_id=session_row.id)


@pytest.fixture()
def memory(db, session_row) -> ResearchMemory:
    return ResearchMemory(db, session_id=session_row.id)


@pytest.fixture()
def kg(db) -> KnowledgeGraph:
    return KnowledgeGraph(db)


@pytest.fixture()
def sandbox(settings) -> SandboxManager:
    return SandboxManager(settings, PROJECT_ROOT)


@pytest.fixture()
def executor(db, sandbox, artifacts, settings) -> ExperimentExecutor:
    return ExperimentExecutor(db, sandbox, artifacts, settings)


@pytest.fixture()
def make_ctx(db, settings, router, artifacts, memory, kg, session_row):
    """Factory building an AgentContext wired to all test services."""

    def _make(state: dict | None = None, objective: str = OBJECTIVE, **services) -> AgentContext:
        return AgentContext(
            session_id=session_row.id,
            objective=objective,
            db=db,
            settings=settings,
            router=router,
            memory=memory,
            knowledge_graph=kg,
            artifacts=artifacts,
            services={"state": {} if state is None else state, **services},
        )

    return _make
