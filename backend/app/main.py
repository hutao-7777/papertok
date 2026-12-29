"""PaperAgent — FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import all_routers
from .config import AgentConfig
from .errors import AppError
from .infra.llm.base import LLMError
from .services.container import AppServices

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("paperagent")

APP_VERSION = "0.2.0"


def create_app(config: AgentConfig | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cfg = config or AgentConfig.load()
        services = await AppServices.create(cfg)
        app.state.services = services
        scheduler_task = asyncio.create_task(services.scheduler.run_forever())
        try:
            yield
        finally:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass
            await services.close()

    app = FastAPI(
        title="PaperAgent",
        description="Academic paper search and recommendation agent",
        version=APP_VERSION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        duration = time.perf_counter() - start
        logger.info("%s %s -> %s (%.2fs)", request.method, request.url.path,
                    response.status_code, duration)
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(LLMError)
    async def handle_llm_error(request: Request, exc: LLMError):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    for router in all_routers:
        app.include_router(router, prefix="/api")

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": APP_VERSION}

    return app


app = create_app()
