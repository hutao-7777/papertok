# PaperAgent — Implementation Plan

**Date**: 2026-07-17

## Global Architecture
- Backend: FastAPI + SQLite + ChromaDB + arxiv SDK
- Frontend: React 18 + TypeScript + Tailwind CSS 3 + Vite
- Deployment: Docker Compose

## Phase 0: Project Scaffolding
### Task 0.1: Root scaffold
- Create docker-compose.yml, .env.example, README.md
- Directory structure for backend/ and frontend/

### Task 0.2: Backend scaffold
- Create backend/ with FastAPI entry point, requirements.txt, Dockerfile
- Set up all module directories: llm/, sources/, agent/, recommender/, subscription/, export/, db/, routes/
- Create placeholder __init__.py files

### Task 0.3: Frontend scaffold
- Create frontend/ with Vite + React + TypeScript + Tailwind
- Set up directory structure, package.json, tsconfig, vite.config, tailwind.config
- Create theme tokens (CSS variables), globals.css with dark mode

## Phase 1: Backend Core
### Task 1.1: Config management
- AgentConfig dataclass with ~30 fields
- Load from .env → SQLite settings table → defaults
- Priority: UI > env > defaults

### Task 1.2: LLM abstraction layer
- LLMClient ABC with chat(), chat_stream(), last_response_info
- DeepSeekChatClient (openai-compatible /chat/completions)
- create_llm_client() factory
- Retry logic (429/5xx, max 3 retries, exponential backoff)
- Timeout handling (180s default)

### Task 1.3: arXiv source provider
- ArxivProvider with search(), retrieval_capabilities()
- arXiv API query syntax support (AND/OR/ANDNOT/ti:/au:/abs:/cat:)
- Throttle: >=3.1s between requests (async lock)
- Normalize responses to PaperRecord dataclass
- arXiv XML/ATOM response parsing

### Task 1.4: Search agent loop (6-step pipeline)
- Step 1: Intent analysis (LLM, t=0.2)
- Step 2: Query generation (LLM, t=0.3, arxiv-specific prompts)
- Step 3: Iterative broaden/narrow (max 5 iterations)
- Step 4: Multi-lane retrieval (RELEVANCE + RECENT)
- Step 5: Dedup + RRF fusion + truncation to top 50
- Step 6: AI quality scoring via DeepSeek (5/batch, concurrency 5)
- SSE event streaming for progress
- All prompts in Chinese (matching frontend language)

### Task 1.5: RRF fusion + quality scoring
- BLAKE2b local embedding (512-dim sparse, no external embedding required)
- BM25 text scoring (pure Python)
- Term coverage scoring
- RRF fusion: Σ(lane_weight / (60 + lane_rank)) + 0.35*bm25 + 0.35*cosine + 0.20*coverage
- Quality scoring: batched LLM calls with quality_score + reasoning + novelty + rigor + impact
- Graceful degradation: LLM fails → keep RRF order

## Phase 2: Backend Data + Routes
### Task 2.1: Database layer
- SQLite schema (7 tables: paper_cache, search_history, preference_events, user_profile, settings, subscription_configs, recommendation_log)
- ChromaDB wrapper (paper_embeddings 128-dim, user_interest 128-dim)
- Connection management, schema migration

### Task 2.2: Recommendation engine
- Signal collection (explicit: like/bookmark/dislike + implicit: view/pdf_click/search/export/scroll)
- User profile building (categories, keywords, quality_threshold, topic_vector)
- Hybrid strategy: cold_start (<10 interactions) → content(60%) + collaborative(30%) + explore(10%)
- Profile incremental update (EMA for categories, weighted blend for topic_vector)

### Task 2.3: Subscription + Export + Stats
- Subscription CRUD: keywords, categories, frequency (daily/weekly)
- Background task: check subscriptions daily at 07:00, fetch new papers
- Export: BibTeX, CSV, JSON formats, single + batch
- Stats: total searches, likes, bookmarks, cached papers

### Task 2.4: API routes
- POST /api/search (sync, non-streaming)
- POST /api/search/stream (SSE streaming)
- GET /api/papers/:arxiv_id (detail)
- POST /api/papers/:arxiv_id/preference (record event)
- GET /api/recommend + POST /api/recommend/refresh
- GET/POST/PUT/DELETE /api/subscriptions
- GET/PUT /api/settings + POST /api/settings/test-llm
- POST /api/export + GET /api/stats

## Phase 3: Frontend Pages + Components
### Task 3.1: Shared components + hooks
- Button, Modal, Toast, Spinner, EmptyState, ConfirmDialog, IconButton
- Hooks: useSSE, useDebounce, useInfiniteScroll, useIntersectionObserver
- API client (fetch wrapper), TypeScript types, constants, utils

### Task 3.2: Layout + search components
- TopBar (logo, nav, dark mode toggle)
- Layout shell
- HeroSearch (homepage centered search with ink-wash background)
- SearchBar (sticky top search for results page)
- SearchOptions (source selector, sort selector)

### Task 3.3: Paper components + quality components
- PaperCard, PaperList, PaperSkeleton
- QualitySeal (stamp-style circle), QualityBar, QualityDetail (4-dim)

### Task 3.4: Home page + Search results page
- Home: HeroSearch + RecommendFeed
- SearchResults: FilterSidebar + results list with SSE progress

### Task 3.5: Paper detail + Settings + Subscriptions
- PaperDetail: full paper view with quality analysis
- Settings: API key config + preferences + data management
- Subscriptions: CRUD list

### Task 3.6: Filter components
- FilterSidebar, YearFilter, CategoryFilter, QualityFilter

## Phase 4: Docker + Integration
### Task 4.1: Docker setup + final integration
- Backend Dockerfile (Python 3.11 slim, pip install, uvicorn)
- Frontend Dockerfile (multi-stage: build → nginx serve)
- docker-compose.yml (backend + frontend services, volumes for data)
- .env.example with all config keys
- Verify: docker-compose up works end-to-end

## Task Dependencies
```
Phase 0 (scaffold) ──► Phase 1 (backend core) ──► Phase 2 (backend routes)
                         │
                         └──► Phase 3 (frontend) ──────► Phase 4 (docker)
```

For parallel execution, split into two independent streams:
- **Stream A**: Backend (Phases 0.2 → 1.x → 2.x → 4.1)
- **Stream B**: Frontend (Phases 0.3 → 3.x)
