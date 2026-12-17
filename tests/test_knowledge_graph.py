"""Knowledge graph: nodes, typed edges, dedup and neighborhood queries."""

from __future__ import annotations

import pytest

from knowledge_graph.graph import KnowledgeGraph, NodeType, Relation


@pytest.fixture()
def graph(kg) -> KnowledgeGraph:
    return kg


def _node(graph: KnowledgeGraph, node_type=NodeType.OBJECTIVE, label="obj", ref_id="",
          session_id=None, metadata=None):
    return graph.add_node(
        node_type, label, session_id=session_id, ref_id=ref_id, metadata=metadata
    )


def test_add_and_get_node(graph, session_row):
    node = _node(graph, label="Study RL", session_id=session_row.id)
    assert node.id
    assert node.node_type == "objective"
    assert graph.get_node(node.id).label == "Study RL"
    assert graph.get_node("missing") is None


def test_node_dedup_by_ref_id(graph):
    first = _node(graph, ref_id="r1", session_id="s")
    second = _node(graph, ref_id="r1", session_id="s")
    assert first.id == second.id
    third = _node(graph, ref_id="r1", session_id="other")
    assert third.id != first.id


def test_add_edge_and_dedup(graph, session_row):
    a = _node(graph, NodeType.HYPOTHESIS, "h", session_id=session_row.id)
    b = _node(graph, NodeType.FINDING, "f", session_id=session_row.id)
    edge = graph.link(a, b, Relation.SUPPORTS, session_id=session_row.id)
    assert edge.relation == "SUPPORTS"
    again = graph.link(a, b, Relation.SUPPORTS, session_id=session_row.id)
    assert again.id == edge.id
    reverse = graph.link(b, a, Relation.SUPPORTS)
    assert reverse.id != edge.id


def test_self_edges_rejected(graph):
    a = _node(graph)
    with pytest.raises(ValueError, match="self-edges"):
        graph.add_edge(a.id, a.id, Relation.SUPPORTS)


def test_edges_require_existing_endpoints(graph):
    a = _node(graph)
    with pytest.raises(ValueError, match="endpoints must exist"):
        graph.add_edge(a.id, "missing", Relation.SUPPORTS)


def test_neighborhood_depth(graph):
    a = _node(graph, ref_id="a")
    b = _node(graph, ref_id="b")
    c = _node(graph, ref_id="c")
    graph.link(a, b, Relation.DEPENDS_ON)
    graph.link(b, c, Relation.DEPENDS_ON)

    depth1 = graph.neighborhood(a.id, depth=1)
    assert {n["ref_id"] for n in depth1["nodes"]} == {"a", "b"}
    assert len(depth1["edges"]) == 1

    depth2 = graph.neighborhood(a.id, depth=2)
    assert {n["ref_id"] for n in depth2["nodes"]} == {"a", "b", "c"}
    assert len(depth2["edges"]) == 2

    with pytest.raises(KeyError):
        graph.neighborhood("missing")


def test_session_graph_filters_foreign_nodes(graph):
    a = _node(graph, ref_id="a", session_id="s1")
    b = _node(graph, ref_id="b", session_id="s1")
    other = _node(graph, ref_id="c", session_id="s2")
    graph.link(a, b, Relation.SUPPORTS, session_id="s1")
    graph.link(b, other, Relation.SUPPORTS, session_id="s1")  # cross-session edge

    result = graph.session_graph("s1")
    assert {n["ref_id"] for n in result["nodes"]} == {"a", "b"}
    assert len(result["edges"]) == 1


def test_node_and_edge_serialization(graph):
    a = _node(graph, NodeType.CITATION, "paper", ref_id="doi:1", metadata={"year": 2020})
    b = _node(graph, NodeType.CONCLUSION, "done")
    graph.link(a, b, Relation.DERIVED_FROM, metadata={"why": "because"})
    data = graph.session_graph("ignored")  # nodes have no session -> empty
    assert data == {"nodes": [], "edges": []}
    # direct node dict via neighborhood
    nb = graph.neighborhood(a.id, depth=1)
    node = next(n for n in nb["nodes"] if n["id"] == a.id)
    assert node["metadata"] == {"year": 2020}
    assert nb["edges"][0]["relation"] == "DERIVED_FROM"
    assert nb["edges"][0]["metadata"] == {"why": "because"}
