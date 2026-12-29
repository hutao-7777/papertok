"""Chat routes: /api/chat"""

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ..deps import get_services
from ..schemas import ChatRequest
from ..sse import SSE_HEADERS, sse_stream

router = APIRouter()


@router.post("/chat")
async def chat_endpoint(req: ChatRequest, request: Request):
    services = get_services(request)

    async def run(emit):
        await services.chat.run(req.messages, req.arxiv_ids, emit)

    return StreamingResponse(
        sse_stream(run), media_type="text/event-stream", headers=SSE_HEADERS
    )
