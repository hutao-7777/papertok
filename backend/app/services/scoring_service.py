"""Quality scoring service: TTL-aware caching, batching, persistence."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from .. import events
from ..config import AgentConfig
from ..domain import scoring as scoring_domain
from ..domain.models import QualityScore
from ..events import Emitter, noop_emit
from ..infra.db.repositories import PapersRepo
from ..infra.llm.base import LLMClient

QUALITY_KEYS = (
    "quality_score", "quality_reasoning", "quality_novelty",
    "quality_rigor", "quality_impact", "quality_timestamp",
)


def score_to_fields(qs: QualityScore, timestamp: str) -> dict:
    return {
        "quality_score": qs.quality_score,
        "quality_reasoning": qs.reasoning,
        "quality_novelty": qs.novelty,
        "quality_rigor": qs.rigor,
        "quality_impact": qs.impact,
        "quality_timestamp": timestamp,
    }


def _is_fresh(timestamp: str | None, days: int, now: datetime) -> bool:
    if not timestamp:
        return False
    try:
        dt = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return False
    return now - dt <= timedelta(days=days)


class ScoringService:
    def __init__(self, llm: LLMClient, config: AgentConfig, papers: PapersRepo):
        self.llm = llm
        self.config = config
        self.papers = papers

    async def score(
        self, question: str, papers: list[dict],
        emit: Emitter = noop_emit, force: bool = False,
    ) -> dict[str, dict]:
        """Return {arxiv_id: quality fields} for every paper with cached or new scores."""
        if not papers:
            return {}
        now = datetime.now(timezone.utc)
        results: dict[str, dict] = {}
        to_score: list[dict] = []
        for p in papers:
            aid = p.get("arxiv_id", "")
            if not aid:
                continue
            cached = {k: p.get(k) for k in QUALITY_KEYS}
            if (not force and cached["quality_score"] is not None
                    and _is_fresh(cached["quality_timestamp"], self.config.quality_cache_days, now)):
                results[aid] = cached
            else:
                to_score.append(p)
        if not to_score:
            return results

        await emit(events.log_event(f"正在为 {len(to_score)} 篇论文评分..."))
        batch_size = max(1, self.config.quality_batch_size)
        batches = [to_score[i:i + batch_size] for i in range(0, len(to_score), batch_size)]
        sem = asyncio.Semaphore(max(1, self.config.quality_concurrency))
        newly: dict[str, QualityScore] = {}

        async def score_batch(idx: int, batch: list[dict]) -> None:
            async with sem:
                try:
                    messages = scoring_domain.build_scoring_messages(question, batch)
                    raw = await asyncio.wait_for(
                        self.llm.chat(messages, temperature=0.1),
                        timeout=self.config.quality_timeout_seconds,
                    )
                    newly.update(scoring_domain.parse_scores(raw))
                    await emit(events.log_event(f"评分批次 {idx + 1}/{len(batches)} 完成"))
                except Exception as exc:
                    await emit(events.log_event(f"评分批次 {idx + 1}/{len(batches)} 失败: {exc}"))

        await asyncio.gather(*(score_batch(i, b) for i, b in enumerate(batches)),
                             return_exceptions=True)

        ts = datetime.now(timezone.utc).isoformat()
        requested = {p.get("arxiv_id", "") for p in to_score}
        to_persist: dict[str, dict] = {}
        for aid, qs in newly.items():
            if aid not in requested:
                continue
            fields = score_to_fields(qs, ts)
            results[aid] = fields
            to_persist[aid] = fields
        if to_persist:
            await self.papers.update_quality_scores(to_persist)
        return results

    async def rescore(
        self, question: str, papers: list[dict], emit: Emitter = noop_emit
    ) -> dict[str, dict]:
        return await self.score(question, papers, emit, force=True)
