"""Search routes: /api/search, /api/search/stream"""

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

router = APIRouter()


class SearchRequest(BaseModel):
    question: str
    source: str = "arxiv"


@router.post("/search")
async def search(req: SearchRequest, request: Request):
    """Non-streaming search endpoint."""
    agent = request.app.state.search_agent
    result = await agent.search(req.question)
    return result


@router.post("/search/stream")
async def search_stream(req: SearchRequest, request: Request):
    """SSE streaming search endpoint."""
    agent = request.app.state.search_agent

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()

        def handler(event):
            queue.put_nowait(event)

        agent.on_event(handler)
        try:
            result = await agent.search(req.question)
            # Drain all queued events first
            while not queue.empty():
                evt = queue.get_nowait()
                yield f"event: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
            # Then yield the final result
            yield f"event: result\ndata: {json.dumps(result, ensure_ascii=False)}\n\n"
        finally:
            agent._event_handlers.remove(handler)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
