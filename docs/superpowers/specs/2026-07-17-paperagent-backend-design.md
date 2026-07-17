# PaperAgent — 后端设计文档

**Date**: 2026-07-17
**Status**: Review

---

## 1. 概述

PaperAgent 后端是一个基于 FastAPI 的学术论文检索与推荐引擎。核心职责：

- 接收自然语言查询，通过 LLM 驱动的 Agent 循环在 arXiv 上检索论文
- 调用 DeepSeek LLM 对论文进行含金量分析排序
- 基于用户行为 (显式+隐式) 构建画像并生成推荐
- 管理论文缓存、搜索历史、订阅追踪、文献导出
- 通过 REST API + SSE 流式事件推送给前端

### 技术栈

| 组件 | 技术 |
|------|------|
| Web 框架 | Python 3.11+ / FastAPI |
| 默认 LLM | DeepSeek (openai-compatible `/chat/completions`) |
| 业务数据库 | SQLite |
| 向量数据库 | ChromaDB |
| arXiv 接入 | `arxiv` Python SDK + HTTP API 直调 |
| 部署 | Docker Compose |

---

## 2. 目录结构

```
backend/
├── app/
│   ├── main.py                     # FastAPI 入口, 生命周期管理
│   ├── config.py                   # AgentConfig dataclass + 加载逻辑
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── base.py                 # LLMClient ABC
│   │   ├── deepseek.py             # DeepSeekChatClient
│   │   └── factory.py              # create_llm_client(config) → LLMClient
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── arxiv.py                # ArxivProvider (search + 规范化)
│   │   └── normalizer.py           # PaperRecord 统一数据模型
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── searcher.py             # PaperSearchAgent — 6-step pipeline
│   │   ├── prompts.py              # DeepSeek 专用 system prompts (中英双语)
│   │   └── ranking.py              # RRF 融合 + LLM 含金量评分
│   ├── recommender/
│   │   ├── __init__.py
│   │   ├── signals.py              # 显式+隐式信号采集
│   │   ├── profile.py              # 用户画像构建与更新
│   │   └── engine.py               # 混合推荐策略
│   ├── subscription/
│   │   ├── __init__.py
│   │   └── tracker.py              # 关键词订阅 + 定时抓取调度
│   ├── export/
│   │   └── __init__.py             # BibTeX / CSV / JSON 导出
│   ├── db/
│   │   ├── __init__.py
│   │   ├── sqlite.py               # SQLite 连接管理, schema, 迁移
│   │   └── chroma.py               # ChromaDB 封装 (embedding 生成+检索)
│   └── routes/
│       ├── __init__.py
│       ├── search.py               # /api/search, /api/search/stream
│       ├── recommend.py            # /api/recommend, /api/recommend/refresh
│       ├── papers.py               # /api/papers/:id, /api/papers/:id/preference
│       ├── settings.py             # /api/settings, /api/settings/test-llm
│       ├── subscriptions.py        # /api/subscriptions CRUD
│       ├── export.py               # /api/export
│       └── stats.py                # /api/stats
├── tests/
│   ├── test_llm.py
│   ├── test_arxiv.py
│   ├── test_agent.py
│   ├── test_ranking.py
│   ├── test_recommender.py
│   └── test_api.py
├── requirements.txt
└── Dockerfile
```

---

## 3. LLM 抽象层

### 3.1 接口设计

```python
from abc import ABC, abstractmethod
from typing import AsyncIterator

class LLMClient(ABC):
    """LLM 客户端抽象基类，所有 LLM 实现遵循此接口。"""

    @abstractmethod
    async def chat(
        self, messages: list[dict], temperature: float = 0.3
    ) -> str:
        """发送消息，返回响应文本。失败抛出 LLMError。"""
        ...

    @abstractmethod
    async def chat_stream(
        self, messages: list[dict], temperature: float = 0.3
    ) -> AsyncIterator[str]:
        """流式返回响应文本。"""
        ...

    @property
    @abstractmethod
    def last_response_info(self) -> dict:
        """最近一次请求的元信息 (status, elapsed_ms, model, attempts)。"""
        ...

class LLMError(Exception):
    """LLM 调用错误，包含友好中文消息。"""
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code
```

