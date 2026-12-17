"""Academic metadata clients and citation verification (offline, fake transport)."""

from __future__ import annotations

import json

from research.literature_sources import (
    AcademicSources,
    ReferenceCandidate,
    _normalize_title,
    _titles_match,
)

ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>  Proximal Policy
      Optimization Algorithms </title>
    <published>2017-07-20T17:04:03Z</published>
    <author><name>John Schulman</name></author>
    <author><name>Filip Wolski</name></author>
  </entry>
</feed>
"""

ARXIV_ERROR_XML = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><title>Error</title></entry>
</feed>
"""


def _sources(responses: dict[str, tuple[int, str]]) -> AcademicSources:
    def fake_get(url: str) -> tuple[int, str]:
        for fragment, response in responses.items():
            if fragment in url:
                return response
        return 404, "not found"

    return AcademicSources(http_get=fake_get)


def test_title_normalization():
    assert _normalize_title("  A  B\nC ") == "a b c"
    assert _titles_match("Proximal Policy Optimization", "proximal policy optimization")
    assert not _titles_match("One title", "a completely different title")


def test_arxiv_metadata_parsed():
    sources = _sources({"export.arxiv.org": (200, ARXIV_XML)})
    meta = sources.arxiv_metadata("1707.06347")
    assert meta is not None
    assert meta["title"] == "Proximal Policy Optimization Algorithms"
    assert meta["authors"] == ["John Schulman", "Filip Wolski"]
    assert meta["year"] == 2017
    assert meta["venue"] == "arXiv"
    assert meta["url"].endswith("1707.06347")


def test_arxiv_metadata_failure_modes():
    assert _sources({"arxiv": (500, "")}).arxiv_metadata("1") is None
    assert _sources({"arxiv": (200, ARXIV_ERROR_XML)}).arxiv_metadata("1") is None
    assert _sources({"arxiv": (200, "not xml")}).arxiv_metadata("1") is None

    def boom(url):
        raise RuntimeError("offline")

    assert AcademicSources(http_get=boom).arxiv_metadata("1") is None


def test_crossref_parsed():
    body = json.dumps(
        {
            "message": {
                "title": ["Human-level control through deep reinforcement learning"],
                "author": [{"given": "Volodymyr", "family": "Mnih"}],
                "issued": {"date-parts": [[2015, 2, 26]]},
                "container-title": ["Nature"],
            }
        }
    )
    meta = _sources({"api.crossref.org": (200, body)}).crossref_by_doi("10.1038/nature14236")
    assert meta is not None
    assert meta["title"].startswith("Human-level")
    assert meta["authors"] == ["Volodymyr Mnih"]
    assert meta["year"] == 2015
    assert meta["venue"] == "Nature"
    assert meta["doi"] == "10.1038/nature14236"


def test_crossref_malformed():
    assert _sources({"crossref": (200, "{}")}).crossref_by_doi("x") is None
    assert _sources({"crossref": (200, "not json")}).crossref_by_doi("x") is None
    assert _sources({"crossref": (404, "")}).crossref_by_doi("x") is None


def test_openalex_parsed():
    body = json.dumps(
        {
            "title": "An open work",
            "authorships": [{"author": {"display_name": "Ada L."}}],
            "publication_year": 2021,
            "primary_location": {"source": {"display_name": "Journal"}},
            "doi": "https://doi.org/10.1/x",
        }
    )
    meta = _sources({"api.openalex.org": (200, body)}).openalex_by_doi("10.1/x")
    assert meta is not None
    assert meta["title"] == "An open work"
    assert meta["authors"] == ["Ada L."]
    assert meta["year"] == 2021
    assert meta["venue"] == "Journal"


def test_semantic_scholar_parsed():
    body = json.dumps(
        {"title": "S2 paper", "authors": [{"name": "A"}, {"name": "B"}], "year": 2019, "venue": "V"}
    )
    meta = _sources({"semanticscholar.org": (200, body)}).semantic_scholar_by_doi("10.1/x")
    assert meta is not None
    assert meta["title"] == "S2 paper"
    assert meta["authors"] == ["A", "B"]
    assert meta["year"] == 2019


def test_pubmed_parsed():
    body = json.dumps({"esearchresult": {"idlist": ["12345"]}})
    meta = _sources({"eutils.ncbi.nlm.nih.gov": (200, body)}).pubmed_by_doi("10.1/x")
    assert meta is not None
    assert meta["pmid"] == "12345"
    assert meta["title"] == ""
    empty = json.dumps({"esearchresult": {"idlist": []}})
    assert _sources({"eutils": (200, empty)}).pubmed_by_doi("x") is None


def test_verify_arxiv_success():
    sources = _sources({"arxiv": (200, ARXIV_XML)})
    result = sources.verify(
        ReferenceCandidate(key="k", title="Proximal Policy Optimization Algorithms", arxiv_id="1707.06347")
    )
    assert result.verified is True
    assert result.provider == "arxiv"
    assert result.metadata["year"] == 2017


def test_verify_doi_fallback_after_arxiv_mismatch():
    crossref = json.dumps({"message": {"title": ["The real title"], "author": [], "issued": {"date-parts": [[2015]]}, "container-title": ["Nature"]}})
    sources = _sources({"arxiv": (200, ARXIV_XML), "crossref": (200, crossref)})
    result = sources.verify(
        ReferenceCandidate(key="k", title="The real title", doi="10.1/x", arxiv_id="1707.06347")
    )
    assert result.verified is True
    assert result.provider == "crossref"


def test_verify_pubmed_without_title():
    body = json.dumps({"esearchresult": {"idlist": ["42"]}})
    sources = _sources({"pubmed": (200, body)})
    result = sources.verify(ReferenceCandidate(key="k", title="Some medical paper", doi="10.1/x"))
    assert result.verified is True
    assert result.provider == "pubmed"


def test_verify_fails_honestly():
    sources = _sources({})
    result = sources.verify(ReferenceCandidate(key="k", title="T", doi="10.1/x"))
    assert result.verified is False
    assert result.provider == ""
    assert "crossref" in result.reason and "openalex" in result.reason

    no_ids = sources.verify(ReferenceCandidate(key="k", title="T"))
    assert no_ids.verified is False
    assert "no provider" in no_ids.reason

    mismatch = _sources({"arxiv": (200, ARXIV_XML)}).verify(
        ReferenceCandidate(key="k", title="Something else entirely", arxiv_id="1")
    )
    assert mismatch.verified is False
    assert "arxiv" in mismatch.reason
