"""Research memory: verification policy, provenance and offline retrieval."""

from __future__ import annotations

import pytest

from database.models import AuditEvent
from memory.retrieval import MemoryRetriever
from memory.store import (
    ESTABLISHED,
    MemoryCategory,
    MemoryError_,
    ResearchMemory,
    VerificationStatus,
)


def _record(memory: ResearchMemory, content: str = "PPO outperforms random",
            category: MemoryCategory = MemoryCategory.LONG_TERM_RESEARCH, **kwargs):
    return memory.record(category, content, **kwargs)


def test_record_persists_fields(memory):
    record = _record(memory, "  claim text  ", provenance={"source": "x"}, tags=["t"])
    assert record.content == "claim text"
    assert record.category == MemoryCategory.LONG_TERM_RESEARCH.value
    assert record.verification_status == VerificationStatus.UNVERIFIED.value
    assert record.tags == ["t"]
    assert record.session_id is not None


def test_record_rejects_empty_content(memory):
    with pytest.raises(MemoryError_, match="must not be empty"):
        _record(memory, "   ")


def test_get_and_list_filters(memory):
    first = _record(memory, "first")
    _record(memory, "second", category=MemoryCategory.FAILED_EXPERIMENT)
    assert memory.get(first.id).content == "first"
    assert memory.get("missing") is None
    assert len(memory.list()) == 2
    assert [r.content for r in memory.list(category=MemoryCategory.FAILED_EXPERIMENT)] == ["second"]
    assert memory.list(verification=VerificationStatus.CONFIRMED) == []


def test_list_scopes_by_session(memory):
    _record(memory, "own session")
    _record(memory, "other session", session_id="someone-else")
    assert [r.content for r in memory.list()] == ["own session"]
    assert len(memory.list(session_id="someone-else")) == 1


def test_unverified_cannot_jump_to_confirmed(memory):
    record = _record(memory)
    with pytest.raises(MemoryError_, match="illegal promotion"):
        memory.promote(record.id, VerificationStatus.CONFIRMED)


def test_confirmed_requires_evidence(memory):
    record = _record(memory)
    memory.promote(record.id, VerificationStatus.SUPPORTED)
    with pytest.raises(MemoryError_, match="without evidence"):
        memory.promote(record.id, VerificationStatus.CONFIRMED)


def test_legal_promotion_path_with_evidence(memory):
    record = _record(memory)
    memory.promote(record.id, VerificationStatus.SUPPORTED, reason="stats")
    memory.promote(
        record.id,
        VerificationStatus.CONFIRMED,
        evidence_refs=[{"kind": "analysis", "ref": "a1"}],
        reason="replicated",
    )
    refreshed = memory.get(record.id)
    assert refreshed.verification_status == VerificationStatus.CONFIRMED.value
    assert refreshed.provenance["evidence_refs"] == [{"kind": "analysis", "ref": "a1"}]
    history = refreshed.provenance["promotion_history"]
    assert [h["to"] for h in history] == ["SUPPORTED", "CONFIRMED"]
    audit = memory.db.query(AuditEvent).filter(AuditEvent.action == "memory.promote").all()
    assert len(audit) == 2


def test_promotion_history_reuses_existing_evidence(memory):
    record = _record(memory, provenance={"evidence_refs": [{"ref": "pre"}]})
    memory.promote(record.id, VerificationStatus.SUPPORTED)
    memory.promote(record.id, VerificationStatus.CONFIRMED)  # provenance evidence suffices
    assert memory.get(record.id).verification_status == "CONFIRMED"


def test_terminal_state_cannot_be_promoted(memory):
    record = _record(memory)
    memory.promote(record.id, VerificationStatus.REFUTED)
    memory.promote(record.id, VerificationStatus.SUPERSEDED)
    with pytest.raises(MemoryError_, match="illegal promotion"):
        memory.promote(record.id, VerificationStatus.SUPPORTED)


def test_promote_unknown_record(memory):
    with pytest.raises(MemoryError_, match="unknown memory record"):
        memory.promote("missing", VerificationStatus.SUPPORTED)


def test_established_set():
    assert {VerificationStatus.CONFIRMED} == ESTABLISHED


def test_retrieval_ranks_relevant_records(memory):
    _record(memory, "PPO is a policy gradient algorithm with clipped updates")
    _record(memory, "The sandbox enforces memory and CPU limits")
    _record(memory, "Grid navigation uses a sparse reward signal")
    hits = MemoryRetriever(memory).search("policy gradient clipped", k=2)
    assert hits
    assert len(hits) <= 2
    assert "policy gradient" in hits[0].content
    assert hits[0].score > 0
    assert hits[0].record_id


def test_retrieval_edge_cases(memory):
    retriever = MemoryRetriever(memory)
    assert retriever.search("") == []
    assert retriever.search("anything") == []  # empty store
    _record(memory, "alpha beta")
    assert retriever.search("zzz-unrelated", k=5) == []
    hits = retriever.search("alpha", category=MemoryCategory.FAILED_EXPERIMENT)
    assert hits == []


def test_retrieval_preserves_provenance(memory):
    _record(memory, "replicated claim", provenance={"finding_id": "f1"})
    hit = MemoryRetriever(memory).search("replicated claim")[0]
    assert hit.provenance == {"finding_id": "f1"}
    assert hit.verification_status == "UNVERIFIED"
