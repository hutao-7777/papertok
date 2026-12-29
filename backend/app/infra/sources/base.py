"""Paper source provider protocol and shared result types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ...domain.models import PaperRecord


@dataclass
class SearchMetadata:
    total: int = 0
    page: int = 1
    limit: int = 10


@dataclass
class ProviderSearchResult:
    metadata: SearchMetadata = field(default_factory=SearchMetadata)
    hits: list[PaperRecord] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievalCapabilities:
    source: str
    lanes: tuple[str, ...]
    max_lane_limit: int


class PaperProvider(Protocol):
    def retrieval_capabilities(self) -> RetrievalCapabilities: ...

    async def search(
        self,
        query: str,
        limit: int = 50,
        page: int = 0,
        lane: str = "relevance",
    ) -> ProviderSearchResult: ...