### 3.2 DeepSeek 实现

```python
class DeepSeekChatClient(LLMClient):
    """DeepSeek API 客户端 — 标准 OpenAI-compatible /chat/completions 协议。"""

    def __init__(self, config: AgentConfig):
        self.api_key = config.llm_api_key
        self.model = config.llm_model        # 默认 "deepseek-chat"
        self.base_url = config.llm_base_url  # 默认 "https://api.deepseek.com/v1"
        self.timeout = config.llm_timeout_seconds   # 默认 180s
        self.max_retries = config.llm_max_retries   # 默认 3

    async def chat(self, messages, temperature=0.3) -> str:
        url = f"{self.base_url}/chat/completions"
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = await http_post(url, json=body,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=self.timeout)
                if resp.status in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    await asyncio.sleep(2 ** attempt)  # 指数退避
                    continue
                if resp.status >= 400:
                    raise LLMError(f"DeepSeek API 错误 ({resp.status})", resp.status)
                return resp.json()["choices"][0]["message"]["content"]
            except asyncio.TimeoutError:
                if attempt < self.max_retries:
                    continue
                raise LLMError("DeepSeek 服务响应超时，请稍后重试")
        raise LLMError("DeepSeek 服务暂时不可用，请检查网络或稍后重试")
```

### 3.3 工厂函数 + 配置来源

```python
def create_llm_client(config: AgentConfig) -> LLMClient:
    providers = {
        "deepseek": DeepSeekChatClient,
        "openai": OpenAICompatibleClient,
        "anthropic": AnthropicClient,
        "custom": OpenAICompatibleClient,
    }
    cls = providers.get(config.llm_provider, OpenAICompatibleClient)
    return cls(config)
```

**配置优先级** (从高到低):

1. UI 设定值 (存入 SQLite `settings` 表，启动时读取)
2. 环境变量: `DEEPSEEK_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL`
3. 内置默认值: model=`deepseek-chat`, base_url=`https://api.deepseek.com/v1`

---

## 4. arXiv 数据源

### 4.1 Provider 接口

```python
class ArxivProvider:
    BASE_URL = "http://export.arxiv.org/api/query"

    def retrieval_capabilities(self) -> ProviderRetrievalCapabilities:
        return ProviderRetrievalCapabilities(
            source="arxiv",
            lanes=("relevance", "recent"),
            max_lane_limit=100,
        )

    async def search(
        self, query: str, limit: int = 50, page: int = 0,
        lane: str = "relevance"
    ) -> ProviderSearchResult:
        """执行 arxiv API 查询，返回规范化结果。"""
        ...

    async def _throttle(self):
        """arXiv 要求两次请求间隔 ≥ 3.1 秒，类级异步锁保护。"""
        async with self._throttle_lock:
            elapsed = time.time() - self._last_request_time
            if elapsed < 3.1:
                await asyncio.sleep(3.1 - elapsed)
            self._last_request_time = time.time()
```

### 4.2 arXiv 查询语法 (LLM 生成)

| 功能 | 语法 | 示例 |
|------|------|------|
| 布尔与 | `AND` | `transformer AND vision` |
| 布尔或 | `OR` | `segmentation OR detection` |
| 布尔非 | `ANDNOT` | `ANDNOT "language model"` |
| 标题限定 | `ti:` | `ti:"diffusion model"` |
| 作者限定 | `au:` | `au:hinton` |
| 摘要限定 | `abs:` | `abs:transformer` |
| 分类限定 | `cat:` | `cat:cs.CV` |
| 精确短语 | `"..."` | `"dense prediction"` |
| 组合 | — | `ti:"transformer" AND cat:cs.CV ANDNOT "language model"` |

### 4.3 数据规范化 → PaperRecord

