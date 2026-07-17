"""Search routes: /api/search, /api/search/stream"""

import asyncio
import json

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from typing import Literal

from ..agent.searcher import SearchAgent

router = APIRouter()


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    source: Literal["arxiv"] = "arxiv"


class SearchMoreRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    source: Literal["arxiv"] = "arxiv"
    page: int = Field(default=1, ge=1, le=20)


class QualityScoreRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    arxiv_ids: list[str] = Field(min_length=1, max_length=50)


class TranslateTitlesRequest(BaseModel):
    titles: list[dict]  # [{"arxiv_id": "...", "title": "..."}]


@router.post("/search/quality-score")
async def quality_score_endpoint(req: QualityScoreRequest, request: Request):
    """On-demand quality scoring for user-selected papers."""
    from ..agent.ranking import quality_scoring as do_scoring

    db = request.app.state.db
    config = request.app.state.config
    llm = request.app.state.llm

    # Fetch cached papers from DB
    paper_dicts = await db.get_cached_papers(req.arxiv_ids)
    papers_list = [paper_dicts[aid] for aid in req.arxiv_ids if aid in paper_dicts]

    if not papers_list:
        raise HTTPException(status_code=404, detail="未找到指定论文")

    # Run quality scoring
    scores = await do_scoring(
        llm_client=llm,
        question=req.question,
        candidates=papers_list,
        batch_size=config.quality_batch_size,
        concurrency=config.quality_concurrency,
        timeout_seconds=config.quality_timeout_seconds,
        enabled=True,
    )

    # Merge scores back into papers and cache
    ranked = []
    for paper in papers_list:
        aid = paper.get("arxiv_id", "")
        if aid in scores:
            qs = scores[aid]
            paper["quality_score"] = qs.get("quality_score")
            paper["quality_reasoning"] = qs.get("reasoning", "")
            paper["quality_novelty"] = qs.get("novelty")
            paper["quality_rigor"] = qs.get("rigor")
            paper["quality_impact"] = qs.get("impact")
        ranked.append(paper)

    # Sort by quality_score DESC, papers without score at bottom
    ranked.sort(
        key=lambda x: (
            x.get("quality_score") is not None,
            x.get("quality_score") or 0,
        ),
        reverse=True,
    )

    # Cache updated quality scores back to DB
    for paper in ranked:
        try:
            await db.cache_paper(paper)
        except Exception:
            pass

    return {"ranked": ranked, "total": len(ranked)}


@router.get("/search/history")
async def search_history(request: Request, limit: int = Query(default=10, ge=1, le=100)):
    """Get recent search history from DB."""
    db = request.app.state.db
    history = await db.get_search_history(limit)
    return history


@router.post("/search/more")
async def search_more(req: SearchMoreRequest, request: Request):
    """Fetch additional pages of search results."""
    provider = request.app.state.provider
    db = request.app.state.db
    try:
        result = await provider.search(req.question, limit=50, page=req.page - 1, lane="relevance")

        papers = []
        for paper in result.hits:
            papers.append({
                "uid": paper.uid,
                "arxiv_id": paper.arxiv_id,
                "title": paper.title,
                "authors": paper.authors,
                "abstract": paper.abstract,
                "year": paper.year,
                "primary_category": paper.primary_category,
                "categories": paper.categories,
                "doi": paper.doi,
                "pdf_url": paper.pdf_url,
                "published": paper.published,
                "updated": paper.updated,
            })

        # Cache in DB
        for p in papers:
            try:
                await db.cache_paper(p)
            except Exception:
                pass

        return {
            "ranked": papers,
            "total": result.metadata.total,
            "page": req.page,
            "has_more": (req.page * 50) < result.metadata.total,
        }
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "detail": "加载更多论文失败"},
        )


@router.post("/search")
async def search(req: SearchRequest, request: Request):
    """Non-streaming search endpoint."""
    agent = request.app.state.search_agent
    try:
        result = await agent.search(req.question)
        return result
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "detail": "搜索失败，请检查 API Key 是否配置正确"},
        )


@router.post("/search/stream")
async def search_stream(req: SearchRequest, request: Request):
    """SSE streaming search endpoint."""
    # Create a fresh SearchAgent per request so that event callbacks are not
    # shared across concurrent streams.
    old_agent = request.app.state.search_agent
    agent = SearchAgent(old_agent.config, old_agent.llm, old_agent.provider, old_agent.db)

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()

        def handler(event):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        # Run the search in a background task so events stream as they arrive
        search_task = asyncio.create_task(agent.search(req.question, on_event=handler))

        try:
            # Stream events as they arrive, until the search completes
            while not search_task.done() or not queue.empty():
                try:
                    evt = queue.get_nowait()
                    yield f"event: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
                except asyncio.QueueEmpty:
                    # No events yet, wait briefly for more
                    await asyncio.sleep(0.05)

            # Get the final result (which may have raised)
            result = await search_task

            # Yield the final result event in the format the frontend expects
            sse_result = {
                "ranked": result.get("ranked", []),
                "total": len(result.get("ranked", [])),
                "iterations": result.get("iterations", 0),
                "query": result.get("final_query", ""),
            }
            yield f"event: result\ndata: {json.dumps(sse_result, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            if not search_task.done():
                search_task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/search/ai")
async def search_ai(req: SearchRequest, request: Request):
    """AI-powered search — LLM generates optimized query."""
    agent = request.app.state.search_agent
    try:
        result = await agent.search_ai(req.question)
        return result
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "detail": "AI搜索失败，请检查 API Key 是否配置正确"},
        )


@router.post("/search/ai/stream")
async def search_ai_stream(req: SearchRequest, request: Request):
    """AI-powered search with SSE streaming."""
    old_agent = request.app.state.search_agent
    agent = SearchAgent(old_agent.config, old_agent.llm, old_agent.provider, old_agent.db)

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()

        def handler(event):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        search_task = asyncio.create_task(agent.search_ai(req.question, on_event=handler))

        try:
            while not search_task.done() or not queue.empty():
                try:
                    evt = queue.get_nowait()
                    yield f"event: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.05)

            result = await search_task
            sse_result = {
                "ranked": result.get("ranked", []),
                "total": len(result.get("ranked", [])),
                "iterations": result.get("iterations", 0),
                "query": result.get("final_query", ""),
            }
            yield f"event: result\ndata: {json.dumps(sse_result, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            if not search_task.done():
                search_task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/search/translate-titles")
async def translate_titles(req: TranslateTitlesRequest, request: Request):
    """Batch translate paper titles to Chinese using LLM."""
    if not req.titles:
        return {"translations": {}}

    llm = request.app.state.llm

    # Build a compact prompt
    titles_text = "\n".join(
        f"{i+1}. [{t['arxiv_id']}] {t['title']}"
        for i, t in enumerate(req.titles[:50])
    )

    prompt = f"""将以下英文学术论文标题翻译成简洁、专业的中文。保持术语准确。

{titles_text}

返回JSON格式: {{"translations": {{"arxiv_id": "中文标题", ...}}}}
只返回JSON，不要有其他文字。"""

    try:
        raw = await llm.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.1
        )
        # Extract JSON
        import re
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        if match:
            result = json.loads(match.group(0))
            return result
        return {"translations": {}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"翻译失败: {str(e)}")
