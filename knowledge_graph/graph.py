"""Research knowledge graph.

Connects Research Objective -> Question -> Hypothesis -> Experiment ->
Observation -> Finding -> Citation -> Conclusion, with typed relations such as
SUPPORTS, CONTRADICTS, REPLICATES, FAILED_TO_REPLICATE, DEPENDS_ON, SUPERSEDES,
DERIVED_FROM and REQUIRES_VERIFICATION.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import KGEdge, KGNode


class NodeType(StrEnum):
    OBJECTIVE = "objective"
    RESEARCH_QUESTION = "research_question"
    HYPOTHESIS = "hypothesis"
    EXPERIMENT = "experiment"
    OBSERVATION = "observation"
    FINDING = "finding"
    CITATION = "citation"
    CONCLUSION = "conclusion"


class Relation(StrEnum):
    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    DERIVED_FROM = "DERIVED_FROM"
    REPLICATES = "REPLICATES"
    FAILED_TO_REPLICATE = "FAILED_TO_REPLICATE"
    DEPENDS_ON = "DEPENDS_ON"
    SUPERSEDES = "SUPERSEDES"
    REQUIRES_VERIFICATION = "REQUIRES_VERIFICATION"


class KnowledgeGraph:
    def __init__(self, db: Session) -> None:
        self.db = db

    # -- nodes --------------------------------------------------------------
    def add_node(
        self,
        node_type: NodeType,
        label: str,
        *,
        session_id: str | None = None,
        ref_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> KGNode:
        if ref_id:
            existing = self.db.scalar(
                select(KGNode).where(
                    KGNode.session_id == session_id,
                    KGNode.node_type == node_type.value,
                    KGNode.ref_id == ref_id,
                )
            )
            if existing:
                return existing
        node = KGNode(
            session_id=session_id,
            node_type=node_type.value,
            ref_id=ref_id,
            label=label,
            metadata_=metadata or {},
        )
        self.db.add(node)
        self.db.flush()
        return node

    def get_node(self, node_id: str) -> KGNode | None:
        return self.db.get(KGNode, node_id)

    # -- edges --------------------------------------------------------------
    def add_edge(
        self,
        source_id: str,
        target_id: str,
        relation: Relation,
        *,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> KGEdge:
        if source_id == target_id:
            raise ValueError("self-edges are not allowed in the knowledge graph")
        if self.get_node(source_id) is None or self.get_node(target_id) is None:
            raise ValueError("both edge endpoints must exist")
        existing = self.db.scalar(
            select(KGEdge).where(
                KGEdge.source_id == source_id,
                KGEdge.target_id == target_id,
                KGEdge.relation == relation.value,
            )
        )
        if existing:
            return existing
        edge = KGEdge(
            session_id=session_id,
            source_id=source_id,
            target_id=target_id,
            relation=relation.value,
            metadata_=metadata or {},
        )
        self.db.add(edge)
        self.db.flush()
        return edge

    def link(
        self,
        source: KGNode,
        target: KGNode,
        relation: Relation,
        *,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> KGEdge:
        return self.add_edge(
            source.id, target.id, relation, session_id=session_id, metadata=metadata
        )

    # -- queries ------------------------------------------------------------
    def neighborhood(self, node_id: str, depth: int = 1) -> dict[str, Any]:
        if self.get_node(node_id) is None:
            raise KeyError(f"unknown node: {node_id}")
        seen = {node_id}
        frontier = {node_id}
        edges: dict[str, KGEdge] = {}
        for _ in range(max(0, depth)):
            if not frontier:
                break
            rows = self.db.scalars(
                select(KGEdge).where(
                    (KGEdge.source_id.in_(frontier)) | (KGEdge.target_id.in_(frontier))
                )
            ).all()
            next_frontier: set[str] = set()
            for edge in rows:
                edges[edge.id] = edge
                for nid in (edge.source_id, edge.target_id):
                    if nid not in seen:
                        seen.add(nid)
                        next_frontier.add(nid)
            frontier = next_frontier
        nodes = [self.db.get(KGNode, nid) for nid in seen]
        return {
            "nodes": [self._node_dict(n) for n in nodes if n is not None],
            "edges": [self._edge_dict(e) for e in edges.values()],
        }

    def session_graph(self, session_id: str) -> dict[str, Any]:
        nodes = self.db.scalars(
            select(KGNode).where(KGNode.session_id == session_id)
        ).all()
        node_ids = {n.id for n in nodes}
        edges = [
            e
            for e in self.db.scalars(select(KGEdge).where(KGEdge.session_id == session_id)).all()
            if e.source_id in node_ids and e.target_id in node_ids
        ]
        return {
            "nodes": [self._node_dict(n) for n in nodes],
            "edges": [self._edge_dict(e) for e in edges],
        }

    @staticmethod
    def _node_dict(node: KGNode) -> dict[str, Any]:
        return {
            "id": node.id,
            "node_type": node.node_type,
            "ref_id": node.ref_id,
            "label": node.label,
            "metadata": node.metadata_ or {},
        }

    @staticmethod
    def _edge_dict(edge: KGEdge) -> dict[str, Any]:
        return {
            "id": edge.id,
            "source": edge.source_id,
            "target": edge.target_id,
            "relation": edge.relation,
            "metadata": edge.metadata_ or {},
        }