```python
@dataclass
class PaperRecord:
    uid: str                  # "arxiv:2301.12345v2"
    arxiv_id: str             # "2301.12345"
    title: str
    authors: list[dict]       # [{"name": "...", "affiliation": "..."}]
    abstract: str
    year: int | None
    primary_category: str     # "cs.CV"
    categories: list[str]     # ["cs.CV", "cs.AI", "cs.LG"]
    doi: str
    pdf_url: str              # "http://arxiv.org/pdf/2301.12345"
    published: str            # ISO date
    updated: str
    comment: str              # 作者备注 (页数、会议等)
    journal_ref: str
    raw: dict                 # 原始 API 响应保留

@dataclass
class ProviderSearchResult:
    metadata: SearchMetadata  # total, page, limit
    hits: list[PaperRecord]

@dataclass
class SearchMetadata:
    total: int
    page: int
    limit: int

@dataclass(frozen=True)
class ProviderRetrievalCapabilities:
    source: str
    lanes: tuple[str, ...]
    max_lane_limit: int
```

---

## 5. 搜索 Agent 循环

### 5.1 6-Step Pipeline

```
用户问题 ──────────────────────────────────────────► 排序结果 + SSE 事件
    │                                                       ▲
    ├─ Step 1. 意图分析 (LLM, t=0.2)                         │
    ├─ Step 2. 查询生成 (LLM, t=0.3)                         │
    ├─ Step 3. 迭代优化 (LLM + arXiv API, max 5 iters)       │
    ├─ Step 4. 多路检索 (RELEVANCE + RECENT, 各 ≤100)        │
    ├─ Step 5. 去重 + RRF 融合 → 截断 top 50                 │
    └─ Step 6. AI 含金量评分 (DeepSeek, t=0.1) ─────────────┘
```

### 5.2 Step 1: 意图分析

```python
async def _analyze_intent(self, question: str) -> str:
    """LLM 分析研究问题，提取核心概念和边界。"""
    messages = [
        {"role": "system", "content": SYSTEM_INTENT_ANALYSIS},
        {"role": "user", "content": question},
    ]
    return await self.llm.chat(messages, temperature=0.2)

# System prompt 要求返回 JSON:
# {"intent": "一句话", "concepts": ["key", "terms"], "boundaries": "排除什么"}
```

### 5.3 Step 2: 查询生成

```python
async def _generate_query(self, question: str, intent: str) -> str:
    """LLM 生成 arXiv 专用 search_query 语法。"""
    messages = [
        {"role": "system", "content": SYSTEM_ARXIV_QUERY_GENERATION},
        {"role": "user", "content": f"问题: {question}\n意图分析: {intent}"},
    ]
    raw = await self.llm.chat(messages, temperature=0.3)
    return self._validate_and_extract_query(raw)  # 从 JSON 提取 query 字段
```

### 5.4 Step 3: 迭代优化

```python
async def _iterative_search(self, question: str, intent: str) -> tuple[str, int, list]:
    """核心控制循环: broaden / narrow / accept。"""
    query = await self._generate_query(question, intent)
    history = []

    for i in range(self.config.max_iterations):
        result = await self.provider.search(query)
        total = result.metadata.total
        history.append({"iteration": i+1, "query": query, "total": total})

        # 决策树
        if self.config.target_min <= total <= self.config.target_max:
            break  # 命中目标范围
        elif total == 0:
            query = await self._broaden_query(question, query, "0 results")  # LLM
        elif total < self.config.target_min and i < self.config.max_iterations - 1:
            query = await self._broaden_query(question, query, f"只有 {total} 篇")
        elif total > self.config.target_max and i < self.config.max_iterations - 1:
            query = await self._narrow_query(question, query, f"共 {total} 篇，太多")
        else:
            break  # 达到迭代上限

    return query, total, history
```

**Broaden 策略**: 删 AND 子句、加 OR 同义词、去年份/分类限制、用更泛化术语
**Narrow 策略**: 加 `ti:` 限定核心概念、加年份范围、加 `cat:` 分类、加 AND 精确词

