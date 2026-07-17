"""Recommendation routes: /api/recommend, /api/recommend/refresh"""

from fastapi import APIRouter, Request, Query

router = APIRouter()


@router.get("/recommend")
async def recommend(request: Request, limit: int = Query(default=20, ge=1, le=100)):
    """Get personalized paper recommendations (does not log to recommendation_log)."""
    engine = request.app.state.recommender
    recs = await engine.recommend(limit, save_log=False)
    return recs


@router.post("/recommend/refresh")
async def recommend_refresh(request: Request, limit: int = Query(default=20, ge=1, le=100)):
    """Force a new recommendation generation and log it."""
    engine = request.app.state.recommender
    recs = await engine.recommend(limit, save_log=True)
    return recs
