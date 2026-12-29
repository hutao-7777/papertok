"""Subscription CRUD service."""

from __future__ import annotations

from ..errors import InvalidInputError, NotFoundError
from ..infra.db.repositories import SubscriptionsRepo


class SubscriptionService:
    def __init__(self, repo: SubscriptionsRepo):
        self.repo = repo

    async def list_all(self) -> list[dict]:
        return await self.repo.list_all()

    async def get(self, sub_id: int) -> dict:
        for sub in await self.repo.list_all():
            if sub["id"] == sub_id:
                return sub
        raise NotFoundError("订阅不存在")

    async def create(self, keywords: list[str], categories: list[str],
                     frequency: str = "daily") -> int:
        return await self.repo.create(keywords, categories, frequency)

    async def update(self, sub_id: int, data: dict) -> None:
        clean: dict = {}
        if data.get("keywords") is not None:
            clean["keywords"] = data["keywords"]
        if data.get("categories") is not None:
            clean["categories"] = data["categories"]
        if data.get("frequency") is not None:
            clean["frequency"] = data["frequency"]
        if data.get("enabled") is not None:
            clean["enabled"] = 1 if data["enabled"] else 0
        if not clean:
            raise InvalidInputError("没有提供可更新的字段")
        if not await self.repo.update(sub_id, clean):
            raise NotFoundError("订阅未找到")

    async def delete(self, sub_id: int) -> None:
        if not await self.repo.delete(sub_id):
            raise NotFoundError("订阅未找到")
