"""Tests for the SQLite Database and ChromaDB VectorStore layers."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from app.db.sqlite import Database
from app.db.chroma import VectorStore


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def db():
    """In-memory SQLite database, connected and schema-ready."""
    database = Database(db_path=":memory:")
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def chroma_store():
    """ChromaDB VectorStore backed by a temporary directory."""
    tmp = tempfile.mkdtemp(prefix="chroma_test_")
    store = VectorStore(persist_path=tmp)
    yield store
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# 1. Connect + schema
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_connect_and_schema(db: Database):
    """Verify that all expected tables exist after connect."""
    cursor = await db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    rows = await cursor.fetchall()
    table_names = {r["name"] for r in rows}

    expected = {
        "paper_cache", "search_history", "preference_events",
        "user_profile", "settings", "subscription_configs",
        "recommendation_log",
    }
    assert expected <= table_names


# ---------------------------------------------------------------------------
# 2. Paper cache
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cache_paper_and_get(db: Database):
    paper = _sample_paper("2301.12345", "Test Paper", "cs.CV")
    await db.cache_paper(paper)

    cached = await db.get_cached_paper("2301.12345")
    assert cached is not None
    assert cached["arxiv_id"] == "2301.12345"
    assert cached["title"] == "Test Paper"
    assert cached["primary_category"] == "cs.CV"
    assert cached["authors"] == [{"name": "Alice"}, {"name": "Bob"}]
    assert cached["categories"] == ["cs.CV", "cs.AI"]
    assert cached["raw"] == {"source": "arxiv"}


@pytest.mark.asyncio
async def test_get_cached_paper_missing(db: Database):
    cached = await db.get_cached_paper("nonexistent")
    assert cached is None


@pytest.mark.asyncio
async def test_get_cached_papers_batch(db: Database):
    await db.cache_paper(_sample_paper("id1", "Paper 1", "cs.CV"))
    await db.cache_paper(_sample_paper("id2", "Paper 2", "cs.AI"))
    await db.cache_paper(_sample_paper("id3", "Paper 3", "cs.LG"))

    result = await db.get_cached_papers(["id1", "id2", "id99"])
    assert len(result) == 2
    assert "id1" in result
    assert "id2" in result
    assert "id99" not in result


@pytest.mark.asyncio
async def test_get_cached_papers_empty(db: Database):
    result = await db.get_cached_papers([])
    assert result == {}


@pytest.mark.asyncio
async def test_update_quality_scores(db: Database):
    await db.cache_paper(_sample_paper("q1", "Quality Test", "cs.AI"))
    scores = {
        "q1": {
            "quality_score": 8.5,
            "quality_reasoning": "Good work",
            "quality_novelty": 9.0,
            "quality_rigor": 7.0,
            "quality_impact": 8.0,
            "quality_timestamp": "2026-07-17T12:00:00",
        }
    }
    await db.update_quality_scores(scores)

    cached = await db.get_cached_paper("q1")
    assert cached is not None
    assert cached["quality_score"] == 8.5
    assert cached["quality_reasoning"] == "Good work"
    assert cached["quality_novelty"] == 9.0
    assert cached["quality_rigor"] == 7.0
    assert cached["quality_impact"] == 8.0


@pytest.mark.asyncio
async def test_prune_cache(db: Database):
    for i in range(5):
        await db.cache_paper(_sample_paper(f"p{i}", f"Paper {i}", "cs.CV"))
    deleted = await db.prune_cache(max_entries=3)
    assert deleted == 2

    cursor = await db.conn.execute("SELECT COUNT(*) FROM paper_cache")
    count = (await cursor.fetchone())[0]
    assert count == 3


@pytest.mark.asyncio
async def test_prune_cache_below_limit(db: Database):
    for i in range(3):
        await db.cache_paper(_sample_paper(f"p{i}", f"Paper {i}", "cs.CV"))
    deleted = await db.prune_cache(max_entries=100)
    assert deleted == 0


# ---------------------------------------------------------------------------
# 3. Search history
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_save_and_get_search_history(db: Database):
    sid = await db.save_search(
        question="What is a transformer?",
        source="arxiv",
        final_query='ti:"transformer"',
        total=42,
        iterations=2,
        ranked_ids=["id1", "id2", "id3"],
    )
    assert isinstance(sid, int)

    history = await db.get_search_history(limit=10)
    assert len(history) == 1
    entry = history[0]
    assert entry["question"] == "What is a transformer?"
    assert entry["total"] == 42
    assert entry["iterations"] == 2
    assert entry["ranked_ids"] == ["id1", "id2", "id3"]


@pytest.mark.asyncio
async def test_get_search_history_empty(db: Database):
    history = await db.get_search_history()
    assert history == []


# ---------------------------------------------------------------------------
# 4. Preference events
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_record_and_get_preferences(db: Database):
    await db.cache_paper(_sample_paper("ev1", "Event Paper", "cs.CV"))

    await db.record_preference("ev1", "like", value=1.0)
    await db.record_preference("ev1", "view", value=0.4, duration_ms=30000)
    await db.record_preference("ev2", "bookmark", value=0.8)  # ev2 not in cache, allowed

    events = await db.get_preference_events(limit=50)
    assert len(events) == 3

    like_events = await db.get_preference_events(event_type="like")
    assert len(like_events) == 1
    assert like_events[0]["arxiv_id"] == "ev1"
    assert like_events[0]["value"] == 1.0

    ev1_events = await db.get_preference_events(arxiv_id="ev1")
    assert len(ev1_events) == 2


@pytest.mark.asyncio
async def test_get_liked_papers(db: Database):
    await db.cache_paper(_sample_paper("lp1", "Liked 1", "cs.CV"))
    await db.cache_paper(_sample_paper("lp2", "Liked 2", "cs.AI"))
    await db.cache_paper(_sample_paper("lp3", "Viewed", "cs.LG"))

    await db.record_preference("lp1", "like", value=1.0)
    await db.record_preference("lp2", "bookmark", value=0.8)
    await db.record_preference("lp3", "view", value=0.4)

    liked = await db.get_liked_papers()
    assert set(liked) == {"lp1", "lp2"}


# ---------------------------------------------------------------------------
# 5. User profile
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_default_profile(db: Database):
    profile = await db.get_profile()
    assert profile["id"] == 1
    assert profile["top_categories"] == {}
    assert profile["top_keywords"] == []
    assert profile["quality_threshold"] == 5.0
    assert profile["preferred_years"] == []
    assert profile["topic_vector"] == []
    assert profile["total_interactions"] == 0


@pytest.mark.asyncio
async def test_update_profile(db: Database):
    await db.update_profile({
        "top_categories": {"cs.CV": 0.8, "cs.AI": 0.6},
        "top_keywords": ["transformer", "diffusion"],
        "quality_threshold": 6.5,
        "total_interactions": 42,
    })

    profile = await db.get_profile()
    assert profile["top_categories"] == {"cs.CV": 0.8, "cs.AI": 0.6}
    assert profile["top_keywords"] == ["transformer", "diffusion"]
    assert profile["quality_threshold"] == 6.5
    assert profile["total_interactions"] == 42


@pytest.mark.asyncio
async def test_update_profile_partial(db: Database):
    await db.update_profile({"quality_threshold": 7.0})
    profile = await db.get_profile()
    assert profile["quality_threshold"] == 7.0
    # other fields kept at defaults
    assert profile["top_categories"] == {}


# ---------------------------------------------------------------------------
# 6. Settings
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_settings_crud(db: Database):
    val = await db.get_setting("llm_model")
    assert val is None

    await db.set_setting("llm_model", "deepseek-chat")
    val = await db.get_setting("llm_model")
    assert val == "deepseek-chat"

    await db.set_setting("llm_model", "deepseek-v3")
    val = await db.get_setting("llm_model")
    assert val == "deepseek-v3"


@pytest.mark.asyncio
async def test_get_all_settings(db: Database):
    await db.set_setting("key1", "val1")
    await db.set_setting("key2", "val2")
    all_s = await db.get_all_settings()
    assert all_s["key1"] == "val1"
    assert all_s["key2"] == "val2"


# ---------------------------------------------------------------------------
# 7. Subscription CRUD
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_subscription_crud(db: Database):
    # Create
    sub_id = await db.create_subscription(
        keywords=["transformer", "attention"],
        categories=["cs.CV", "cs.AI"],
        frequency="weekly",
    )
    assert isinstance(sub_id, int)

    # Read
    subs = await db.get_subscriptions()
    assert len(subs) == 1
    assert subs[0]["keywords"] == ["transformer", "attention"]
    assert subs[0]["categories"] == ["cs.CV", "cs.AI"]
    assert subs[0]["frequency"] == "weekly"
    assert subs[0]["enabled"] == 1

    # Update
    updated = await db.update_subscription(sub_id, {
        "keywords": ["diffusion"],
        "frequency": "daily",
        "enabled": 0,
    })
    assert updated is True

    subs = await db.get_subscriptions()
    assert subs[0]["keywords"] == ["diffusion"]
    assert subs[0]["frequency"] == "daily"
    assert subs[0]["enabled"] == 0

    # Update non-existent
    updated = await db.update_subscription(999, {"keywords": ["x"]})
    assert updated is True  # SQL returns True even when no rows match

    # Delete
    deleted = await db.delete_subscription(sub_id)
    assert deleted is True

    # Delete non-existent
    deleted = await db.delete_subscription(999)
    assert deleted is False

    subs = await db.get_subscriptions()
    assert subs == []


@pytest.mark.asyncio
async def test_get_active_subscriptions(db: Database):
    await db.create_subscription(["a"], ["cs.CV"])
    await db.create_subscription(["b"], ["cs.AI"])
    sub3 = await db.create_subscription(["c"], ["cs.LG"])
    await db.update_subscription(sub3, {"enabled": 0})

    active = await db.get_active_subscriptions()
    assert len(active) == 2


@pytest.mark.asyncio
async def test_update_subscription_last_run(db: Database):
    sub_id = await db.create_subscription(["x"], ["cs.CV"])
    await db.update_subscription_last_run(sub_id, "2026-07-17T08:00:00")

    subs = await db.get_subscriptions()
    assert subs[0]["last_run"] == "2026-07-17T08:00:00"


# ---------------------------------------------------------------------------
# 8. Recommendation log
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_save_and_get_recommendations(db: Database):
    await db.cache_paper(_sample_paper("r1", "Rec Paper", "cs.CV"))

    recs = [
        {"arxiv_id": "r1", "strategy": "content", "score": 0.95},
        {"arxiv_id": "r1", "strategy": "collaborative", "score": 0.72},
    ]
    await db.save_recommendations(recs)

    recent = await db.get_recent_recommendations(limit=10)
    assert len(recent) == 2
    strategies = {r["strategy"] for r in recent}
    assert strategies == {"content", "collaborative"}


# ---------------------------------------------------------------------------
# 9. Stats
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_stats(db: Database):
    await db.cache_paper(_sample_paper("s1", "S1", "cs.CV"))
    await db.cache_paper(_sample_paper("s2", "S2", "cs.AI"))

    await db.save_search("q?", "arxiv", "q", 10, 1, ["s1"])
    await db.record_preference("s1", "like", 1.0)
    await db.record_preference("s1", "bookmark", 0.8)
    await db.record_preference("s2", "view", 0.4)

    stats = await db.get_stats()
    assert stats["total_searches"] == 1
    assert stats["total_likes"] == 1
    assert stats["total_bookmarks"] == 1
    assert stats["total_cached_papers"] == 2


# ---------------------------------------------------------------------------
# 10. ChromaDB VectorStore
# ---------------------------------------------------------------------------

def test_chroma_collections(chroma_store: VectorStore):
    coll = chroma_store.get_or_create_paper_collection()
    assert coll is not None
    assert coll.name == "paper_embeddings"

    user_coll = chroma_store.get_or_create_user_collection()
    assert user_coll is not None
    assert user_coll.name == "user_interest"


def test_add_and_search_paper_embeddings(chroma_store: VectorStore):
    chroma_store.add_paper_embedding(
        "2301.12345",
        [0.1] * 128,
        metadata={"title": "Test Paper", "year": 2024, "primary_category": "cs.CV"},
    )
    chroma_store.add_paper_embedding(
        "2301.99999",
        [0.9] * 128,
        metadata={"title": "Other Paper", "year": 2023, "primary_category": "cs.AI"},
    )

    # Query with an embedding close to the first paper
    results = chroma_store.search_similar_papers([0.15] * 128, n_results=2)
    assert len(results) >= 1
    # First result should be closer to the 0.1-embedding paper
    assert results[0]["id"] == "2301.12345"


def test_add_user_interest(chroma_store: VectorStore):
    embedding = [0.05] * 128
    chroma_store.add_user_interest(embedding)

    collection = chroma_store.get_or_create_user_collection()
    result = collection.get(ids=["user"], include=["embeddings"])
    assert result["ids"] == ["user"]
    assert result["embeddings"] is not None
    assert len(result["embeddings"][0]) == 128


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sample_paper(arxiv_id: str, title: str, primary_category: str) -> dict:
    return {
        "arxiv_id": arxiv_id,
        "title": title,
        "authors": [{"name": "Alice"}, {"name": "Bob"}],
        "abstract": f"Abstract for {arxiv_id}",
        "year": 2024,
        "primary_category": primary_category,
        "categories": [primary_category, "cs.AI"],
        "doi": f"10.1234/{arxiv_id}",
        "pdf_url": f"http://arxiv.org/pdf/{arxiv_id}",
        "published": "2024-01-15",
        "updated": "2024-06-01",
        "comment": "8 pages",
        "journal_ref": "CVPR 2024",
        "quality_score": None,
        "quality_reasoning": "",
        "quality_novelty": None,
        "quality_rigor": None,
        "quality_impact": None,
        "quality_timestamp": None,
        "raw": {"source": "arxiv"},
    }
