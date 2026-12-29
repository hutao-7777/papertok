"""Search pipeline orchestration: intent → query → calibration → lanes → RRF → scoring."""

from __future__ import annotations

import asyncio
import json
import re

from .. import events
from ..config import AgentConfig
from ..domain import fusion, query as query_domain
from ..domain.models import PaperRecord
from ..domain.prompts import (
    SYSTEM_ARXIV_QUERY_BROADEN,
    SYSTEM_ARXIV_QUERY_GENERATION,
    SYSTEM_ARXIV_QUERY_NARROW,
    SYSTEM_INTENT_ANALYSIS,
)
from ..events import Emitter, noop_emit
from ..infra.db.repositories import PapersRepo, SearchRepo
from ..infra.llm.base import LLMClient
from ..infra.sources.base import PaperProvider
from .scoring_service import QUALITY_KEYS, ScoringService

_POOL_MAX = 3000


def _extract_json(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _distance_to_range(total: int, lo: int, hi: int) -> int:
    if total < lo:
        return lo - total
    if total > hi:
        return total - hi
    return 0


class SearchService:
    def __init__(
        self,
        config: AgentConfig,
        llm: LLMClient,
        provider: PaperProvider,
        papers_repo: PapersRepo,
        search_repo: SearchRepo,
        scoring: ScoringService,
    ):
        self.config = config
        self.llm = llm
        self.provider = provider
        self.papers = papers_repo
        self.search_repo = search_repo
        self.scoring = scoring

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self, question: str, emit: Emitter = noop_emit) -> dict:
        # 1. intent analysis
        await emit(events.stage_event("intent", "processing"))
        await emit(events.log_event("AI 正在分析研究意图..."))
        intent = await self._analyze_intent(question)
        await emit(events.stage_event("intent", "complete"))

        # 2. query generation
        await emit(events.stage_event("query", "processing"))
        query = await self._generate_query(question, intent)
        await emit(events.stage_event("query", "complete", query=query))

        # 3. iterative calibration
        await emit(events.stage_event("calibrate", "processing"))
        final_query, total, history = await self._iterative_search(question, intent, query, emit)
        await emit(events.stage_event("calibrate", "complete", query=final_query, total=total))

        # 4. multi-lane retrieval
        await emit(events.stage_event("retrieve", "processing"))
        lane_docs = await self._multi_lane_retrieve(final_query, emit)
        await emit(events.stage_event("retrieve", "complete"))

        # 5. RRF fusion (lexical query = original question + English keywords)
        lexical_query = self._lexical_query(question, intent)
        fused = await asyncio.to_thread(
            fusion.fuse_candidates_rrf, lexical_query, lane_docs, _POOL_MAX
        )
        pairs = fused[: self.config.quality_top_n]
        entries = [p.to_dict() for p, _ in pairs]
        fusion_scores = [s for _, s in pairs]
        await emit(events.log_event(f"融合完成，候选 {len(entries)} 篇"))

        # Ensure rows exist before scoring persists quality columns against them.
        for entry in entries:
            try:
                await self.papers.save_metadata(entry)
            except Exception as exc:
                await emit(events.log_event(f"缓存论文失败: {exc}"))

        # 6. quality scoring (default on)
        scores: dict[str, dict] = {}
        if self.config.quality_scoring_enabled and entries:
            await emit(events.stage_event("scoring", "processing"))
            # Give ScoringService the cached fields so it can apply its own TTL
            # freshness check and reuse fresh scores without calling the LLM.
            try:
                cached = await self.papers.get_many(
                    [e.get("arxiv_id", "") for e in entries if e.get("arxiv_id")]
                )
            except Exception as exc:
                await emit(events.log_event(f"读取缓存论文失败: {exc}"))
                cached = {}
            for entry in entries:
                record = cached.get(entry.get("arxiv_id", ""))
                if record:
                    for key in QUALITY_KEYS:
                        entry[key] = record.get(key)
            scores = await self.scoring.score(question, entries, emit)
            await emit(events.stage_event("scoring", "complete"))

        # 7. assemble + sort: quality_score DESC (None last) → fusion_score DESC
        ranked: list[dict] = []
        for entry, fscore in zip(entries, fusion_scores):
            entry["fusion_score"] = fscore
            # Drop any cached quality fields: only fresh scores returned by
            # ScoringService are merged, so stale/unscored entries have none.
            for key in QUALITY_KEYS:
                entry.pop(key, None)
            q = scores.get(entry.get("arxiv_id", ""))
            if q:
                entry.update(q)
            ranked.append(entry)
        ranked.sort(
            key=lambda e: (
                e.get("quality_score") is not None,
                e.get("quality_score") or 0.0,
                e.get("fusion_score") or 0.0,
            ),
            reverse=True,
        )
        for i, entry in enumerate(ranked, start=1):
            entry["rank"] = i

        # 8. persistence — save search history + prune paper cache
        try:
            await self.search_repo.save_search(
                question, "arxiv", final_query, len(ranked), len(history),
                [e.get("arxiv_id", "") for e in ranked],
            )
        except Exception:
            pass
        try:
            if await self.papers.count() > self.config.paper_cache_max:
                await self.papers.prune(self.config.paper_cache_max)
        except Exception:
            pass

        return {
            "question": question,
            "source": "arxiv",
            "final_query": final_query,
            "total": len(ranked),
            "iterations": len(history),
            "history": history,
            "ranked": ranked,
        }

    async def search_more(self, question: str, page: int) -> dict:
        result = await self.provider.search(question, limit=50, page=page - 1, lane="relevance")
        papers = [p.to_dict() for p in result.hits]
        for p in papers:
            try:
                await self.papers.save_metadata(p)
            except Exception:
                pass
        return {
            "ranked": papers,
            "total": result.metadata.total,
            "page": page,
            "has_more": (page * 50) < result.metadata.total,
        }

    async def translate_titles(self, titles: list[dict]) -> dict:
        if not titles:
            return {"translations": {}}
        lines = "\n".join(
            f"{i + 1}. [{t['arxiv_id']}] {t['title']}" for i, t in enumerate(titles[:50])
        )
        prompt = (
            f"将以下英文学术论文标题翻译成简洁、专业的中文。保持术语准确。\n\n{lines}\n\n"
            '返回JSON格式: {"translations": {"arxiv_id": "中文标题", ...}}\n'
            "只返回JSON，不要有其他文字。"
        )
        raw = await self.llm.chat([{"role": "user", "content": prompt}], temperature=0.1)
        parsed = _extract_json(raw)
        if parsed and isinstance(parsed.get("translations"), dict):
            return {"translations": parsed["translations"]}
        return {"translations": {}}

    # ------------------------------------------------------------------
    # Pipeline steps
    # ------------------------------------------------------------------

    async def _analyze_intent(self, question: str) -> dict:
        default = {"keywords_en": [], "categories": [], "summary": question}
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": SYSTEM_INTENT_ANALYSIS},
                    {"role": "user", "content": question},
                ],
                temperature=0.2,
            )
        except Exception:
            return default
        parsed = _extract_json(raw) or {}
        kws = parsed.get("keywords_en")
        cats = parsed.get("categories")
        return {
            "keywords_en": [str(k) for k in kws][:6] if isinstance(kws, list) else [],
            "categories": [str(c) for c in cats][:3] if isinstance(cats, list) else [],
            "summary": str(parsed.get("summary") or question),
        }

    async def _generate_query(self, question: str, intent: dict) -> str:
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": SYSTEM_ARXIV_QUERY_GENERATION},
                    {
                        "role": "user",
                        "content": (
                            f"研究问题: {question}\n"
                            f"意图分析: {json.dumps(intent, ensure_ascii=False)}"
                        ),
                    },
                ],
                temperature=0.3,
            )
            parsed = _extract_json(raw) or {}
            validated = query_domain.validate_arxiv_query(str(parsed.get("query", "")))
            if validated:
                return validated
        except Exception:
            pass
        fallback = query_domain.build_fallback_query(intent.get("keywords_en") or [question])
        if fallback:
            return fallback
        escaped = query_domain.escape_term(question)
        return f'all:"{escaped}"' if escaped else "all:the"

    def _lane_limit(self) -> int:
        caps = self.provider.retrieval_capabilities()
        return max(1, min(self.config.retrieval_lane_limit, caps.max_lane_limit))

    async def _iterative_search(
        self, question: str, intent: dict, initial_query: str, emit: Emitter
    ) -> tuple[str, int, list[dict]]:
        query = initial_query
        history: list[dict] = []
        lo, hi = self.config.target_min, self.config.target_max
        max_iters = max(1, self.config.max_iterations)
        best: tuple[int, str, int] | None = None
        action = "initial"

        for iteration in range(1, max_iters + 1):
            await emit(events.log_event(f"开始第 {iteration} 轮 arXiv 检索..."))
            result = await self.provider.search(query, limit=self._lane_limit(), lane="relevance")
            total = result.metadata.total
            history.append(
                {"iteration": iteration, "query": query, "total": total, "action": action}
            )
            await emit(events.log_event(f"第 {iteration} 轮命中 {total} 篇（目标 {lo}~{hi}）"))
            dist = _distance_to_range(total, lo, hi)
            if best is None or dist < best[0]:
                best = (dist, query, total)
            if dist == 0 or iteration == max_iters:
                break
            feedback = f"当前查询命中 {total} 篇，目标范围 {lo}~{hi}"
            if total < lo:
                new_query = await self._adjust_query(
                    SYSTEM_ARXIV_QUERY_BROADEN, question, intent, query, feedback
                )
                next_action = "broaden"
            else:
                new_query = await self._adjust_query(
                    SYSTEM_ARXIV_QUERY_NARROW, question, intent, query, feedback
                )
                next_action = "narrow"
            if not new_query or new_query == query:
                break
            query, action = new_query, next_action

        if best is not None:
            return best[1], best[2], history
        return query, 0, history

    async def _adjust_query(
        self, system_prompt: str, question: str, intent: dict,
        current: str, feedback: str,
    ) -> str:
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": (
                            f"研究问题: {question}\n"
                            f"意图: {json.dumps(intent, ensure_ascii=False)}\n"
                            f"当前查询: {current}\n状态: {feedback}"
                        ),
                    },
                ],
                temperature=0.3,
            )
        except Exception:
            return ""
        parsed = _extract_json(raw) or {}
        return query_domain.validate_arxiv_query(str(parsed.get("query", ""))) or ""

    async def _multi_lane_retrieve(
        self, query: str, emit: Emitter
    ) -> dict[str, list[PaperRecord]]:
        caps = self.provider.retrieval_capabilities()
        limit = self._lane_limit()

        async def fetch(lane: str) -> tuple[str, list[PaperRecord]]:
            try:
                res = await self.provider.search(query, limit=limit, lane=lane)
                return lane, res.hits
            except Exception as exc:
                await emit(events.log_event(f"检索通道 {lane} 失败: {exc}"))
                return lane, []

        results = await asyncio.gather(*(fetch(lane) for lane in caps.lanes))
        return {lane: hits for lane, hits in results}

    @staticmethod
    def _lexical_query(question: str, intent: dict) -> str:
        keywords = intent.get("keywords_en") or []
        return " ".join([question, *keywords]).strip()
