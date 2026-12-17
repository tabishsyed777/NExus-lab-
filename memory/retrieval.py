"""Semantic-style retrieval over research memory.

A TF-IDF cosine ranking is used so retrieval works fully offline with no
embedding service. Every hit keeps a link to the record's provenance and
evidence references.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from database.models import MemoryRecord
from memory.store import MemoryCategory, ResearchMemory


@dataclass
class MemoryHit:
    record_id: str
    category: str
    content: str
    score: float
    verification_status: str
    provenance: dict[str, Any]


class MemoryRetriever:
    def __init__(self, memory: ResearchMemory) -> None:
        self.memory = memory

    def search(
        self,
        query: str,
        *,
        category: MemoryCategory | None = None,
        k: int = 5,
    ) -> list[MemoryHit]:
        if not query.strip():
            return []
        records: list[MemoryRecord] = self.memory.list(category=category)
        if not records:
            return []
        corpus = [r.content for r in records]
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        try:
            matrix = vectorizer.fit_transform(corpus)
            query_vec = vectorizer.transform([query])
        except ValueError:
            return []  # empty vocabulary
        scores = cosine_similarity(query_vec, matrix).ravel()
        ranked = sorted(zip(records, scores, strict=True), key=lambda p: p[1], reverse=True)
        hits: list[MemoryHit] = []
        for record, score in ranked[:k]:
            if score <= 0:
                continue
            hits.append(
                MemoryHit(
                    record_id=record.id,
                    category=record.category,
                    content=record.content,
                    score=round(float(score), 4),
                    verification_status=record.verification_status,
                    provenance=record.provenance or {},
                )
            )
        return hits
