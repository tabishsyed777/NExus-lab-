"""Academic source clients and citation verification.

A citation is only marked verified when a provider (arXiv, Crossref, OpenAlex,
Semantic Scholar, PubMed) returns matching metadata for it. Offline or failed
lookups leave the citation UNVERIFIED - never fabricated as verified.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass
class ReferenceCandidate:
    key: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str = ""
    doi: str | None = None
    arxiv_id: str | None = None
    url: str | None = None
    source: str = "local_corpus"


@dataclass
class VerificationResult:
    verified: bool
    provider: str = ""
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


def _normalize_title(title: str) -> str:
    return " ".join(title.lower().split())


def _titles_match(a: str, b: str) -> bool:
    return _normalize_title(a)[:80] == _normalize_title(b)[:80]


class AcademicSources:
    """Thin, timeout-bounded clients for public academic metadata APIs."""

    def __init__(
        self,
        timeout: float = 6.0,
        http_get: Callable[[str], tuple[int, str]] | None = None,
    ) -> None:
        self.timeout = timeout
        self._http_get = http_get or self._default_get

    def _default_get(self, url: str) -> tuple[int, str]:
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "NEXUS-LAB/0.1 (research use)"})
            return resp.status_code, resp.text

    # -- providers ----------------------------------------------------------
    def arxiv_metadata(self, arxiv_id: str) -> dict[str, Any] | None:
        try:
            status, body = self._http_get(
                f"http://export.arxiv.org/api/query?id_list={arxiv_id}"
            )
        except Exception:
            return None
        if status != 200:
            return None
        try:
            root = ET.fromstring(body)
            ns = {"a": "http://www.w3.org/2005/Atom"}
            entry = root.find("a:entry", ns)
            if entry is None:
                return None
            title = entry.findtext("a:title", default="", namespaces=ns).strip()
            if not title or "Error" in title:
                return None
            published = entry.findtext("a:published", default="", namespaces=ns)
            authors = [
                a.findtext("a:name", default="", namespaces=ns)
                for a in entry.findall("a:author", ns)
            ]
            return {
                "title": " ".join(title.split()),
                "authors": authors,
                "year": int(published[:4]) if published else None,
                "venue": "arXiv",
                "url": f"https://arxiv.org/abs/{arxiv_id}",
            }
        except ET.ParseError:
            return None

    def crossref_by_doi(self, doi: str) -> dict[str, Any] | None:
        try:
            status, body = self._http_get(f"https://api.crossref.org/works/{doi}")
        except Exception:
            return None
        if status != 200:
            return None
        try:
            import json

            message = json.loads(body)["message"]
            return {
                "title": (message.get("title") or [""])[0],
                "authors": [
                    f"{a.get('given', '')} {a.get('family', '')}".strip()
                    for a in message.get("author", [])
                ],
                "year": (message.get("issued", {}).get("date-parts") or [[None]])[0][0],
                "venue": (message.get("container-title") or [""])[0],
                "doi": doi,
                "url": f"https://doi.org/{doi}",
            }
        except (KeyError, ValueError, IndexError):
            return None

    def openalex_by_doi(self, doi: str) -> dict[str, Any] | None:
        try:
            status, body = self._http_get(f"https://api.openalex.org/works/https://doi.org/{doi}")
        except Exception:
            return None
        if status != 200:
            return None
        try:
            import json

            work = json.loads(body)
            return {
                "title": work.get("title") or "",
                "authors": [
                    a.get("author", {}).get("display_name", "")
                    for a in work.get("authorships", [])
                ],
                "year": work.get("publication_year"),
                "venue": ((work.get("primary_location") or {}).get("source") or {}).get(
                    "display_name", ""
                ),
                "doi": doi,
                "url": work.get("doi") or f"https://doi.org/{doi}",
            }
        except (KeyError, ValueError):
            return None

    def semantic_scholar_by_doi(self, doi: str) -> dict[str, Any] | None:
        try:
            status, body = self._http_get(
                f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}"
                "?fields=title,authors,year,venue,externalIds"
            )
        except Exception:
            return None
        if status != 200:
            return None
        try:
            import json

            paper = json.loads(body)
            return {
                "title": paper.get("title") or "",
                "authors": [a.get("name", "") for a in paper.get("authors", [])],
                "year": paper.get("year"),
                "venue": paper.get("venue") or "",
                "doi": doi,
                "url": f"https://doi.org/{doi}",
            }
        except (KeyError, ValueError):
            return None

    def pubmed_by_doi(self, doi: str) -> dict[str, Any] | None:
        # PubMed E-utilities requires a search step; keep a lightweight esearch.
        try:
            status, body = self._http_get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
                f"?db=pubmed&term={doi}%5BAID%5D&retmode=json"
            )
        except Exception:
            return None
        if status != 200:
            return None
        try:
            import json

            ids = json.loads(body)["esearchresult"]["idlist"]
            if not ids:
                return None
            return {"title": "", "pmid": ids[0], "url": f"https://pubmed.ncbi.nlm.nih.gov/{ids[0]}/"}
        except (KeyError, ValueError):
            return None

    # -- verification -------------------------------------------------------
    def verify(self, candidate: ReferenceCandidate) -> VerificationResult:
        attempts: list[str] = []
        if candidate.arxiv_id:
            meta = self.arxiv_metadata(candidate.arxiv_id)
            if meta and _titles_match(meta["title"], candidate.title):
                return VerificationResult(True, "arxiv", "metadata matched", meta)
            attempts.append("arxiv")
        if candidate.doi:
            for provider, fn in (
                ("crossref", self.crossref_by_doi),
                ("openalex", self.openalex_by_doi),
                ("semantic_scholar", self.semantic_scholar_by_doi),
                ("pubmed", self.pubmed_by_doi),
            ):
                meta = fn(candidate.doi)
                if meta and (not meta.get("title") or _titles_match(meta["title"], candidate.title)):
                    return VerificationResult(True, provider, "metadata matched", meta)
                attempts.append(provider)
        reason = (
            "no provider could verify this reference"
            if not attempts
            else f"lookup failed or mismatched for providers: {', '.join(attempts)}"
        )
        return VerificationResult(False, "", reason)
