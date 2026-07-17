"""API integration tests using FastAPI TestClient.

Tests build a clean FastAPI app (no lifespan) so mocked dependencies on
``app.state`` are never overwritten by startup code.
"""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_db():
    """Create a mocked Database with all required async methods."""
    db = MagicMock()
    db.connect = AsyncMock()
    db.close = AsyncMock()

    db.cache_paper = AsyncMock()
    db.get_cached_paper = AsyncMock(return_value=None)
    db.get_cached_papers = AsyncMock(return_value={})
    db.save_search = AsyncMock(return_value=1)
    db.get_search_history = AsyncMock(return_value=[])
    db.record_preference = AsyncMock(return_value=1)
    db.get_preference_events = AsyncMock(return_value=[])
    db.get_liked_papers = AsyncMock(return_value=[])
    db.get_all_settings = AsyncMock(return_value={})
    db.get_setting = AsyncMock(return_value=None)
    db.set_setting = AsyncMock()
    db.get_subscriptions = AsyncMock(return_value=[])
    db.create_subscription = AsyncMock(return_value=1)
    db.update_subscription = AsyncMock(return_value=True)
    db.delete_subscription = AsyncMock(return_value=True)
    db.get_active_subscriptions = AsyncMock(return_value=[])
    db.update_subscription_last_run = AsyncMock()
    db.get_profile = AsyncMock(
        return_value={
            "id": 1,
            "top_categories": {},
            "top_keywords": [],
            "quality_threshold": 5.0,
            "preferred_years": [],
            "topic_vector": [],
            "total_interactions": 0,
        }
    )
    db.get_stats = AsyncMock(
        return_value={
            "total_searches": 5,
            "total_likes": 3,
            "total_bookmarks": 1,
            "total_cached_papers": 42,
        }
    )
    db.update_profile = AsyncMock()
    db.save_recommendations = AsyncMock()

    return db


@pytest.fixture
def mock_search_agent():
    """Create a mocked SearchAgent."""
    agent = MagicMock()
    agent._event_handlers = []
    agent.search = AsyncMock(
        return_value={
            "question": "test",
            "source": "arxiv",
            "final_query": "test query",
            "total": 10,
            "iterations": 2,
            "history": [],
            "ranked": [
                {
                    "arxiv_id": "2301.12345",
                    "title": "Test Paper",
                    "authors": [{"name": "Author One"}],
                    "abstract": "An abstract.",
                    "year": 2023,
                    "primary_category": "cs.AI",
                    "categories": ["cs.AI"],
                    "doi": "",
                    "pdf_url": "http://example.com/pdf",
                    "published": "2023-01-15",
                    "updated": "2023-01-16",
                    "comment": "",
                    "journal_ref": "",
                    "raw": {},
                    "rank": 1,
                }
            ],
        }
    )

    def on_event(handler):
        agent._event_handlers.append(handler)

    agent.on_event = on_event
    return agent


@pytest.fixture
def mock_recommender():
    """Create a mocked RecommendationEngine."""
    engine = MagicMock()
    engine.recommend = AsyncMock(
        return_value=[
            {
                "paper": {"arxiv_id": "2301.12345", "title": "Test Paper"},
                "reason": "Test reason",
                "strategy": "cold_start",
                "score": 8.0,
            }
        ]
    )
    return engine


@pytest.fixture
def app(mock_db, mock_search_agent, mock_recommender):
    """Build a clean FastAPI app with mocked state (no lifespan)."""
    from app.routes import search, papers, recommend, subscriptions, settings, export, stats

    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Set up mocked state BEFORE mounting routers
    app.state.db = mock_db
    app.state.search_agent = mock_search_agent
    app.state.recommender = mock_recommender
    app.state.llm = MagicMock()
    app.state.provider = MagicMock()
    app.state.config = MagicMock()
    # Make the mock config support hasattr/setattr/getattr for setting updates
    app.state.config.llm_api_key = ""
    app.state.config.llm_model = "deepseek-chat"
    app.state.config.llm_base_url = "https://api.deepseek.com/v1"
    app.state.config.llm_timeout_seconds = 30
    app.state.config.llm_max_retries = 1
    app.state.config.llm_provider = "deepseek"
    app.state.tracker = MagicMock()

    # Mount routes
    app.include_router(search.router, prefix="/api")
    app.include_router(papers.router, prefix="/api")
    app.include_router(recommend.router, prefix="/api")
    app.include_router(subscriptions.router, prefix="/api")
    app.include_router(settings.router, prefix="/api")
    app.include_router(export.router, prefix="/api")
    app.include_router(stats.router, prefix="/api")

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": "0.1.0"}

    return app


