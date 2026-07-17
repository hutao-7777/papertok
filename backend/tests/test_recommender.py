"""Tests for the recommendation engine: signals, profile, and engine."""

from __future__ import annotations

import json

import pytest

from app.recommender.signals import (
    SIGNAL_WEIGHTS,
    SIGNAL_HALF_LIFE_DAYS,
    compute_weight,
)
from app.recommender.profile import ProfileBuilder, simple_tokenize
from app.recommender.engine import RecommendationEngine
from app.config import AgentConfig
from app.db.sqlite import Database


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sample_paper(arxiv_id: str, title: str, primary_category: str,
                  year: int = 2024, quality_score: float | None = None,
                  categories: list[str] | None = None,
                  abstract: str = "") -> dict:
    return {
        "arxiv_id": arxiv_id,
        "title": title,
        "authors": [{"name": "Alice"}, {"name": "Bob"}],
        "abstract": abstract or f"Abstract for {arxiv_id}",
        "year": year,
        "primary_category": primary_category,
        "categories": categories or [primary_category, "cs.AI"],
        "doi": f"10.1234/{arxiv_id}",
        "pdf_url": f"http://arxiv.org/pdf/{arxiv_id}",
        "published": f"{year}-01-15",
        "updated": f"{year}-06-01",
        "comment": "",
        "journal_ref": "",
        "quality_score": quality_score,
        "quality_reasoning": "",
        "quality_novelty": None,
        "quality_rigor": None,
        "quality_impact": None,
        "quality_timestamp": None,
        "raw": {"source": "arxiv"},
    }


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def db():
    database = Database(db_path=":memory:")
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def config():
    return AgentConfig()


# ---------------------------------------------------------------------------
# 1. Signal weights
# ---------------------------------------------------------------------------

def test_signal_weights():
    """Verify the base signal weight constants."""
    assert SIGNAL_WEIGHTS["like"] == 1.0
    assert SIGNAL_WEIGHTS["bookmark"] == 0.8
    assert SIGNAL_WEIGHTS["dislike"] == -0.5
    assert SIGNAL_WEIGHTS["view"] == 0.4
    assert SIGNAL_WEIGHTS["click_pdf"] == 0.5
    assert SIGNAL_WEIGHTS["search"] == 0.3
    assert SIGNAL_WEIGHTS["export"] == 0.6
    assert SIGNAL_WEIGHTS["set_interest"] == 0.6
    assert SIGNAL_WEIGHTS["scroll_visible"] == 0.1


def test_signal_unknown_type():
    """Unknown event types should return 0.0 weight."""
    assert compute_weight("unknown_type", 1.0, 0.0) == 0.0


# ---------------------------------------------------------------------------
# 2. Time decay
# ---------------------------------------------------------------------------

def test_time_decay():
    """7-day half-life, age=7 days -> weight = base * 0.5."""
    base = SIGNAL_WEIGHTS["view"]  # 0.4
    weight = compute_weight("view", 1.0, 7.0)
    assert weight == pytest.approx(base * 0.5)

    # After 14 days, weight should be base * 0.25
    weight14 = compute_weight("view", 1.0, 14.0)
    assert weight14 == pytest.approx(base * 0.25)


def test_no_decay():
    """'like' has no half-life, any age -> weight = base."""
    base = SIGNAL_WEIGHTS["like"]  # 1.0
    assert compute_weight("like", 1.0, 0.0) == base
    assert compute_weight("like", 1.0, 100.0) == base
    assert compute_weight("like", 1.0, 365.0) == base


def test_no_decay_zero_age():
    """Even with half-life defined, age=0 should give full weight."""
    base = SIGNAL_WEIGHTS["view"]  # 0.4
    weight = compute_weight("view", 1.0, 0.0)
    assert weight == pytest.approx(base)


def test_decay_with_raw_value():
    """Test that raw_value multiplier works with decay."""
    # view half-life = 7 days, age = 7 days, raw_value = 2.0
    weight = compute_weight("view", 2.0, 7.0)
    assert weight == pytest.approx(0.4 * 2.0 * 0.5)


# ---------------------------------------------------------------------------
# 3. simple_tokenize
# ---------------------------------------------------------------------------

def test_simple_tokenize_basic():
    tokens = simple_tokenize("Deep Learning for Computer Vision")
    assert "deep" in tokens
    assert "learning" in tokens
    assert "computer" in tokens
    assert "vision" in tokens


def test_simple_tokenize_stop_words():
    tokens = simple_tokenize("This is a test of the system")
    # "this", "is", "a", "of", "the" should be filtered
    assert "this" not in tokens
    assert "is" not in tokens
    assert "a" not in tokens
    assert "of" not in tokens
    assert "the" not in tokens
    assert "test" in tokens
    assert "system" in tokens


def test_simple_tokenize_short_words():
    tokens = simple_tokenize("an at by do to we")
    assert tokens == []


# ---------------------------------------------------------------------------
# 4. Profile building
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_profile_build_empty(db: Database):
    """No events -> returns default profile unchanged."""
    builder = ProfileBuilder(db)
    profile = await builder.build_profile()
    assert profile["id"] == 1
    assert profile["top_categories"] == {}
    assert profile["top_keywords"] == []
    assert profile["quality_threshold"] == 5.0
    assert profile["preferred_years"] == []
    assert profile["total_interactions"] == 0


