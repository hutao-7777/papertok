"""6-step search agent loop."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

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
        self._event_handlers: list = []

    # ------------------------------------------------------------------
    # SSE event helpers
    # ------------------------------------------------------------------

    def on_event(self, handler):
        """Register an SSE event handler callback.  *handler* receives a dict."""
        self._event_handlers.append(handler)

    async def _emit(self, event: dict):
        for handler in self._event_handlers:
            try:
                handler(event)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def search(self, question: str) -> dict:
        """Execute the full 6-step search pipeline.

        Returns
        -------
        dict
            Keys: ``question``, ``source``, ``final_query``, ``total``,
            ``iterations``, ``history`` (list[dict]), ``ranked`` (list[dict]).
        """
        await self._emit({"type": "stage", "stage": "intent", "status": "processing"})

        # Step 1: Intent analysis
        await self._emit({"type": "log", "message": "正在分析研究问题..."})
        intent = await self._analyze_intent(question)
        await self._emit({"type": "stage", "stage": "intent", "status": "complete", "intent": intent})

        # Step 2: Generate initial query
        await self._emit({"type": "stage", "stage": "query", "status": "processing"})
        query = await self._generate_query(question, intent)
        await self._emit({"type": "stage", "stage": "query", "status": "complete", "query": query})

        # Step 3: Iterative refinement
        total, query, history = await self._iterative_search(question, intent, query)

        # Step 4: Multi-lane retrieval
        await self._emit({"type": "log", "message": "正在多路检索..."})
        lane_docs = await self._multi_lane_retrieve(query)

        # Step 5: Dedup + RRF fusion -> top N
        candidates = fuse_candidates_rrf(question, lane_docs, pool_max=3000)
        top_n = min(len(candidates), self.config.quality_top_n)
        candidates = [c[0] for c in candidates[:top_n]]
        await self._emit({"type": "log", "message": f"检索完成，共 {len(candidates)} 篇论文进入含金量分析"})

        # Step 6: AI quality scoring
        quality_scores: dict[str, dict[str, Any]] = {}
        if self.config.quality_scoring_enabled:
            total_batches = math.ceil(len(candidates) / self.config.quality_batch_size)
            await self._emit({
                "type": "stage", "stage": "ranking", "status": "processing",
                "current": 0, "total": total_batches,
            })
            await self._emit({"type": "log", "message": "AI 正在分析论文含金量..."})

            quality_scores = await quality_scoring(
                llm_client=self.llm,
                question=question,
                candidates=candidates,
                batch_size=self.config.quality_batch_size,
                concurrency=self.config.quality_concurrency,
                timeout_seconds=self.config.quality_timeout_seconds,
                enabled=True,
            )

        # Merge quality scores into results
        ranked = []
        for i, paper in enumerate(candidates):
            entry = self._paper_to_dict(paper)
            entry["rank"] = i + 1
            if quality_scores and paper.arxiv_id in quality_scores:
                qs = quality_scores[paper.arxiv_id]
                entry.update(qs)
            ranked.append(entry)

        # Cache papers in DB
        for r in ranked:
            try:
                await self.db.cache_paper(r)
            except Exception:
                pass

        await self._emit({
            "type": "result",
            "ranked_count": len(ranked),
            "total": total,
            "iterations": len(history),
            "query": query,
        })

        return {
            "question": question,
            "source": "arxiv",
            "final_query": query,
            "total": total,
            "iterations": len(history),
            "history": history,
            "ranked": ranked,
        }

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
        try:
            json_text = raw.strip()
            if json_text.startswith("```"):
                json_text = json_text.split("\n", 1)[1]
                if json_text.endswith("```"):
                    json_text = json_text[:-3]
            parsed = json.loads(json_text)
            return parsed.get("intent", question)
        except json.JSONDecodeError:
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
        try:
            json_text = raw.strip()
            if json_text.startswith("```"):
                json_text = json_text.split("\n", 1)[1].rstrip("```").strip()
            parsed = json.loads(json_text)
            return parsed.get("query", question)
        except json.JSONDecodeError:
            return question

    # ------------------------------------------------------------------
    # Step 3: Iterative search (broaden / narrow)
    # ------------------------------------------------------------------

    async def _iterative_search(
        self, question: str, intent: str, initial_query: str
    ) -> tuple[int, str, list[dict]]:
        """Iteratively broaden or narrow until the result count is in range.

        Returns ``(total, final_query, history)``.
        """
        query = initial_query
        history: list[dict] = []
        total = 0

        for i in range(self.config.max_iterations):
            await self._emit({"type": "log", "message": f"搜索中... (第{i + 1}次尝试)"})

            result = await self.provider.search(query)
            total = result.metadata.total
            history.append({"iteration": i + 1, "query": query, "total": total})

            if self.config.target_min <= total <= self.config.target_max:
                await self._emit({"type": "log", "message": f"搜索完成，共 {total} 篇"})
                break
            elif total == 0:
                await self._emit({"type": "log", "message": "无结果，尝试放宽查询..."})
                query = await self._broaden_query(question, query, "0 results", intent)
            elif total < self.config.target_min and i < self.config.max_iterations - 1:
                await self._emit({"type": "log", "message": f"结果偏少 ({total})，尝试放宽查询..."})
                query = await self._broaden_query(question, query, f"only {total} results", intent)
            elif total > self.config.target_max and i < self.config.max_iterations - 1:
                await self._emit({"type": "log", "message": f"结果偏多 ({total})，尝试缩小查询..."})
                query = await self._narrow_query(question, query, f"too many results ({total})", intent)
            else:
                await self._emit({"type": "log", "message": f"搜索完成，共 {total} 篇"})
                break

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
        try:
            json_text = raw.strip()
            if json_text.startswith("```"):
                json_text = json_text.split("\n", 1)[1].rstrip("```").strip()
            return json.loads(json_text).get("query", current)
        except json.JSONDecodeError:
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
        try:
            json_text = raw.strip()
            if json_text.startswith("```"):
                json_text = json_text.split("\n", 1)[1].rstrip("```").strip()
            return json.loads(json_text).get("query", current)
        except json.JSONDecodeError:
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
