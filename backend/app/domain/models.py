"""Pure domain models shared across layers."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PaperRecord:
    """Normalized paper record across all data sources."""

    uid: str
    arxiv_id: str
    title: str = ""
    authors: list[dict] = field(default_factory=list)
    abstract: str = ""
    year: int | None = None
    primary_category: str = ""
    categories: list[str] = field(default_factory=list)
    doi: str = ""
    pdf_url: str = ""
    published: str = ""
    updated: str = ""
    comment: str = ""
    journal_ref: str = ""
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "uid": self.uid,
            "arxiv_id": self.arxiv_id,
            "title": self.title,
            "authors": self.authors,
            "abstract": self.abstract,
            "year": self.year,
            "primary_category": self.primary_category,
            "categories": self.categories,
            "doi": self.doi,
            "pdf_url": self.pdf_url,
            "published": self.published,
            "updated": self.updated,
            "comment": self.comment,
            "journal_ref": self.journal_ref,
            "raw": self.raw,
        }


@dataclass
class QualityScore:
    arxiv_id: str
    quality_score: float
    reasoning: str = ""
    novelty: float | None = None
    rigor: float | None = None
    impact: float | None = None
    timestamp: str | None = None
