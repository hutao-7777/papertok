"""Pydantic request schemas for the API layer."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

_EventType = Literal[
    "like", "dislike", "bookmark", "view", "click_pdf", "export", "scroll_visible",
]


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    source: Literal["arxiv"] = "arxiv"


class SearchMoreRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    source: Literal["arxiv"] = "arxiv"
    page: int = Field(default=1, ge=1, le=20)


class QualityScoreRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    arxiv_ids: list[str] = Field(min_length=1, max_length=50)


class TranslateTitlesRequest(BaseModel):
    titles: list[dict]


class ExportRequest(BaseModel):
    ids: list[str] = Field(max_length=500)
    format: Literal["bibtex", "csv", "json"]


class PreferenceRequest(BaseModel):
    event_type: _EventType
    value: float = 1.0
    duration_ms: int | None = Field(default=None, ge=0)


class SubscriptionCreate(BaseModel):
    keywords: list[str] = []
    categories: list[str] = []
    frequency: str = "daily"


class SubscriptionUpdate(BaseModel):
    keywords: list[str] | None = None
    categories: list[str] | None = None
    frequency: str | None = None
    enabled: bool | None = None


class TestLLMRequest(BaseModel):
    api_key: str = ""
    base_url: str | None = None
    model: str | None = None


class ChatRequest(BaseModel):
    messages: list[dict]
    arxiv_ids: list[str] = []
