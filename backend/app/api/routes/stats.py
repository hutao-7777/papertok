"""Statistics routes: /api/stats"""

from fastapi import APIRouter, Request

from ..deps import get_services

router = APIRouter()


@router.get("/stats")
async def get_stats(request: Request):
    return await get_services(request).stats_repo.stats()
