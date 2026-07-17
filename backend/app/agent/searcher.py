"""6-step search agent loop."""

from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Callable

from ..config import AgentConfig
from ..db.sqlite import Database
from ..llm.base import LLMClient
from ..sources.arxiv import ArxivProvider
from ..sources.normalizer import PaperRecord

from ..agent.prompts import (
    SYSTEM_ARXIV_QUERY_BROADEN,
    SYSTEM_ARXIV_QUERY_GENERATION,
    SYSTEM_ARXIV_QUERY_NARROW,
    SYSTEM_INTENT_ANALYSIS,
)
from ..agent.ranking import fuse_candidates_rrf, quality_scoring


class SearchAgent:
    """Orchestrates the 6-step academic literature search pipeline.

    Steps
    -----
    1. Intent analysis — LLM extracts structured intent from the question.
    2. Query generation — LLM produces an arXiv API query string.
    3. Iterative refinement — broaden/narrow until result count is in range.
    4. Multi-lane retrieval — fetch from relevance + recent lanes in parallel.
    5. Dedup + RRF fusion — merge lanes, rank, and select top-N candidates.
    6. AI quality scoring — LLM scores each candidate for novelty/rigor/impact.

    The ``on_event`` callback is scoped to a single ``search()`` call, so
    concurrent streaming requests do not share event handlers.
    """

    def __init__(
        self,
        config: AgentConfig,
        llm: LLMClient,
        provider: ArxivProvider,
        db: Database,
    ):
        self.config = config
        self.llm = llm
        self.provider = provider
        self.db = db

    # ------------------------------------------------------------------
    # SSE event helpers
    # ------------------------------------------------------------------

    async def _emit(self, event: dict):
        """Emit an SSE event to the per-request callback, if any."""
        handler = getattr(self, "_on_event", None)
        if handler:
            try:
                handler(event)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def search(self, question: str, on_event: Callable | None = None) -> dict:
        """Execute the full 6-step search pipeline.

        Parameters
        ----------
        on_event : callable | None
            Optional callback that receives progress/log SSE events for this
            single search invocation.

        Returns
        -------
        dict
            Keys: ``question``, ``source``, ``final_query``, ``total``,
            ``iterations``, ``history`` (list[dict]), ``ranked`` (list[dict]).
        """
        self._on_event = on_event

        # Step 1-2: No LLM intent analysis or query generation.
        # Use the user's question directly as the arXiv search query.
        # arXiv's API supports free-text search (all: prefix) naturally.
        query = question

        # Step 3: Search arXiv and reflect results
        total, query, history = await self._iterative_search(question, query)

        # Step 4: Multi-lane retrieval
        await self._emit({"type": "log", "message": "正在多路检索..."})
        lane_docs = await self._multi_lane_retrieve(query)

        # Step 5: Dedup + RRF fusion -> top N
        fused = await asyncio.to_thread(fuse_candidates_rrf, question, lane_docs, 3000)
        top_n = min(len(fused), self.config.quality_top_n)
        candidates = [(c[0], c[1]) for c in fused[:top_n]]
        await self._emit({"type": "log", "message": f"检索完成，共 {len(candidates)} 篇论文"})

        # Step 6: AI quality scoring
        quality_scores: dict[str, dict[str, Any]] = {}
        if self.config.quality_scoring_enabled:
            quality_scores = await quality_scoring(
                llm_client=self.llm,
                question=question,
                candidates=[c[0] for c in candidates],
                batch_size=self.config.quality_batch_size,
                concurrency=self.config.quality_concurrency,
                timeout_seconds=self.config.quality_timeout_seconds,
                enabled=False,
            )

        # Merge quality scores into results
        ranked = []
        for i, (paper, fusion_score) in enumerate(candidates):
            entry = self._paper_to_dict(paper)
            entry["rank"] = i + 1
            entry["fusion_score"] = fusion_score
            if quality_scores and paper.arxiv_id in quality_scores:
                qs = quality_scores[paper.arxiv_id]
                entry.update({
                    "quality_score": qs.get("quality_score"),
                    "quality_reasoning": qs.get("reasoning", ""),
                    "quality_novelty": qs.get("novelty"),
                    "quality_rigor": qs.get("rigor"),
                    "quality_impact": qs.get("impact"),
                    "quality_timestamp": qs.get("quality_timestamp"),
                })
            ranked.append(entry)

        # Sort by RRF fusion score (descending). Quality scoring is on-demand,
        # not performed during default search.
        ranked.sort(
            key=lambda x: (x.get("fusion_score") or 0),
            reverse=True,
        )
        # Re-assign rank based on new order
        for i, entry in enumerate(ranked):
            entry["rank"] = i + 1

        # Cache papers in DB
        for r in ranked:
            try:
                await self.db.cache_paper(r)
            except Exception:
                pass

        # Save search history to DB so frontend can retrieve it
        ranked_ids = [r.get("arxiv_id", "") for r in ranked]
        try:
            await self.db.save_search(question, "arxiv", query, len(ranked), len(history), ranked_ids)
        except Exception:
            pass

        return {
            "question": question,
            "source": "arxiv",
            "final_query": query,
            "total": len(ranked),
            "iterations": len(history),
            "history": history,
            "ranked": ranked,
        }

    async def search_ai(self, question: str, on_event: Callable | None = None) -> dict:
        """AI-powered search — LLM generates optimized arXiv query.

        Adds AI intent analysis and query generation before the standard
        search pipeline.  Falls back to the raw question if the LLM fails.

        Parameters
        ----------
        on_event : callable | None
            Optional callback that receives progress/log SSE events for this
            single search invocation.

        Returns
        -------
        dict
            Same shape as ``search()``.
        """
        self._on_event = on_event

        # Step 1: AI intent analysis
        await self._emit({"type": "stage", "stage": "intent", "status": "processing"})
        await self._emit({"type": "log", "message": "AI 正在分析你的问题..."})
        try:
            intent = await self._analyze_intent(question)
        except Exception:
            intent = question
            await self._emit({"type": "log", "message": "AI 分析失败，使用原始搜索词"})
        await self._emit({"type": "stage", "stage": "intent", "status": "complete"})

        # Step 2: AI query generation
        await self._emit({"type": "stage", "stage": "query", "status": "processing"})
        await self._emit({"type": "log", "message": "AI 正在生成搜索策略..."})
        try:
            query = await self._generate_query(question, intent)
        except Exception:
            query = question
            await self._emit({"type": "log", "message": "AI 生成失败，使用原始搜索词"})
        await self._emit({"type": "stage", "stage": "query", "status": "complete", "query": query})

        # Step 3: Iterative search (same as regular search)
        total, query, history = await self._iterative_search(question, query)

        # Step 4: Multi-lane retrieval
        await self._emit({"type": "log", "message": "正在多路检索..."})
        lane_docs = await self._multi_lane_retrieve(query)

        # Step 5: Dedup + RRF fusion -> top N
        fused = await asyncio.to_thread(fuse_candidates_rrf, question, lane_docs, 3000)
        top_n = min(len(fused), self.config.quality_top_n)
        candidates = [(c[0], c[1]) for c in fused[:top_n]]
        await self._emit({"type": "log", "message": f"检索完成，共 {len(candidates)} 篇论文"})

        # Build ranked results (no quality scoring in AI search)
        ranked = []
        for i, (paper, fusion_score) in enumerate(candidates):
            entry = self._paper_to_dict(paper)
            entry["rank"] = i + 1
            entry["fusion_score"] = fusion_score
            ranked.append(entry)

        ranked.sort(key=lambda x: (x.get("fusion_score") or 0), reverse=True)
        for i, entry in enumerate(ranked):
            entry["rank"] = i + 1

        # Cache papers in DB
        for r in ranked:
            try:
                await self.db.cache_paper(r)
            except Exception:
                pass

        # Save search history to DB
        ranked_ids = [r.get("arxiv_id", "") for r in ranked]
        try:
            await self.db.save_search(question, "arxiv", query, len(ranked), len(history), ranked_ids)
        except Exception:
            pass

        return {
            "question": question,
            "source": "arxiv",
            "final_query": query,
            "total": len(ranked),
            "iterations": len(history),
            "history": history,
            "ranked": ranked,
        }

    # ------------------------------------------------------------------
    # JSON extraction helper
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_json(text: str) -> dict | None:
        """Extract the first JSON object from *text* (handles markdown fences)."""
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

    # ------------------------------------------------------------------
    # Step 1: Intent analysis
    # ------------------------------------------------------------------

    async def _analyze_intent(self, question: str) -> str:
        """Analyze the research question and extract a structured intent string."""
        messages = [
            {"role": "system", "content": SYSTEM_INTENT_ANALYSIS},
            {"role": "user", "content": question},
        ]
        raw = await self.llm.chat(messages, temperature=0.2)
        parsed = self._extract_json(raw)
        if parsed and isinstance(parsed, dict):
            return parsed.get("intent", question)
        return question

    # ------------------------------------------------------------------
    # Step 2: Query generation
    # ------------------------------------------------------------------

    async def _generate_query(self, question: str, intent: str) -> str:
        """Generate an arXiv API search query from the question + intent."""
        messages = [
            {"role": "system", "content": SYSTEM_ARXIV_QUERY_GENERATION},
            {"role": "user", "content": f"研究问题: {question}\n意图分析: {intent}"},
        ]
        raw = await self.llm.chat(messages, temperature=0.3)
        parsed = self._extract_json(raw)
        if parsed and isinstance(parsed, dict):
            return parsed.get("query", question)
        return question

    # ------------------------------------------------------------------
    # Step 3: Iterative search (broaden / narrow)
    # ------------------------------------------------------------------

    async def _iterative_search(
        self, question: str, initial_query: str
    ) -> tuple[int, str, list[dict]]:
        query = initial_query
        history: list[dict] = []
        total = 0

        await self._emit({"type": "log", "message": "正在搜索 arXiv..."})
        result = await self.provider.search(query)
        total = result.metadata.total
        history.append({"iteration": 1, "query": query, "total": total})
        await self._emit({"type": "log", "message": f"搜索完成，共 {total} 篇"})

        return total, query, history

    async def _broaden_query(
        self, question: str, current: str, feedback: str, intent: str
    ) -> str:
        """Ask the LLM to generate a broader arXiv query."""
        messages = [
            {"role": "system", "content": SYSTEM_ARXIV_QUERY_BROADEN},
            {"role": "user", "content": f"问题: {question}\n意图: {intent}\n当前查询: {current}\n状态: {feedback}"},
        ]
        raw = await self.llm.chat(messages, temperature=0.3)
        parsed = self._extract_json(raw)
        if parsed and isinstance(parsed, dict):
            return parsed.get("query", current)
        return current

    async def _narrow_query(
        self, question: str, current: str, feedback: str, intent: str
    ) -> str:
        """Ask the LLM to generate a narrower arXiv query."""
        messages = [
            {"role": "system", "content": SYSTEM_ARXIV_QUERY_NARROW},
            {"role": "user", "content": f"问题: {question}\n意图: {intent}\n当前查询: {current}\n状态: {feedback}"},
        ]
        raw = await self.llm.chat(messages, temperature=0.3)
        parsed = self._extract_json(raw)
        if parsed and isinstance(parsed, dict):
            return parsed.get("query", current)
        return current

    # ------------------------------------------------------------------
    # Step 4: Multi-lane retrieval
    # ------------------------------------------------------------------

    async def _multi_lane_retrieve(self, query: str) -> dict[str, list[PaperRecord]]:
        """Retrieve results from all provider lanes in parallel.

        Returns ``{lane_name: [PaperRecord, ...]}``.
        """
        lanes: dict[str, list[PaperRecord]] = {}
        caps = self.provider.retrieval_capabilities()

        for lane in caps.lanes:
            try:
                result = await self.provider.search(
                    query, limit=caps.max_lane_limit, lane=lane
                )
                lanes[lane] = result.hits
            except Exception as e:
                await self._emit({"type": "log", "message": f"检索通道 {lane} 失败: {str(e)}"})
                lanes[lane] = []

        return lanes

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _paper_to_dict(self, paper: PaperRecord) -> dict:
        """Convert a ``PaperRecord`` into a JSON-serializable dict."""
        return {
            "uid": paper.uid,
            "arxiv_id": paper.arxiv_id,
            "title": paper.title,
            "authors": paper.authors,
            "abstract": paper.abstract,
            "year": paper.year,
            "primary_category": paper.primary_category,
            "categories": paper.categories,
            "doi": paper.doi,
            "pdf_url": paper.pdf_url,
            "published": paper.published,
            "updated": paper.updated,
            "comment": paper.comment,
            "journal_ref": paper.journal_ref,
            "raw": paper.raw,
        }
