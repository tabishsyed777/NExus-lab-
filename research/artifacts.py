"""Content-addressed artifact storage with database registration.

Artifacts are the physical evidence of the laboratory: generated code, raw
experiment outputs, metrics, charts and reports. Every artifact is hashed with
SHA-256 and registered in the database so that findings can reference evidence
that provably exists.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Artifact

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_json_hash(data: Any) -> str:
    return sha256_bytes(json.dumps(data, sort_keys=True, default=str).encode())


class ArtifactStore:
    """Persists artifacts under ``root/<session>/<kind>/`` and registers them."""

    def __init__(self, db: Session, root: Path | str, session_id: str | None = None) -> None:
        self.db = db
        self.root = Path(root).resolve()
        self.session_id = session_id
        self.root.mkdir(parents=True, exist_ok=True)

    # -- path handling ------------------------------------------------------
    def _dir(self, kind: str) -> Path:
        scope = self.session_id or "shared"
        kind_safe = _SAFE_NAME.sub("_", kind)[:60] or "misc"
        path = (self.root / scope / kind_safe).resolve()
        if not str(path).startswith(str(self.root)):
            raise ValueError("artifact path escapes the artifact root")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _register(self, kind: str, path: Path, metadata: dict[str, Any] | None) -> Artifact:
        artifact = Artifact(
            session_id=self.session_id,
            kind=kind,
            path=str(path),
            sha256=sha256_file(path),
            size_bytes=path.stat().st_size,
            metadata_=metadata or {},
        )
        self.db.add(artifact)
        self.db.flush()
        return artifact

    # -- writers ------------------------------------------------------------
    def save_bytes(
        self, kind: str, name: str, data: bytes, metadata: dict[str, Any] | None = None
    ) -> Artifact:
        safe = _SAFE_NAME.sub("_", name)
        path = self._dir(kind) / safe
        path.write_bytes(data)
        return self._register(kind, path, metadata)

    def save_text(
        self, kind: str, name: str, text: str, metadata: dict[str, Any] | None = None
    ) -> Artifact:
        return self.save_bytes(kind, name, text.encode("utf-8"), metadata)

    def save_json(
        self, kind: str, name: str, data: Any, metadata: dict[str, Any] | None = None
    ) -> Artifact:
        return self.save_text(
            kind, name, json.dumps(data, indent=2, sort_keys=True, default=str), metadata
        )

    def save_file(
        self, kind: str, src: Path | str, name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Artifact:
        src = Path(src)
        if not src.is_file():
            raise FileNotFoundError(f"artifact source not found: {src}")
        safe = _SAFE_NAME.sub("_", name or src.name)
        dest = self._dir(kind) / safe
        shutil.copy2(src, dest)
        return self._register(kind, dest, metadata)

    # -- readers ------------------------------------------------------------
    def get(self, artifact_id: str) -> Artifact | None:
        return self.db.get(Artifact, artifact_id)

    def resolve(self, artifact: Artifact) -> Path:
        path = Path(artifact.path).resolve()
        if not str(path).startswith(str(self.root)):
            raise ValueError("artifact path escapes the artifact root")
        return path

    def exists(self, ref_id: str) -> bool:
        artifact = self.get(ref_id)
        if artifact is None:
            return False
        return Path(artifact.path).is_file()

    def read_json(self, artifact_id: str) -> Any:
        artifact = self.get(artifact_id)
        if artifact is None:
            raise KeyError(f"unknown artifact: {artifact_id}")
        return json.loads(self.resolve(artifact).read_text(encoding="utf-8"))

    def list_for_session(self, kind: str | None = None) -> list[Artifact]:
        stmt = select(Artifact).where(Artifact.session_id == self.session_id)
        if kind:
            stmt = stmt.where(Artifact.kind == kind)
        return list(self.db.scalars(stmt.order_by(Artifact.created_at.desc())))

    def manifest(self) -> list[dict[str, Any]]:
        return [
            {
                "id": a.id,
                "kind": a.kind,
                "path": a.path,
                "sha256": a.sha256,
                "size_bytes": a.size_bytes,
            }
            for a in self.list_for_session()
        ]
