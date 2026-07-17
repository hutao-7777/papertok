"""PaperAgent - FastAPI application entry point."""

import asyncio
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import AgentConfig
from .llm.factory import create_llm_client
from .sources.arxiv import ArxivProvider
from .agent.searcher import SearchAgent
from .recommender.engine import RecommendationEngine
from .db.sqlite import Database
from .subscription.tracker import SubscriptionTracker
from .routes import search, papers, recommend, subscriptions, settings, export, stats, chat


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown."""
    # Startup
    config = AgentConfig.load()
    app.state.config = config
    app.state.db = Database(config.db_path)
    await app.state.db.connect()
    app.state.llm = create_llm_client(config)
    app.state.provider = ArxivProvider()
    app.state.search_agent = SearchAgent(config, app.state.llm, app.state.provider, app.state.db)
    app.state.recommender = RecommendationEngine(config, app.state.db)
    app.state.tracker = SubscriptionTracker(app.state.db, app.state.provider)

    # Start subscription scheduler (background task)
    scheduler_task = asyncio.create_task(app.state.tracker.run_scheduler())

    yield

    # Shutdown
    scheduler_task.cancel()
    try:
        await scheduler_task
    except asyncio.CancelledError:
        pass
    await app.state.db.close()


app = FastAPI(
    title="PaperAgent",
    description="Academic paper search and recommendation agent",
    version="0.1.0",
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
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start
    # Log to stderr (won't interfere with SSE)
    print(f"[{response.status_code}] {request.method} {request.url.path} ({duration:.2f}s)", file=sys.stderr)
    return response


app.include_router(search.router, prefix="/api")
app.include_router(papers.router, prefix="/api")
app.include_router(recommend.router, prefix="/api")
app.include_router(subscriptions.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(export.router, prefix="/api")
app.include_router(stats.router, prefix="/api")
app.include_router(chat.router, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
