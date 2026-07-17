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
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        agent.on_event(handler)

        # Run the search in a background task so events stream as they arrive
        search_task = asyncio.create_task(agent.search(req.question))

        try:
            # Stream events as they arrive, until the search completes
            while not search_task.done() or not queue.empty():
                try:
                    evt = queue.get_nowait()
                    yield f"event: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
                except asyncio.QueueFull:
                    pass
                except asyncio.QueueEmpty:
                    # No events yet, wait briefly for more
                    await asyncio.sleep(0.05)

            # Get the final result (which may have raised)
            result = await search_task

            # Yield the final result event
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