### 5.5 Step 4-5: 多路检索 + RRF 融合

```python
# 多路检索
async def _multi_lane_retrieve(self, query: str) -> dict[str, list[PaperRecord]]:
    tasks = {
        "relevance": self.provider.search(query, limit=100, lane="relevance"),
        "recent":    self.provider.search(query, limit=100, lane="recent"),
    }
    results = await asyncio.gather(*tasks.values())
    return dict(zip(tasks.keys(), [r.hits for r in results]))

# RRF 融合
def fuse_candidates_rrf(
    query: str,
    lane_docs: dict[str, list[PaperRecord]],
    pool_max: int = 3000,
    rrf_k: int = 60,
) -> list[tuple[PaperRecord, float]]:
    """
    多路融合:
      rrf_score = Σ(lane_weight / (rrf_k + lane_rank))
      final = rrf_score
              + 0.35 * bm25_normalized
              + 0.35 * local_cosine  (BLAKE2b hash)
              + 0.20 * term_coverage
    """
    # 1. 去重 (arxiv_id > DOI > normalized_title)
    # 2. 每路 lane_rank (1-indexed)
    # 3. BM25 文本相关性 (纯 Python 实现)
    # 4. BLAKE2b 本地 embedding (512-dim sparse)
    # 5. Term coverage (query 词元在文档中的覆盖率)
    # 6. 加权求和 → 排序 → 截断
```

### 5.6 Step 6: AI 含金量评分

```python
async def _quality_scoring(
    self, question: str, candidates: list[PaperRecord]
) -> list[dict]:
    """
    DeepSeek 批量评分 top 50 篇论文:
      - 每批 5 篇, 并发 5
      - 温度 0.1 (追求一致性)
      - 超时 60s/批
      - 降级: 全部失败 → 保持 RRF 排序, quality_score=None
    """
    batches = [candidates[i:i+5] for i in range(0, len(candidates), 5)]
    scores = []

    sem = asyncio.Semaphore(self.config.quality_concurrency)

    async def score_batch(batch: list[PaperRecord], idx: int):
        async with sem:
            try:
                result = await asyncio.wait_for(
                    self._rank_batch(question, batch),
                    timeout=self.config.quality_timeout_seconds,
                )
                scores.extend(result)
            except asyncio.TimeoutError:
                emit_log(f"批次 {idx+1} 评分超时，跳过")
            except Exception as e:
                emit_log(f"批次 {idx+1} 评分失败: {e}")

    await asyncio.gather(*[score_batch(b, i) for i, b in enumerate(batches)])
    return scores
```

**评分 Schema**:

```json
[
  {
    "arxiv_id": "2301.12345",
    "quality_score": 8,        // 1-10 综合含金量
    "reasoning": "新颖的视角，实验扎实，但数据集偏小",
    "novelty": 9,              // 创新性 1-10
    "rigor": 7,                // 方法严谨度 1-10
    "impact": 8                // 学术影响力 1-10
  }
]
```

**评分指南** (注入 prompt):
- 9-10: 直接回答核心问题，方法创新，证据充分
- 7-8:  强相关，覆盖主要方面，有一定创新
- 5-6:  相关但边缘，无重大创新
- 3-4:  仅浅层关联
- 1-2:  无关

### 5.7 SSE 事件流

```
event: stage   data: {"stage":"intent","status":"complete"}
event: stage   data: {"stage":"query","status":"complete","query":"..."}
event: log     data: {"message":"搜索中... (第1次)"}
event: log     data: {"message":"结果偏多 (203), 缩小范围中..."}
event: log     data: {"message":"搜索完成, 87篇"}
event: stage   data: {"stage":"ranking","status":"processing","current":1,"total":10}
event: log     data: {"message":"AI 分析含金量中..."}
event: stage   data: {"stage":"ranking","status":"complete"}
event: result  data: {"ranked":[...],"total":87,"iterations":2,"query":"..."}
```

