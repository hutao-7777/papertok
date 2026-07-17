"""Subscription tracking and scheduled paper fetching."""

import asyncio
import json
from datetime import datetime, timezone

from ..db.sqlite import Database
from ..sources.arxiv import ArxivProvider


def paper_to_dict(paper) -> dict:
    """Convert PaperRecord to cache-compatible dict."""
    return {
        "arxiv_id": paper.arxiv_id,
        "uid": paper.uid,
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


class SubscriptionTracker:
    """Tracks subscriptions and periodically fetches new papers from arXiv."""

    def __init__(self, db: Database, provider: ArxivProvider):
        self.db = db
        self.provider = provider

    async def check_all(self) -> dict[str, int]:
        """
        Check all active subscriptions for new papers.

        Called by the daily scheduler.
        Returns ``{subscription_name: new_papers_found}``.
        """
        results: dict[str, int] = {}
        subs = await self.db.get_active_subscriptions()
        now = datetime.now(timezone.utc).isoformat()

        for sub in subs:
            keywords = sub.get("keywords", [])
            if not keywords:
                continue

            # Build query from keywords (strip quotes and blanks)
            clean_keywords = [kw.replace('"', "").strip() for kw in keywords if kw.replace('"', "").strip()]
            if not clean_keywords:
                continue
            query = " OR ".join(f'ti:"{kw}" OR abs:"{kw}"' for kw in clean_keywords)
            try:
                result = await self.provider.search(query, limit=50, lane="recent")
                new_count = 0
                for paper in result.hits:
                    try:
                        await self.db.cache_paper(paper_to_dict(paper))
                        new_count += 1
                    except Exception:
                        pass

                await self.db.update_subscription_last_run(sub["id"], now)
                results[str(sub["id"])] = new_count
            except Exception:
                results[str(sub["id"])] = 0

        return results

    async def run_scheduler(self):
        """Background task: check subscriptions daily at 07:00."""
        while True:
            now = datetime.now()
            # Calculate seconds until next 07:00
            next_run = now.replace(hour=7, minute=0, second=0, microsecond=0)
            if next_run <= now:
                from datetime import timedelta
                next_run = next_run + timedelta(days=1)
            wait_seconds = (next_run - now).total_seconds()

            await asyncio.sleep(wait_seconds)
            try:
                await self.check_all()
            except Exception:
                pass
