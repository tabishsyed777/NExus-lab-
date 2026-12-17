"""Content-addressed artifact storage."""

from __future__ import annotations

import hashlib
import json

import pytest

from database.models import Artifact
from research.artifacts import ArtifactStore, sha256_bytes, sha256_file, stable_json_hash


@pytest.fixture()
def store(artifacts) -> ArtifactStore:
    return artifacts


def test_hash_helpers(tmp_path):
    assert sha256_bytes(b"abc") == hashlib.sha256(b"abc").hexdigest()
    path = tmp_path / "f.txt"
    path.write_bytes(b"hello")
    assert sha256_file(path) == hashlib.sha256(b"hello").hexdigest()
    assert stable_json_hash({"b": 1, "a": 2}) == stable_json_hash({"a": 2, "b": 1})
    assert stable_json_hash({"a": 1}) != stable_json_hash({"a": 2})


def test_save_text_registers_artifact(store):
    artifact = store.save_text("note", "hello.txt", "hello world", metadata={"k": "v"})
    assert artifact.id
    assert artifact.kind == "note"
    assert artifact.size_bytes == len(b"hello world")
    assert artifact.sha256 == sha256_bytes(b"hello world")
    assert artifact.metadata_ == {"k": "v"}
    assert store.get(artifact.id) is artifact
    assert store.exists(artifact.id)
    assert store.resolve(artifact).read_text() == "hello world"


def test_save_json_roundtrip(store):
    artifact = store.save_json("data", "d.json", {"z": 1, "a": [1, 2]})
    assert store.read_json(artifact.id) == {"a": [1, 2], "z": 1}
    assert store.read_json(artifact.id) == json.loads(store.resolve(artifact).read_text())


def test_save_file_copies(store, tmp_path):
    src = tmp_path / "source.bin"
    src.write_bytes(b"\x00\x01\x02")
    artifact = store.save_file("dataset", src)
    assert store.resolve(artifact).read_bytes() == b"\x00\x01\x02"
    named = store.save_file("dataset", src, name="renamed.bin")
    assert named.path.endswith("renamed.bin")
    with pytest.raises(FileNotFoundError):
        store.save_file("dataset", tmp_path / "missing.bin")


def test_names_and_kinds_are_sanitized(store):
    artifact = store.save_text("weird/kind", "../../evil name.txt", "x")
    path = store.resolve(artifact)
    assert path.parent.name == "weird_kind"
    assert path.name == ".._.._evil_name.txt"
    assert path.exists()


def test_get_unknown_and_exists(store):
    assert store.get("missing") is None
    assert store.exists("missing") is False
    with pytest.raises(KeyError):
        store.read_json("missing")


def test_resolve_rejects_escape(store, db, session_row):
    from database.models import Artifact as ArtifactModel

    outside = store.root.parent / "outside.txt"
    outside.write_text("secret")
    row = ArtifactModel(
        session_id=session_row.id, kind="evil", path=str(outside), sha256="x", size_bytes=1
    )
    db.add(row)
    db.flush()
    with pytest.raises(ValueError, match="escapes the artifact root"):
        store.resolve(row)


def test_list_and_manifest(store):
    a = store.save_text("alpha", "a.txt", "a")
    b = store.save_text("beta", "b.txt", "b")
    c = store.save_json("alpha", "c.json", {})
    assert {x.id for x in store.list_for_session()} == {a.id, b.id, c.id}
    assert {x.id for x in store.list_for_session(kind="alpha")} == {a.id, c.id}
    manifest = store.manifest()
    assert {m["id"] for m in manifest} == {a.id, b.id, c.id}
    assert all({"id", "kind", "path", "sha256", "size_bytes"} == set(m) for m in manifest)


def test_sessions_are_isolated(db, tmp_path):
    one = ArtifactStore(db, tmp_path / "root", session_id="s1")
    two = ArtifactStore(db, tmp_path / "root", session_id="s2")
    a1 = one.save_text("k", "a.txt", "one")
    b1 = two.save_text("k", "b.txt", "two")
    assert [a.id for a in one.list_for_session()] == [a1.id]
    assert [a.id for a in two.list_for_session()] == [b1.id]
    assert db.query(Artifact).count() == 2