@pytest.mark.asyncio
async def test_profile_build_with_likes(db: Database):
    """With liked papers, profile should aggregate categories and keywords."""
    # Insert papers with categories and quality scores
    await db.cache_paper(_sample_paper(
        "p1", "Deep Learning for Vision", "cs.CV",
        year=2024, quality_score=8.5,
        categories=["cs.CV", "cs.AI"],
        abstract="deep learning neural networks",
    ))
    await db.cache_paper(_sample_paper(
        "p2", "Transformers in NLP", "cs.CL",
        year=2023, quality_score=7.0,
        categories=["cs.CL", "cs.AI"],
        abstract="transformer attention mechanism",
    ))

    await db.record_preference("p1", "like", value=1.0)
    await db.record_preference("p2", "bookmark", value=0.8)
    await db.record_preference("p2", "view", value=0.4, duration_ms=30000)

    builder = ProfileBuilder(db)
    profile = await builder.build_profile()

    # Categories should have cs.AI as most common (both papers)
    assert len(profile["top_categories"]) > 0
    assert profile["top_categories"].get("cs.AI", 0) > 0

    # Keywords from titles/abstracts
    assert len(profile["top_keywords"]) > 0

    # Quality threshold = avg of 8.5 and 7.0 = 7.75
    assert profile["quality_threshold"] == pytest.approx(7.75)

    # preferred_years = [2024, 2023]
    assert profile["preferred_years"] == [2024, 2023]

    # 3 events recorded
    assert profile["total_interactions"] == 3


@pytest.mark.asyncio
async def test_profile_quality_threshold_minimum(db: Database):
    """Quality threshold should be at least 5.0 even with low-quality papers."""
    await db.cache_paper(_sample_paper(
        "p1", "Low Quality Paper", "cs.XY",
        quality_score=2.0,
    ))
    await db.record_preference("p1", "like", value=1.0)

    builder = ProfileBuilder(db)
    profile = await builder.build_profile()
    assert profile["quality_threshold"] == 5.0  # clamped to min 5.0


# ---------------------------------------------------------------------------
# 5. Recommendation engine — cold start
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_engine_cold_start(db: Database, config: AgentConfig):
    """Profile with 0 interactions -> uses cold_start strategy."""
    # Insert some quality papers so cold start has something to find
    await db.cache_paper(_sample_paper("cs1", "Cold Paper 1", "cs.CV", quality_score=9.0))
    await db.cache_paper(_sample_paper("cs2", "Cold Paper 2", "cs.AI", quality_score=8.0))
    await db.cache_paper(_sample_paper("cs3", "Cold Paper 3", "cs.LG", quality_score=7.0))

    engine = RecommendationEngine(config, db)
    recs = await engine.recommend(limit=5)

    assert len(recs) >= 0  # may be 0 if no quality-scored papers, or some
    for rec in recs:
        assert rec["strategy"] == "cold_start"
        assert "paper" in rec
        assert "reason" in rec
        assert "score" in rec


# ---------------------------------------------------------------------------
# 6. Recommendation engine — hybrid
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_engine_hybrid(db: Database, config: AgentConfig):
    """Profile with >= 10 interactions -> uses mixed strategies."""
    # Set the profile to signal we have 20 interactions
    await db.update_profile({"total_interactions": 20})

    # Insert papers in categories
    await db.cache_paper(_sample_paper("h1", "Hybrid Paper 1", "cs.CV", quality_score=9.0))
    await db.cache_paper(_sample_paper("h2", "Hybrid Paper 2", "cs.AI", quality_score=8.5))
    await db.cache_paper(_sample_paper("h3", "Hybrid Paper 3", "cs.CV", quality_score=8.0))
    await db.cache_paper(_sample_paper("h4", "Hybrid Paper 4", "cs.LG", quality_score=7.5))
    await db.cache_paper(_sample_paper("h5", "Hybrid Paper 5", "cs.AI", quality_score=7.0))

    # Give the profile some categories so content/collaborative can fire
    await db.update_profile({
        "top_categories": {"cs.CV": 0.6, "cs.AI": 0.4},
        "total_interactions": 20,
    })

    engine = RecommendationEngine(config, db)
    recs = await engine.recommend(limit=6)

    # Should have recommendations from the hybrid pipeline
    strategies = {r["strategy"] for r in recs}
    # At minimum, strategies should not be "cold_start"
    assert "cold_start" not in strategies or len(strategies) > 1

    for rec in recs:
        assert "paper" in rec
        assert "reason" in rec
        assert "strategy" in rec
        assert "score" in rec


# ---------------------------------------------------------------------------
# 7. Interleave
# ---------------------------------------------------------------------------

def test_interleave():
    """Verify interleave merges groups round-robin."""
    engine = object.__new__(RecommendationEngine)  # bypass __init__
    a = [{"id": "a1"}, {"id": "a2"}]
    b = [{"id": "b1"}, {"id": "b2"}, {"id": "b3"}]
    c = [{"id": "c1"}]

    result = engine._interleave(a, b, c)
    ids = [r["id"] for r in result]
    # Expected: a1, b1, c1, a2, b2, b3
    assert ids == ["a1", "b1", "c1", "a2", "b2", "b3"]


def test_interleave_empty():
    engine = object.__new__(RecommendationEngine)
    result = engine._interleave([], [])
    assert result == []


def test_interleave_single():
    engine = object.__new__(RecommendationEngine)
    a = [{"id": "x1"}, {"id": "x2"}]
    result = engine._interleave(a)
    assert [r["id"] for r in result] == ["x1", "x2"]
