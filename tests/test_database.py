"""Database layer: migrations, models, engine and session lifecycle."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import database.db as db_module
from database.migrations import current_version, run_migrations
from database.models import (
    Agent,
    AgentMessage,
    Base,
    ExperimentRun,
    ExperimentSpec,
    Finding,
    Hypothesis,
    ResearchProject,
    ResearchSession,
)


def test_initial_migration_creates_all_tables(engine):
    tables = set(inspect(engine).get_table_names())
    expected = set(Base.metadata.tables) | {"schema_migrations"}
    assert expected <= tables
    assert current_version(engine) == 1


def test_migrations_are_idempotent(engine):
    assert run_migrations(engine) == []
    assert current_version(engine) == 1


def test_current_version_zero_without_migrations(tmp_path):
    from sqlalchemy import create_engine

    eng = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    try:
        assert current_version(eng) == 0
    finally:
        eng.dispose()


def test_models_roundtrip_with_defaults(db):
    project = ResearchProject(name="p", objective="o")
    db.add(project)
    db.flush()
    session = ResearchSession(project_id=project.id)
    db.add(session)
    db.flush()

    task = AgentMessage(session_id=session.id, sender="PI", recipient="ORCHESTRATOR",
                        message_type="TASK_ASSIGNED", objective="do", status="PENDING")
    db.add(task)
    db.flush()

    assert project.id and session.id and task.id
    assert session.status == "OBJECTIVE_RECEIVED"
    assert session.budget_used_usd == 0.0
    assert task.schema_version == "1.0"
    assert task.created_at is not None
    assert db.get(ResearchSession, session.id).project_id == project.id


def test_models_have_unique_constraints(db):
    db.add(Agent(id="a1", name="dup", role="r"))
    db.add(Agent(id="a2", name="dup", role="r"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_research_entities_roundtrip(db, session_row):
    hyp = Hypothesis(session_id=session_row.id, statement="S")
    db.add(hyp)
    db.flush()
    spec = ExperimentSpec(
        session_id=session_row.id, hypothesis_id=hyp.id, name="n",
        spec={"a": 1}, spec_hash="h" * 64,
    )
    db.add(spec)
    db.flush()
    run = ExperimentRun(spec_id=spec.id, session_id=session_row.id, algorithm="ppo", seed=3)
    db.add(run)
    db.flush()
    finding = Finding(session_id=session_row.id, statement="f")
    db.add(finding)
    db.flush()
    assert db.get(ExperimentRun, run.id).algorithm == "ppo"
    assert db.get(Finding, finding.id).status == "UNVERIFIED"


def test_session_scope_commits_and_rolls_back(engine):
    db_module.reset_engine()
    db_module._engine = engine
    db_module._SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with db_module.session_scope() as session:
            session.add(ResearchProject(name="committed", objective="o"))
        with pytest.raises(RuntimeError), db_module.session_scope() as session:
            session.add(ResearchProject(name="rolled-back", objective="o"))
            raise RuntimeError("boom")
        with db_module.session_scope() as session:
            names = [p.name for p in session.query(ResearchProject).all()]
        assert names == ["committed"]
    finally:
        db_module.reset_engine()


def test_init_db_uses_configured_url(monkeypatch, tmp_path):
    target = tmp_path / "fresh.db"
    monkeypatch.setenv("NEXUS_DATABASE_URL", f"sqlite:///{target}")
    db_module.reset_engine()
    try:
        db_module.init_db()
        with db_module.get_engine().connect() as conn:
            assert conn.execute(
                text("SELECT name FROM sqlite_master WHERE name='research_sessions'")
            ).fetchone()
        assert current_version(db_module.get_engine()) == 1
    finally:
        db_module.reset_engine()


def test_reset_engine_releases_globals(engine):
    db_module.reset_engine()
    db_module._engine = engine
    db_module._SessionLocal = sessionmaker(bind=engine)
    db_module.reset_engine()
    assert db_module._engine is None
    assert db_module._SessionLocal is None
