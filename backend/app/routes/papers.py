"""Paper routes: /api/papers/:id, /api/papers/:id/preference"""

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

router = APIRouter()


class PreferenceRequest(BaseModel):
    event_type: str  # like, dislike, bookmark, view, click_pdf, export, scroll_visible
    value: float = 1.0
    duration_ms: int | None = None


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
    return {"ok": True}
