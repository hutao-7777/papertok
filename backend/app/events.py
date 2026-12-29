"""Progress event helpers and the emit-callback type used across services."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

Emitter = Callable[[dict], Awaitable[None]]


async def noop_emit(event: dict) -> None:
    """Default emitter used by non-streaming callers."""
    return None


def stage_event(stage: str, status: str, **extra: Any) -> dict:
    return {"type": "stage", "stage": stage, "status": status, **extra}


def log_event(message: str) -> dict:
    return {"type": "log", "message": message}
