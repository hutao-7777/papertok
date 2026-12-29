"""Server-Sent Events helper with heartbeats."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import AsyncIterator, Awaitable, Callable

from ..events import Emitter

_SENTINEL = object()

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
HEARTBEAT_SECONDS = 15.0


async def sse_stream(run: Callable[[Emitter], Awaitable[None]]) -> AsyncIterator[str]:
    """Run *run(emit)* in a task and stream its events as SSE."""
    queue: asyncio.Queue = asyncio.Queue()

    async def emit(evt: dict) -> None:
        await queue.put(evt)

    async def runner() -> None:
        try:
            await run(emit)
        except Exception as exc:  # surface all errors to the client
            await queue.put({"type": "error", "message": str(exc)})
        finally:
            await queue.put(_SENTINEL)

    task = asyncio.create_task(runner())
    try:
        while True:
            try:
                evt = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                yield ": heartbeat\n\n"
                continue
            if evt is _SENTINEL:
                break
            yield f"event: {evt['type']}\ndata: {json.dumps(evt, ensure_ascii=False)}\n\n"
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
