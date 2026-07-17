"""PaperAgent search agent package."""

from .prompts import (
    QUALITY_SCORING_SYSTEM_PROMPT,
    SYSTEM_ARXIV_QUERY_BROADEN,
    SYSTEM_ARXIV_QUERY_GENERATION,
    SYSTEM_ARXIV_QUERY_NARROW,
    SYSTEM_INTENT_ANALYSIS,
)
from .ranking import (
    LANE_WEIGHTS,
    RRF_K,
    PaperRecord,
    deduplicate,
    fuse_candidates_rrf,
    quality_scoring,
)
from .searcher import SearchAgent

__all__ = [
    # prompts
    "SYSTEM_INTENT_ANALYSIS",
    "SYSTEM_ARXIV_QUERY_GENERATION",
    "SYSTEM_ARXIV_QUERY_BROADEN",
    "SYSTEM_ARXIV_QUERY_NARROW",
    "QUALITY_SCORING_SYSTEM_PROMPT",
    # ranking
    "PaperRecord",
    "LANE_WEIGHTS",
    "RRF_K",
    "deduplicate",
    "fuse_candidates_rrf",
    "quality_scoring",
    # searcher
    "SearchAgent",
]
