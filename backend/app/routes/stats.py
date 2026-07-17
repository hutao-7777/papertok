"""Statistics routes: /api/stats"""

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/stats")
async def get_stats(request: Request):
    """Get user statistics."""
    db = request.app.state.db
    return await db.get_stats()
