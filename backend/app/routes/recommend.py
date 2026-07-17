"""Recommendation routes: /api/recommend, /api/recommend/refresh"""

from fastapi import APIRouter, Request, Query

router = APIRouter()


@router.get("/recommend")
async def recommend(limit: int = Query(default=20, ge=1, le=100), request: Request = None):
    """Get personalized paper recommendations."""
    engine = request.app.state.recommender
    recs = await engine.recommend(limit)
    return recs


@router.post("/recommend/refresh")
async def recommend_refresh(limit: int = Query(default=20, ge=1, le=100), request: Request = None):
    """Force a new recommendation generation."""
    engine = request.app.state.recommender
    recs = await engine.recommend(limit)
    return recs
