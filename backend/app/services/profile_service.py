"""User profile service: records preference events and rebuilds the profile."""

from __future__ import annotations

import logging

from ..domain.profile import build_profile_data
from ..infra.db.repositories import PapersRepo, PreferencesRepo, ProfileRepo

logger = logging.getLogger(__name__)


class ProfileService:
    def __init__(self, preferences: PreferencesRepo, profile: ProfileRepo, papers: PapersRepo):
        self.preferences = preferences
        self.profile = profile
        self.papers = papers

    async def get(self) -> dict:
        return await self.profile.get()

    async def rebuild(self) -> dict:
        events = await self.preferences.list_events(limit=10000)
        ids = list({e["arxiv_id"] for e in events})
        papers = await self.papers.get_many(ids)
        data = build_profile_data(events, papers)
        await self.profile.update(data)
        return await self.profile.get()

    async def record_preference(
        self, arxiv_id: str, event_type: str, value: float = 1.0,
        duration_ms: int | None = None,
    ) -> None:
        await self.preferences.record(arxiv_id, event_type, value, duration_ms)
        try:
            await self.rebuild()
        except Exception:
            # The event is already recorded; a rebuild failure must not fail the request.
            logger.exception("profile rebuild failed for %s", arxiv_id)

    async def clear(self) -> int:
        deleted = await self.preferences.clear_all()
        await self.profile.reset()
        return deleted
