"""Standardized data models for all paper sources."""

from dataclasses import dataclass, field


@dataclass
class PaperRecord:
    """Normalized paper record across all data sources."""

    uid: str  # "arxiv:2301.12345v2"
    arxiv_id: str  # "2301.12345"
    title: str = ""
    authors: list[dict] = field(default_factory=list)  # [{"name": "...", "affiliation": "..."}]
    abstract: str = ""
    year: int | None = None
    primary_category: str = ""  # "cs.CV"
    categories: list[str] = field(default_factory=list)
    doi: str = ""
    pdf_url: str = ""
    published: str = ""  # ISO date
    updated: str = ""
    comment: str = ""  # author comments (pages, conf, etc.)
    journal_ref: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class SearchMetadata:
    """Metadata for a search result page."""

    total: int = 0
    page: int = 1
    limit: int = 10


@dataclass
class ProviderSearchResult:
    """Wrapper for search results from any provider."""

    metadata: SearchMetadata = field(default_factory=SearchMetadata)
    hits: list[PaperRecord] = field(default_factory=list)


@dataclass(frozen=True)
class ProviderRetrievalCapabilities:
    """Declares what a search provider supports."""

    source: str
    lanes: tuple[str, ...]
    max_lane_limit: int
