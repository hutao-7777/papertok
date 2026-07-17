"""Paper routes: /api/papers/:id, /api/papers/:id/preference"""

import logging
from typing import Literal

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field

from ..db.sqlite import _unpack_paper_row
from ..recommender.profile import ProfileBuilder

router = APIRouter()
logger = logging.getLogger(__name__)

_EventType = Literal[
    "like", "dislike", "bookmark", "view", "click_pdf", "export", "scroll_visible"
]


class PreferenceRequest(BaseModel):
    event_type: _EventType
    value: float = 1.0
    duration_ms: int | None = Field(default=None, ge=0)


@router.get("/papers/{arxiv_id}")
async def get_paper(arxiv_id: str, request: Request):
    db = request.app.state.db
    paper = await db.get_cached_paper(arxiv_id)
    if not paper:
        raise HTTPException(status_code=404, detail="论文未找到")
    return paper


@router.post("/papers/{arxiv_id}/preference")
async def record_preference(arxiv_id: str, req: PreferenceRequest, request: Request):
    db = request.app.state.db
    await db.record_preference(arxiv_id, req.event_type, req.value, req.duration_ms)
    # Rebuild user profile asynchronously; failures must not break the response.
    try:
        await ProfileBuilder(db).build_profile()
    except Exception:
        logger.exception("profile rebuild failed after preference event")
    return {"ok": True}


@router.get("/papers/{arxiv_id}/similar")
async def get_similar_papers(arxiv_id: str, request: Request):
    """Return papers similar to the given paper (same category)."""
    db = request.app.state.db
    paper = await db.get_cached_paper(arxiv_id)
    if not paper:
        raise HTTPException(status_code=404, detail="论文未找到")

    category = paper.get("primary_category", "")
    cursor = await db.conn.execute(
        "SELECT * FROM paper_cache WHERE primary_category = ? AND arxiv_id != ? ORDER BY quality_score DESC LIMIT 5",
        (category, arxiv_id),
    )
    rows = await cursor.fetchall()
    similar = []
    for r in rows:
        d = _unpack_paper_row(dict(r))
        d.pop("raw", None)
        similar.append(d)
    return {"similar": similar}
