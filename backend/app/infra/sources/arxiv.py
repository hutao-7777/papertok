"""arXiv API data source provider.

Implements the arXiv v2 API (Atom XML) with rate-limit throttling,
response parsing, and normalization into PaperRecord.
"""

from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from datetime import datetime

import httpx

from ...domain.models import PaperRecord
from ...errors import ProviderError
from .base import ProviderSearchResult, RetrievalCapabilities, SearchMetadata


class ArxivProvider:
    """Search provider for the arXiv academic preprint server.

    Uses the public arXiv API (http://export.arxiv.org/api/query) which
    returns Atom XML.  Results are parsed and normalised into PaperRecord
    objects.

    Rate limiting: the arXiv API requires at least 3.1 seconds between
    requests.  ``_throttle()`` enforces this via an async lock + sleep.
    """

    BASE_URL = "https://export.arxiv.org/api/query"
    ATOM_NS = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    def __init__(self) -> None:
        self._last_request_time: float = 0.0
        self._throttle_lock: asyncio.Lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def retrieval_capabilities(self) -> RetrievalCapabilities:
        """Return the capabilities advertised by this provider."""
        return RetrievalCapabilities(
            source="arxiv",
            lanes=("relevance", "recent"),
            max_lane_limit=100,
        )

    async def search(
        self,
        query: str,
        limit: int = 50,
        page: int = 0,
        lane: str = "relevance",
    ) -> ProviderSearchResult:
        """Execute an arXiv API search and return normalised results.

        Parameters
        ----------
        query:
            arXiv query string (e.g. ``ti:"diffusion" AND cat:cs.CV``).
        limit:
            Maximum number of results (capped at 100).
        page:
            Zero-based page index.
        lane:
            Sort lane: ``"relevance"`` or ``"recent"``.
        """
        await self._throttle()

        start_index = page * limit
        sort_by = "submittedDate" if lane == "recent" else "relevance"

        params = {
            "search_query": query,
            "max_results": min(limit, 100),
            "start": start_index,
            "sortBy": sort_by,
        }

        try:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                resp = await client.get(self.BASE_URL, params=params)
                resp.raise_for_status()
            return self._parse_response(resp.text, page, limit)
        except httpx.HTTPError as exc:
            raise ProviderError(f"arXiv 请求失败: {exc}") from exc
        except (ET.ParseError, ValueError) as exc:
            raise ProviderError(f"arXiv 响应解析失败: {exc}") from exc

    # ------------------------------------------------------------------
    # Rate limiting
    # ------------------------------------------------------------------

    async def _throttle(self) -> None:
        """Enforce arXiv's >= 3.1 second inter-request delay.

        Uses an async lock so that concurrent coroutines are serialised
        and the delay is measured from the last request that actually
        completed.
        """
        async with self._throttle_lock:
            elapsed = time.time() - self._last_request_time
            if elapsed < 3.1:
                await asyncio.sleep(3.1 - elapsed)
            self._last_request_time = time.time()

    # ------------------------------------------------------------------
    # XML parsing
    # ------------------------------------------------------------------

    def _parse_response(
        self, xml_text: str, page: int, limit: int
    ) -> ProviderSearchResult:
        """Parse an arXiv Atom XML response into a ``ProviderSearchResult``."""
        root = ET.fromstring(xml_text)
        entries = root.findall("atom:entry", self.ATOM_NS)

        total_text = "0"
        for child in root:
            if child.tag.rsplit("}", 1)[-1] == "totalResults" and child.text:
                total_text = child.text
                break
        total = int(total_text)

        hits = [self._entry_to_record(entry) for entry in entries]

        return ProviderSearchResult(
            metadata=SearchMetadata(total=total, page=page + 1, limit=limit),
            hits=hits,
        )

    def _entry_to_record(self, entry: ET.Element) -> PaperRecord:
        """Convert a single ``<atom:entry>`` element to a ``PaperRecord``."""

        # --- arxiv ID ----------------------------------------------------
        id_url = entry.findtext("atom:id", "", self.ATOM_NS)
        arxiv_id = id_url.split("/abs/")[-1] if "/abs/" in id_url else id_url

        # Strip version suffix (e.g. "2301.12345v2" → "2301.12345").
        # Works for both new-style (YYMM.NNNNNvV) and old-style
        # (hep-th/9901001v3) identifiers.
        clean_id = (
            arxiv_id.rsplit("v", 1)[0]
            if arxiv_id and arxiv_id[-1].isdigit()
            else arxiv_id
        )

        # --- categories --------------------------------------------------
        categories: list[str] = []
        primary_category = ""
        for cat in entry.findall("atom:category", self.ATOM_NS):
            term = cat.attrib.get("term", "")
            if term:
                categories.append(term)
        if categories:
            primary_category = categories[0]

        # --- authors -----------------------------------------------------
        authors: list[dict] = []
        for author_elem in entry.findall("atom:author", self.ATOM_NS):
            name = author_elem.findtext("atom:name", "", self.ATOM_NS)
            affiliation_elem = author_elem.find("arxiv:affiliation", self.ATOM_NS)
            author: dict = {"name": name}
            if affiliation_elem is not None and affiliation_elem.text:
                author["affiliation"] = affiliation_elem.text.strip()
            authors.append(author)

        # --- links -------------------------------------------------------
        pdf_url = ""
        for link in entry.findall("atom:link", self.ATOM_NS):
            title = link.attrib.get("title", "")
            href = link.attrib.get("href", "")
            if title == "pdf":
                pdf_url = href

        # --- dates -------------------------------------------------------
        published = entry.findtext("atom:published", "", self.ATOM_NS)
        updated = entry.findtext("atom:updated", "", self.ATOM_NS)

        year: int | None = None
        if published:
            try:
                year = datetime.fromisoformat(
                    published.replace("Z", "+00:00")
                ).year
            except (ValueError, TypeError):
                pass

        # --- DOI ---------------------------------------------------------
        doi = entry.findtext("arxiv:doi", "", self.ATOM_NS)

        # --- extras ------------------------------------------------------
        title = " ".join(
            entry.findtext("atom:title", "", self.ATOM_NS).split()
        )
        abstract = " ".join(
            entry.findtext("atom:summary", "", self.ATOM_NS).split()
        )
        comment = entry.findtext("arxiv:comment", "", self.ATOM_NS) or ""
        journal_ref = entry.findtext("arxiv:journal_ref", "", self.ATOM_NS) or ""

        return PaperRecord(
            uid=f"arxiv:{clean_id}",
            arxiv_id=clean_id,
            title=title,
            authors=authors,
            abstract=abstract,
            year=year,
            primary_category=primary_category,
            categories=categories,
            doi=doi,
            pdf_url=pdf_url,
            published=published,
            updated=updated,
            comment=comment,
            journal_ref=journal_ref,
            raw=self._entry_to_raw(entry),
        )

    def _entry_to_raw(self, entry: ET.Element) -> dict:
        """Preserve the original entry as a plain dict for debugging."""
        return {
            "id": entry.findtext("atom:id", "", self.ATOM_NS),
            "title": entry.findtext("atom:title", "", self.ATOM_NS),
            "summary": entry.findtext("atom:summary", "", self.ATOM_NS),
            "published": entry.findtext("atom:published", "", self.ATOM_NS),
            "updated": entry.findtext("atom:updated", "", self.ATOM_NS),
            "doi": entry.findtext("arxiv:doi", "", self.ATOM_NS),
            "comment": entry.findtext("arxiv:comment", "", self.ATOM_NS),
            "journal_ref": entry.findtext("arxiv:journal_ref", "", self.ATOM_NS),
            "authors": [
                {
                    "name": a.findtext("atom:name", "", self.ATOM_NS),
                    "affiliation": (
                        aff.text.strip()
                        if (aff := a.find("arxiv:affiliation", self.ATOM_NS))
                        is not None
                        and aff.text
                        else ""
                    ),
                }
                for a in entry.findall("atom:author", self.ATOM_NS)
            ],
            "categories": [
                c.attrib.get("term", "")
                for c in entry.findall("atom:category", self.ATOM_NS)
            ],
            "links": [
                {"href": link.attrib.get("href", ""), "title": link.attrib.get("title", "")}
                for link in entry.findall("atom:link", self.ATOM_NS)
            ],
        }
