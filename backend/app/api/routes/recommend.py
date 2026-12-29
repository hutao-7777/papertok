"""Recommendation routes: /api/recommend*"""

from fastapi import APIRouter, Query, Request

from ..deps import get_services

router = APIRouter()


@router.get("/recommend")
async def recommend(request: Request, limit: int = Query(default=20, ge=1, le=100)):
    services = get_services(request)
    return await services.recommend.recommend(limit, save_log=False)


@router.post("/recommend/refresh")
async def recommend_refresh(request: Request, limit: int = Query(default=20, ge=1, le=100)):
    services = get_services(request)
    return await services.recommend.recommend(limit, save_log=True)
