"""Versioned database migrations.

Each migration has a monotonically increasing version, a name and an ``apply``
function receiving a SQLAlchemy Connection. Applied versions are tracked in the
``schema_migrations`` table.

Policy: schema changes are always introduced as a new migration with explicit
DDL. Migration 0001 bootstraps the initial schema from the ORM metadata.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from database.models import Base


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Connection], None]


def _initial_schema(conn: Connection) -> None:
    Base.metadata.create_all(bind=conn)


MIGRATIONS: list[Migration] = [
    Migration(1, "initial_schema", _initial_schema),
]


def run_migrations(engine: Engine) -> list[int]:
    applied_now: list[int] = []
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, "
                "name VARCHAR(200) NOT NULL, "
                "applied_at VARCHAR(40) NOT NULL)"
            )
        )
        rows = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        applied = {row[0] for row in rows}
        for migration in sorted(MIGRATIONS, key=lambda m: m.version):
            if migration.version in applied:
                continue
            migration.apply(conn)
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, name, applied_at) "
                    "VALUES (:v, :n, :t)"
                ),
                {
                    "v": migration.version,
                    "n": migration.name,
                    "t": datetime.now(UTC).isoformat(),
                },
            )
            applied_now.append(migration.version)
    return applied_now


def current_version(engine: Engine) -> int:
    with engine.connect() as conn:
        exists = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'")
        ).fetchone()
        if not exists:
            return 0
        row = conn.execute(text("SELECT MAX(version) FROM schema_migrations")).fetchone()
        return int((row[0] if row else 0) or 0)