@pytest.fixture
def client(app):
    """TestClient wrapping the mocked app."""
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Test: Health
# ---------------------------------------------------------------------------


def test_health_check(client):
    """GET /api/health should return ok."""
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "version" in data


# ---------------------------------------------------------------------------
# Test: Search
# ---------------------------------------------------------------------------


def test_search_non_streaming(client, mock_search_agent):
    """POST /api/search should invoke agent.search and return results."""
    resp = client.post("/api/search", json={"question": "What is deep learning?"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["question"] == "test"
    assert "ranked" in data
    mock_search_agent.search.assert_awaited_once()


def test_search_streaming(client, mock_search_agent):
    """POST /api/search/stream should return SSE stream."""
    # Save the original return value before replacing
    original_result = {
        "question": "test",
        "source": "arxiv",
        "final_query": "test query",
        "total": 10,
        "iterations": 2,
        "history": [],
        "ranked": [
            {
                "arxiv_id": "2301.12345",
                "title": "Test Paper",
                "authors": [{"name": "Author One"}],
                "abstract": "An abstract.",
                "year": 2023,
                "primary_category": "cs.AI",
                "categories": ["cs.AI"],
                "doi": "",
                "pdf_url": "http://example.com/pdf",
                "published": "2023-01-15",
                "updated": "2023-01-16",
                "comment": "",
                "journal_ref": "",
                "raw": {},
                "rank": 1,
            }
        ],
    }

    async def search_side_effect(question, on_event=None):
        if on_event:
            on_event({"type": "log", "message": "Processing..."})
        return original_result

    mock_search_agent.search = AsyncMock(side_effect=search_side_effect)

    # The streaming route now creates a fresh SearchAgent per request. Patch it
    # so the test can verify the SSE wire-up with the existing mock.
    class FakeAgent:
        def __init__(self, *args, **kwargs):
            pass

        async def search(self, question, on_event=None):
            return await mock_search_agent.search(question, on_event=on_event)

    from unittest.mock import patch
    with patch("app.routes.search.SearchAgent", FakeAgent):
        with client.stream(
            "POST", "/api/search/stream", json={"question": "test"}
        ) as resp:
            assert resp.status_code == 200
            body = resp.iter_text()
            content = "".join(list(body))
            assert "event: log" in content
            assert "event: result" in content
            assert "ranked" in content


# ---------------------------------------------------------------------------
# Test: Papers
# ---------------------------------------------------------------------------


def test_get_paper_cached(client, mock_db):
    """GET /api/papers/{id} should return cached paper."""
    mock_db.get_cached_paper = AsyncMock(
        return_value={
            "arxiv_id": "2301.12345",
            "title": "Cached Paper",
            "authors": [{"name": "Author"}],
            "abstract": "Test",
            "year": 2023,
            "primary_category": "cs.AI",
            "categories": ["cs.AI"],
            "doi": "",
            "pdf_url": "",
            "published": "",
            "updated": "",
            "comment": "",
            "journal_ref": "",
        }
    )
    resp = client.get("/api/papers/2301.12345")
    assert resp.status_code == 200
    data = resp.json()
    assert data["arxiv_id"] == "2301.12345"
    assert data["title"] == "Cached Paper"


def test_get_paper_not_found(client, mock_db):
    """GET /api/papers/{id} with uncached paper should return 404."""
    mock_db.get_cached_paper = AsyncMock(return_value=None)
    resp = client.get("/api/papers/nonexistent.12345")
    assert resp.status_code == 404


def test_record_preference(client, mock_db):
    """POST /api/papers/{id}/preference should record event."""
    resp = client.post(
        "/api/papers/2301.12345/preference",
        json={"event_type": "like", "value": 1.0},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    mock_db.record_preference.assert_awaited_once_with(
        "2301.12345", "like", 1.0, None
    )


# ---------------------------------------------------------------------------
# Test: Recommendations
# ---------------------------------------------------------------------------


def test_get_recommendations(client, mock_recommender):
    """GET /api/recommend should return recommendations."""
    resp = client.get("/api/recommend?limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert "paper" in data[0]
    assert "strategy" in data[0]


def test_refresh_recommendations(client, mock_recommender):
    """POST /api/recommend/refresh should return recommendations."""
    resp = client.post("/api/recommend/refresh?limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)


# ---------------------------------------------------------------------------
# Test: Subscriptions
# ---------------------------------------------------------------------------


def test_get_subscriptions_empty(client, mock_db):
    """GET /api/subscriptions with no subscriptions."""
    mock_db.get_subscriptions = AsyncMock(return_value=[])
    resp = client.get("/api/subscriptions")
    assert resp.status_code == 200
    assert resp.json() == []


def test_create_subscription(client, mock_db):
    """POST /api/subscriptions should create subscription."""
    resp = client.post(
        "/api/subscriptions",
        json={
            "keywords": ["deep learning"],
            "categories": ["cs.AI"],
            "frequency": "daily",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "id" in data
    mock_db.create_subscription.assert_awaited_once()


def test_update_subscription(client, mock_db):
    """PUT /api/subscriptions/{id} should update subscription."""
    mock_db.update_subscription = AsyncMock(return_value=True)
    resp = client.put(
        "/api/subscriptions/1",
        json={"keywords": ["machine learning"], "enabled": False},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_update_subscription_not_found(client, mock_db):
    """PUT /api/subscriptions/{id} for nonexistent id should return 404."""
    mock_db.update_subscription = AsyncMock(return_value=False)
    resp = client.put("/api/subscriptions/999", json={"keywords": ["test"]})
    assert resp.status_code == 404


def test_delete_subscription(client, mock_db):
    """DELETE /api/subscriptions/{id} should delete subscription."""
    resp = client.delete("/api/subscriptions/1")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_delete_subscription_not_found(client, mock_db):
    """DELETE /api/subscriptions/{id} for nonexistent id should return 404."""
    mock_db.delete_subscription = AsyncMock(return_value=False)
    resp = client.delete("/api/subscriptions/999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Test: Settings
# ---------------------------------------------------------------------------


def test_get_settings(client, mock_db):
    """GET /api/settings should return masked API key values."""
    mock_db.get_all_settings = AsyncMock(
        return_value={
            "llm_api_key": "sk-secret-123",
            "llm_model": "deepseek-chat",
        }
    )
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("llm_api_key") == "***"
    assert data.get("has_llm_api_key") is True
    assert data.get("llm_model") == "deepseek-chat"


def test_get_settings_empty(client, mock_db):
    """GET /api/settings with no settings still exposes defaults/masks."""
    mock_db.get_all_settings = AsyncMock(return_value={})
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("has_llm_api_key") is False
    assert data.get("llm_model") == "deepseek-chat"


def test_update_settings(client, mock_db):
    """PUT /api/settings should update settings."""
    resp = client.put(
        "/api/settings",
        json={"llm_model": "deepseek-chat", "target_min": "50"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert mock_db.set_setting.call_count == 2


def test_test_llm_failure(client):
    """POST /api/settings/test-llm with bad credentials returns 502."""
    resp = client.post(
        "/api/settings/test-llm",
        json={
            "api_key": "bad-key",
            "base_url": "https://invalid.example.com/v1",
        },
    )
    assert resp.status_code == 502
    data = resp.json()
    assert "detail" in data


# ---------------------------------------------------------------------------
# Test: Stats
# ---------------------------------------------------------------------------


def test_get_stats(client, mock_db):
    """GET /api/stats should return statistics."""
    resp = client.get("/api/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_searches"] == 5
    assert data["total_likes"] == 3
    assert data["total_bookmarks"] == 1
    assert data["total_cached_papers"] == 42


# ---------------------------------------------------------------------------
# Test: Export
# ---------------------------------------------------------------------------


def test_export_bibtex(client, mock_db):
    """POST /api/export with format=bibtex should return BibTeX."""
    mock_db.get_cached_papers = AsyncMock(
        return_value={
            "2301.12345": {
                "arxiv_id": "2301.12345",
                "title": "Deep Learning",
                "authors": [{"name": "John Smith"}],
                "year": 2023,
                "primary_category": "cs.AI",
                "categories": ["cs.AI"],
                "doi": "10.1234/foo",
                "pdf_url": "",
                "abstract": "An abstract",
                "published": "",
                "updated": "",
                "comment": "",
                "journal_ref": "",
            }
        }
    )
    resp = client.post(
        "/api/export", json={"ids": ["2301.12345"], "format": "bibtex"}
    )
    assert resp.status_code == 200
    text = resp.text
    assert "@article" in text
    assert "Smith2023" in text
    assert "10.1234/foo" in text


def test_export_json(client, mock_db):
    """POST /api/export with format=json should return JSON."""
    mock_db.get_cached_papers = AsyncMock(
        return_value={
            "2301.12345": {
                "arxiv_id": "2301.12345",
                "title": "Test",
                "authors": [],
                "year": 2023,
                "primary_category": "cs.AI",
                "categories": ["cs.AI"],
                "doi": "",
                "pdf_url": "",
                "abstract": "",
                "published": "",
                "updated": "",
                "comment": "",
                "journal_ref": "",
            }
        }
    )
    resp = client.post(
        "/api/export", json={"ids": ["2301.12345"], "format": "json"}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["arxiv_id"] == "2301.12345"
    assert "raw" not in data[0]


def test_export_csv(client, mock_db):
    """POST /api/export with format=csv should return CSV."""
    mock_db.get_cached_papers = AsyncMock(
        return_value={
            "2301.12345": {
                "arxiv_id": "2301.12345",
                "title": "Test Paper",
                "authors": [{"name": "Author"}],
                "year": 2023,
                "primary_category": "cs.AI",
                "categories": ["cs.AI"],
                "doi": "",
                "pdf_url": "http://example.com/pdf",
                "abstract": "",
                "published": "",
                "updated": "",
                "comment": "",
                "journal_ref": "",
            }
        }
    )
    resp = client.post(
        "/api/export", json={"ids": ["2301.12345"], "format": "csv"}
    )
    assert resp.status_code == 200
    text = resp.text
    assert "title" in text
    assert "Test Paper" in text


def test_export_not_found(client, mock_db):
    """POST /api/export with nonexistent ids should return 404."""
    mock_db.get_cached_papers = AsyncMock(return_value={})
    resp = client.post(
        "/api/export", json={"ids": ["nonexistent"], "format": "json"}
    )
    assert resp.status_code == 404


def test_export_invalid_format(client, mock_db):
    """POST /api/export with bad format should return 422 (Pydantic validation)."""
    mock_db.get_cached_papers = AsyncMock(
        return_value={
            "2301.12345": {
                "arxiv_id": "2301.12345",
                "title": "T",
                "authors": [],
                "year": 2023,
                "primary_category": "cs.AI",
                "categories": ["cs.AI"],
                "doi": "",
                "pdf_url": "",
                "abstract": "",
                "published": "",
                "updated": "",
                "comment": "",
                "journal_ref": "",
            }
        }
    )
    resp = client.post(
        "/api/export", json={"ids": ["2301.12345"], "format": "xml"}
    )
    assert resp.status_code == 422