---

## 6. 推荐引擎

### 6.1 信号定义

| 类型 | 事件 | value | 衰减 |
|------|------|-------|------|
| 显式 | `like` | +1.0 | 无 |
| 显式 | `bookmark` | +0.8 | 无 |
| 显式 | `dislike` | -0.5 | 无 |
| 显式 | `set_interest` | +0.6 | 无 |
| 隐式 | `view` (duration >= 30s) | +0.4 | 7天半衰 |
| 隐式 | `click_pdf` | +0.5 | 14天半衰 |
| 隐式 | `search` (关键词匹配) | +0.3 | 30天半衰 |
| 隐式 | `export` | +0.6 | 无 |
| 隐式 | `scroll_visible` (>= 3s) | +0.1 | 7天半衰 |

### 6.2 用户画像

```python
@dataclass
class UserProfile:
    top_categories: dict[str, float]    # {"cs.CV": 0.8, "cs.AI": 0.6}
    top_keywords: list[str]             # ["diffusion", "transformer"]
    quality_threshold: float            # 6.0 — 低于此的不推荐
    preferred_years: list[int]          # [2023, 2024, 2025]
    topic_vector: list[float]           # 128-dim, 加权平均
    total_interactions: int
```

### 6.3 混合推荐策略

```python
class RecommendationEngine:
    async def recommend(self, profile: UserProfile, limit: int = 20) -> list[Recommendation]:
        if profile.total_interactions < 10:
            return await self._cold_start(limit)      # 领域热门 + 最新

        # 按比例混合
        content_n      = int(limit * 0.6)   # 60% 内容推荐
        collaborative_n = int(limit * 0.3)   # 30% 协同过滤
        explore_n      = limit - content_n - collaborative_n  # 10% 探索

        content       = await self._content_recommend(profile, content_n)
        collaborative = await self._collaborative_filter(profile, collaborative_n)
        explore       = await self._explore_diverse(profile, explore_n)

        return self._interleave(content, collaborative, explore)
```

**冷启动**: 抓各 arxiv 分类近期高引用论文 + 最新论文
**内容推荐**: 用 ChromaDB `user_interest` 向量检索相似论文
**协同过滤**: 基于 "点过赞的人也看了" 的分类+关键词共现
**探索发现**: 随机采样优质论文 (quality_score >= 7 且不在用户历史中)

### 6.4 画像更新

```python
async def update_profile(self, event: PreferenceEvent, profile: UserProfile):
    """增量更新用户画像。"""
    paper = await self._get_paper(event.arxiv_id)

    # 分类权重更新 (指数移动平均)
    alpha = 0.1
    for cat in paper.categories:
        profile.top_categories[cat] = (1 - alpha) * profile.top_categories.get(cat, 0.0) + alpha * event.value

    # topic_vector 加权更新
    doc_vec = await self._get_embedding(paper)
    weight = event.value * self._time_decay(event.created_at)
    profile.topic_vector = self._weighted_blend(profile.topic_vector, doc_vec, weight)

    profile.total_interactions += 1
```

---

## 7. 论文缓存

```
paper_cache 表 (SQLite)

缓存逻辑:
  Step 1. 搜索 → 查 paper_cache WHERE arxiv_id IN (...)
  Step 2. 命中且有 AI 评分 (90天内) → 直接返回
  Step 3. 命中无评分 → 跳过 AI 评分成本
  Step 4. 未命中 → arxiv API + 规范化 → INSERT
  Step 5. 搜索结果排序后 → AI 评分 top 50 → UPDATE quality_* 字段

缓存策略:
  - 不主动失效 (arxiv 论文元数据不变)
  - AI 评分保留 90 天 (quality_timestamp 控制)
  - 空间上限 10,000 条 → 超出删 created_at 最旧的
```

---

## 8. 订阅与定时调度

