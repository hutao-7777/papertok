"""Hermetic fixtures for API tests: no legacy DB copy, no network calls."""

import pytest

from app.infra.sources.base import ProviderSearchResult


@pytest.fixture(autouse=True)
def _hermetic_api_env(monkeypatch):
    monkeypatch.setattr("app.services.container.migrate_legacy_db", lambda db_path: None)

    async def _offline_search(self, query, limit=50, page=0, lane="relevance"):
        return ProviderSearchResult()

    monkeypatch.setattr("app.infra.sources.arxiv.ArxivProvider.search", _offline_search)
