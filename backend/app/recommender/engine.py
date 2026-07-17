"""Recommendation engine with hybrid strategy."""

import json
import logging
from datetime import datetime, timezone

from ..config import AgentConfig
from ..db.sqlite import Database, _unpack_paper_row

logger = logging.getLogger(__name__)


class RecommendationEngine:
    def __init__(self, config: AgentConfig, db: Database, vector_store=None):
        self.config = config
        self.db = db
        self.vector_store = vector_store  # optional ChromaDB

    async def recommend(self, limit: int = 20, save_log: bool = True) -> list[dict]:
        """
        Generate personalized recommendations.

        1. If < 10 interactions: cold start (popular + recent papers)
        2. Else: 60% content + 30% collaborative + 10% explore

        Parameters
        ----------
        save_log : bool
            If True, persist recommendations to ``recommendation_log``.
        """
        profile = await self.db.get_profile()
        total_interactions = profile.get("total_interactions", 0)

        if total_interactions < 10:
            recs = await self._cold_start(limit)
        else:
            content_n = int(limit * 0.6)
            collab_n = int(limit * 0.3)
            explore_n = limit - content_n - collab_n

            content_recs = await self._content_recommend(profile, content_n)
            collab_recs = await self._collaborative_filter(profile, collab_n)
            explore_recs = await self._explore_diverse(profile, explore_n)

            recs = self._interleave(content_recs, collab_recs, explore_recs)

        # Deduplicate by arxiv_id while preserving order.
        seen: set[str] = set()
        deduped: list[dict] = []
        for rec in recs:
            aid = rec["paper"].get("arxiv_id", "")
            if aid and aid in seen:
                continue
            if aid:
                seen.add(aid)
            deduped.append(rec)
        recs = deduped

        # Cache recommendations in one batch write.
        if save_log and recs:
            batch = [
                {
                    "arxiv_id": rec["paper"].get("arxiv_id", ""),
                    "strategy": rec["strategy"],
                    "score": rec.get("score", 0.0),
                }
                for rec in recs
            ]
            await self.db.save_recommendations(batch)

        return recs

    async def _cold_start(self, limit: int) -> list[dict]:
        """Cold start: popular papers from recent years."""
        recs = []
        try:
            papers = await self._get_random_quality_papers(limit * 2)
            for p in papers:
                recs.append(
                    {
                        "paper": p,
                        "reason": "精选高含金量论文",
                        "strategy": "cold_start",
                        "score": p.get("quality_score") or 0.0,
                    }
                )
        except Exception:
            logger.exception("cold start recommendation failed")
        return recs[:limit]

    async def _content_recommend(self, profile: dict, n: int) -> list[dict]:
        """Content-based: papers similar to user's interest profile."""
        top_categories = profile.get("top_categories", {})
        recs = []

        num_cats = min(3, len(top_categories))
        if num_cats == 0:
            return recs

        per_cat = max(5, n // num_cats)
        for cat, weight in sorted(top_categories.items(), key=lambda x: -x[1])[:3]:
            try:
                papers = await self._get_papers_by_category(cat, per_cat)
                for p in papers:
                    recs.append(
                        {
                            "paper": p,
                            "reason": f"基于你感兴趣的 {cat} 领域",
                            "strategy": "content",
                            "score": weight * (p.get("quality_score") or 5.0) / 10.0,
                        }
                    )
            except Exception:
                logger.exception("content recommendation failed for %s", cat)

        return recs[:n]

    async def _collaborative_filter(self, profile: dict, n: int) -> list[dict]:
        """Collaborative: papers liked by users with similar interests.
        Simplified: same-category papers not yet viewed by this user."""
        liked = await self.db.get_liked_papers(limit=50)
        top_categories = profile.get("top_categories", {})

        recs = []
        for cat in top_categories:
            papers = await self._get_papers_by_category(cat, 10)
            for p in papers:
                if p["arxiv_id"] not in liked:
                    recs.append(
                        {
                            "paper": p,
                            "reason": "同类热门论文",
                            "strategy": "collaborative",
                            "score": (p.get("quality_score") or 5.0) / 10.0,
                        }
                    )
        return recs[:n]

    async def _explore_diverse(self, profile: dict, n: int) -> list[dict]:
        """Exploration: random high-quality papers outside user's usual topics."""
        papers = await self._get_random_quality_papers(n * 2)
        recs = []
        for p in papers:
            recs.append(
                {
                    "paper": p,
                    "reason": "拓展视野的精选论文",
                    "strategy": "explore",
                    "score": (p.get("quality_score") or 5.0) / 10.0 * 0.5,
                }
            )
        return recs[:n]

    def _interleave(self, *groups: list[dict]) -> list[dict]:
        """Interleave recommendations from different strategies for diversity."""
        result = []
        max_len = max(len(g) for g in groups) if groups else 0
        for i in range(max_len):
            for g in groups:
                if i < len(g):
                    result.append(g[i])
        return result

    async def _get_papers_by_category(
        self, category: str, limit: int
    ) -> list[dict]:
        """Get cached papers in a given category."""
        cursor = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE primary_category = ? "
            "ORDER BY quality_score DESC NULLS LAST LIMIT ?",
            (category, limit),
        )
        rows = await cursor.fetchall()
        papers = []
        for r in rows:
            d = _unpack_paper_row(dict(r))
            d.pop("raw", None)
            papers.append(d)
        return papers

    async def _get_random_quality_papers(self, limit: int) -> list[dict]:
        """Get papers with quality scores, shuffled."""
        cursor = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE quality_score IS NOT NULL "
            "ORDER BY RANDOM() LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        papers = []
        for r in rows:
            d = _unpack_paper_row(dict(r))
            d.pop("raw", None)
            papers.append(d)
        return papers
