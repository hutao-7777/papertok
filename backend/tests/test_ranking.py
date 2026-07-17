"""Tests for RRF fusion and AI quality scoring."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from unittest.mock import AsyncMock

import pytest

from app.agent.ranking import (
    LANE_WEIGHTS,
    RRF_K,
    _bm25_score,
    _cosine_similarity,
    _hashed_vector,
    _normalize_title,
    _term_coverage,
    _tokenize,
    deduplicate,
    fuse_candidates_rrf,
    quality_scoring,
)


# ═══════════════════════════════════════════════════════════════════════
# Minimal PaperRecord for tests (no dependency on sources.normalizer)
# ═══════════════════════════════════════════════════════════════════════

@dataclass
class PaperRecord:
    uid: str = ""
    arxiv_id: str = ""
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


# ═══════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════

def _make_paper(arxiv_id: str, title: str, abstract: str = "", doi: str = "", year: int | None = None) -> PaperRecord:
    return PaperRecord(
        uid=f"arxiv:{arxiv_id}",
        arxiv_id=arxiv_id,
        title=title,
        abstract=abstract,
        doi=doi,
        year=year,
    )


# ═══════════════════════════════════════════════════════════════════════
# 1. Deduplication
# ═══════════════════════════════════════════════════════════════════════

class TestDeduplicate:
    def test_different_arxiv_ids_not_duplicates(self):
        p1 = _make_paper("2301.00001", "Paper Alpha")
        p2 = _make_paper("2301.00002", "Paper Beta")
        lane_docs = {"relevance": [p1], "recent": [p2]}
        result = deduplicate(lane_docs)
        assert len(result) == 2

    def test_same_arxiv_id_deduplicated(self):
        p1 = _make_paper("2301.00001", "Paper Alpha")
        p2 = _make_paper("2301.00001", "Paper Alpha (duplicate)")
        lane_docs = {"relevance": [p1], "recent": [p2]}
        result = deduplicate(lane_docs)
        assert len(result) == 1
        assert result[0].arxiv_id == "2301.00001"

    def test_same_doi_deduplicated(self):
        p1 = _make_paper("", "Paper Alpha", doi="10.1234/foo")
        p2 = _make_paper("", "Paper Alpha", doi="10.1234/foo")
        lane_docs = {"relevance": [p1], "recent": [p2]}
        result = deduplicate(lane_docs)
        assert len(result) == 1

    def test_same_normalized_title_deduplicated(self):
        p1 = _make_paper("", "Deep Learning for Vision")
        p2 = _make_paper("", "Deep Learning for Vision!")
        lane_docs = {"relevance": [p1], "recent": [p2]}
        result = deduplicate(lane_docs)
        assert len(result) == 1

    def test_3_papers_2_dupes_returns_2(self):
        """Exact test from spec: 2 with same arxiv_id, 1 different → 2 returned."""
        p1 = _make_paper("2301.00001", "Paper One")
        p2 = _make_paper("2301.00001", "Paper One Again")
        p3 = _make_paper("2301.00002", "Paper Two")
        lane_docs = {"relevance": [p1, p3], "recent": [p2]}
        result = deduplicate(lane_docs)
        assert len(result) == 2


# ═══════════════════════════════════════════════════════════════════════
# 2. RRF Fusion
# ═══════════════════════════════════════════════════════════════════════

class TestFuseCandidatesRRF:
    def test_two_lanes_returns_scored_list(self):
        query = "transformer attention mechanism"
        p1 = _make_paper("2301.00001", "Attention Is All You Need",
                         abstract="The dominant sequence transduction models are based on complex recurrent or convolutional neural networks.")
        p2 = _make_paper("2301.00002", "BERT: Pre-training of Deep Bidirectional Transformers",
                         abstract="We introduce a new language representation model called BERT.")
        p3 = _make_paper("2301.00003", "ImageNet Classification with Deep CNNs",
                         abstract="We trained a large, deep convolutional neural network to classify images.")

        lane_docs = {
            "relevance": [p1, p2, p3],
            "recent": [p2, p1, p3],
        }

        scored = fuse_candidates_rrf(query, lane_docs, pool_max=100)
        assert len(scored) == 3
        # Each entry is (PaperRecord, float)
        for paper, score in scored:
            assert isinstance(paper, PaperRecord)
            assert isinstance(score, float)
        # Sorted descending
        for i in range(len(scored) - 1):
            assert scored[i][1] >= scored[i + 1][1]

    def test_rrf_prefers_docs_in_both_lanes(self):
        """A doc appearing in both lanes should score higher than a doc in only one."""
        query = "graph neural networks"
        p_both = _make_paper("2301.00001", "GNN Survey",
                             abstract="Graph neural networks are a powerful framework for representation learning of graphs.")
        p_one = _make_paper("2301.00002", "CNN for Images",
                            abstract="Convolutional neural networks for image classification.")

        lane_docs = {
            "relevance": [p_both, p_one],
            "recent": [p_both],  # p_both in both, p_one only in relevance
        }

        scored = fuse_candidates_rrf(query, lane_docs)
        scores_by_id = {p.arxiv_id: s for p, s in scored}
        assert len(scored) == 2
        assert scores_by_id["2301.00001"] > scores_by_id["2301.00002"]

    def test_empty_lanes_returns_empty(self):
        scored = fuse_candidates_rrf("test", {}, pool_max=100)
        assert scored == []

    def test_single_lane_works(self):
        query = "diffusion models"
        p1 = _make_paper("2301.00001", "Denoising Diffusion Probabilistic Models",
                         abstract="We present high quality image synthesis results using diffusion probabilistic models.")
        lane_docs = {"relevance": [p1]}
        scored = fuse_candidates_rrf(query, lane_docs)
        assert len(scored) == 1
        assert scored[0][0].arxiv_id == "2301.00001"


# ═══════════════════════════════════════════════════════════════════════
# 3. BM25
# ═══════════════════════════════════════════════════════════════════════

class TestBM25:
    def test_relevant_query_scores_positive(self):
        query = "transformer attention"
        text = "The transformer uses attention mechanisms instead of recurrence."
        doc_freq = {"transformer": 3, "attention": 5, "the": 10, "uses": 1,
                    "mechanisms": 2, "instead": 1, "of": 10, "recurrence": 1}
        avg_len = 7.0
        total_docs = 10
        score = _bm25_score(query, text, doc_freq, avg_len, total_docs)
        assert score > 0

    def test_no_match_scores_zero(self):
        query = "quantum computing"
        text = "This paper is about classical machine learning."
        doc_freq = {"classical": 2, "machine": 5, "learning": 8}
        avg_len = 6.0
        total_docs = 10
        score = _bm25_score(query, text, doc_freq, avg_len, total_docs)
        assert score == 0.0

    def test_empty_text_scores_zero(self):
        query = "test query"
        score = _bm25_score(query, "", {"test": 1, "query": 1}, 5.0, 10)
        assert score == 0.0

    def test_empty_query_scores_zero(self):
        score = _bm25_score("", "some text here",
                            {"some": 1, "text": 1, "here": 1}, 3.0, 10)
        assert score == 0.0


# ═══════════════════════════════════════════════════════════════════════
# 4. Tokenize
# ═══════════════════════════════════════════════════════════════════════

class TestTokenize:
    def test_basic_english(self):
        tokens = _tokenize("The quick brown fox jumps over the lazy dog")
        assert "quick" in tokens
        assert "brown" in tokens
        assert "fox" in tokens
        # Stopwords removed
        assert "the" not in tokens
        assert "over" not in tokens

    def test_chinese_mixed(self):
        # CJK characters are contiguous (no spaces) so they form a single token
        # with the current regex. "在", "中", "的" are all CJK Unified Ideographs.
        tokens = _tokenize("transformer 模型在自然语言处理中的表现")
        assert "transformer" in tokens
        # The entire Chinese segment is one token
        assert "模型在自然语言处理中的表现" in tokens

    def test_punctuation_stripped(self):
        tokens = _tokenize("Hello, world! This is a test.")
        assert "hello" in tokens
        assert "world" in tokens
        assert "test" in tokens
        assert "," not in tokens  # punctuation removed


# ═══════════════════════════════════════════════════════════════════════
# 5. Cosine similarity
# ═══════════════════════════════════════════════════════════════════════

class TestCosine:
    def test_identical_vectors(self):
        vec = {1: 0.5, 2: 0.5, 3: 0.5, 4: 0.5}
        sim = _cosine_similarity(vec, vec)
        # L2-normalized: dot product of 4 * (0.5^2) = 4 * 0.25 = 1.0
        assert sim == pytest.approx(1.0)

    def test_orthogonal_vectors(self):
        a = {1: 1.0}  # L2 norm = 1.0
        b = {2: 1.0}  # L2 norm = 1.0
        sim = _cosine_similarity(a, b)
        assert sim == pytest.approx(0.0)

    def test_empty_vectors(self):
        assert _cosine_similarity({}, {1: 1.0}) == 0.0
        assert _cosine_similarity({1: 1.0}, {}) == 0.0
        assert _cosine_similarity({}, {}) == 0.0


# ═══════════════════════════════════════════════════════════════════════
# 6. Term coverage
# ═══════════════════════════════════════════════════════════════════════

class TestTermCoverage:
    def test_full_coverage(self):
        query = "transformer attention mechanism"
        doc = "The transformer uses attention mechanism for sequence modeling"
        cov = _term_coverage(query, doc)
        assert cov == 1.0

    def test_partial_coverage(self):
        query = "transformer attention mechanism"
        doc = "The transformer is a powerful architecture"
        cov = _term_coverage(query, doc)
        # "transformer" matches, "attention" and "mechanism" don't
        assert cov == pytest.approx(1.0 / 3.0)

    def test_no_coverage(self):
        query = "quantum computing"
        doc = "This paper studies classical machine learning"
        cov = _term_coverage(query, doc)
        assert cov == 0.0

    def test_empty_query(self):
        assert _term_coverage("", "some text") == 0.0


# ═══════════════════════════════════════════════════════════════════════
# 7. Quality scoring (mock LLM)
# ═══════════════════════════════════════════════════════════════════════

class TestQualityScoring:
    @pytest.mark.asyncio
    async def test_mock_llm_returns_parsed_scores(self):
        mock_llm = AsyncMock()
        mock_response = json.dumps([
            {
                "arxiv_id": "2301.00001",
                "quality_score": 8,
                "reasoning": "创新性突出，实验扎实",
                "novelty": 9,
                "rigor": 7,
                "impact": 8,
            },
            {
                "arxiv_id": "2301.00002",
                "quality_score": 5,
                "reasoning": "中规中矩",
                "novelty": 5,
                "rigor": 5,
                "impact": 5,
            },
        ])
        mock_llm.chat.return_value = mock_response

        candidates = [
            _make_paper("2301.00001", "Paper One", abstract="A novel approach."),
            _make_paper("2301.00002", "Paper Two", abstract="An incremental improvement."),
        ]

        result = await quality_scoring(
            llm_client=mock_llm,
            question="transformer architecture optimization",
            candidates=candidates,
            batch_size=5,
            concurrency=1,
            timeout_seconds=30,
            enabled=True,
        )

        assert len(result) == 2
        assert result["2301.00001"]["quality_score"] == 8
        assert result["2301.00001"]["novelty"] == 9
        assert result["2301.00001"]["reasoning"] == "创新性突出，实验扎实"
        assert result["2301.00002"]["quality_score"] == 5

    @pytest.mark.asyncio
    async def test_disabled_returns_empty(self):
        mock_llm = AsyncMock()
        result = await quality_scoring(
            llm_client=mock_llm,
            question="test",
            candidates=[],
            enabled=False,
        )
        assert result == {}
        mock_llm.chat.assert_not_called()

    @pytest.mark.asyncio
    async def test_empty_candidates_returns_empty(self):
        mock_llm = AsyncMock()
        result = await quality_scoring(
            llm_client=mock_llm,
            question="test",
            candidates=[],
            enabled=True,
        )
        assert result == {}

    @pytest.mark.asyncio
    async def test_llm_failure_returns_empty(self):
        mock_llm = AsyncMock()
        mock_llm.chat.side_effect = Exception("API down")

        candidates = [
            _make_paper("2301.00001", "Paper One", abstract="abstract."),
        ]

        result = await quality_scoring(
            llm_client=mock_llm,
            question="test",
            candidates=candidates,
            batch_size=5,
            concurrency=1,
            enabled=True,
        )
        assert result == {}

    @pytest.mark.asyncio
    async def test_markdown_fence_response_parsed(self):
        """LLM sometimes wraps JSON in ``` fences."""
        mock_llm = AsyncMock()
        mock_response = '```json\n[{"arxiv_id": "2301.00001", "quality_score": 7, "reasoning": "good", "novelty": 7, "rigor": 7, "impact": 7}]\n```'
        mock_llm.chat.return_value = mock_response

        candidates = [
            _make_paper("2301.00001", "Paper One", abstract="abstract."),
        ]

        result = await quality_scoring(
            llm_client=mock_llm,
            question="test",
            candidates=candidates,
            batch_size=5,
            concurrency=1,
            enabled=True,
        )
        assert len(result) == 1
        assert result["2301.00001"]["quality_score"] == 7


# ═══════════════════════════════════════════════════════════════════════
# 8. Hashed vector
# ═══════════════════════════════════════════════════════════════════════

class TestHashedVector:
    def test_non_empty_text_produces_vector(self):
        vec = _hashed_vector("transformer attention mechanism")
        assert len(vec) > 0
        # Should be L2-normalized
        norm = sum(v * v for v in vec.values())
        assert norm == pytest.approx(1.0)

    def test_empty_text_returns_empty(self):
        vec = _hashed_vector("")
        assert vec == {}

    def test_different_texts_different_vectors(self):
        a = _hashed_vector("transformer attention")
        b = _hashed_vector("convolutional neural network")
        # Should not be identical (statistically extremely unlikely with 512 bins)
        assert a != b

    def test_similar_texts_higher_cosine(self):
        a = _hashed_vector("transformer attention mechanism for NLP")
        b = _hashed_vector("transformer attention in natural language processing")
        sim_ab = _cosine_similarity(a, b)

        c = _hashed_vector("convolutional neural networks for image classification")
        sim_ac = _cosine_similarity(a, c)

        # Similar texts should have higher cosine similarity
        assert sim_ab > sim_ac


# ═══════════════════════════════════════════════════════════════════════
# 9. LANE_WEIGHTS and RRF_K constants
# ═══════════════════════════════════════════════════════════════════════

class TestConstants:
    def test_lane_weights(self):
        assert LANE_WEIGHTS["relevance"] == 1.0
        assert LANE_WEIGHTS["recent"] == 0.8

    def test_rrf_k(self):
        assert RRF_K == 60
