"""Paper routes: /api/papers/*"""

from fastapi import APIRouter, Request

from ...errors import NotFoundError
from ..deps import get_services
from ..schemas import PreferenceRequest

router = APIRouter()


@router.get("/papers/{arxiv_id}")
async def get_paper(arxiv_id: str, request: Request):
    services = get_services(request)
    paper = await services.papers.get(arxiv_id)
    if not paper:
        raise NotFoundError("论文未找到")
    return paper


@router.post("/papers/{arxiv_id}/preference")
async def record_preference(arxiv_id: str, req: PreferenceRequest, request: Request):
    services = get_services(request)
    await services.profile.record_preference(
        arxiv_id, req.event_type, req.value, req.duration_ms
    )
    return {"ok": True}


@router.get("/papers/{arxiv_id}/similar")
async def get_similar_papers(arxiv_id: str, request: Request):
    services = get_services(request)
    paper = await services.papers.get(arxiv_id)
    if not paper:
        raise NotFoundError("论文未找到")
    category = paper.get("primary_category", "")
    similar = [
        p for p in await services.papers.get_by_category(category, 7)
        if p.get("arxiv_id") != arxiv_id
    ][:5]
    return {"similar": similar}
