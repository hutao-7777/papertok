"""Search routes: /api/search*"""

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from ...errors import InvalidInputError, NotFoundError, ProviderError
from ...events import Emitter
from ...infra.llm.base import LLMError
from ..deps import get_services
from ..schemas import (
    QualityScoreRequest,
    SearchMoreRequest,
    SearchRequest,
    TranslateTitlesRequest,
)
from ..sse import SSE_HEADERS, sse_stream

router = APIRouter()


@router.post("/search")
async def search(req: SearchRequest, request: Request):
    services = get_services(request)
    return await services.search.run(req.question)


@router.post("/search/stream")
async def search_stream(req: SearchRequest, request: Request):
    services = get_services(request)

    async def run(emit: Emitter) -> None:
        result = await services.search.run(req.question, emit)
        await emit({
            "type": "result",
            "ranked": result["ranked"],
            "total": result["total"],
            "iterations": result["iterations"],
            "query": result["final_query"],
        })

    return StreamingResponse(
        sse_stream(run), media_type="text/event-stream", headers=SSE_HEADERS
    )


@router.post("/search/ai")
async def search_ai(req: SearchRequest, request: Request):
    """Compatibility alias — same full pipeline as /search."""
    services = get_services(request)
    return await services.search.run(req.question)


@router.post("/search/ai/stream")
async def search_ai_stream(req: SearchRequest, request: Request):
    """Compatibility alias — same full pipeline as /search/stream."""
    return await search_stream(req, request)


@router.post("/search/more")
async def search_more(req: SearchMoreRequest, request: Request):
    services = get_services(request)
    return await services.search.search_more(req.question, req.page)


@router.post("/search/quality-score")
async def quality_score(req: QualityScoreRequest, request: Request):
    services = get_services(request)
    found = await services.papers.get_many(req.arxiv_ids)
    papers_list = [found[aid] for aid in req.arxiv_ids if aid in found]
    if not papers_list:
        raise NotFoundError("未找到指定论文")
    scores = await services.scoring.rescore(req.question, papers_list)
    ranked = []
    for paper in papers_list:
        aid = paper.get("arxiv_id", "")
        if aid in scores:
            paper.update(scores[aid])
        ranked.append(paper)
    ranked.sort(
        key=lambda x: (x.get("quality_score") is not None, x.get("quality_score") or 0.0),
        reverse=True,
    )
    # ScoringService.rescore already persisted the scores via update_quality_scores.
    return {"ranked": ranked, "total": len(ranked)}


@router.get("/search/history")
async def search_history(request: Request, limit: int = Query(default=10, ge=1, le=100)):
    services = get_services(request)
    return await services.search_repo.list_history(limit)


@router.post("/search/translate-titles")
async def translate_titles(req: TranslateTitlesRequest, request: Request):
    services = get_services(request)
    try:
        return await services.search.translate_titles(req.titles)
    except (LLMError, ProviderError):
        # Upstream LLM/provider failures must surface as 502, not 400.
        raise
    except Exception as exc:
        raise InvalidInputError(f"翻译失败: {exc}") from exc
