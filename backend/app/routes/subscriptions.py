"""Subscription management routes."""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

router = APIRouter()


class SubscriptionCreate(BaseModel):
    keywords: list[str] = []
    categories: list[str] = []
    frequency: str = "daily"


class SubscriptionUpdate(BaseModel):
    keywords: list[str] | None = None
    categories: list[str] | None = None
    frequency: str | None = None
    enabled: bool | None = None


@router.get("/subscriptions")
async def get_subscriptions(request: Request):
    """List all subscriptions."""
    db = request.app.state.db
    subs = await db.get_subscriptions()
    return subs


@router.get("/subscriptions/{sub_id}")
async def get_subscription(sub_id: int, request: Request):
    """Get a single subscription by ID."""
    subs = await request.app.state.db.get_subscriptions()
    for s in subs:
        if s["id"] == sub_id:
            return s
    raise HTTPException(status_code=404, detail="订阅不存在")


@router.post("/subscriptions")
async def create_subscription(req: SubscriptionCreate, request: Request):
    """Create a new subscription."""
    db = request.app.state.db
    sub_id = await db.create_subscription(req.keywords, req.categories, req.frequency)
    return {"id": sub_id}


@router.put("/subscriptions/{sub_id}")
async def update_subscription(sub_id: int, req: SubscriptionUpdate, request: Request):
    """Update a subscription."""
    db = request.app.state.db
    data = {}
    if req.keywords is not None:
        data["keywords"] = req.keywords
    if req.categories is not None:
        data["categories"] = req.categories
    if req.frequency is not None:
        data["frequency"] = req.frequency
    if req.enabled is not None:
        data["enabled"] = 1 if req.enabled else 0
    if not data:
        raise HTTPException(status_code=400, detail="没有提供可更新的字段")
    ok = await db.update_subscription(sub_id, data)
    if not ok:
        raise HTTPException(status_code=404, detail="订阅未找到")
    return {"ok": True}


@router.delete("/subscriptions/{sub_id}")
async def delete_subscription(sub_id: int, request: Request):
    """Delete a subscription."""
    db = request.app.state.db
    ok = await db.delete_subscription(sub_id)
    if not ok:
        raise HTTPException(status_code=404, detail="订阅未找到")
    return {"ok": True}
