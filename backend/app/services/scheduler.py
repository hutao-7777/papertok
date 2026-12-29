"""Daily subscription scheduler."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from ..infra.db.repositories import PapersRepo, SubscriptionsRepo
from ..infra.sources.base import PaperProvider

logger = logging.getLogger(__name__)


class SubscriptionScheduler:
    def __init__(self, subscriptions: SubscriptionsRepo, papers: PapersRepo,
                 provider: PaperProvider):
        self.subscriptions = subscriptions
        self.papers = papers
        self.provider = provider

    async def check_all(self) -> dict[str, int]:
        results: dict[str, int] = {}
        subs = await self.subscriptions.active()
        now = datetime.now(timezone.utc).isoformat()
        for sub in subs:
            keywords = sub.get("keywords", [])
            clean_keywords = [
                kw.replace('"', "").strip() for kw in keywords
                if kw.replace('"', "").strip()
            ]
            if not clean_keywords:
                continue
            query = " OR ".join(f'ti:"{kw}" OR abs:"{kw}"' for kw in clean_keywords)
            try:
                result = await self.provider.search(query, limit=50, lane="recent")
                new_count = 0
                for paper in result.hits:
                    try:
                        await self.papers.save_metadata(paper.to_dict())
                        new_count += 1
                    except Exception:
                        logger.exception(
                            "failed to cache paper for subscription %s", sub.get("id")
                        )
                await self.subscriptions.mark_run(sub["id"], now)
                results[str(sub["id"])] = new_count
            except Exception:
                logger.exception("subscription check failed for %s", sub.get("id"))
                results[str(sub["id"])] = 0
        return results

    async def run_forever(self) -> None:
        """Check subscriptions daily at 07:00 (local time)."""
        while True:
            now = datetime.now()
            next_run = now.replace(hour=7, minute=0, second=0, microsecond=0)
            if next_run <= now:
                next_run = next_run + timedelta(days=1)
            await asyncio.sleep((next_run - now).total_seconds())
            try:
                await self.check_all()
            except Exception:
                logger.exception("subscription scheduler run failed")