```
subscription_configs 表: keywords (JSON), categories (JSON), frequency, last_run, enabled

定时逻辑 (backend 启动时注册):
  - asyncio.create_task() 后台循环
  - 每日 07:00 检查所有 enabled 订阅
  - 对每个订阅: 用 keywords 生成 arxiv 查询 → 筛选 published >= last_run 的论文
  - 新论文 → 写入 paper_cache → 次日首页推荐流展示

通知方式:
  - 首页推荐区 "自上次浏览后有 X 篇新论文" 标记
  - (不做 push/email — 单用户 Web 应用)
```

---

## 9. 导出

| 格式 | 字段 |
|------|------|
| **BibTeX** | `@article{arxiv:2301.12345, title={...}, author={...}, year={...}, ...}` |
| **CSV** | `title, authors, year, category, arxiv_id, url, quality_score` |
| **JSON** | 完整 `PaperRecord` 转 JSON |

支持单篇 (`POST /api/export {"ids":["2301.12345"],"format":"bibtex"}`) 和批量导出。

---

## 10. 数据库 Schema

### 10.1 SQLite

```sql
CREATE TABLE paper_cache (
    arxiv_id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    authors_json TEXT NOT NULL DEFAULT '[]',
    abstract TEXT NOT NULL DEFAULT '',
    year INTEGER,
    primary_category TEXT NOT NULL DEFAULT '',
    categories_json TEXT NOT NULL DEFAULT '[]',
    doi TEXT DEFAULT '',
    pdf_url TEXT DEFAULT '',
    published TEXT DEFAULT '',
    updated TEXT DEFAULT '',
    comment TEXT DEFAULT '',
    journal_ref TEXT DEFAULT '',
    quality_score REAL,
    quality_reasoning TEXT DEFAULT '',
    quality_novelty REAL,
    quality_rigor REAL,
    quality_impact REAL,
    quality_timestamp TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'arxiv',
    final_query TEXT NOT NULL DEFAULT '',
    total INTEGER NOT NULL DEFAULT 0,
    iterations INTEGER NOT NULL DEFAULT 0,
    ranked_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE preference_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arxiv_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    value REAL NOT NULL DEFAULT 0.0,
    duration_ms INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (arxiv_id) REFERENCES paper_cache(arxiv_id)
);

CREATE TABLE user_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    top_categories_json TEXT NOT NULL DEFAULT '{}',
    top_keywords_json TEXT NOT NULL DEFAULT '[]',
    quality_threshold REAL NOT NULL DEFAULT 5.0,
    preferred_years_json TEXT NOT NULL DEFAULT '[]',
    topic_vector_json TEXT NOT NULL DEFAULT '[]',
    total_interactions INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE subscription_configs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    categories_json TEXT NOT NULL DEFAULT '[]',
    frequency TEXT NOT NULL DEFAULT 'daily',
    last_run TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE recommendation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arxiv_id TEXT NOT NULL,
    strategy TEXT NOT NULL,
    score REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (arxiv_id) REFERENCES paper_cache(arxiv_id)
);

CREATE INDEX idx_paper_cache_category ON paper_cache(primary_category);
CREATE INDEX idx_paper_cache_year ON paper_cache(year);
CREATE INDEX idx_preference_events_arxiv ON preference_events(arxiv_id);
CREATE INDEX idx_preference_events_type ON preference_events(event_type);
CREATE INDEX idx_recommendation_log_arxiv ON recommendation_log(arxiv_id);
CREATE INDEX idx_recommendation_log_created ON recommendation_log(created_at);
```

### 10.2 ChromaDB

```
collection: paper_embeddings  (128-dim)
  - 来源: 论文标题 + 摘要 → embedding model → 128-dim
  - metadata: {arxiv_id, year, primary_category}
  - 用途: 语义搜索 (query embedding → ANN 检索)

collection: user_interest  (128-dim)
  - 来源: 用户交互论文向量的加权平均
  - 用途: 内容推荐 (user_vec → ANN 检索最相似论文)
```

---

## 11. API 设计

