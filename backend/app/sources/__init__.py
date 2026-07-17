"""Data source providers for PaperAgent.

Each provider implements a common interface:
    - ``retrieval_capabilities()`` declares supported lanes and limits.
    - ``search(query, limit, page, lane)`` returns ``ProviderSearchResult``.
"""

from .arxiv import ArxivProvider
from .normalizer import (
    PaperRecord,
    ProviderRetrievalCapabilities,
    ProviderSearchResult,
    SearchMetadata,
)

__all__ = [
    "ArxivProvider",
    "PaperRecord",
    "ProviderRetrievalCapabilities",
    "ProviderSearchResult",
    "SearchMetadata",
]
