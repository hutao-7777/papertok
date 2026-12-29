"""Subscription routes: /api/subscriptions*"""

from fastapi import APIRouter, Request

from ..deps import get_services
from ..schemas import SubscriptionCreate, SubscriptionUpdate

router = APIRouter()


@router.get("/subscriptions")
async def get_subscriptions(request: Request):
    return await get_services(request).subscriptions.list_all()


@router.get("/subscriptions/{sub_id}")
async def get_subscription(sub_id: int, request: Request):
    return await get_services(request).subscriptions.get(sub_id)


@router.post("/subscriptions")
async def create_subscription(req: SubscriptionCreate, request: Request):
    sub_id = await get_services(request).subscriptions.create(
        req.keywords, req.categories, req.frequency
    )
    return {"id": sub_id}


@router.put("/subscriptions/{sub_id}")
async def update_subscription(sub_id: int, req: SubscriptionUpdate, request: Request):
    await get_services(request).subscriptions.update(sub_id, req.model_dump())
    return {"ok": True}


@router.delete("/subscriptions/{sub_id}")
async def delete_subscription(sub_id: int, request: Request):
    await get_services(request).subscriptions.delete(sub_id)
    return {"ok": True}
