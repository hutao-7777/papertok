"""Tests for SearchAgent 6-step search pipeline."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from unittest.mock import AsyncMock, Mock

import pytest

from app.agent.searcher import SearchAgent
from app.config import AgentConfig
from app.sources.normalizer import (
    PaperRecord,
    ProviderRetrievalCapabilities,
    ProviderSearchResult,
    SearchMetadata,
)


# ═══════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════

def _make_paper(
    arxiv_id: str,
    title: str = "Test Paper",
    abstract: str = "Test abstract.",
    doi: str = "",
    year: int | None = 2024,
) -> PaperRecord:
    return PaperRecord(
        uid=f"arxiv:{arxiv_id}",
        arxiv_id=arxiv_id,
        title=title,
        abstract=abstract,
        doi=doi,
        year=year,
    )


def _make_search_result(total: int, hits: list[PaperRecord] | None = None) -> ProviderSearchResult:
    """Build a ProviderSearchResult with the given total and hits."""
    if hits is None:
        hits = [_make_paper(f"2301.{total:05d}")] if total > 0 else []
    return ProviderSearchResult(
        metadata=SearchMetadata(total=total, page=1, limit=50),
        hits=hits,
    )


def make_mock_llm(responses: list[str]):
    """Return a mock LLMClient that returns *responses* in sequence.

    Each call to ``chat()`` pops the next response.  If the list is
    exhausted the mock returns an empty JSON object.
    """
    call_count = [0]

    async def _chat(messages, temperature=0.3):
        idx = call_count[0]
        call_count[0] += 1
        if idx < len(responses):
            return responses[idx]
        return "{}"

    mock = AsyncMock()
    mock.chat = _chat
    mock.chat_stream = AsyncMock()
    mock.last_response_info = {}
    return mock


def make_mock_provider(responses: list[tuple[int, list[PaperRecord]]]):
    """Return a mock ArxivProvider.

    Each *responses* entry is ``(total, hits)``.  Successive calls to
    ``search()`` pop the next entry.
    """
    call_count = [0]

    async def _search(query, limit=50, page=0, lane="relevance"):
        idx = call_count[0]
        call_count[0] += 1
        if idx < len(responses):
            total, hits = responses[idx]
            # If hits is empty but total > 0, generate synthetic hits
            if not hits and total > 0:
                hits = [_make_paper(f"2301.{total:05d}")]
            return ProviderSearchResult(
                metadata=SearchMetadata(total=total, page=1 + page, limit=limit),
                hits=hits,
            )
        return _make_search_result(0)

    mock = AsyncMock()
    mock.search = _search
    mock.retrieval_capabilities = Mock(
        return_value=ProviderRetrievalCapabilities(
            source="arxiv",
            lanes=("relevance", "recent"),
            max_lane_limit=100,
        )
    )
    return mock


def make_mock_db():
    """Return a mock Database whose ``cache_paper`` is a no-op."""
    mock = AsyncMock()
    mock.cache_paper = AsyncMock()
    mock.connect = AsyncMock()
    mock.close = AsyncMock()
    return mock


def make_agent(
    llm=None,
    provider=None,
    db=None,
    config: AgentConfig | None = None,
) -> SearchAgent:
    """Build a SearchAgent with mock dependencies."""
    if config is None:
        config = AgentConfig()
    if llm is None:
        llm = make_mock_llm(["{}"])
    if provider is None:
        provider = make_mock_provider([(0, [])])
    if db is None:
        db = make_mock_db()
    return SearchAgent(config=config, llm=llm, provider=provider, db=db)


# ═══════════════════════════════════════════════════════════════════════
# 1. Intent analysis
# ═══════════════════════════════════════════════════════════════════════

class TestAnalyzeIntent:
    @pytest.mark.asyncio
    async def test_extracts_intent_from_json(self):
        llm = make_mock_llm([
            json.dumps({"intent": "研究transformers在NLP中的效率优化", "concepts": ["transformer", "efficiency"]}),
        ])
        agent = make_agent(llm=llm)
        result = await agent._analyze_intent("How to optimize transformer efficiency?")
        assert result == "研究transformers在NLP中的效率优化"

    @pytest.mark.asyncio
    async def test_handles_markdown_fence(self):
        llm = make_mock_llm([
            '```json\n{"intent": "分析量子计算在密码学中的应用"}\n```',
        ])
        agent = make_agent(llm=llm)
        result = await agent._analyze_intent("Quantum computing in cryptography")
        assert result == "分析量子计算在密码学中的应用"

    @pytest.mark.asyncio
    async def test_json_decode_error_falls_back_to_question(self):
        llm = make_mock_llm(["not valid json at all"])
        agent = make_agent(llm=llm)
        result = await agent._analyze_intent("some question?")
        assert result == "some question?"

    @pytest.mark.asyncio
    async def test_missing_intent_key_falls_back(self):
        llm = make_mock_llm([json.dumps({"other": "value"})])
        agent = make_agent(llm=llm)
        result = await agent._analyze_intent("some question?")
        assert result == "some question?"


# ═══════════════════════════════════════════════════════════════════════
# 2. Query generation
# ═══════════════════════════════════════════════════════════════════════

class TestGenerateQuery:
    @pytest.mark.asyncio
    async def test_parses_query_from_json(self):
        llm = make_mock_llm([
            json.dumps({"query": 'ti:"transformer" AND cat:cs.CL', "rationale": "标题限定"}),
        ])
        agent = make_agent(llm=llm)
        result = await agent._generate_query("transformer efficiency", "优化transformer效率")
        assert result == 'ti:"transformer" AND cat:cs.CL'

    @pytest.mark.asyncio
    async def test_json_decode_error_falls_back(self):
        llm = make_mock_llm(["garbage response"])
        agent = make_agent(llm=llm)
        result = await agent._generate_query("test", "intent")
        assert result == "test"

    @pytest.mark.asyncio
    async def test_markdown_fence_handled(self):
        llm = make_mock_llm([
            '```\n{"query": "diffusion models"}\n```',
        ])
        agent = make_agent(llm=llm)
        result = await agent._generate_query("diffusion", "扩散模型研究")
        assert result == "diffusion models"


# ═══════════════════════════════════════════════════════════════════════
# 3. Broaden query
# ═══════════════════════════════════════════════════════════════════════

class TestBroadenQuery:
    @pytest.mark.asyncio
    async def test_returns_new_query(self):
        llm = make_mock_llm([
            json.dumps({"query": "transformer OR attention", "adjustment": "added OR"}),
        ])
        agent = make_agent(llm=llm)
        result = await agent._broaden_query(
            "test", 'ti:"transformer"', "only 3 results", "intent"
        )
        assert result == "transformer OR attention"

    @pytest.mark.asyncio
    async def test_json_decode_error_falls_back_to_current(self):
        llm = make_mock_llm(["invalid"])
        agent = make_agent(llm=llm)
        result = await agent._broaden_query("q", "current_query", "3 results", "intent")
        assert result == "current_query"


# ═══════════════════════════════════════════════════════════════════════
# 4. Narrow query
# ═══════════════════════════════════════════════════════════════════════

class TestNarrowQuery:
    @pytest.mark.asyncio
    async def test_returns_new_query(self):
        llm = make_mock_llm([
            json.dumps({"query": 'ti:"transformer" AND cat:cs.CL', "adjustment": "added ti:"}),
        ])
        agent = make_agent(llm=llm)
        result = await agent._narrow_query(
            "test", "transformer", "too many results (500)", "intent"
        )
        assert result == 'ti:"transformer" AND cat:cs.CL'

    @pytest.mark.asyncio
    async def test_json_decode_error_falls_back_to_current(self):
        llm = make_mock_llm(["not json"])
        agent = make_agent(llm=llm)
        result = await agent._narrow_query("q", "current", "too many", "intent")
        assert result == "current"


# ═══════════════════════════════════════════════════════════════════════
# 5. Iterative search
# ═══════════════════════════════════════════════════════════════════════

class TestIterativeSearch:
    @pytest.mark.asyncio
    async def test_accepts_when_total_in_range(self):
        """87 results is within 20-200 range => exits at iteration 1."""
        provider = make_mock_provider([(87, [])])
        config = AgentConfig(target_min=20, target_max=200, max_iterations=5)
        agent = make_agent(provider=provider, config=config)

        total, query, history = await agent._iterative_search("q", "intent", "initial")
        assert total == 87
        assert len(history) == 1
        assert history[0]["iteration"] == 1
        assert history[0]["total"] == 87

    @pytest.mark.asyncio
    async def test_broadens_then_accepts(self):
        """3 results -> broaden -> 87 results => 2 iterations."""
        llm = make_mock_llm([
            json.dumps({"query": "broadened query"}),
        ])
        provider = make_mock_provider([
            (3, []),   # too few -> triggers broaden
            (87, []),  # in range -> accept
        ])
        config = AgentConfig(target_min=20, target_max=200, max_iterations=5)
        agent = make_agent(llm=llm, provider=provider, config=config)

        total, query, history = await agent._iterative_search("q", "intent", "initial")
        assert total == 87
        assert query == "broadened query"
        assert len(history) == 2
        assert history[0]["total"] == 3
        assert history[1]["total"] == 87

    @pytest.mark.asyncio
    async def test_narrows_then_accepts(self):
        """500 results -> narrow -> 150 results => 2 iterations."""
        llm = make_mock_llm([
            json.dumps({"query": "narrowed query"}),
        ])
        provider = make_mock_provider([
            (500, []),  # too many -> triggers narrow
            (150, []),  # in range -> accept
        ])
        config = AgentConfig(target_min=20, target_max=200, max_iterations=5)
        agent = make_agent(llm=llm, provider=provider, config=config)

        total, query, history = await agent._iterative_search("q", "intent", "initial")
        assert total == 150
        assert query == "narrowed query"
        assert len(history) == 2
        assert history[0]["total"] == 500
        assert history[1]["total"] == 150

    @pytest.mark.asyncio
    async def test_zero_results_broadens(self):
        """0 results -> broaden even though it is < target_min."""
        llm = make_mock_llm([
            json.dumps({"query": "broadened query"}),
        ])
        provider = make_mock_provider([
            (0, []),
            (50, []),
        ])
        config = AgentConfig(target_min=20, target_max=200, max_iterations=5)
        agent = make_agent(llm=llm, provider=provider, config=config)

        total, query, history = await agent._iterative_search("q", "intent", "initial")
        assert total == 50
        assert query == "broadened query"
        assert len(history) == 2

    @pytest.mark.asyncio
    async def test_exhausts_iterations(self):
        """After max_iterations, exits even if still out of range."""
        llm = make_mock_llm([
            json.dumps({"query": "q2"}),
            json.dumps({"query": "q3"}),
            json.dumps({"query": "q4"}),
        ])
        # Every search returns 3 (below target_min=20) -> should broaden each time
        # but max_iterations=3 should stop after 3 iterations
        provider = make_mock_provider([
            (3, []),
            (3, []),
            (3, []),
        ])
        config = AgentConfig(target_min=20, target_max=200, max_iterations=3)
        agent = make_agent(llm=llm, provider=provider, config=config)

        total, query, history = await agent._iterative_search("q", "intent", "initial")
        # After 3 iterations of 3 results, it exits
        assert total == 3
        assert len(history) == 3


# ═══════════════════════════════════════════════════════════════════════
# 6. Multi-lane retrieval
# ═══════════════════════════════════════════════════════════════════════

class TestMultiLaneRetrieve:
    @pytest.mark.asyncio
    async def test_queries_both_lanes(self):
        paper_rel = _make_paper("2301.00001", "Relevance Paper")
        paper_rec = _make_paper("2301.00002", "Recent Paper")
        provider = make_mock_provider([
            (2, [paper_rel]),
            (1, [paper_rec]),
        ])
        agent = make_agent(provider=provider)

        lane_docs = await agent._multi_lane_retrieve("test query")
        assert "relevance" in lane_docs
        assert "recent" in lane_docs
        assert len(lane_docs["relevance"]) == 1
        assert len(lane_docs["recent"]) == 1
        assert lane_docs["relevance"][0].arxiv_id == "2301.00001"
        assert lane_docs["recent"][0].arxiv_id == "2301.00002"

    @pytest.mark.asyncio
    async def test_lane_failure_returns_empty_list(self):
        call_count = [0]

        async def _failing_search(query, limit=50, page=0, lane="relevance"):
            call_count[0] += 1
            if lane == "recent":
                raise Exception("Lane failed")
            return _make_search_result(1, [_make_paper("2301.00001")])

        provider = AsyncMock()
        provider.search = _failing_search
        provider.retrieval_capabilities = Mock(
            return_value=ProviderRetrievalCapabilities(
                source="arxiv",
                lanes=("relevance", "recent"),
                max_lane_limit=100,
            )
        )
        agent = make_agent(provider=provider)

        lane_docs = await agent._multi_lane_retrieve("test")
        assert len(lane_docs["relevance"]) == 1
        assert lane_docs["recent"] == []


# ═══════════════════════════════════════════════════════════════════════
# 7. Full search pipeline
# ═══════════════════════════════════════════════════════════════════════

class TestFullSearchPipeline:
    @pytest.mark.asyncio
    async def test_end_to_end(self):
        """End-to-end with mocked LLM and provider."""
        llm = make_mock_llm([
            # Step 1: intent
            json.dumps({"intent": "研究diffusion models在图像生成中的应用"}),
            # Step 2: query generation
            json.dumps({"query": 'ti:"diffusion" AND cat:cs.CV'}),
            # Step 6: quality scoring (1 batch for 2 papers)
            json.dumps([
                {"arxiv_id": "2301.00001", "quality_score": 9, "reasoning": "创新性强", "novelty": 9, "rigor": 8, "impact": 9},
                {"arxiv_id": "2301.00002", "quality_score": 7, "reasoning": "方法扎实", "novelty": 7, "rigor": 8, "impact": 6},
            ]),
        ])

        p1 = _make_paper("2301.00001", "DDPM: Denoising Diffusion", abstract="We present diffusion probabilistic models.")
        p2 = _make_paper("2301.00002", "Improved DDPM", abstract="Improvements to diffusion models.")
        p3 = _make_paper("2301.00003", "Unrelated CNN Paper", abstract="Convolutional networks for images.")

        # Provider: iteration 1 produces 50 results in range
        # Then multi-lane retrieves 3 papers (relevance + recent)
        provider = make_mock_provider([
            (50, [p1, p2, p3]),   # iterative search
            (50, [p1, p2, p3]),   # relevance lane
            (50, [p2, p1, p3]),   # recent lane
        ])

        db = make_mock_db()
        config = AgentConfig(
            target_min=20, target_max=200, max_iterations=5,
            quality_top_n=50, quality_batch_size=5,
            quality_concurrency=1, quality_timeout_seconds=30,
            quality_scoring_enabled=True,
        )
        agent = make_agent(llm=llm, provider=provider, db=db, config=config)

        result = await agent.search("diffusion models for image generation")

        # Verify output shape
        assert result["question"] == "diffusion models for image generation"
        assert result["source"] == "arxiv"
        assert "final_query" in result
        assert result["total"] == 50
        assert result["iterations"] == 1
        assert len(result["history"]) == 1
        assert len(result["ranked"]) >= 1
        assert "rank" in result["ranked"][0]
        assert "arxiv_id" in result["ranked"][0]

        # Check that papers with quality scores have them
        scored_ids = {
            r["arxiv_id"]: r
            for r in result["ranked"]
            if "quality_score" in r
        }
        assert len(scored_ids) >= 1

        # Verify DB cache was called
        assert db.cache_paper.call_count == len(result["ranked"])


# ═══════════════════════════════════════════════════════════════════════
# 8. Quality scoring disabled
# ═══════════════════════════════════════════════════════════════════════

class TestQualityScoringDisabled:
    @pytest.mark.asyncio
    async def test_returns_papers_without_quality_scores(self):
        """With quality_scoring_enabled=False, papers should have no quality fields."""
        llm = make_mock_llm([
            json.dumps({"intent": "test intent"}),
            json.dumps({"query": "test query"}),
        ])

        p1 = _make_paper("2301.00001", "Test Paper")
        p2 = _make_paper("2301.00002", "Another Paper")

        provider = make_mock_provider([
            (42, [p1, p2]),   # iterative search
            (42, [p1, p2]),   # relevance lane
            (42, [p2, p1]),   # recent lane
        ])

        db = make_mock_db()
        config = AgentConfig(
            quality_scoring_enabled=False,
            quality_top_n=50,
        )
        agent = make_agent(llm=llm, provider=provider, db=db, config=config)

        result = await agent.search("test question")

        assert result["source"] == "arxiv"
        assert len(result["ranked"]) >= 1

        # None of the ranked papers should have quality_score
        for paper in result["ranked"]:
            assert "quality_score" not in paper

        # DB cache should still have been called
        assert db.cache_paper.call_count == len(result["ranked"])


# ═══════════════════════════════════════════════════════════════════════
# 9. Event emission
# ═══════════════════════════════════════════════════════════════════════

class TestEvents:
    @pytest.mark.asyncio
    async def test_event_handler_receives_events(self):
        """Registered handlers should receive SSE events."""
        llm = make_mock_llm([
            json.dumps({"intent": "test"}),
            json.dumps({"query": "test"}),
        ])
        p1 = _make_paper("2301.00001", "Paper")
        provider = make_mock_provider([
            (25, [p1]),
            (25, [p1]),
            (25, [p1]),
        ])
        db = make_mock_db()
        config = AgentConfig(quality_scoring_enabled=False)
        agent = make_agent(llm=llm, provider=provider, db=db, config=config)

        events = []
        agent.on_event(lambda e: events.append(e))

        await agent.search("test")

        # Should have received multiple events
        assert len(events) > 0
        event_types = {e.get("type") for e in events}
        assert "stage" in event_types
        assert "log" in event_types
        assert "result" in event_types

    @pytest.mark.asyncio
    async def test_handler_exception_does_not_break_pipeline(self):
        """A handler that throws should not prevent other handlers or the pipeline."""
        llm = make_mock_llm([
            json.dumps({"intent": "test"}),
            json.dumps({"query": "test"}),
        ])
        p1 = _make_paper("2301.00001", "Paper")
        provider = make_mock_provider([
            (25, [p1]),
            (25, [p1]),
            (25, [p1]),
        ])
        db = make_mock_db()
        config = AgentConfig(quality_scoring_enabled=False)
        agent = make_agent(llm=llm, provider=provider, db=db, config=config)

        good_events = []
        agent.on_event(lambda e: 1 / 0)  # this one throws
        agent.on_event(lambda e: good_events.append(e))

        result = await agent.search("test")

        assert result["source"] == "arxiv"
        assert len(good_events) > 0


# ═══════════════════════════════════════════════════════════════════════
# 10. Paper-to-dict
# ═══════════════════════════════════════════════════════════════════════

class TestPaperToDict:
    def test_converts_all_fields(self):
        paper = _make_paper(
            arxiv_id="2301.12345",
            title="Test Title",
            abstract="Test abstract.",
            doi="10.1234/test",
            year=2024,
        )
        paper.uid = "arxiv:2301.12345v2"
        paper.primary_category = "cs.AI"
        paper.categories = ["cs.AI", "cs.LG"]
        paper.authors = [{"name": "Alice"}, {"name": "Bob"}]
        paper.pdf_url = "https://arxiv.org/pdf/2301.12345"
        paper.published = "2024-01-01T00:00:00Z"
        paper.updated = "2024-06-01T00:00:00Z"
        paper.comment = "10 pages"
        paper.journal_ref = "NeurIPS 2024"
        paper.raw = {"key": "value"}

        agent = make_agent()
        d = agent._paper_to_dict(paper)

        assert d["uid"] == "arxiv:2301.12345v2"
        assert d["arxiv_id"] == "2301.12345"
        assert d["title"] == "Test Title"
        assert d["abstract"] == "Test abstract."
        assert d["doi"] == "10.1234/test"
        assert d["year"] == 2024
        assert d["primary_category"] == "cs.AI"
        assert d["categories"] == ["cs.AI", "cs.LG"]
        assert d["authors"] == [{"name": "Alice"}, {"name": "Bob"}]
        assert d["pdf_url"] == "https://arxiv.org/pdf/2301.12345"
        assert d["published"] == "2024-01-01T00:00:00Z"
        assert d["updated"] == "2024-06-01T00:00:00Z"
        assert d["comment"] == "10 pages"
        assert d["journal_ref"] == "NeurIPS 2024"
        assert d["raw"] == {"key": "value"}
