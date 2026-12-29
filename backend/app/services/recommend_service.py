"""Hybrid recommendation service."""

from __future__ import annotations

import logging

from ..config import AgentConfig
from ..domain.profile import tokenize_keywords
from ..infra.db.repositories import (
    PapersRepo, PreferencesRepo, ProfileRepo, RecLogRepo, SubscriptionsRepo,
)
from ..infra.sources.base import PaperProvider

logger = logging.getLogger(__name__)

_DEFAULT_CATEGORIES = ["cs.AI", "cs.CL", "cs.LG", "cs.CV"]


class RecommendService:
    def __init__(
        self,
        config: AgentConfig,
        papers: PapersRepo,
        profile_repo: ProfileRepo,
        preferences: PreferencesRepo,
        subscriptions: SubscriptionsRepo,
        reclog: RecLogRepo,
        provider: PaperProvider,
    ):
        self.config = config
        self.papers = papers
        self.profile_repo = profile_repo
        self.preferences = preferences
        self.subscriptions = subscriptions
        self.reclog = reclog
        self.provider = provider

    async def recommend(self, limit: int = 20, save_log: bool = False) -> list[dict]:
        profile = await self.profile_repo.get()
        excluded = await self._excluded_ids()
        if profile.get("total_interactions", 0) < 10:
            recs = await self._cold_start(limit, excluded)
        else:
            content_n = int(limit * 0.6)
            collab_n = int(limit * 0.3)
            explore_n = limit - content_n - collab_n
            recs = self._interleave(
                await self._content_recommend(profile, content_n, excluded),
                await self._collaborative_filter(profile, collab_n, excluded),
                await self._explore_diverse(profile, explore_n, excluded),
            )
        recs = self._dedupe(recs)
        if save_log and recs:
            await self.reclog.save_batch(
                [
                    {
                        "arxiv_id": r["paper"].get("arxiv_id", ""),
                        "strategy": r["strategy"],
                        "score": r.get("score", 0.0),
                    }
                    for r in recs
                ]
            )
        return recs

    # ── Cold start ───────────────────────────────────────────────────────

    async def _cold_start(
        self, limit: int, excluded: set[str] | None = None
    ) -> list[dict]:
        if excluded is None:
            excluded = await self._excluded_ids()
        papers = await self.papers.get_random_scored(limit * 2)
        if papers:
            recs = [
                {
                    "paper": p,
                    "reason": "精选高含金量论文",
                    "strategy": "cold_start",
                    "score": p.get("quality_score") or 0.0,
                }
                for p in papers
                if p.get("arxiv_id") not in excluded
            ][:limit]
            if recs:
                return recs
        # No scored cache yet → fetch fresh arXiv preprints from subscribed
        # (or default) categories so the feed is never empty.
        try:
            cats = await self._cold_start_categories()
            query = " OR ".join(f"cat:{c}" for c in cats)
            result = await self.provider.search(
                query, limit=min(limit * 3, 100), lane="recent"
            )
        except Exception:
            logger.exception("cold start recommendation fetch failed")
            return []
        recs: list[dict] = []
        for paper in result.hits[:limit]:
            d = paper.to_dict()
            if d.get("arxiv_id") in excluded:
                continue
            try:
                await self.papers.save_metadata(d)
            except Exception:
                logger.exception(
                    "cold start metadata cache failed for %s",
                    d.get("arxiv_id", "?"),
                )
            d.pop("raw", None)
            recs.append(
                {
                    "paper": d,
                    "reason": "arXiv 最新预印本",
                    "strategy": "cold_start",
                    "score": 0.0,
                }
            )
        return recs

    async def _cold_start_categories(self) -> list[str]:
        try:
            subs = await self.subscriptions.active()
        except Exception:
            logger.exception("cold start subscription lookup failed")
            subs = []
        cats: list[str] = []
        for sub in subs:
            for c in sub.get("categories") or []:
                if c and c not in cats:
                    cats.append(c)
        if not cats:
            cats = list(_DEFAULT_CATEGORIES)
        return cats[:5]

    # ── Content / collaborative / explore ────────────────────────────────

    async def _excluded_ids(self) -> set[str]:
        """Papers already liked, viewed, or disliked (never re-recommend)."""
        excluded = set(await self.preferences.liked_ids(limit=10000))
        for event_type in ("view", "dislike"):
            events = await self.preferences.list_events(
                limit=10000, event_type=event_type
            )
            excluded.update(
                e["arxiv_id"] for e in events if e.get("arxiv_id")
            )
        return excluded

    async def _content_recommend(
        self, profile: dict, n: int, excluded: set[str] | None = None
    ) -> list[dict]:
        top_categories = profile.get("top_categories", {})
        num_cats = min(3, len(top_categories))
        if num_cats == 0 or n <= 0:
            return []
        if excluded is None:
            excluded = await self._excluded_ids()
        per_cat = max(5, n // num_cats)
        top_keywords = {kw for kw in (profile.get("top_keywords") or []) if kw}
        candidates: list[dict] = []
        seen: set[str] = set()
        for cat, weight in sorted(top_categories.items(), key=lambda kv: -kv[1])[:3]:
            try:
                papers = await self.papers.get_by_category(cat, per_cat * 2)
            except Exception:
                logger.exception("category lookup failed for %s", cat)
                continue
            for p in papers:
                aid = p["arxiv_id"]
                if aid in excluded or aid in seen:
                    continue
                seen.add(aid)
                # Keyword-hit bonus: count distinct profile keywords present in
                # title+abstract, scaled to a bounded +1.0 at 3+ hits.
                text = f"{p.get('title', '')} {p.get('abstract', '')}"
                hits = len(top_keywords & set(tokenize_keywords(text)))
                bonus = min(1.0, hits / 3.0)
                candidates.append(
                    {
                        "paper": p,
                        "reason": f"基于你感兴趣的 {cat} 领域",
                        "strategy": "content",
                        "score": weight * (p.get("quality_score") or 5.0) / 10.0 + bonus,
                    }
                )
        candidates.sort(key=lambda r: r["score"], reverse=True)
        return candidates[:n]

    async def _collaborative_filter(
        self, profile: dict, n: int, excluded: set[str] | None = None
    ) -> list[dict]:
        if n <= 0:
            return []
        if excluded is None:
            excluded = await self._excluded_ids()
        recs: list[dict] = []
        for cat in profile.get("top_categories", {}):
            papers = await self.papers.get_by_category(cat, 10)
            for p in papers:
                if p["arxiv_id"] in excluded:
                    continue
                recs.append(
                    {
                        "paper": p,
                        "reason": "同类热门论文",
                        "strategy": "collaborative",
                        "score": (p.get("quality_score") or 5.0) / 10.0,
                    }
                )
                if len(recs) >= n:
                    return recs[:n]
        return recs[:n]

    async def _explore_diverse(
        self, profile: dict, n: int, excluded: set[str] | None = None
    ) -> list[dict]:
        if n <= 0:
            return []
        if excluded is None:
            excluded = await self._excluded_ids()
        papers = await self.papers.get_random_scored(n * 2)
        top_cats = set(profile.get("top_categories", {}))
        recs: list[dict] = []
        for p in papers:
            if p.get("arxiv_id") in excluded:
                continue
            if p.get("primary_category") in top_cats and len(papers) > n:
                continue
            recs.append(
                {
                    "paper": p,
                    "reason": "拓展视野的精选论文",
                    "strategy": "explore",
                    "score": (p.get("quality_score") or 5.0) / 10.0 * 0.5,
                }
            )
            if len(recs) >= n:
                break
        return recs[:n]

    @staticmethod
    def _interleave(*groups: list[dict]) -> list[dict]:
        result: list[dict] = []
        max_len = max((len(g) for g in groups), default=0)
        for i in range(max_len):
            for g in groups:
                if i < len(g):
                    result.append(g[i])
        return result

    @staticmethod
    def _dedupe(recs: list[dict]) -> list[dict]:
        seen: set[str] = set()
        out: list[dict] = []
        for rec in recs:
            aid = rec["paper"].get("arxiv_id", "")
            if aid and aid in seen:
                continue
            if aid:
                seen.add(aid)
            out.append(rec)
        return out