| Method | Path | 请求体 | 响应 |
|--------|------|--------|------|
| `POST` | `/api/search` | `{question, source?}` | `{ranked, total, ...}` |
| `POST` | `/api/search/stream` | `{question, source?}` | `text/event-stream` |
| `GET` | `/api/papers/:arxiv_id` | — | `{paper, quality_detail}` |
| `POST` | `/api/papers/:arxiv_id/preference` | `{event_type, value?, duration_ms?}` | `{ok: true}` |
| `GET` | `/api/recommend` | `?limit=20` | `{recommendations, updated_at}` |
| `POST` | `/api/recommend/refresh` | — | `{recommendations}` |
| `GET` | `/api/subscriptions` | — | `[Subscription]` |
| `POST` | `/api/subscriptions` | `{keywords, categories, frequency}` | `{id}` |
| `PUT` | `/api/subscriptions/:id` | `{...}` | `{ok: true}` |
| `DELETE` | `/api/subscriptions/:id` | — | `{ok: true}` |
| `GET` | `/api/settings` | — | `{llm_provider, llm_model, ...}` |
| `PUT` | `/api/settings` | `{key: value, ...}` | `{ok: true}` |
| `POST` | `/api/settings/test-llm` | `{api_key?, model?}` | `{ok, model, elapsed_ms}` |
| `POST` | `/api/export` | `{ids[], format}` | `text/plain` 或 `application/json` |
| `GET` | `/api/stats` | — | `{total_searches, total_likes, ...}` |

---

## 12. 配置管理

```python
@dataclass
class AgentConfig:
    # ── LLM ──
    llm_provider: str = "deepseek"
    llm_model: str = "deepseek-chat"
    llm_api_key: str = ""               # ★ 用户 UI 填入
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_timeout_seconds: int = 180
    llm_max_retries: int = 3

    # ── Search ──
    target_min: int = 20
    target_max: int = 200
    max_iterations: int = 5
    retrieval_lane_limit: int = 100

    # ── Quality Scoring ──
    quality_scoring_enabled: bool = True
    quality_top_n: int = 50
    quality_batch_size: int = 5
    quality_concurrency: int = 5
    quality_timeout_seconds: int = 60

    # ── Recommendation ──
    recommend_cold_start_count: int = 10
    recommend_daily_count: int = 20

    # ── Cache ──
    paper_cache_max: int = 10_000
    quality_cache_days: int = 90

    # ── DB ──
    db_path: str = "./data/paperagent.db"
    chroma_path: str = "./data/chroma"

    @classmethod
    def load(cls) -> "AgentConfig":
        """从 .env → settings 表 → 默认值 加载配置。"""
```

---

## 13. 非功能需求

### 13.1 性能
- 搜索首结果 ≤ 15s (含 AI 评分 50 篇)
- 论文详情 ≤ 500ms
- arXiv 节流 ≥ 3.1s/request
- LLM 调用均带超时

### 13.2 安全
- API Key 不入日志、不入 SSE 事件
- SQLite 文件权限 600
- `.env` 不提交 git
- Settings 表中 API key 不随 `/api/settings` GET 完整返回 (仅返回 `has_api_key: true/false`)

### 13.3 鲁棒性
- DeepSeek 超时/错误 → 回退到 RRF 排序 (无 AI 评分)
- arXiv 429 → 指数退避
- ChromaDB 不可用 → 语义搜索降级为 SQLite LIKE
- 所有外部调用均带重试和降级

### 13.4 可测试性
- 核心模块 (llm/sources/agent/ranking/recommender) 零 FastAPI 依赖
- LLMClient 可 mock 进行单元测试
- arXiv 响应可录制回放 (VCR 模式)

---

## 14. 测试

| 层 | 范围 | 工具 |
|----|------|------|
| 单元 | Agent 循环、RRF 融合、推荐算法、信号处理 | pytest |
| 集成 | FastAPI 路由 + SQLite + mock LLM | pytest + httpx |
| 合约 | API 响应 Schema 验证 | hypothesis + jsonschema |
