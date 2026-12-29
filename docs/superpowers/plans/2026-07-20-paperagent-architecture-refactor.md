# PaperAgent 架构重构实施计划（v0.2.0）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 按 `docs/superpowers/specs/2026-07-20-paperagent-architecture-refactor-design.md` 把 PaperAgent 后端重构为 `api → services → domain` + `infra` 四层，默认搜索走完整 Agent 流水线，修复评分缓存丢失与推荐冷启动，删除 ChromaDB。

**Architecture:** 新代码全部放在 `backend/app/{api,services,domain,infra}/`，旧模块（`agent/llm/db/sources/routes/recommender/export/subscription`）在 Task 14 统一删除。所有新模块不 import 旧模块（除 `config`/`events`/`errors`）。事件通过显式 `emit` 回调传递（无实例状态）。DB 表结构不变，新增 `schema_migrations` 表。

**Tech Stack:** Python 3.11+ / FastAPI / aiosqlite / httpx / pytest + pytest-asyncio；前端 React 19 / TypeScript / Vite（仅微调）。

## Global Constraints

- 技术栈不变：FastAPI + SQLite + React；不引入新第三方依赖。
- 所有 `/api/*` 路径保持兼容；`/api/search/ai*` 保留为兼容别名。
- SSE 事件格式：`event: <type>\ndata: <json with "type" key>\n\n`，类型集合 `stage` / `log` / `result` / `error`；`result` 载荷含 `{ranked, total, iterations, query}`。
- 推荐条目结构保持 `{paper, reason, strategy, score}`；论文对象字段名保持（`arxiv_id`、`quality_score`、`quality_reasoning`、`quality_novelty`、`quality_rigor`、`quality_impact`、`quality_timestamp`）。
- 现有 SQLite 表名/列名不变；旧库数据必须保留；元数据写入（`save_metadata`）永不写 `quality_*` 列，`update_quality_scores` 是唯一写评分入口。
- 默认值：`max_iterations=5`、`target_min=20`、`target_max=200`、`retrieval_lane_limit=100`、`quality_top_n=50`、`quality_batch_size=25`、`quality_concurrency=3`、`quality_cache_days=90`、`paper_cache_max=10000`。
- 依赖清理：`requirements.txt` 删除 `chromadb` 与 `arxiv`。
- 所有 service 无实例可变状态；处理器事件通过参数 `emit: Emitter` 传递。
- 测试命令：`cd backend && python -m pytest tests -q`（各任务内用 `python -m pytest <path> -v`）。
- 每个 Task 完成后提交一次 git commit。

---

### Task 1: 依赖清理 + config / events / errors

**Files:**
- Modify: `backend/requirements.txt`
- Modify: `backend/app/config.py`（整体替换）
- Create: `backend/app/events.py`
- Create: `backend/app/errors.py`
- Modify: `backend/tests/test_config.py`（整体替换）

**Interfaces:**
- Produces: `AgentConfig.load(db_path=None, *, _env=None) -> AgentConfig`（字段同现有，去掉 `chroma_path`，`max_iterations` 默认 5，`db_path` 解析为绝对路径）；`events.Emitter = Callable[[dict], Awaitable[None]]`、`events.noop_emit(event) -> None`、`events.stage_event(stage, status, **extra) -> dict`、`events.log_event(message) -> dict`；`errors.{AppError, NotFoundError, InvalidInputError, ProviderError}`。

- [ ] **Step 1: 更新 requirements.txt**

`backend/requirements.txt` 全部内容替换为：

```text
# Runtime dependencies (versions pinned to the verified local dev env).
fastapi==0.139.2
uvicorn[standard]==0.51.0
pydantic==2.12.5
httpx==0.28.1
python-dotenv==1.2.2
aiosqlite==0.22.1
```

- [ ] **Step 2: 写失败的 config 测试**

`backend/tests/test_config.py` 全部内容替换为：

```python
"""Tests for AgentConfig loading."""

import sqlite3
from pathlib import Path

from app.config import AgentConfig, _base_dir, _default_db_path


def test_defaults():
    cfg = AgentConfig.load(_env={})
    assert cfg.max_iterations == 5
    assert cfg.target_min == 20
    assert cfg.target_max == 200
    assert cfg.llm_model


def test_env_overrides_defaults():
    cfg = AgentConfig.load(_env={"TARGET_MIN": "5", "MAX_ITERATIONS": "3", "LLM_MODEL": "m1"})
    assert cfg.target_min == 5
    assert cfg.max_iterations == 3
    assert cfg.llm_model == "m1"


def test_bool_conversion():
    cfg = AgentConfig.load(_env={"QUALITY_SCORING_ENABLED": "false"})
    assert cfg.quality_scoring_enabled is False


def test_default_db_path_is_absolute():
    cfg = AgentConfig.load(_env={})
    assert Path(cfg.db_path).is_absolute()
    assert cfg.db_path.endswith("data/paperagent.db") or cfg.db_path.endswith("data\\paperagent.db")
    assert str(_base_dir() / "data" / "paperagent.db") == _default_db_path()


def test_relative_db_path_resolved_against_base_dir():
    cfg = AgentConfig.load(_env={"DB_PATH": "./data/x.db"})
    assert Path(cfg.db_path).is_absolute()
    assert cfg.db_path.endswith("x.db")


def test_sqlite_settings_overlay(tmp_path):
    db = tmp_path / "t.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('target_min', '7')")
        conn.execute("INSERT INTO settings VALUES ('max_iterations', '2')")
    cfg = AgentConfig.load(db_path=str(db), _env={})
    assert cfg.target_min == 7
    assert cfg.max_iterations == 2


def test_env_beats_sqlite(tmp_path):
    db = tmp_path / "t.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('target_min', '7')")
    cfg = AgentConfig.load(db_path=str(db), _env={"TARGET_MIN": "9"})
    assert cfg.target_min == 9
```

- [ ] **Step 3: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/test_config.py -v`
Expected: FAIL（`ImportError: cannot import name '_base_dir'` 等）

- [ ] **Step 4: 实现 config.py / events.py / errors.py**

`backend/app/config.py` 全部内容替换为：

```python
"""AgentConfig — configuration management with multi-source loading.

Priority: environment variables > SQLite settings table > built-in defaults.
"""

import os
import sqlite3
from dataclasses import MISSING, dataclass, fields
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

# Load .env (if present) into the process environment before anything reads
# os.environ. Existing environment variables always take precedence.
load_dotenv()


def _base_dir() -> Path:
    """Project base directory used to resolve relative data paths.

    In the repo checkout (``docker-compose.yml`` sits next to ``backend/``) the
    repo root wins; inside the Docker image (``/app``) the backend directory is
    used instead.
    """
    backend_dir = Path(__file__).resolve().parents[1]
    repo_root = backend_dir.parent
    if (repo_root / "docker-compose.yml").exists():
        return repo_root
    return backend_dir


def _default_db_path() -> str:
    return str(_base_dir() / "data" / "paperagent.db")


_ENV_VAR_MAP: dict[str, str] = {
    "DEEPSEEK_API_KEY": "llm_api_key",
    "LLM_MODEL": "llm_model",
    "LLM_BASE_URL": "llm_base_url",
    "LLM_TIMEOUT_SECONDS": "llm_timeout_seconds",
    "LLM_MAX_RETRIES": "llm_max_retries",
    "TARGET_MIN": "target_min",
    "TARGET_MAX": "target_max",
    "MAX_ITERATIONS": "max_iterations",
    "RETRIEVAL_LANE_LIMIT": "retrieval_lane_limit",
    "QUALITY_SCORING_ENABLED": "quality_scoring_enabled",
    "QUALITY_TOP_N": "quality_top_n",
    "QUALITY_BATCH_SIZE": "quality_batch_size",
    "QUALITY_CONCURRENCY": "quality_concurrency",
    "QUALITY_TIMEOUT_SECONDS": "quality_timeout_seconds",
    "RECOMMEND_COLD_START_COUNT": "recommend_cold_start_count",
    "RECOMMEND_DAILY_COUNT": "recommend_daily_count",
    "PAPER_CACHE_MAX": "paper_cache_max",
    "QUALITY_CACHE_DAYS": "quality_cache_days",
    "DB_PATH": "db_path",
}


@dataclass
class AgentConfig:
    """Runtime configuration for the PaperAgent backend."""

    # ── LLM ──────────────────────────────────────────────────────────────
    llm_provider: str = "deepseek"
    llm_model: str = "deepseek-v4-flash"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_timeout_seconds: int = 180
    llm_max_retries: int = 3

    # ── Search ───────────────────────────────────────────────────────────
    target_min: int = 20
    target_max: int = 200
    max_iterations: int = 5
    retrieval_lane_limit: int = 100

    # ── Quality Scoring ──────────────────────────────────────────────────
    quality_scoring_enabled: bool = True
    quality_top_n: int = 50
    quality_batch_size: int = 25
    quality_concurrency: int = 3
    quality_timeout_seconds: int = 180

    # ── Recommendation ───────────────────────────────────────────────────
    recommend_cold_start_count: int = 10
    recommend_daily_count: int = 20

    # ── Cache ────────────────────────────────────────────────────────────
    paper_cache_max: int = 10_000
    quality_cache_days: int = 90

    # ── DB ───────────────────────────────────────────────────────────────
    db_path: str = ""  # resolved in load(); empty → default data dir

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @classmethod
    def _field_types(cls) -> dict[str, type]:
        return {f.name: f.type for f in fields(cls)}

    @classmethod
    def _convert_value(cls, key: str, raw: str) -> Any:
        typ = cls._field_types().get(key, str)
        if typ is bool:
            return raw.lower() in ("true", "1", "yes")
        if typ is int:
            return int(raw)
        return raw

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, db_path: Optional[str] = None, *, _env: Optional[dict] = None) -> "AgentConfig":
        """Load configuration from environment → SQLite → defaults."""
        kwargs: dict[str, Any] = {
            f.name: f.default for f in fields(cls) if f.default is not MISSING
        }

        # 1. SQLite settings overlay (if reachable)
        sqlite_path = db_path or _default_db_path()
        try:
            with sqlite3.connect(sqlite_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT key, value FROM settings").fetchall()
            for row in rows:
                key = row["key"]
                if key in kwargs:
                    kwargs[key] = cls._convert_value(key, row["value"])
        except (sqlite3.Error, OSError):
            pass

        # 2. Environment overlay (highest priority)
        env_source = _env if _env is not None else os.environ
        field_to_env: dict[str, list[str]] = {}
        for env_name, field_name in _ENV_VAR_MAP.items():
            field_to_env.setdefault(field_name, []).append(env_name)
        for field_name in kwargs:
            env_upper = field_name.upper()
            if env_upper not in _ENV_VAR_MAP:
                field_to_env.setdefault(field_name, []).append(env_upper)
        for field_name, env_names in field_to_env.items():
            for env_name in env_names:
                raw = env_source.get(env_name)
                if raw is not None and raw != "":
                    kwargs[field_name] = cls._convert_value(field_name, raw)
                    break

        # 3. Resolve db_path (explicit arg wins; relative paths → base dir)
        if db_path:
            kwargs["db_path"] = db_path
        raw_path = str(kwargs.get("db_path") or "")
        if not raw_path:
            kwargs["db_path"] = _default_db_path()
        elif not Path(raw_path).is_absolute():
            kwargs["db_path"] = str((_base_dir() / raw_path).resolve())

        return cls(**kwargs)
```

`backend/app/events.py`:

```python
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
```

`backend/app/errors.py`:

```python
"""Application-level exceptions mapped to HTTP responses in main.py."""

from __future__ import annotations


class AppError(Exception):
    status_code: int = 500

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    status_code = 404


class InvalidInputError(AppError):
    status_code = 400


class ProviderError(AppError):
    status_code = 502
```

- [ ] **Step 5: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/test_config.py -v`
Expected: 7 passed

- [ ] **Step 6: Commit**

```bash
git add backend/requirements.txt backend/app/config.py backend/app/events.py backend/app/errors.py backend/tests/test_config.py
git commit -m "refactor: clean deps, add events/errors, fix config defaults and db path"
```

---

### Task 2: domain — models / prompts / query

**Files:**
- Create: `backend/app/domain/__init__.py`（空文件）
- Create: `backend/app/domain/models.py`
- Create: `backend/app/domain/prompts.py`
- Create: `backend/app/domain/query.py`
- Create: `backend/tests/domain/__init__.py`（空）、`backend/tests/domain/test_query.py`

**Interfaces:**
- Produces: `domain.models.PaperRecord`（字段与旧 normalizer 相同 + `to_dict() -> dict`）、`domain.models.QualityScore(arxiv_id, quality_score, reasoning="", novelty=None, rigor=None, impact=None, timestamp=None)`；`domain.prompts.{SYSTEM_INTENT_ANALYSIS, SYSTEM_ARXIV_QUERY_GENERATION, SYSTEM_ARXIV_QUERY_BROADEN, SYSTEM_ARXIV_QUERY_NARROW, QUALITY_SCORING_SYSTEM_PROMPT, CHAT_SYSTEM_PROMPT}`；`domain.query.{ALLOWED_PREFIXES, normalize_query, escape_term, validate_arxiv_query, build_fallback_query}`。

- [ ] **Step 1: 写失败的 query 测试**

`backend/tests/domain/test_query.py`：

```python
from app.domain import query


def test_validate_accepts_standard_query():
    q = 'all:"diffusion model" AND cat:cs.CV'
    assert query.validate_arxiv_query(q) == q


def test_validate_normalizes_whitespace():
    assert query.validate_arxiv_query('  all:foo   AND   ti:"bar baz" ') == 'all:foo AND ti:"bar baz"'


def test_validate_rejects_unknown_prefix():
    assert query.validate_arxiv_query("foo:bar AND cat:cs.CV") is None


def test_validate_rejects_unbalanced_quotes():
    assert query.validate_arxiv_query('all:"unterminated') is None


def test_validate_rejects_unbalanced_parens():
    assert query.validate_arxiv_query("(all:a OR all:b") is None


def test_validate_rejects_trailing_operator():
    assert query.validate_arxiv_query("all:a AND") is None
    assert query.validate_arxiv_query("OR all:a") is None


def test_validate_rejects_empty_and_oversized():
    assert query.validate_arxiv_query("   ") is None
    assert query.validate_arxiv_query("all:" + "a" * 600) is None


def test_validate_ignores_prefix_inside_quotes():
    assert query.validate_arxiv_query('all:"foo:bar baz"') == 'all:"foo:bar baz"'


def test_build_fallback_query_single_and_multi():
    assert query.build_fallback_query(["diffusion model"]) == 'all:"diffusion model"'
    assert query.build_fallback_query(["a", "b"]) == 'all:"a" AND all:"b"'


def test_build_fallback_query_escapes_quotes_and_caps_terms():
    assert query.build_fallback_query(['a"b']) == 'all:"a b"'
    many = ["k1", "k2", "k3", "k4", "k5", "k6"]
    out = query.build_fallback_query(many)
    assert out.count("all:") == 5


def test_build_fallback_query_empty():
    assert query.build_fallback_query([]) == ""
    assert query.build_fallback_query(["  "]) == ""


def test_escape_term():
    assert query.escape_term('hello "world"') == "hello world"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/domain/test_query.py -v`
Expected: FAIL（`ModuleNotFoundError: app.domain`）

- [ ] **Step 3: 实现 domain 文件**

`backend/app/domain/__init__.py`：空文件。

`backend/app/domain/models.py`：

```python
"""Pure domain models shared across layers."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PaperRecord:
    """Normalized paper record across all data sources."""

    uid: str
    arxiv_id: str
    title: str = ""
    authors: list[dict] = field(default_factory=list)
    abstract: str = ""
    year: int | None = None
    primary_category: str = ""
    categories: list[str] = field(default_factory=list)
    doi: str = ""
    pdf_url: str = ""
    published: str = ""
    updated: str = ""
    comment: str = ""
    journal_ref: str = ""
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "uid": self.uid,
            "arxiv_id": self.arxiv_id,
            "title": self.title,
            "authors": self.authors,
            "abstract": self.abstract,
            "year": self.year,
            "primary_category": self.primary_category,
            "categories": self.categories,
            "doi": self.doi,
            "pdf_url": self.pdf_url,
            "published": self.published,
            "updated": self.updated,
            "comment": self.comment,
            "journal_ref": self.journal_ref,
            "raw": self.raw,
        }


@dataclass
class QualityScore:
    arxiv_id: str
    quality_score: float
    reasoning: str = ""
    novelty: float | None = None
    rigor: float | None = None
    impact: float | None = None
    timestamp: str | None = None
```

`backend/app/domain/prompts.py`：

```python
"""System prompts for the LLM-powered pipeline."""

SYSTEM_INTENT_ANALYSIS = """你是一个学术研究助手。分析用户的研究问题，提取结构化意图。

返回JSON:
{
  "keywords_en": ["英文检索关键词1", "英文检索关键词2"],
  "categories": ["cs.CL", "cs.AI"],
  "summary": "一句话概括研究目标"
}

要求：
- keywords_en 必须是英文（用户问题为中文时翻译成英文学术术语），3-6 个核心关键词
- categories 从 arXiv 分类中选择最相关的 1-3 个（如 cs.AI/cs.CL/cs.CV/cs.LG/cs.RO/cs.SE/stat.ML/math.OC），不确定时返回空数组
- 只返回JSON，不要有其他文字。"""

SYSTEM_ARXIV_QUERY_GENERATION = """你是一个arXiv搜索专家。根据用户的研究问题和意图分析，生成arXiv API的 search_query 检索式。

arXiv 查询语法（必须遵守）：
- 字段前缀：all:（全字段）、ti:（标题）、abs:（摘要）、au:（作者）、cat:（分类，如 cat:cs.CV）
- 布尔运算符：AND / OR / ANDNOT（大写）
- "..." 精确短语；同义词用括号和 OR 分组：(ti:"diffusion model" OR ti:"diffusion models")
- 每个词项都必须带字段前缀；关键词必须是英文

返回JSON: {"query": "生成的检索式", "rationale": "构造逻辑"}

只返回JSON，不要有其他文字。"""

SYSTEM_ARXIV_QUERY_BROADEN = """扩展现有arXiv检索式以获取更多结果。

策略：删除最严格的AND条件，使用OR添加同义词，移除cat:限制，使用更宽泛的术语。保持合法的字段前缀语法。

返回JSON: {"query": "扩展后的检索式", "adjustment": "解释如何放宽的"}

只返回JSON。"""

SYSTEM_ARXIV_QUERY_NARROW = """缩小现有arXiv检索式以减少结果数量。

策略：增加ti:限定核心概念，增加与AND连接的限定词，增加cat:分类限制，使用ANDNOT排除。

返回JSON: {"query": "缩小后的检索式", "adjustment": "解释如何缩小的"}

只返回JSON。"""

QUALITY_SCORING_SYSTEM_PROMPT = """你是一个学术论文评审专家。请对以下论文进行含金量分析。

评分标准：
- 9-10分：直接解决核心问题，方法创新性强，实验证据充分
- 7-8分：与问题强相关，覆盖主要方面，有一定创新点
- 5-6分：与问题相关但不够深入，无明显创新
- 3-4分：仅表面关联
- 1-2分：基本无关

请从三个维度评分：
- novelty (创新性): 方法/思路是否新颖
- rigor (严谨度): 实验设计、数据分析是否扎实
- impact (影响力): 对领域的潜在推动力

对每篇论文，返回JSON格式: {"arxiv_id": "...", "quality_score": N, "reasoning": "一句话中文评价", "novelty": N, "rigor": N, "impact": N}

只返回JSON数组，不要有其他文字。"""

CHAT_SYSTEM_PROMPT = """你是一个学术论文助手，名叫 PaperAgent。你可以帮助用户搜索论文、分析论文质量、讨论研究方法。

## 你的能力
- 搜索 arXiv 上的最新论文
- 对论文进行质量评估（创新性、严谨性、影响力）
- 回答关于论文内容、方法、贡献的问题
- 对比不同论文的优缺点
- 根据用户需求推荐最相关的论文

## 工具使用
当你需要搜索论文或分析论文时，在回复末尾使用以下格式调用工具：
[TOOL:search_papers] {"query": "arxiv搜索查询"} [/TOOL]
[TOOL:analyze_papers] {"arxiv_ids": ["id1", "id2"], "criterion": "分析标准"} [/TOOL]

- search_papers: 搜索arXiv论文
- analyze_papers: 对指定论文进行质量评分，criterion描述用户关注的重点

## 回答风格
- 使用中文回答
- 专业但不失亲切
- 引用论文时给出标题和作者
- 如果使用了搜索结果，简要说明为什么这些论文与用户的问题相关
- 回答简洁有力，不要啰嗦"""
```

`backend/app/domain/query.py`：

```python
"""arXiv query string validation, sanitisation and fallback construction."""

from __future__ import annotations

import re

ALLOWED_PREFIXES: frozenset[str] = frozenset(
    {"all", "ti", "abs", "au", "cat", "co", "jr", "rn", "id"}
)
MAX_QUERY_LENGTH = 512

_QUOTED_RE = re.compile(r'"[^"]*"')
_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]+):")
_EDGE_OP_RE = re.compile(r"(\b(?:AND|OR|ANDNOT)\s*$)|(^(?:AND|OR|ANDNOT)\b)")


def normalize_query(query: str) -> str:
    """Strip control characters and collapse whitespace."""
    cleaned = "".join(ch for ch in query if ch >= " " or ch == "\t")
    return re.sub(r"\s+", " ", cleaned).strip()


def escape_term(term: str) -> str:
    """Escape a free-text term for use inside a quoted arXiv phrase."""
    return normalize_query(term).replace('"', " ")


def validate_arxiv_query(query: str) -> str | None:
    """Return a normalised query if valid, else ``None``."""
    q = normalize_query(query)
    if not q or len(q) > MAX_QUERY_LENGTH:
        return None
    if q.count('"') % 2 != 0:
        return None
    if q.count("(") != q.count(")"):
        return None
    if _EDGE_OP_RE.search(q):
        return None
    unquoted = _QUOTED_RE.sub(" ", q)
    for m in _PREFIX_RE.finditer(unquoted):
        if m.group(1).lower() not in ALLOWED_PREFIXES:
            return None
    return q


def build_fallback_query(keywords: list[str]) -> str:
    """Build a safe ``all:`` query from keywords (max 5 AND-ed terms)."""
    terms = [escape_term(k) for k in keywords]
    terms = [t for t in terms if t]
    if not terms:
        return ""
    return " AND ".join(f'all:"{t}"' for t in terms[:5])
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/domain/test_query.py -v`
Expected: 12 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain backend/tests/domain
git commit -m "feat(domain): models, prompts, arxiv query validation"
```

---

### Task 3: domain — fusion / export

**Files:**
- Create: `backend/app/domain/fusion.py`
- Create: `backend/app/domain/export.py`
- Create: `backend/tests/domain/test_fusion.py`、`backend/tests/domain/test_export.py`

**Interfaces:**
- Consumes: `domain.models.PaperRecord`。
- Produces: `domain.fusion.{LANE_WEIGHTS, RRF_K, deduplicate(lane_docs) -> list[PaperRecord], fuse_candidates_rrf(query, lane_docs, pool_max=3000, rrf_k=60) -> list[tuple[PaperRecord, float]]}`；`domain.export.export_papers(papers: list[dict], format: str) -> tuple[str, str]`（format ∈ bibtex/csv/json，非法抛 `ValueError`）。

- [ ] **Step 1: 写失败的测试**

`backend/tests/domain/test_fusion.py`：

```python
from app.domain.fusion import deduplicate, fuse_candidates_rrf
from app.domain.models import PaperRecord


def _paper(aid: str, title: str = "", abstract: str = "") -> PaperRecord:
    return PaperRecord(uid=f"arxiv:{aid}", arxiv_id=aid, title=title or f"title {aid}", abstract=abstract)


def test_deduplicate_by_arxiv_id_doi_and_title():
    a = _paper("1", title="Same Title")
    b = _paper("1", title="Other")
    c = _paper("2", title="Same Title")
    d = PaperRecord(uid="x", arxiv_id="3", title="T3", doi="10.1/x")
    e = PaperRecord(uid="y", arxiv_id="4", title="T4", doi="10.1/x")
    out = deduplicate({"relevance": [a, c], "recent": [b, d, e]})
    assert [p.arxiv_id for p in out] == ["1", "3"]


def test_fuse_prefers_paper_in_both_lanes():
    both = _paper("1", title="diffusion model", abstract="diffusion model image generation")
    only = _paper("2", title="diffusion model", abstract="diffusion model image generation")
    fused = fuse_candidates_rrf("diffusion model", {"relevance": [only, both], "recent": [both]})
    assert fused[0][0].arxiv_id == "1"


def test_fuse_empty_lanes():
    assert fuse_candidates_rrf("q", {}) == []
    assert fuse_candidates_rrf("q", {"relevance": []}) == []


def test_fuse_term_coverage_boosts_relevant():
    rel = _paper("1", title="quantum computing error correction", abstract="quantum error correction codes")
    irr = _paper("2", title="medieval poetry", abstract="poetry analysis")
    fused = fuse_candidates_rrf(
        "quantum error correction",
        {"relevance": [rel, irr]},
    )
    assert fused[0][0].arxiv_id == "1"
```

`backend/tests/domain/test_export.py`：

```python
import json
import pytest

from app.domain.export import export_papers

PAPERS = [
    {
        "arxiv_id": "2301.00001",
        "title": "A & B_test",
        "authors": [{"name": "Ada Lovelace"}],
        "year": 2023,
        "primary_category": "cs.CL",
        "pdf_url": "https://example.com/1.pdf",
        "quality_score": 7.5,
        "raw": {"secret": 1},
    },
    {
        "arxiv_id": "2301.00002",
        "title": "=cmd",
        "authors": [{"name": "Bob"}],
        "year": 2022,
        "primary_category": "cs.AI",
        "pdf_url": "",
        "quality_score": None,
        "raw": {},
    },
]


def test_bibtex_escapes_and_key():
    content, mime = export_papers(PAPERS, "bibtex")
    assert "text/plain" in mime
    assert "@article{Lovelace2023_2301.00001," in content
    assert r"A \& B\_test" in content


def test_csv_injects_formula_guard():
    content, mime = export_papers(PAPERS, "csv")
    assert "text/csv" in mime
    assert "'=cmd" in content


def test_json_strips_raw():
    content, mime = export_papers(PAPERS, "json")
    assert "application/json" in mime
    parsed = json.loads(content)
    assert "raw" not in parsed[0]
    assert parsed[0]["quality_score"] == 7.5


def test_invalid_format_raises():
    with pytest.raises(ValueError):
        export_papers(PAPERS, "nope")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/domain/test_fusion.py tests/domain/test_export.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 fusion.py 与 export.py**

`backend/app/domain/fusion.py`——把旧 `backend/app/agent/ranking.py` 中 fusion 部分（`LANE_WEIGHTS`、`RRF_K`、`_STOPWORDS`、`_tokenize`、`_normalize_title`、`deduplicate`、`_bm25_score`、`_hashed_vector`、`_cosine_similarity`、`_term_coverage`、`fuse_candidates_rrf`）原样搬入，仅改 import：`from .models import PaperRecord`。函数签名与逻辑保持不变（`fuse_candidates_rrf(query, lane_docs, pool_max=3000, rrf_k=60)`）。

`backend/app/domain/export.py`——把旧 `backend/app/export/__init__.py` 的全部内容（`export_papers`、`_bib_escape`、`_csv_escape_cell`、`_to_bibtex`、`_format_authors_bibtex`、`_to_csv`、`_to_json`、`_BIBTEX_ESCAPES`）原样搬入，无需修改。

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/domain/test_fusion.py tests/domain/test_export.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/fusion.py backend/app/domain/export.py backend/tests/domain
git commit -m "feat(domain): RRF fusion and export formatting"
```

---

### Task 4: domain — profile / scoring

**Files:**
- Create: `backend/app/domain/profile.py`
- Create: `backend/app/domain/scoring.py`
- Create: `backend/tests/domain/test_profile.py`、`backend/tests/domain/test_scoring.py`

**Interfaces:**
- Produces:
  - `domain.profile.{SIGNAL_WEIGHTS, SIGNAL_HALF_LIFE_DAYS, compute_weight(event_type, raw_value, event_age_days) -> float, tokenize_keywords(text) -> list[str], build_profile_data(events: list[dict], papers: dict[str, dict], now: datetime | None = None) -> dict}`，返回键：`top_categories: dict[str, float]`、`top_keywords: list[str]`、`quality_threshold: float`、`preferred_years: list[int]`、`total_interactions: int`。事件 dict 键：`arxiv_id, event_type, value, created_at`。
  - `domain.scoring.{format_paper_for_prompt(paper) -> str, build_scoring_messages(question, batch) -> list[dict], parse_scores(raw: str) -> dict[str, QualityScore]}`。

- [ ] **Step 1: 写失败的测试**

`backend/tests/domain/test_profile.py`：

```python
from datetime import datetime, timedelta, timezone

from app.domain.profile import build_profile_data, compute_weight


def test_compute_weight_basic_and_decay():
    assert compute_weight("like", 1.0, 100) == 1.0  # no decay
    assert compute_weight("dislike", 1.0, 100) == -0.5
    w = compute_weight("view", 1.0, 7)
    assert abs(w - 0.2) < 1e-6  # 0.4 * 0.5 after one half-life


def test_compute_weight_unknown_event():
    assert compute_weight("unknown", 1.0, 1) == 0.0


def _paper(cats, title="quantum computing", year=2023, q=None):
    return {
        "arxiv_id": "1",
        "categories": cats,
        "title": title,
        "abstract": "",
        "year": year,
        "quality_score": q,
    }


def test_build_profile_data_aggregates():
    now = datetime.now(timezone.utc)
    events = [
        {"arxiv_id": "1", "event_type": "like", "value": 1.0, "created_at": now.isoformat()},
        {"arxiv_id": "1", "event_type": "like", "value": 1.0, "created_at": now.isoformat()},
    ]
    papers = {"1": _paper(["cs.CL", "cs.AI"], q=8.0)}
    data = build_profile_data(events, papers, now=now)
    assert abs(data["top_categories"]["cs.CL"] - 0.5) < 1e-6
    assert "quantum" in data["top_keywords"]
    assert data["preferred_years"] == [2023]
    assert data["quality_threshold"] == 8.0
    assert data["total_interactions"] == 2


def test_build_profile_data_dislike_subtracts():
    now = datetime.now(timezone.utc)
    events = [{"arxiv_id": "1", "event_type": "dislike", "value": 1.0, "created_at": now.isoformat()}]
    data = build_profile_data(events, {"1": _paper(["cs.CL"])}, now=now)
    assert data["top_categories"] == {}
    assert data["total_interactions"] == 1


def test_build_profile_data_empty_and_missing_papers():
    data = build_profile_data([], {})
    assert data["top_categories"] == {}
    assert data["quality_threshold"] == 5.0
    assert data["total_interactions"] == 0
    events = [{"arxiv_id": "missing", "event_type": "like", "value": 1.0, "created_at": datetime.now(timezone.utc).isoformat()}]
    data2 = build_profile_data(events, {})
    assert data2["top_keywords"] == []
```

`backend/tests/domain/test_scoring.py`：

```python
from app.domain.scoring import build_scoring_messages, parse_scores


def test_parse_scores_valid_and_fenced():
    raw = ('```json\n[{"arxiv_id": "2301.00001", "quality_score": 8, '
           '"reasoning": "good", "novelty": 7, "rigor": 8, "impact": 9}]\n```')
    out = parse_scores(raw)
    assert out["2301.00001"].quality_score == 8.0
    assert out["2301.00001"].reasoning == "good"
    assert out["2301.00001"].impact == 9.0


def test_parse_scores_clamps_and_skips_invalid():
    raw = '[{"arxiv_id": "a", "quality_score": 99}, {"arxiv_id": "", "quality_score": 5}, {"arxiv_id": "b", "quality_score": "x"}]'
    out = parse_scores(raw)
    assert out["a"].quality_score == 10.0
    assert "b" not in out
    assert "" not in out


def test_parse_scores_garbage_returns_empty():
    assert parse_scores("no json here") == {}
    assert parse_scores("[not json") == {}
    assert parse_scores('{"arxiv_id": "a"}') == {}


def test_build_scoring_messages_shape():
    paper = {"arxiv_id": "a", "title": "T", "authors": [{"name": "Ada"}], "abstract": "x" * 500, "year": 2024, "primary_category": "cs.CL"}
    msgs = build_scoring_messages("question", [paper])
    assert msgs[0]["role"] == "system"
    assert "研究问题: question" in msgs[1]["content"]
    assert "arxiv_id: a" in msgs[1]["content"]
    assert "x" * 201 not in msgs[1]["content"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/domain/test_profile.py tests/domain/test_scoring.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 profile.py 与 scoring.py**

`backend/app/domain/profile.py`：

```python
"""Pure profile computation: signal weights with time decay."""

from __future__ import annotations

import re
from datetime import datetime, timezone

SIGNAL_WEIGHTS: dict[str, float] = {
    "like": 1.0,
    "bookmark": 0.8,
    "dislike": -0.5,
    "set_interest": 0.6,
    "view": 0.4,
    "click_pdf": 0.5,
    "search": 0.3,
    "export": 0.6,
    "scroll_visible": 0.1,
}

SIGNAL_HALF_LIFE_DAYS: dict[str, float | None] = {
    "like": None,
    "bookmark": None,
    "dislike": None,
    "set_interest": None,
    "view": 7,
    "click_pdf": 14,
    "search": 30,
    "export": None,
    "scroll_visible": 7,
}

_STOPWORDS: set[str] = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will",
    "would", "could", "should", "may", "might", "can", "shall",
    "to", "of", "in", "for", "on", "with", "at", "by", "from",
    "as", "into", "through", "during", "before", "after", "above",
    "below", "between", "under", "and", "but", "or", "nor", "not",
    "so", "yet", "both", "either", "neither", "each", "every",
    "all", "any", "few", "more", "most", "other", "some", "such",
    "no", "only", "own", "same", "than", "too", "very", "just",
    "that", "this", "these", "those", "it", "its", "we", "they",
    "them", "their", "he", "she", "his", "her", "which", "who",
    "whom", "what", "when", "where", "how", "if", "then", "else",
}


def compute_weight(event_type: str, raw_value: float, event_age_days: float) -> float:
    """weight = SIGNAL_WEIGHTS[type] * value * decay(0.5 ^ age/half_life)."""
    base = SIGNAL_WEIGHTS.get(event_type, 0.0)
    half_life = SIGNAL_HALF_LIFE_DAYS.get(event_type)
    if half_life is not None and event_age_days > 0:
        decay = 0.5 ** (event_age_days / half_life)
    else:
        decay = 1.0
    return base * raw_value * decay


def tokenize_keywords(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z-]*[a-zA-Z]", text.lower())
    return [w for w in words if len(w) > 2 and w not in _STOPWORDS]


def _age_days(created_at: str, now: datetime) -> float:
    try:
        dt = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (now - dt).total_seconds() / 86400.0)
    except (ValueError, TypeError):
        return 0.0


def build_profile_data(
    events: list[dict], papers: dict[str, dict], now: datetime | None = None
) -> dict:
    """Aggregate preference events into profile fields."""
    if now is None:
        now = datetime.now(timezone.utc)

    category_weights: dict[str, float] = {}
    keyword_weights: dict[str, float] = {}
    year_weights: dict[int, float] = {}
    quality_weighted_sum = 0.0
    quality_weight_total = 0.0

    for ev in events:
        w = compute_weight(
            str(ev.get("event_type", "")),
            float(ev.get("value") or 1.0),
            _age_days(str(ev.get("created_at", "")), now),
        )
        if w == 0:
            continue
        paper = papers.get(str(ev.get("arxiv_id", "")))
        if not paper:
            continue
        for cat in paper.get("categories", []) or []:
            category_weights[cat] = category_weights.get(cat, 0.0) + w
        text = f"{paper.get('title', '')} {paper.get('abstract', '')}"
        for tok in tokenize_keywords(text):
            keyword_weights[tok] = keyword_weights.get(tok, 0.0) + w
        year = paper.get("year")
        if year:
            year_weights[int(year)] = year_weights.get(int(year), 0.0) + w
        qs = paper.get("quality_score")
        if qs is not None and w > 0:
            quality_weighted_sum += float(qs) * w
            quality_weight_total += w

    positive_cats = {c: w for c, w in category_weights.items() if w > 0}
    total_cat = sum(positive_cats.values()) or 1.0
    top_categories = {
        c: w / total_cat
        for c, w in sorted(positive_cats.items(), key=lambda kv: -kv[1])[:10]
    }
    top_keywords = [
        k for k, w in sorted(keyword_weights.items(), key=lambda kv: -kv[1]) if w > 0
    ][:30]
    preferred_years = [
        y for y, w in sorted(year_weights.items(), key=lambda kv: -kv[1]) if w > 0
    ][:5]
    quality_threshold = (
        max(5.0, quality_weighted_sum / quality_weight_total)
        if quality_weight_total > 0
        else 5.0
    )

    return {
        "top_categories": top_categories,
        "top_keywords": top_keywords,
        "quality_threshold": quality_threshold,
        "preferred_years": preferred_years,
        "total_interactions": len(events),
    }
```

`backend/app/domain/scoring.py`：

```python
"""Pure quality-scoring helpers: prompt building and LLM output parsing."""

from __future__ import annotations

import json
import re
from typing import Any

from .models import QualityScore
from .prompts import QUALITY_SCORING_SYSTEM_PROMPT


def _as_dict(paper: Any) -> dict:
    if isinstance(paper, dict):
        return paper
    if hasattr(paper, "to_dict"):
        return paper.to_dict()
    return {}


def format_paper_for_prompt(paper: Any) -> str:
    p = _as_dict(paper)
    authors_raw = p.get("authors", [])
    author_list = authors_raw if isinstance(authors_raw, list) else []
    authors = ", ".join(
        a.get("name", "") if isinstance(a, dict) else str(a) for a in author_list[:5]
    )
    if len(author_list) > 5:
        authors += " et al."
    return "\n".join(
        [
            f"arxiv_id: {p.get('arxiv_id', '')}",
            f"标题: {p.get('title', '')}",
            f"作者: {authors}",
            f"年份: {p.get('year') or 'N/A'}",
            f"分类: {p.get('primary_category', '')}",
            f"摘要: {(p.get('abstract') or '')[:200]}",
        ]
    )


def build_scoring_messages(question: str, batch: list[Any]) -> list[dict]:
    papers_text = "\n\n---\n\n".join(format_paper_for_prompt(p) for p in batch)
    user_prompt = (
        f"研究问题: {question}\n\n"
        f"请对以下 {len(batch)} 篇论文进行含金量分析:\n\n{papers_text}"
    )
    return [
        {"role": "system", "content": QUALITY_SCORING_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def _clamp_score(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(10.0, v))


def parse_scores(raw: str) -> dict[str, QualityScore]:
    """Parse the LLM's JSON array response into ``{arxiv_id: QualityScore}``."""
    out: dict[str, QualityScore] = {}
    match = re.search(r"\[\s*\{.*\}\s*\]", raw, re.DOTALL)
    if not match:
        return out
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return out
    if not isinstance(parsed, list):
        return out
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        aid = str(entry.get("arxiv_id", "")).strip()
        score = _clamp_score(entry.get("quality_score"))
        if not aid or score is None:
            continue
        out[aid] = QualityScore(
            arxiv_id=aid,
            quality_score=score,
            reasoning=str(entry.get("reasoning", "") or ""),
            novelty=_clamp_score(entry.get("novelty")),
            rigor=_clamp_score(entry.get("rigor")),
            impact=_clamp_score(entry.get("impact")),
        )
    return out
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/domain -v`
Expected: 全部 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/profile.py backend/app/domain/scoring.py backend/tests/domain
git commit -m "feat(domain): profile weighting and scoring helpers"
```

---

### Task 5: infra/llm — protocol + OpenAI-compatible client + factory

**Files:**
- Create: `backend/app/infra/__init__.py`（空）、`backend/app/infra/llm/__init__.py`、`backend/app/infra/llm/base.py`
- Create: `backend/app/infra/llm/openai_compat.py`
- Create: `backend/app/infra/llm/factory.py`
- Create: `backend/tests/infra/__init__.py`（空）、`backend/tests/infra/test_llm.py`

**Interfaces:**
- Produces: `infra.llm.base.{LLMClient, LLMError}`（与旧 `app/llm/base.py` 相同的方法签名：`async chat(messages, temperature=0.3) -> str`、`chat_stream(messages, temperature=0.3) -> AsyncIterator[str]`、`last_response_info` 属性；`LLMError(message, status_code=None)`）；`infra.llm.openai_compat.OpenAICompatClient(config)`；`infra.llm.factory.create_llm_client(config) -> LLMClient`。

- [ ] **Step 1: 写失败的测试**

`backend/tests/infra/test_llm.py`：

```python
import pytest

from app.config import AgentConfig
from app.infra.llm.base import LLMError
from app.infra.llm.factory import create_llm_client
from app.infra.llm.openai_compat import OpenAICompatClient


def test_factory_returns_client():
    cfg = AgentConfig.load(_env={"LLM_MODEL": "m1", "LLM_BASE_URL": "https://x/v1"})
    client = create_llm_client(cfg)
    assert isinstance(client, OpenAICompatClient)


@pytest.mark.asyncio
async def test_missing_api_key_raises_llm_error():
    cfg = AgentConfig.load(_env={"LLM_MODEL": "m1"})
    client = create_llm_client(cfg)
    with pytest.raises(LLMError):
        await client.chat([{"role": "user", "content": "hi"}])


def test_last_response_info_shape():
    cfg = AgentConfig.load(_env={"LLM_MODEL": "m1"})
    info = create_llm_client(cfg).last_response_info
    assert set(info) == {"status", "elapsed_ms", "model", "attempts"}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/infra/test_llm.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现**

- `backend/app/infra/__init__.py`：空文件。
- `backend/app/infra/llm/base.py`：把旧 `backend/app/llm/base.py` 内容原样搬入（`LLMClient` ABC + `LLMError`）。
- `backend/app/infra/llm/openai_compat.py`：把旧 `backend/app/llm/deepseek.py` 内容搬入，类名 `DeepSeekChatClient` 改为 `OpenAICompatClient`，import 改为 `from .base import LLMClient, LLMError`，其余逐字保留（chat/chat_stream 重试、`_build_headers`、`_build_body`、`_record_meta`、`_extract_error`）。
- `backend/app/infra/llm/factory.py`：

```python
"""LLM client factory — one OpenAI-compatible protocol for all providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .base import LLMClient
from .openai_compat import OpenAICompatClient

if TYPE_CHECKING:
    from ...config import AgentConfig


def create_llm_client(config: "AgentConfig") -> LLMClient:
    """Create an LLM client from config (DeepSeek / OpenAI / custom all use
    the OpenAI-compatible protocol)."""
    return OpenAICompatClient(config)
```

- `backend/app/infra/llm/__init__.py`：

```python
from .base import LLMClient, LLMError
from .factory import create_llm_client

__all__ = ["LLMClient", "LLMError", "create_llm_client"]
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/infra/test_llm.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/infra/__init__.py backend/app/infra/llm backend/tests/infra
git commit -m "feat(infra): LLM protocol, OpenAI-compatible client, factory"
```

---

### Task 6: infra/sources — provider protocol + arXiv implementation

**Files:**
- Create: `backend/app/infra/sources/__init__.py`、`base.py`、`arxiv.py`
- Create: `backend/tests/infra/test_arxiv.py`

**Interfaces:**
- Consumes: `domain.models.PaperRecord`。
- Produces: `infra.sources.base.{SearchMetadata, ProviderSearchResult, RetrievalCapabilities, PaperProvider}`；`infra.sources.arxiv.ArxivProvider`（`retrieval_capabilities() -> RetrievalCapabilities(source="arxiv", lanes=("relevance","recent"), max_lane_limit=100)`；`async search(query, limit=50, page=0, lane="relevance") -> ProviderSearchResult`）。

- [ ] **Step 1: 写失败的测试**

`backend/tests/infra/test_arxiv.py`：

```python
from app.infra.sources.arxiv import ArxivProvider
from app.infra.sources.base import ProviderSearchResult, RetrievalCapabilities

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <opensearch:totalResults xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">42</opensearch:totalResults>
  <entry>
    <id>http://arxiv.org/abs/2301.12345v2</id>
    <title>  A Sample   Title </title>
    <summary>  Some abstract </summary>
    <published>2023-01-20T00:00:00Z</published>
    <updated>2023-02-01T00:00:00Z</updated>
    <category term="cs.CL"/>
    <category term="cs.AI"/>
    <author><name>Ada Lovelace</name></author>
    <link href="http://arxiv.org/pdf/2301.12345v2" title="pdf"/>
    <arxiv:doi>10.1/abc</arxiv:doi>
  </entry>
</feed>"""


def test_capabilities():
    caps = ArxivProvider().retrieval_capabilities()
    assert caps == RetrievalCapabilities(source="arxiv", lanes=("relevance", "recent"), max_lane_limit=100)


def test_parse_response_normalizes():
    result = ArxivProvider()._parse_response(SAMPLE_XML, page=0, limit=10)
    assert isinstance(result, ProviderSearchResult)
    assert result.metadata.total == 42
    assert len(result.hits) == 1
    hit = result.hits[0]
    assert hit.arxiv_id == "2301.12345"
    assert hit.uid == "arxiv:2301.12345"
    assert hit.title == "A Sample Title"
    assert hit.abstract == "Some abstract"
    assert hit.year == 2023
    assert hit.primary_category == "cs.CL"
    assert hit.categories == ["cs.CL", "cs.AI"]
    assert hit.doi == "10.1/abc"
    assert hit.pdf_url.endswith("2301.12345v2")
    assert hit.authors == [{"name": "Ada Lovelace"}]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/infra/test_arxiv.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现**

`backend/app/infra/sources/base.py`：

```python
"""Paper source provider protocol and shared result types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ...domain.models import PaperRecord


@dataclass
class SearchMetadata:
    total: int = 0
    page: int = 1
    limit: int = 10


@dataclass
class ProviderSearchResult:
    metadata: SearchMetadata = field(default_factory=SearchMetadata)
    hits: list[PaperRecord] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievalCapabilities:
    source: str
    lanes: tuple[str, ...]
    max_lane_limit: int


class PaperProvider(Protocol):
    def retrieval_capabilities(self) -> RetrievalCapabilities: ...

    async def search(
        self,
        query: str,
        limit: int = 50,
        page: int = 0,
        lane: str = "relevance",
    ) -> ProviderSearchResult: ...
```

`backend/app/infra/sources/arxiv.py`：把旧 `backend/app/sources/arxiv.py` 原样搬入，仅改 import 为：

```python
from ...domain.models import PaperRecord
from .base import ProviderRetrievalCapabilities  # 不存在，改为 RetrievalCapabilities
```

即：

```python
from .base import ProviderSearchResult, RetrievalCapabilities, SearchMetadata
```

并把 `retrieval_capabilities()` 的构造类型从 `ProviderRetrievalCapabilities` 改为 `RetrievalCapabilities`（字段 `source/lanes/max_lane_limit` 相同）。`_throttle`（3.1s）、`_parse_response`、`_entry_to_record`、`_entry_to_raw` 逻辑保持不变。

`backend/app/infra/sources/__init__.py`：

```python
from .arxiv import ArxivProvider
from .base import (
    PaperProvider,
    ProviderSearchResult,
    RetrievalCapabilities,
    SearchMetadata,
)

__all__ = [
    "ArxivProvider",
    "PaperProvider",
    "ProviderSearchResult",
    "RetrievalCapabilities",
    "SearchMetadata",
]
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/infra/test_arxiv.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/infra/sources backend/tests/infra
git commit -m "feat(infra): provider protocol and arXiv source"
```

---

### Task 7: infra/db — schema / migrations / database / repositories

**Files:**
- Create: `backend/app/infra/db/__init__.py`、`schema.py`、`database.py`、`repositories.py`
- Create: `backend/tests/infra/test_db.py`

**Interfaces:**
- Produces:
  - `infra.db.database.Database(db_path)`：`async connect()`、`async close()`、`conn` 属性（`aiosqlite.Connection`）；`migrate_legacy_db(db_path: str) -> None`。
  - `infra.db.repositories`:
    - `PapersRepo(db)`：`save_metadata(paper) -> None`（**不写 quality_\* 列**）、`update_quality_scores(scores: dict[str, dict]) -> None`、`get(arxiv_id) -> dict | None`、`get_many(ids) -> dict[str, dict]`、`get_by_category(category, limit) -> list[dict]`、`get_random_scored(limit) -> list[dict]`、`count() -> int`、`prune(max_entries) -> int`。论文 dict 字段与旧 `_unpack_paper_row` 输出一致（`authors`/`categories`/`raw` 已反序列化，另含 `quality_*` 列）。
    - `SearchRepo(db)`：`save_search(question, source, final_query, total, iterations, ranked_ids) -> int`、`list_history(limit) -> list[dict]`。
    - `PreferencesRepo(db)`：`record(arxiv_id, event_type, value, duration_ms) -> int`、`list_events(limit=10000, arxiv_id=None, event_type=None) -> list[dict]`、`liked_ids(limit=100) -> list[str]`、`clear_all() -> int`。
    - `ProfileRepo(db)`：`get() -> dict`、`update(data: dict) -> None`、`reset() -> None`。
    - `SettingsRepo(db)`：`get(key) -> str | None`、`set(key, value) -> None`、`all() -> dict[str, str]`。
    - `SubscriptionsRepo(db)`：`create(keywords, categories, frequency) -> int`、`list_all() -> list[dict]`、`update(sub_id, data) -> bool`、`delete(sub_id) -> bool`、`active() -> list[dict]`、`mark_run(sub_id, ts) -> None`。
    - `RecLogRepo(db)`：`save_batch(recs: list[dict]) -> None`（每项 `{arxiv_id, strategy, score}`）、`recent(limit) -> list[dict]`。
    - `StatsRepo(db)`：`stats() -> dict`（`total_searches`/`total_likes`/`total_bookmarks`/`total_cached_papers`）。

- [ ] **Step 1: 写失败的测试**

`backend/tests/infra/test_db.py`：

```python
import pytest

from app.infra.db.database import Database, migrate_legacy_db
from app.infra.db.repositories import (
    PapersRepo,
    PreferencesRepo,
    ProfileRepo,
    RecLogRepo,
    SearchRepo,
    SettingsRepo,
    StatsRepo,
    SubscriptionsRepo,
)


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


PAPER = {
    "arxiv_id": "2301.00001",
    "title": "T1",
    "authors": [{"name": "Ada"}],
    "abstract": "A",
    "year": 2023,
    "primary_category": "cs.CL",
    "categories": ["cs.CL"],
    "doi": "",
    "pdf_url": "",
    "published": "",
    "updated": "",
    "comment": "",
    "journal_ref": "",
    "raw": {},
}


async def test_save_metadata_never_clobbers_quality(db):
    papers = PapersRepo(db)
    await papers.save_metadata(PAPER)
    await papers.update_quality_scores({
        "2301.00001": {
            "quality_score": 8.0, "quality_reasoning": "good",
            "quality_novelty": 7.0, "quality_rigor": 8.0, "quality_impact": 9.0,
            "quality_timestamp": "2026-07-20T00:00:00+00:00",
        }
    })
    # Re-saving metadata (e.g. a new search) must NOT clear quality fields.
    await papers.save_metadata({**PAPER, "title": "T1-updated"})
    got = await papers.get("2301.00001")
    assert got["title"] == "T1-updated"
    assert got["quality_score"] == 8.0
    assert got["quality_reasoning"] == "good"
    assert got["quality_timestamp"] == "2026-07-20T00:00:00+00:00"


async def test_papers_get_many_and_category_and_prune(db):
    papers = PapersRepo(db)
    await papers.save_metadata({**PAPER, "arxiv_id": "a"})
    await papers.save_metadata({**PAPER, "arxiv_id": "b", "primary_category": "cs.AI"})
    got = await papers.get_many(["a", "b", "missing"])
    assert set(got) == {"a", "b"}
    assert got["a"]["authors"] == [{"name": "Ada"}]
    assert [p["arxiv_id"] for p in await papers.get_by_category("cs.CL", 10)] == ["a"]
    assert await papers.count() == 2
    assert await papers.get_random_scored(5) == []
    await papers.update_quality_scores({"a": {"quality_score": 6.0}})
    assert len(await papers.get_random_scored(5)) == 1


async def test_search_history(db):
    repo = SearchRepo(db)
    sid = await repo.save_search("q", "arxiv", "all:q", 1, 1, ["a"])
    assert sid == 1
    hist = await repo.list_history(10)
    assert hist[0]["question"] == "q"
    assert hist[0]["ranked_ids"] == ["a"]


async def test_preferences_and_profile(db):
    prefs = PreferencesRepo(db)
    await prefs.record("a", "like", 1.0, None)
    await prefs.record("b", "view", 1.0, 5000)
    assert await prefs.liked_ids() == ["a"]
    assert len(await prefs.list_events()) == 2
    assert len(await prefs.list_events(event_type="like")) == 1
    prof = ProfileRepo(db)
    await prof.update({"top_categories": {"cs.CL": 1.0}, "top_keywords": ["x"], "quality_threshold": 7.0, "preferred_years": [2023], "total_interactions": 2})
    p = await prof.get()
    assert p["top_categories"] == {"cs.CL": 1.0}
    assert p["total_interactions"] == 2
    await prof.reset()
    p = await prof.get()
    assert p["top_categories"] == {}
    assert p["total_interactions"] == 0
    deleted = await prefs.clear_all()
    assert deleted == 2


async def test_settings_repo(db):
    repo = SettingsRepo(db)
    await repo.set("target_min", "9")
    await repo.set("target_min", "10")
    assert await repo.get("target_min") == "10"
    assert await repo.all() == {"target_min": "10"}


async def test_subscriptions_repo(db):
    repo = SubscriptionsRepo(db)
    sid = await repo.create(["kw"], ["cs.CL"], "daily")
    subs = await repo.list_all()
    assert subs[0]["keywords"] == ["kw"]
    assert subs[0]["enabled"] is True
    assert await repo.active() == subs
    assert await repo.update(sid, {"enabled": 0}) is True
    assert await repo.active() == []
    await repo.mark_run(sid, "2026-07-20T00:00:00Z")
    assert (await repo.list_all())[0]["last_run"] == "2026-07-20T00:00:00Z"
    assert await repo.delete(sid) is True
    assert await repo.delete(sid) is False


async def test_reclog_and_stats(db):
    papers = PapersRepo(db)
    await papers.save_metadata(PAPER)
    log = RecLogRepo(db)
    await log.save_batch([{"arxiv_id": "2301.00001", "strategy": "cold_start", "score": 1.0}])
    assert len(await log.recent(5)) == 1
    prefs = PreferencesRepo(db)
    await prefs.record("2301.00001", "like", 1.0, None)
    s = await StatsRepo(db).stats()
    assert s["total_cached_papers"] == 1
    assert s["total_likes"] == 1
    assert s["total_searches"] == 0


async def test_migrations_idempotent(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    await d.close()
    d2 = Database(str(tmp_path / "t.db"))
    await d2.connect()
    await d2.close()


def test_migrate_legacy_db_copies_once(tmp_path, monkeypatch):
    from app.infra.db import database as db_mod
    legacy = tmp_path / "backend" / "data" / "paperagent.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"old")
    target = tmp_path / "data" / "paperagent.db"
    monkeypatch.setattr(db_mod, "_legacy_db_path", lambda: legacy)
    migrate_legacy_db(str(target))
    assert target.read_bytes() == b"old"
    target.write_bytes(b"new")
    migrate_legacy_db(str(target))
    assert target.read_bytes() == b"new"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/infra/test_db.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现**

`backend/app/infra/db/__init__.py`：

```python
from .database import Database, migrate_legacy_db
from .repositories import (
    PapersRepo,
    PreferencesRepo,
    ProfileRepo,
    RecLogRepo,
    SearchRepo,
    SettingsRepo,
    StatsRepo,
    SubscriptionsRepo,
)

__all__ = [
    "Database",
    "migrate_legacy_db",
    "PapersRepo",
    "PreferencesRepo",
    "ProfileRepo",
    "RecLogRepo",
    "SearchRepo",
    "SettingsRepo",
    "StatsRepo",
    "SubscriptionsRepo",
]
```

`backend/app/infra/db/schema.py`：把旧 `backend/app/db/sqlite.py` 的 `SCHEMA_SQL` 原文搬入，并加：

```python
"""Database schema and ordered migrations."""

SCHEMA_V1_SQL = """..."""  # （旧 SCHEMA_SQL 原文，7 张表 + 索引 + INSERT OR IGNORE user_profile）

MIGRATIONS: list[tuple[int, str]] = [(1, SCHEMA_V1_SQL)]
```

`backend/app/infra/db/database.py`：

```python
"""Async SQLite connection, migrations and legacy-data handoff."""

from __future__ import annotations

import shutil
from pathlib import Path

import aiosqlite

from .schema import MIGRATIONS


def _legacy_db_path() -> Path:
    """Old per-CWD location: ``backend/data/paperagent.db``."""
    return Path(__file__).resolve().parents[3] / "data" / "paperagent.db"


def migrate_legacy_db(db_path: str) -> None:
    """Copy a legacy DB from backend/data once if the target does not exist."""
    target = Path(db_path)
    legacy = _legacy_db_path()
    if target.resolve() == legacy.resolve():
        return
    if not target.exists() and legacy.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(legacy, target)


async def _table_exists(conn: aiosqlite.Connection, name: str) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    )
    return (await cur.fetchone()) is not None


async def run_migrations(conn: aiosqlite.Connection) -> None:
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, "
        "applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    cur = await conn.execute("SELECT version FROM schema_migrations")
    applied = {row[0] for row in await cur.fetchall()}
    # Legacy DB: paper_cache exists but no migration records yet → mark v1.
    if 1 not in applied and await _table_exists(conn, "paper_cache"):
        await conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (1)")
        await conn.commit()
        applied.add(1)
    for version, sql in MIGRATIONS:
        if version in applied:
            continue
        await conn.executescript(sql)
        await conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)", (version,)
        )
        await conn.commit()


class Database:
    """Async SQLite database handle."""

    def __init__(self, db_path: str = "./data/paperagent.db"):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await run_migrations(self._conn)

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call await db.connect() first.")
        return self._conn
```

`backend/app/infra/db/repositories.py`：各 Repo 按 Interfaces 实现。要点：

```python
"""Repository classes split by table domain."""

from __future__ import annotations

import json

from .database import Database


def _unpack_paper_row(d: dict) -> dict:
    d["authors"] = json.loads(d.pop("authors_json", "[]"))
    d["categories"] = json.loads(d.pop("categories_json", "[]"))
    d["raw"] = json.loads(d.pop("raw_json", "{}"))
    return d


def _unpack_subscription_row(d: dict) -> dict:
    d["keywords"] = json.loads(d.pop("keywords_json", "[]"))
    d["categories"] = json.loads(d.pop("categories_json", "[]"))
    if "enabled" in d:
        d["enabled"] = bool(d["enabled"])
    return d


class PapersRepo:
    def __init__(self, db: Database):
        self.db = db

    async def save_metadata(self, paper: dict) -> None:
        """Insert/update metadata columns ONLY — never touches quality_* columns."""
        await self.db.conn.execute(
            """INSERT INTO paper_cache (
                arxiv_id, title, authors_json, abstract, year, primary_category,
                categories_json, doi, pdf_url, published, updated, comment,
                journal_ref, raw_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(arxiv_id) DO UPDATE SET
                title = excluded.title,
                authors_json = excluded.authors_json,
                abstract = excluded.abstract,
                year = excluded.year,
                primary_category = excluded.primary_category,
                categories_json = excluded.categories_json,
                doi = excluded.doi,
                pdf_url = excluded.pdf_url,
                published = excluded.published,
                updated = excluded.updated,
                comment = excluded.comment,
                journal_ref = excluded.journal_ref,
                raw_json = excluded.raw_json,
                updated_at = datetime('now')""",
            (
                paper.get("arxiv_id", ""), paper.get("title", ""),
                json.dumps(paper.get("authors", [])), paper.get("abstract", ""),
                paper.get("year"), paper.get("primary_category", ""),
                json.dumps(paper.get("categories", [])), paper.get("doi", ""),
                paper.get("pdf_url", ""), paper.get("published", ""),
                paper.get("updated", ""), paper.get("comment", ""),
                paper.get("journal_ref", ""), json.dumps(paper.get("raw", {})),
            ),
        )
        await self.db.conn.commit()

    async def update_quality_scores(self, scores: dict[str, dict]) -> None:
        """The ONLY way to write quality columns. scores: {arxiv_id: field dict}."""
        for aid, f in scores.items():
            await self.db.conn.execute(
                """UPDATE paper_cache SET
                    quality_score = ?, quality_reasoning = ?, quality_novelty = ?,
                    quality_rigor = ?, quality_impact = ?, quality_timestamp = ?,
                    updated_at = datetime('now')
                WHERE arxiv_id = ?""",
                (
                    f.get("quality_score"), f.get("quality_reasoning", ""),
                    f.get("quality_novelty"), f.get("quality_rigor"),
                    f.get("quality_impact"), f.get("quality_timestamp"), aid,
                ),
            )
        await self.db.conn.commit()

    async def get(self, arxiv_id: str) -> dict | None:
        cur = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE arxiv_id = ?", (arxiv_id,)
        )
        row = await cur.fetchone()
        return _unpack_paper_row(dict(row)) if row else None

    async def get_many(self, arxiv_ids: list[str]) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for i in range(0, len(arxiv_ids), 500):
            chunk = arxiv_ids[i : i + 500]
            placeholders = ",".join("?" for _ in chunk)
            cur = await self.db.conn.execute(
                f"SELECT * FROM paper_cache WHERE arxiv_id IN ({placeholders})",
                tuple(chunk),
            )
            for row in await cur.fetchall():
                d = dict(row)
                result[d["arxiv_id"]] = _unpack_paper_row(d)
        return result

    async def get_by_category(self, category: str, limit: int) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE primary_category = ? "
            "ORDER BY quality_score DESC NULLS LAST LIMIT ?",
            (category, limit),
        )
        out = []
        for row in await cur.fetchall():
            d = _unpack_paper_row(dict(row))
            d.pop("raw", None)
            out.append(d)
        return out

    async def get_random_scored(self, limit: int) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE quality_score IS NOT NULL "
            "ORDER BY RANDOM() LIMIT ?",
            (limit,),
        )
        out = []
        for row in await cur.fetchall():
            d = _unpack_paper_row(dict(row))
            d.pop("raw", None)
            out.append(d)
        return out

    async def count(self) -> int:
        cur = await self.db.conn.execute("SELECT COUNT(*) FROM paper_cache")
        return (await cur.fetchone())[0]

    async def prune(self, max_entries: int) -> int:
        if await self.count() <= max_entries:
            return 0
        excess = await self.count() - max_entries
        cur = await self.db.conn.execute(
            """DELETE FROM paper_cache WHERE arxiv_id IN (
                SELECT arxiv_id FROM paper_cache
                WHERE arxiv_id NOT IN (
                    SELECT DISTINCT arxiv_id FROM preference_events
                    WHERE event_type IN ('like', 'bookmark')
                )
                ORDER BY created_at ASC LIMIT ?
            )""",
            (excess,),
        )
        await self.db.conn.commit()
        return cur.rowcount


class SearchRepo:
    def __init__(self, db: Database):
        self.db = db

    async def save_search(self, question: str, source: str, final_query: str,
                          total: int, iterations: int, ranked_ids: list[str]) -> int:
        cur = await self.db.conn.execute(
            """INSERT INTO search_history
                (question, source, final_query, total, iterations, ranked_ids_json)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (question, source, final_query, total, iterations, json.dumps(ranked_ids)),
        )
        await self.db.conn.commit()
        return cur.lastrowid

    async def list_history(self, limit: int = 50) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM search_history ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        out = []
        for row in await cur.fetchall():
            d = dict(row)
            d["ranked_ids"] = json.loads(d.pop("ranked_ids_json", "[]"))
            out.append(d)
        return out


class PreferencesRepo:
    def __init__(self, db: Database):
        self.db = db

    async def record(self, arxiv_id: str, event_type: str,
                     value: float = 0.0, duration_ms: int | None = None) -> int:
        cur = await self.db.conn.execute(
            """INSERT INTO preference_events
                (arxiv_id, event_type, value, duration_ms) VALUES (?, ?, ?, ?)""",
            (arxiv_id, event_type, value, duration_ms),
        )
        await self.db.conn.commit()
        return cur.lastrowid

    async def list_events(self, limit: int = 10000, arxiv_id: str | None = None,
                          event_type: str | None = None) -> list[dict]:
        clauses: list[str] = []
        params: list = []
        if arxiv_id is not None:
            clauses.append("arxiv_id = ?")
            params.append(arxiv_id)
        if event_type is not None:
            clauses.append("event_type = ?")
            params.append(event_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cur = await self.db.conn.execute(
            f"SELECT * FROM preference_events {where} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        )
        return [dict(r) for r in await cur.fetchall()]

    async def liked_ids(self, limit: int = 100) -> list[str]:
        cur = await self.db.conn.execute(
            """SELECT DISTINCT arxiv_id FROM preference_events
            WHERE event_type IN ('like', 'bookmark')
            ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        )
        return [r["arxiv_id"] for r in await cur.fetchall()]

    async def clear_all(self) -> int:
        cur = await self.db.conn.execute("SELECT COUNT(*) FROM preference_events")
        count = (await cur.fetchone())[0]
        await self.db.conn.execute("DELETE FROM preference_events")
        await self.db.conn.commit()
        return count


class ProfileRepo:
    def __init__(self, db: Database):
        self.db = db

    async def get(self) -> dict:
        cur = await self.db.conn.execute("SELECT * FROM user_profile WHERE id = 1")
        row = await cur.fetchone()
        if row is None:
            await self.db.conn.execute("INSERT OR IGNORE INTO user_profile (id) VALUES (1)")
            await self.db.conn.commit()
            cur = await self.db.conn.execute("SELECT * FROM user_profile WHERE id = 1")
            row = await cur.fetchone()
        d = dict(row)
        d["top_categories"] = json.loads(d.pop("top_categories_json", "{}"))
        d["top_keywords"] = json.loads(d.pop("top_keywords_json", "[]"))
        d["preferred_years"] = json.loads(d.pop("preferred_years_json", "[]"))
        d["topic_vector"] = json.loads(d.pop("topic_vector_json", "[]"))
        return d

    async def update(self, data: dict) -> None:
        set_parts: list[str] = []
        params: dict = {}
        for key in ("top_categories", "top_keywords", "preferred_years", "topic_vector"):
            if key in data:
                set_parts.append(f"{key}_json = :{key}")
                params[key] = json.dumps(data[key])
        for key in ("quality_threshold", "total_interactions"):
            if key in data:
                set_parts.append(f"{key} = :{key}")
                params[key] = data[key]
        if not set_parts:
            return
        set_parts.append("updated_at = datetime('now')")
        await self.db.conn.execute(
            f"UPDATE user_profile SET {', '.join(set_parts)} WHERE id = 1", params
        )
        await self.db.conn.commit()

    async def reset(self) -> None:
        await self.db.conn.execute(
            """UPDATE user_profile SET
                top_categories_json = '{}', top_keywords_json = '[]',
                quality_threshold = 5.0, topic_vector_json = '[]',
                total_interactions = 0, updated_at = datetime('now')
            WHERE id = 1"""
        )
        await self.db.conn.commit()


class SettingsRepo:
    def __init__(self, db: Database):
        self.db = db

    async def get(self, key: str) -> str | None:
        cur = await self.db.conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = await cur.fetchone()
        return row["value"] if row else None

    async def set(self, key: str, value: str) -> None:
        await self.db.conn.execute(
            """INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')""",
            (key, value),
        )
        await self.db.conn.commit()

    async def all(self) -> dict[str, str]:
        cur = await self.db.conn.execute("SELECT key, value FROM settings")
        return {r["key"]: r["value"] for r in await cur.fetchall()}


class SubscriptionsRepo:
    def __init__(self, db: Database):
        self.db = db

    async def create(self, keywords: list[str], categories: list[str],
                     frequency: str = "daily") -> int:
        cur = await self.db.conn.execute(
            """INSERT INTO subscription_configs (keywords_json, categories_json, frequency)
            VALUES (?, ?, ?)""",
            (json.dumps(keywords), json.dumps(categories), frequency),
        )
        await self.db.conn.commit()
        return cur.lastrowid

    async def list_all(self) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM subscription_configs ORDER BY created_at DESC"
        )
        return [_unpack_subscription_row(dict(r)) for r in await cur.fetchall()]

    async def update(self, sub_id: int, data: dict) -> bool:
        set_parts: list[str] = []
        params: dict = {"sub_id": sub_id}
        for field in ("keywords", "categories"):
            if field in data:
                set_parts.append(f"{field}_json = :{field}")
                params[field] = json.dumps(data[field])
        for field in ("frequency", "last_run", "enabled"):
            if field in data:
                set_parts.append(f"{field} = :{field}")
                params[field] = data[field]
        if not set_parts:
            return False
        cur = await self.db.conn.execute(
            f"UPDATE subscription_configs SET {', '.join(set_parts)} WHERE id = :sub_id",
            params,
        )
        await self.db.conn.commit()
        return cur.rowcount > 0

    async def delete(self, sub_id: int) -> bool:
        cur = await self.db.conn.execute(
            "DELETE FROM subscription_configs WHERE id = ?", (sub_id,)
        )
        await self.db.conn.commit()
        return cur.rowcount > 0

    async def active(self) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM subscription_configs WHERE enabled = 1 ORDER BY created_at DESC"
        )
        return [_unpack_subscription_row(dict(r)) for r in await cur.fetchall()]

    async def mark_run(self, sub_id: int, ts: str) -> None:
        await self.db.conn.execute(
            "UPDATE subscription_configs SET last_run = ? WHERE id = ?", (ts, sub_id)
        )
        await self.db.conn.commit()


class RecLogRepo:
    def __init__(self, db: Database):
        self.db = db

    async def save_batch(self, recs: list[dict]) -> None:
        for rec in recs:
            await self.db.conn.execute(
                "INSERT INTO recommendation_log (arxiv_id, strategy, score) VALUES (?, ?, ?)",
                (rec["arxiv_id"], rec["strategy"], rec.get("score", 0.0)),
            )
        await self.db.conn.commit()

    async def recent(self, limit: int = 20) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM recommendation_log ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in await cur.fetchall()]


class StatsRepo:
    def __init__(self, db: Database):
        self.db = db

    async def stats(self) -> dict:
        async def count(sql: str, params: tuple = ()) -> int:
            cur = await self.db.conn.execute(sql, params)
            return (await cur.fetchone())[0]

        return {
            "total_searches": await count("SELECT COUNT(*) FROM search_history"),
            "total_likes": await count(
                "SELECT COUNT(*) FROM preference_events WHERE event_type = 'like'"
            ),
            "total_bookmarks": await count(
                "SELECT COUNT(*) FROM preference_events WHERE event_type = 'bookmark'"
            ),
            "total_cached_papers": await count("SELECT COUNT(*) FROM paper_cache"),
        }
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/infra/test_db.py -v`
Expected: 9 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/infra/db backend/tests/infra
git commit -m "feat(infra): sqlite database with migrations and repositories"
```

---

### Task 8: services — scoring_service

**Files:**
- Create: `backend/app/services/__init__.py`（空）
- Create: `backend/app/services/scoring_service.py`
- Create: `backend/tests/services/__init__.py`（空）、`backend/tests/services/fakes.py`
- Create: `backend/tests/services/test_scoring_service.py`

**Interfaces:**
- Consumes: `domain.scoring.{build_scoring_messages, parse_scores}`、`domain.models.QualityScore`、`infra.db.repositories.PapersRepo`、`infra.llm.base.LLMClient`、`config.AgentConfig`、`events.Emitter`。
- Produces: `ScoringService(llm, config, papers)`，方法：
  - `async score(question: str, papers: list[dict], emit: Emitter = noop_emit, force: bool = False) -> dict[str, dict]` —— 返回 `{arxiv_id: {quality_score, quality_reasoning, quality_novelty, quality_rigor, quality_impact, quality_timestamp}}`；新鲜缓存（`quality_cache_days` 内）不重评；单批失败仅丢失该批评分，不抛异常。
  - `async rescore(question: str, papers: list[dict], emit: Emitter = noop_emit) -> dict[str, dict]`（等价 `force=True`）。

- [ ] **Step 1: 写 fakes 与失败测试**

`backend/tests/services/fakes.py`：

```python
"""Shared test fakes: scripted LLM and fake provider."""

from app.infra.sources.base import ProviderSearchResult, RetrievalCapabilities, SearchMetadata


class ScriptedLLM:
    """Returns scripted responses in order. Raises scripted exceptions as-is."""

    def __init__(self, responses: list):
        self.responses = list(responses)
        self.calls: list[list[dict]] = []

    async def chat(self, messages, temperature=0.3):
        self.calls.append(messages)
        if not self.responses:
            raise RuntimeError("no scripted response left")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    async def chat_stream(self, messages, temperature=0.3):
        text = await self.chat(messages, temperature)
        for ch in text:
            yield ch

    @property
    def last_response_info(self):
        return {"status": 200, "elapsed_ms": 1, "model": "fake", "attempts": 1}


class FakeProvider:
    """Fake arXiv provider. ``totals`` are consumed on relevance-lane calls."""

    def __init__(self, totals: list[int] | None = None, hits: list | None = None):
        self.totals = list(totals or [])
        self.hits = hits or []
        self.calls: list[dict] = []

    def retrieval_capabilities(self):
        return RetrievalCapabilities(source="arxiv", lanes=("relevance", "recent"), max_lane_limit=100)

    async def search(self, query, limit=50, page=0, lane="relevance"):
        self.calls.append({"query": query, "lane": lane, "page": page, "limit": limit})
        total = self.totals.pop(0) if (lane == "relevance" and self.totals) else 0
        return ProviderSearchResult(
            metadata=SearchMetadata(total=total, page=page + 1, limit=limit),
            hits=list(self.hits),
        )
```

`backend/tests/services/test_scoring_service.py`：

```python
import pytest

from app.config import AgentConfig
from app.infra.db.database import Database
from app.infra.db.repositories import PapersRepo
from app.services.scoring_service import ScoringService
from tests.services.fakes import ScriptedLLM

SCORE_JSON = '[{"arxiv_id": "a1", "quality_score": 8, "reasoning": "r", "novelty": 7, "rigor": 8, "impact": 9}]'


def _paper(aid="a1", **kw):
    return {"arxiv_id": aid, "title": "T", "authors": [], "abstract": "A", "year": 2024,
            "primary_category": "cs.CL", **kw}


@pytest.fixture
async def papers_repo(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield PapersRepo(db)
    await db.close()


async def test_scores_and_persists(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    llm = ScriptedLLM([SCORE_JSON])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.score("q", [_paper()])
    assert out["a1"]["quality_score"] == 8.0
    assert out["a1"]["quality_reasoning"] == "r"
    got = await papers_repo.get("a1")
    assert got["quality_score"] == 8.0
    assert got["quality_novelty"] == 7.0
    assert len(llm.calls) == 1


async def test_fresh_cache_skips_llm(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    await papers_repo.update_quality_scores({
        "a1": {"quality_score": 9.0, "quality_reasoning": "cached", "quality_timestamp": "2999-01-01T00:00:00+00:00"}
    })
    paper = await papers_repo.get("a1")
    llm = ScriptedLLM([])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.score("q", [paper])
    assert out["a1"]["quality_score"] == 9.0
    assert llm.calls == []


async def test_force_rescore_ignores_cache(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    await papers_repo.update_quality_scores({
        "a1": {"quality_score": 9.0, "quality_timestamp": "2999-01-01T00:00:00+00:00"}
    })
    paper = await papers_repo.get("a1")
    llm = ScriptedLLM([SCORE_JSON])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.rescore("q", [paper])
    assert out["a1"]["quality_score"] == 8.0
    assert len(llm.calls) == 1


async def test_batch_failure_is_isolated(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper("a1"))
    await papers_repo.save_metadata(_paper("a2"))
    cfg.quality_batch_size = 1
    cfg.quality_concurrency = 1
    failed_paper = '[{"arxiv_id": "a1", "quality_score": 5}]'
    llm = ScriptedLLM([RuntimeError("boom"), failed_paper])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.score("q", [_paper("a1"), _paper("a2")])
    assert "a1" in out or "a2" in out  # one failed, the other succeeded
    assert len(out) == 1


async def test_cached_fields_shape_matches_service_output(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    await papers_repo.update_quality_scores({
        "a1": {"quality_score": 9.0, "quality_reasoning": "c", "quality_novelty": 8.0,
               "quality_rigor": 9.0, "quality_impact": 9.0,
               "quality_timestamp": "2999-01-01T00:00:00+00:00"}
    })
    paper = await papers_repo.get("a1")
    out = await ScoringService(ScriptedLLM([]), cfg, papers_repo).score("q", [paper])
    assert set(out["a1"]) == {"quality_score", "quality_reasoning", "quality_novelty",
                              "quality_rigor", "quality_impact", "quality_timestamp"}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/services/test_scoring_service.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 scoring_service.py**

`backend/app/services/scoring_service.py`：

```python
"""Quality scoring service: TTL-aware caching, batching, persistence."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from .. import events
from ..config import AgentConfig
from ..domain import scoring as scoring_domain
from ..domain.models import QualityScore
from ..events import Emitter, noop_emit
from ..infra.db.repositories import PapersRepo
from ..infra.llm.base import LLMClient

QUALITY_KEYS = (
    "quality_score", "quality_reasoning", "quality_novelty",
    "quality_rigor", "quality_impact", "quality_timestamp",
)


def score_to_fields(qs: QualityScore, timestamp: str) -> dict:
    return {
        "quality_score": qs.quality_score,
        "quality_reasoning": qs.reasoning,
        "quality_novelty": qs.novelty,
        "quality_rigor": qs.rigor,
        "quality_impact": qs.impact,
        "quality_timestamp": timestamp,
    }


def _is_fresh(timestamp: str | None, days: int, now: datetime) -> bool:
    if not timestamp:
        return False
    try:
        dt = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return False
    return now - dt <= timedelta(days=days)


class ScoringService:
    def __init__(self, llm: LLMClient, config: AgentConfig, papers: PapersRepo):
        self.llm = llm
        self.config = config
        self.papers = papers

    async def score(
        self, question: str, papers: list[dict],
        emit: Emitter = noop_emit, force: bool = False,
    ) -> dict[str, dict]:
        """Return {arxiv_id: quality fields} for every paper with cached or new scores."""
        if not papers:
            return {}
        now = datetime.now(timezone.utc)
        results: dict[str, dict] = {}
        to_score: list[dict] = []
        for p in papers:
            aid = p.get("arxiv_id", "")
            if not aid:
                continue
            cached = {k: p.get(k) for k in QUALITY_KEYS}
            if (not force and cached["quality_score"] is not None
                    and _is_fresh(cached["quality_timestamp"], self.config.quality_cache_days, now)):
                results[aid] = cached
            else:
                to_score.append(p)
        if not to_score:
            return results

        await emit(events.log_event(f"正在为 {len(to_score)} 篇论文评分..."))
        batch_size = max(1, self.config.quality_batch_size)
        batches = [to_score[i:i + batch_size] for i in range(0, len(to_score), batch_size)]
        sem = asyncio.Semaphore(max(1, self.config.quality_concurrency))
        newly: dict[str, QualityScore] = {}

        async def score_batch(idx: int, batch: list[dict]) -> None:
            async with sem:
                try:
                    messages = scoring_domain.build_scoring_messages(question, batch)
                    raw = await asyncio.wait_for(
                        self.llm.chat(messages, temperature=0.1),
                        timeout=self.config.quality_timeout_seconds,
                    )
                    newly.update(scoring_domain.parse_scores(raw))
                    await emit(events.log_event(f"评分批次 {idx + 1}/{len(batches)} 完成"))
                except Exception as exc:
                    await emit(events.log_event(f"评分批次 {idx + 1}/{len(batches)} 失败: {exc}"))

        await asyncio.gather(*(score_batch(i, b) for i, b in enumerate(batches)),
                             return_exceptions=True)

        ts = datetime.now(timezone.utc).isoformat()
        requested = {p.get("arxiv_id", "") for p in to_score}
        to_persist: dict[str, dict] = {}
        for aid, qs in newly.items():
            if aid not in requested:
                continue
            fields = score_to_fields(qs, ts)
            results[aid] = fields
            to_persist[aid] = fields
        if to_persist:
            await self.papers.update_quality_scores(to_persist)
        return results

    async def rescore(
        self, question: str, papers: list[dict], emit: Emitter = noop_emit
    ) -> dict[str, dict]:
        return await self.score(question, papers, emit, force=True)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/services/test_scoring_service.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/__init__.py backend/app/services/scoring_service.py backend/tests/services
git commit -m "feat(services): TTL-aware scoring service"
```

---

### Task 9: services — search_service（核心流水线）

**Files:**
- Create: `backend/app/services/search_service.py`
- Create: `backend/tests/services/test_search_service.py`

**Interfaces:**
- Consumes: `domain.{fusion, query, prompts}`、`domain.models.PaperRecord`、`infra.{llm.base.LLMClient, sources.base.PaperProvider}`、`services.scoring_service.ScoringService`、`infra.db.repositories.{PapersRepo, SearchRepo}`、`config.AgentConfig`、`events.Emitter`。
- Produces: `SearchService(config, llm, provider, papers_repo, search_repo, scoring)`，方法：
  - `async run(question: str, emit: Emitter = noop_emit) -> dict` —— 返回 `{question, source, final_query, total, iterations, history, ranked}`；`history` 每项 `{iteration, query, total, action}`（action ∈ `initial|broaden|narrow`）；`ranked` 每项为 paper dict + `rank` + `fusion_score` +（若有评分）`quality_*` 字段；排序：`quality_score` DESC（None 最后）→ `fusion_score` DESC。
  - `async search_more(question: str, page: int) -> dict` —— 返回 `{ranked, total, page, has_more}`。
  - `async translate_titles(titles: list[dict]) -> dict` —— 返回 `{"translations": {arxiv_id: 中文标题}}`。

- [ ] **Step 1: 写失败的测试**

`backend/tests/services/test_search_service.py`：

```python
import json

import pytest

from app.config import AgentConfig
from app.domain.models import PaperRecord
from app.infra.db.database import Database
from app.infra.db.repositories import PapersRepo, SearchRepo
from app.services.scoring_service import ScoringService
from app.services.search_service import SearchService
from tests.services.fakes import FakeProvider, ScriptedLLM

INTENT = json.dumps({"keywords_en": ["diffusion model"], "categories": ["cs.CV"], "summary": "s"})
QUERY = json.dumps({"query": 'ti:"diffusion model" AND cat:cs.CV'})
BROADEN = json.dumps({"query": 'all:"diffusion model"'})
NARROW = json.dumps({"query": 'ti:"diffusion model" AND cat:cs.CV'})


def _rec(aid: str, title: str = "", abstract: str = "") -> PaperRecord:
    return PaperRecord(uid=f"arxiv:{aid}", arxiv_id=aid,
                       title=title or f"diffusion model {aid}",
                       abstract=abstract or "diffusion model image generation",
                       categories=["cs.CV"], primary_category="cs.CV", year=2024)


@pytest.fixture
async def repos(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield PapersRepo(db), SearchRepo(db)
    await db.close()


def _svc(cfg, llm, provider, papers, search_repo):
    scoring = ScoringService(llm, cfg, papers)
    return SearchService(cfg, llm, provider, papers, search_repo, scoring)


async def test_calibration_broadens_until_in_range(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"TARGET_MIN": "20", "TARGET_MAX": "200", "MAX_ITERATIONS": "5"})
    provider = FakeProvider(totals=[3, 50], hits=[_rec("a1"), _rec("a2")])
    llm = ScriptedLLM([INTENT, QUERY, BROADEN, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("diffusion model image generation")
    assert out["final_query"] == 'all:"diffusion model"'
    assert out["iterations"] == 2
    actions = [h["action"] for h in out["history"]]
    assert actions == ["initial", "broaden"]
    assert [h["total"] for h in out["history"]] == [3, 50]
    # lanes: relevance+recent fetched for the final query
    lane_calls = [c for c in provider.calls if c["lane"] in ("relevance", "recent")]
    assert any(c["lane"] == "recent" and c["query"] == 'all:"diffusion model"' for c in lane_calls)


async def test_calibration_narrows_when_too_many(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"TARGET_MIN": "20", "TARGET_MAX": "200"})
    provider = FakeProvider(totals=[5000, 100], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY, NARROW, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert out["iterations"] == 2
    assert out["history"][1]["action"] == "narrow"


async def test_llm_intent_failure_falls_back(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([RuntimeError("down"), RuntimeError("down"), "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("扩散模型")
    assert out["ranked"]
    assert out["final_query"].startswith('all:"')
    assert out["history"][0]["iteration"] == 1


async def test_invalid_generated_query_falls_back_to_safe(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    bad_query = json.dumps({"query": "nonsense:foo bar"})
    llm = ScriptedLLM([INTENT, bad_query, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert out["final_query"] == 'all:"diffusion model"'
    assert provider.calls[0]["query"] == 'all:"diffusion model"'
    assert provider.calls[0]["lane"] == "relevance"


async def test_scoring_merges_sorts_and_caches_metadata_without_wiping(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1"), _rec("a2")])
    score_resp = ('[{"arxiv_id": "a1", "quality_score": 9}, '
                  '{"arxiv_id": "a2", "quality_score": 4}]')
    llm = ScriptedLLM([INTENT, QUERY, score_resp])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert [e["arxiv_id"] for e in out["ranked"]] == ["a1", "a2"]
    assert out["ranked"][0]["quality_score"] == 9.0
    assert out["ranked"][0]["rank"] == 1
    got = await papers.get("a1")
    assert got["quality_score"] == 9.0

    # Second run: cached scores reused (no scoring LLM call) and metadata
    # re-save must not clobber the scores.
    llm2 = ScriptedLLM([INTENT, QUERY])
    svc2 = _svc(cfg, llm2, provider, papers, search_repo)
    out2 = await svc2.run("q")
    assert out2["ranked"][0]["quality_score"] == 9.0
    got2 = await papers.get("a1")
    assert got2["quality_score"] == 9.0
    assert len(llm2.calls) == 2  # intent + query only, no scoring call


async def test_scoring_disabled_skips_llm_scores(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1", "QUALITY_SCORING_ENABLED": "false"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert "quality_score" not in out["ranked"][0]
    assert out["ranked"][0]["fusion_score"] > 0


async def test_search_history_saved(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    await svc.run("q")
    hist = await search_repo.list_history(10)
    assert hist[0]["question"] == "q"
    assert hist[0]["ranked_ids"] == ["a1"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/services/test_search_service.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 search_service.py**

`backend/app/services/search_service.py`：

```python
"""Search pipeline orchestration: intent → query → calibration → lanes → RRF → scoring."""

from __future__ import annotations

import asyncio
import json
import re

from .. import events
from ..config import AgentConfig
from ..domain import fusion, query as query_domain
from ..domain.models import PaperRecord
from ..domain.prompts import (
    SYSTEM_ARXIV_QUERY_BROADEN,
    SYSTEM_ARXIV_QUERY_GENERATION,
    SYSTEM_ARXIV_QUERY_NARROW,
    SYSTEM_INTENT_ANALYSIS,
)
from ..events import Emitter, noop_emit
from ..infra.db.repositories import PapersRepo, SearchRepo
from ..infra.llm.base import LLMClient
from ..infra.sources.base import PaperProvider
from .scoring_service import ScoringService

_POOL_MAX = 3000


def _extract_json(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _distance_to_range(total: int, lo: int, hi: int) -> int:
    if total < lo:
        return lo - total
    if total > hi:
        return total - hi
    return 0


class SearchService:
    def __init__(
        self,
        config: AgentConfig,
        llm: LLMClient,
        provider: PaperProvider,
        papers_repo: PapersRepo,
        search_repo: SearchRepo,
        scoring: ScoringService,
    ):
        self.config = config
        self.llm = llm
        self.provider = provider
        self.papers = papers_repo
        self.search_repo = search_repo
        self.scoring = scoring

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self, question: str, emit: Emitter = noop_emit) -> dict:
        # 1. intent analysis
        await emit(events.stage_event("intent", "processing"))
        await emit(events.log_event("AI 正在分析研究意图..."))
        intent = await self._analyze_intent(question)
        await emit(events.stage_event("intent", "complete"))

        # 2. query generation
        await emit(events.stage_event("query", "processing"))
        query = await self._generate_query(question, intent)
        await emit(events.stage_event("query", "complete", query=query))

        # 3. iterative calibration
        await emit(events.stage_event("calibrate", "processing"))
        final_query, total, history = await self._iterative_search(question, intent, query, emit)
        await emit(events.stage_event("calibrate", "complete", query=final_query, total=total))

        # 4. multi-lane retrieval
        await emit(events.stage_event("retrieve", "processing"))
        lane_docs = await self._multi_lane_retrieve(final_query, emit)
        await emit(events.stage_event("retrieve", "complete"))

        # 5. RRF fusion (lexical query = original question + English keywords)
        lexical_query = self._lexical_query(question, intent)
        fused = await asyncio.to_thread(
            fusion.fuse_candidates_rrf, lexical_query, lane_docs, _POOL_MAX
        )
        pairs = fused[: self.config.quality_top_n]
        entries = [p.to_dict() for p, _ in pairs]
        fusion_scores = [s for _, s in pairs]
        await emit(events.log_event(f"融合完成，候选 {len(entries)} 篇"))

        # 6. quality scoring (default on)
        scores: dict[str, dict] = {}
        if self.config.quality_scoring_enabled and entries:
            await emit(events.stage_event("scoring", "processing"))
            scores = await self.scoring.score(question, entries, emit)
            await emit(events.stage_event("scoring", "complete"))

        # 7. assemble + sort: quality_score DESC (None last) → fusion_score DESC
        ranked: list[dict] = []
        for entry, fscore in zip(entries, fusion_scores):
            entry["fusion_score"] = fscore
            q = scores.get(entry.get("arxiv_id", ""))
            if q:
                entry.update(q)
            ranked.append(entry)
        ranked.sort(
            key=lambda e: (
                e.get("quality_score") is not None,
                e.get("quality_score") or 0.0,
                e.get("fusion_score") or 0.0,
            ),
            reverse=True,
        )
        for i, entry in enumerate(ranked, start=1):
            entry["rank"] = i

        # 8. persistence — metadata ONLY (never touches quality columns)
        for entry in ranked:
            try:
                await self.papers.save_metadata(entry)
            except Exception:
                pass
        try:
            await self.search_repo.save_search(
                question, "arxiv", final_query, len(ranked), len(history),
                [e.get("arxiv_id", "") for e in ranked],
            )
        except Exception:
            pass
        try:
            if await self.papers.count() > self.config.paper_cache_max:
                await self.papers.prune(self.config.paper_cache_max)
        except Exception:
            pass

        return {
            "question": question,
            "source": "arxiv",
            "final_query": final_query,
            "total": len(ranked),
            "iterations": len(history),
            "history": history,
            "ranked": ranked,
        }

    async def search_more(self, question: str, page: int) -> dict:
        result = await self.provider.search(question, limit=50, page=page - 1, lane="relevance")
        papers = [p.to_dict() for p in result.hits]
        for p in papers:
            try:
                await self.papers.save_metadata(p)
            except Exception:
                pass
        return {
            "ranked": papers,
            "total": result.metadata.total,
            "page": page,
            "has_more": (page * 50) < result.metadata.total,
        }

    async def translate_titles(self, titles: list[dict]) -> dict:
        if not titles:
            return {"translations": {}}
        lines = "\n".join(
            f"{i + 1}. [{t['arxiv_id']}] {t['title']}" for i, t in enumerate(titles[:50])
        )
        prompt = (
            f"将以下英文学术论文标题翻译成简洁、专业的中文。保持术语准确。\n\n{lines}\n\n"
            '返回JSON格式: {"translations": {"arxiv_id": "中文标题", ...}}\n'
            "只返回JSON，不要有其他文字。"
        )
        raw = await self.llm.chat([{"role": "user", "content": prompt}], temperature=0.1)
        parsed = _extract_json(raw)
        if parsed and isinstance(parsed.get("translations"), dict):
            return {"translations": parsed["translations"]}
        return {"translations": {}}

    # ------------------------------------------------------------------
    # Pipeline steps
    # ------------------------------------------------------------------

    async def _analyze_intent(self, question: str) -> dict:
        default = {"keywords_en": [], "categories": [], "summary": question}
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": SYSTEM_INTENT_ANALYSIS},
                    {"role": "user", "content": question},
                ],
                temperature=0.2,
            )
        except Exception:
            return default
        parsed = _extract_json(raw) or {}
        kws = parsed.get("keywords_en")
        cats = parsed.get("categories")
        return {
            "keywords_en": [str(k) for k in kws][:6] if isinstance(kws, list) else [],
            "categories": [str(c) for c in cats][:3] if isinstance(cats, list) else [],
            "summary": str(parsed.get("summary") or question),
        }

    async def _generate_query(self, question: str, intent: dict) -> str:
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": SYSTEM_ARXIV_QUERY_GENERATION},
                    {
                        "role": "user",
                        "content": (
                            f"研究问题: {question}\n"
                            f"意图分析: {json.dumps(intent, ensure_ascii=False)}"
                        ),
                    },
                ],
                temperature=0.3,
            )
            parsed = _extract_json(raw) or {}
            validated = query_domain.validate_arxiv_query(str(parsed.get("query", "")))
            if validated:
                return validated
        except Exception:
            pass
        fallback = query_domain.build_fallback_query(intent.get("keywords_en") or [question])
        if fallback:
            return fallback
        escaped = query_domain.escape_term(question)
        return f'all:"{escaped}"' if escaped else "all:the"

    def _lane_limit(self) -> int:
        caps = self.provider.retrieval_capabilities()
        return max(1, min(self.config.retrieval_lane_limit, caps.max_lane_limit))

    async def _iterative_search(
        self, question: str, intent: dict, initial_query: str, emit: Emitter
    ) -> tuple[str, int, list[dict]]:
        query = initial_query
        history: list[dict] = []
        lo, hi = self.config.target_min, self.config.target_max
        max_iters = max(1, self.config.max_iterations)
        best: tuple[int, str, int] | None = None
        action = "initial"

        for iteration in range(1, max_iters + 1):
            await emit(events.log_event(f"开始第 {iteration} 轮 arXiv 检索..."))
            result = await self.provider.search(query, limit=self._lane_limit(), lane="relevance")
            total = result.metadata.total
            history.append(
                {"iteration": iteration, "query": query, "total": total, "action": action}
            )
            await emit(events.log_event(f"第 {iteration} 轮命中 {total} 篇（目标 {lo}~{hi}）"))
            dist = _distance_to_range(total, lo, hi)
            if best is None or dist < best[0]:
                best = (dist, query, total)
            if dist == 0 or iteration == max_iters:
                break
            feedback = f"当前查询命中 {total} 篇，目标范围 {lo}~{hi}"
            if total < lo:
                new_query = await self._adjust_query(
                    SYSTEM_ARXIV_QUERY_BROADEN, question, intent, query, feedback
                )
                next_action = "broaden"
            else:
                new_query = await self._adjust_query(
                    SYSTEM_ARXIV_QUERY_NARROW, question, intent, query, feedback
                )
                next_action = "narrow"
            if not new_query or new_query == query:
                break
            query, action = new_query, next_action

        if best is not None:
            return best[1], best[2], history
        return query, 0, history

    async def _adjust_query(
        self, system_prompt: str, question: str, intent: dict,
        current: str, feedback: str,
    ) -> str:
        try:
            raw = await self.llm.chat(
                [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": (
                            f"研究问题: {question}\n"
                            f"意图: {json.dumps(intent, ensure_ascii=False)}\n"
                            f"当前查询: {current}\n状态: {feedback}"
                        ),
                    },
                ],
                temperature=0.3,
            )
        except Exception:
            return ""
        parsed = _extract_json(raw) or {}
        return query_domain.validate_arxiv_query(str(parsed.get("query", ""))) or ""

    async def _multi_lane_retrieve(
        self, query: str, emit: Emitter
    ) -> dict[str, list[PaperRecord]]:
        caps = self.provider.retrieval_capabilities()
        limit = self._lane_limit()

        async def fetch(lane: str) -> tuple[str, list[PaperRecord]]:
            try:
                res = await self.provider.search(query, limit=limit, lane=lane)
                return lane, res.hits
            except Exception as exc:
                await emit(events.log_event(f"检索通道 {lane} 失败: {exc}"))
                return lane, []

        results = await asyncio.gather(*(fetch(lane) for lane in caps.lanes))
        return {lane: hits for lane, hits in results}

    @staticmethod
    def _lexical_query(question: str, intent: dict) -> str:
        keywords = intent.get("keywords_en") or []
        return " ".join([question, *keywords]).strip()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/services/test_search_service.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/search_service.py backend/tests/services/test_search_service.py
git commit -m "feat(services): full agentic search pipeline with calibration and scoring"
```

---

### Task 10: services — profile_service / recommend_service

**Files:**
- Create: `backend/app/services/profile_service.py`
- Create: `backend/app/services/recommend_service.py`
- Create: `backend/tests/services/test_profile_and_recommend.py`

**Interfaces:**
- Consumes: `domain.profile.build_profile_data`、`infra.db.repositories.*`、`infra.sources.base.PaperProvider`。
- Produces:
  - `ProfileService(preferences: PreferencesRepo, profile: ProfileRepo, papers: PapersRepo)`：`async rebuild() -> dict`、`async record_preference(arxiv_id, event_type, value=1.0, duration_ms=None) -> None`、`async clear() -> int`、`async get() -> dict`。
  - `RecommendService(config, papers: PapersRepo, profile_repo: ProfileRepo, preferences: PreferencesRepo, subscriptions: SubscriptionsRepo, reclog: RecLogRepo, provider: PaperProvider)`：`async recommend(limit=20, save_log=False) -> list[dict]`（每项 `{paper, reason, strategy, score}`）；冷启动在无已评分缓存时从订阅分类（默认 `cs.AI/cs.CL/cs.LG/cs.CV`）向 `recent` lane 抓取并缓存。

- [ ] **Step 1: 写失败的测试**

`backend/tests/services/test_profile_and_recommend.py`：

```python
import pytest

from app.config import AgentConfig
from app.domain.models import PaperRecord
from app.infra.db.database import Database
from app.infra.db.repositories import (
    PapersRepo, PreferencesRepo, ProfileRepo, RecLogRepo, SubscriptionsRepo,
)
from app.services.profile_service import ProfileService
from app.services.recommend_service import RecommendService
from tests.services.fakes import FakeProvider


@pytest.fixture
async def repos(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield {
        "papers": PapersRepo(db),
        "prefs": PreferencesRepo(db),
        "profile": ProfileRepo(db),
        "subs": SubscriptionsRepo(db),
        "reclog": RecLogRepo(db),
    }
    await db.close()


PAPER = {"arxiv_id": "a1", "title": "quantum error correction", "authors": [], "abstract": "",
         "year": 2024, "primary_category": "cs.CL", "categories": ["cs.CL"]}


async def test_profile_service_record_and_rebuild(repos):
    await repos["papers"].save_metadata(PAPER)
    svc = ProfileService(repos["prefs"], repos["profile"], repos["papers"])
    await svc.record_preference("a1", "like", 1.0)
    prof = await svc.get()
    assert prof["top_categories"] == {"cs.CL": 1.0}
    assert "quantum" in prof["top_keywords"]
    assert prof["total_interactions"] == 1
    deleted = await svc.clear()
    assert deleted == 1
    prof = await svc.get()
    assert prof["total_interactions"] == 0
    assert prof["top_categories"] == {}


async def test_cold_start_falls_back_to_recent_arxiv(repos):
    cfg = AgentConfig.load(_env={})
    provider = FakeProvider(hits=[
        PaperRecord(uid="arxiv:x1", arxiv_id="x1", title="T1", categories=["cs.CL"], primary_category="cs.CL"),
        PaperRecord(uid="arxiv:x2", arxiv_id="x2", title="T2", categories=["cs.AI"], primary_category="cs.AI"),
    ])
    svc = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                           repos["subs"], repos["reclog"], provider)
    recs = await svc.recommend(10)
    assert len(recs) == 2
    assert recs[0]["strategy"] == "cold_start"
    assert recs[0]["reason"]
    assert provider.calls[0]["lane"] == "recent"
    assert "cat:cs.AI" in provider.calls[0]["query"]
    # picked up from subscription categories when present
    await repos["subs"].create(["kw"], ["cs.RO"], "daily")
    provider2 = FakeProvider(hits=[])
    svc2 = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                            repos["subs"], repos["reclog"], provider2)
    await svc2.recommend(10)
    assert provider2.calls[0]["query"] == "cat:cs.RO"


async def test_cold_start_prefers_scored_cache(repos):
    cfg = AgentConfig.load(_env={})
    await repos["papers"].save_metadata(PAPER)
    await repos["papers"].update_quality_scores({"a1": {"quality_score": 8.0}})
    provider = FakeProvider(hits=[])
    svc = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                           repos["subs"], repos["reclog"], provider)
    recs = await svc.recommend(5)
    assert recs[0]["paper"]["arxiv_id"] == "a1"
    assert recs[0]["score"] == 8.0
    assert provider.calls == []


async def test_warm_content_recommendation_and_log(repos):
    cfg = AgentConfig.load(_env={})
    await repos["papers"].save_metadata(PAPER)
    svc = ProfileService(repos["prefs"], repos["profile"], repos["papers"])
    # 10+ interactions → warm path
    for _ in range(10):
        await repos["prefs"].record("a1", "like", 1.0)
    await svc.rebuild()
    provider = FakeProvider(hits=[])
    rec = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                           repos["subs"], repos["reclog"], provider)
    recs = await rec.recommend(10, save_log=True)
    assert any(r["strategy"] in ("content", "collaborative", "explore") for r in recs)
    assert len(await repos["reclog"].recent(50)) == len(recs)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/services/test_profile_and_recommend.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现**

`backend/app/services/profile_service.py`：

```python
"""User profile service: records preference events and rebuilds the profile."""

from __future__ import annotations

from ..domain.profile import build_profile_data
from ..infra.db.repositories import PapersRepo, PreferencesRepo, ProfileRepo


class ProfileService:
    def __init__(self, preferences: PreferencesRepo, profile: ProfileRepo, papers: PapersRepo):
        self.preferences = preferences
        self.profile = profile
        self.papers = papers

    async def get(self) -> dict:
        return await self.profile.get()

    async def rebuild(self) -> dict:
        events = await self.preferences.list_events(limit=10000)
        ids = list({e["arxiv_id"] for e in events})
        papers = await self.papers.get_many(ids)
        data = build_profile_data(events, papers)
        await self.profile.update(data)
        return await self.profile.get()

    async def record_preference(
        self, arxiv_id: str, event_type: str, value: float = 1.0,
        duration_ms: int | None = None,
    ) -> None:
        await self.preferences.record(arxiv_id, event_type, value, duration_ms)
        await self.rebuild()

    async def clear(self) -> int:
        deleted = await self.preferences.clear_all()
        await self.profile.reset()
        return deleted
```

`backend/app/services/recommend_service.py`：

```python
"""Hybrid recommendation service."""

from __future__ import annotations

from ..config import AgentConfig
from ..infra.db.repositories import (
    PapersRepo, PreferencesRepo, ProfileRepo, RecLogRepo, SubscriptionsRepo,
)
from ..infra.sources.base import PaperProvider

_DEFAULT_CATEGORIES = ["cs.AI", "cs.CL", "cs.LG", "cs.CV"]


class RecommendService:
    def __init__(
        self,
        config: AgentConfig,
        papers: PapersRepo,
        profile_repo: ProfileRepo,
        preferences: PreferencesRepo,
        subscriptions: SubscriptionsRepo,
        reclog: RecLogRepo,
        provider: PaperProvider,
    ):
        self.config = config
        self.papers = papers
        self.profile_repo = profile_repo
        self.preferences = preferences
        self.subscriptions = subscriptions
        self.reclog = reclog
        self.provider = provider

    async def recommend(self, limit: int = 20, save_log: bool = False) -> list[dict]:
        profile = await self.profile_repo.get()
        if profile.get("total_interactions", 0) < 10:
            recs = await self._cold_start(limit)
        else:
            content_n = int(limit * 0.6)
            collab_n = int(limit * 0.3)
            explore_n = limit - content_n - collab_n
            recs = self._interleave(
                await self._content_recommend(profile, content_n),
                await self._collaborative_filter(profile, collab_n),
                await self._explore_diverse(profile, explore_n),
            )
        recs = self._dedupe(recs)
        if save_log and recs:
            await self.reclog.save_batch(
                [
                    {
                        "arxiv_id": r["paper"].get("arxiv_id", ""),
                        "strategy": r["strategy"],
                        "score": r.get("score", 0.0),
                    }
                    for r in recs
                ]
            )
        return recs

    # ── Cold start ───────────────────────────────────────────────────────

    async def _cold_start(self, limit: int) -> list[dict]:
        papers = await self.papers.get_random_scored(limit * 2)
        if papers:
            return [
                {
                    "paper": p,
                    "reason": "精选高含金量论文",
                    "strategy": "cold_start",
                    "score": p.get("quality_score") or 0.0,
                }
                for p in papers[:limit]
            ]
        # No scored cache yet → fetch fresh arXiv preprints from subscribed
        # (or default) categories so the feed is never empty.
        try:
            cats = await self._cold_start_categories()
            query = " OR ".join(f"cat:{c}" for c in cats)
            result = await self.provider.search(
                query, limit=min(limit * 3, 100), lane="recent"
            )
        except Exception:
            return []
        recs: list[dict] = []
        for paper in result.hits[:limit]:
            d = paper.to_dict()
            try:
                await self.papers.save_metadata(d)
            except Exception:
                pass
            d.pop("raw", None)
            recs.append(
                {
                    "paper": d,
                    "reason": "arXiv 最新预印本",
                    "strategy": "cold_start",
                    "score": 0.0,
                }
            )
        return recs

    async def _cold_start_categories(self) -> list[str]:
        try:
            subs = await self.subscriptions.active()
        except Exception:
            subs = []
        cats: list[str] = []
        for sub in subs:
            for c in sub.get("categories") or []:
                if c and c not in cats:
                    cats.append(c)
        if not cats:
            cats = list(_DEFAULT_CATEGORIES)
        return cats[:5]

    # ── Content / collaborative / explore ────────────────────────────────

    async def _content_recommend(self, profile: dict, n: int) -> list[dict]:
        top_categories = profile.get("top_categories", {})
        num_cats = min(3, len(top_categories))
        if num_cats == 0 or n <= 0:
            return []
        per_cat = max(5, n // num_cats)
        excluded = set(await self.preferences.liked_ids(limit=200))
        recs: list[dict] = []
        for cat, weight in sorted(top_categories.items(), key=lambda kv: -kv[1])[:3]:
            try:
                papers = await self.papers.get_by_category(cat, per_cat * 2)
            except Exception:
                continue
            for p in papers:
                if p["arxiv_id"] in excluded:
                    continue
                recs.append(
                    {
                        "paper": p,
                        "reason": f"基于你感兴趣的 {cat} 领域",
                        "strategy": "content",
                        "score": weight * (p.get("quality_score") or 5.0) / 10.0,
                    }
                )
                if len(recs) >= n:
                    return recs[:n]
        return recs[:n]

    async def _collaborative_filter(self, profile: dict, n: int) -> list[dict]:
        if n <= 0:
            return []
        liked = set(await self.preferences.liked_ids(limit=50))
        recs: list[dict] = []
        for cat in profile.get("top_categories", {}):
            papers = await self.papers.get_by_category(cat, 10)
            for p in papers:
                if p["arxiv_id"] in liked:
                    continue
                recs.append(
                    {
                        "paper": p,
                        "reason": "同类热门论文",
                        "strategy": "collaborative",
                        "score": (p.get("quality_score") or 5.0) / 10.0,
                    }
                )
                if len(recs) >= n:
                    return recs[:n]
        return recs[:n]

    async def _explore_diverse(self, profile: dict, n: int) -> list[dict]:
        if n <= 0:
            return []
        papers = await self.papers.get_random_scored(n * 2)
        top_cats = set(profile.get("top_categories", {}))
        recs: list[dict] = []
        for p in papers:
            if p.get("primary_category") in top_cats and len(papers) > n:
                continue
            recs.append(
                {
                    "paper": p,
                    "reason": "拓展视野的精选论文",
                    "strategy": "explore",
                    "score": (p.get("quality_score") or 5.0) / 10.0 * 0.5,
                }
            )
            if len(recs) >= n:
                break
        return recs[:n]

    @staticmethod
    def _interleave(*groups: list[dict]) -> list[dict]:
        result: list[dict] = []
        max_len = max((len(g) for g in groups), default=0)
        for i in range(max_len):
            for g in groups:
                if i < len(g):
                    result.append(g[i])
        return result

    @staticmethod
    def _dedupe(recs: list[dict]) -> list[dict]:
        seen: set[str] = set()
        out: list[dict] = []
        for rec in recs:
            aid = rec["paper"].get("arxiv_id", "")
            if aid and aid in seen:
                continue
            if aid:
                seen.add(aid)
            out.append(rec)
        return out
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/services/test_profile_and_recommend.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/profile_service.py backend/app/services/recommend_service.py backend/tests/services/test_profile_and_recommend.py
git commit -m "feat(services): profile with signal decay and cold-start-safe recommender"
```

---

### Task 11: services — subscription / scheduler / export / settings / chat

**Files:**
- Create: `backend/app/services/subscription_service.py`
- Create: `backend/app/services/scheduler.py`
- Create: `backend/app/services/export_service.py`
- Create: `backend/app/services/settings_service.py`
- Create: `backend/app/services/chat_service.py`
- Create: `backend/tests/services/test_misc_services.py`

**Interfaces:**
- `SubscriptionService(repo: SubscriptionsRepo)`：`async list_all() -> list[dict]`、`async get(sub_id) -> dict`（未找到抛 `NotFoundError`）、`async create(keywords, categories, frequency="daily") -> int`、`async update(sub_id, data: dict) -> None`（空数据抛 `InvalidInputError`；未找到抛 `NotFoundError`；`data` 可含 `keywords/categories/frequency/enabled`，其中 `enabled` 为 bool 转 0/1）、`async delete(sub_id) -> None`。
- `SubscriptionScheduler(subscriptions: SubscriptionsRepo, papers: PapersRepo, provider: PaperProvider)`：`async check_all() -> dict[str, int]`、`async run_forever() -> None`（每日 07:00 触发；`asyncio.sleep` 被取消时让 `CancelledError` 传播）。
- `ExportService(papers: PapersRepo)`：`async export(ids: list[str], fmt: str) -> tuple[str, str]`（无命中抛 `NotFoundError`；非法格式抛 `InvalidInputError`）。
- `SettingsService(config, repo: SettingsRepo, reconfigure: Callable[[AgentConfig], Awaitable[None]])`：`async get_masked() -> dict`、`async update(body: dict) -> None`（白名单外 key 抛 `InvalidInputError`；类型错误抛 `InvalidInputError`；凭证类字段变更后 `await self.reconfigure(self.config)`）、`async test_llm(api_key="", base_url=None, model=None) -> dict`（无 key 抛 `InvalidInputError`；失败抛 `LLMError`）。
- `ChatService(llm, config, search: SearchService, scoring: ScoringService, papers: PapersRepo)`：`pull_tool_calls(text) -> list[tuple[str, dict, tuple[int, int]]]`（静态方法 `parse_tool_calls`）、`async run(messages: list[dict], arxiv_ids: list[str], emit: Emitter) -> None`（事件：`text_delta`/`tool_call`/`tool_result`/`done`/`error`；`search_papers` 调 `search.run(query)`；`analyze_papers` 调 `scoring.rescore(criterion, candidates)`）。

- [ ] **Step 1: 写失败的测试**

`backend/tests/services/test_misc_services.py`：

```python
import json

import pytest

from app.config import AgentConfig
from app.domain.models import PaperRecord
from app.errors import InvalidInputError, NotFoundError
from app.infra.db.database import Database
from app.infra.db.repositories import PapersRepo, SettingsRepo, SubscriptionsRepo
from app.services.chat_service import ChatService
from app.services.export_service import ExportService
from app.services.scheduler import SubscriptionScheduler
from app.services.settings_service import SettingsService
from app.services.subscription_service import SubscriptionService
from tests.services.fakes import FakeProvider, ScriptedLLM


@pytest.fixture
async def env(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield {
        "papers": PapersRepo(db),
        "subs": SubscriptionsRepo(db),
        "settings": SettingsRepo(db),
    }
    await db.close()


PAPER = {"arxiv_id": "a1", "title": "T", "authors": [{"name": "Ada"}], "abstract": "",
         "year": 2024, "primary_category": "cs.CL", "categories": ["cs.CL"], "raw": {}}


async def test_subscription_service_crud(env):
    svc = SubscriptionService(env["subs"])
    sid = await svc.create(["kw"], ["cs.CL"], "daily")
    assert (await svc.list_all())[0]["id"] == sid
    assert (await svc.get(sid))["keywords"] == ["kw"]
    await svc.update(sid, {"enabled": False})
    assert (await svc.get(sid))["enabled"] is False
    with pytest.raises(InvalidInputError):
        await svc.update(sid, {})
    with pytest.raises(NotFoundError):
        await svc.update(999, {"enabled": True})
    await svc.delete(sid)
    with pytest.raises(NotFoundError):
        await svc.get(sid)


async def test_scheduler_check_all_caches_papers(env):
    await env["subs"].create(["diffusion"], [], "daily")
    provider = FakeProvider(hits=[
        PaperRecord(uid="arxiv:n1", arxiv_id="n1", title="New Paper"),
    ])
    sched = SubscriptionScheduler(env["subs"], env["papers"], provider)
    res = await sched.check_all()
    assert list(res.values()) == [1]
    assert provider.calls[0]["lane"] == "recent"
    assert (await env["papers"].get("n1")) is not None
    sub = (await env["subs"].list_all())[0]
    assert sub["last_run"] is not None


async def test_export_service(env):
    await env["papers"].save_metadata(PAPER)
    svc = ExportService(env["papers"])
    content, mime = await svc.export(["a1"], "json")
    assert "application/json" in mime
    assert json.loads(content)[0]["arxiv_id"] == "a1"
    with pytest.raises(NotFoundError):
        await svc.export(["missing"], "json")
    with pytest.raises(InvalidInputError):
        await svc.export(["a1"], "xml")


async def test_settings_service_masks_and_updates(env):
    cfg = AgentConfig.load(_env={"LLM_MODEL": "m1"})
    calls = []

    async def reconfigure(c):
        calls.append(c.llm_model)

    svc = SettingsService(cfg, env["settings"], reconfigure)
    await env["settings"].set("llm_api_key", "sk-secret")
    masked = await svc.get_masked()
    assert masked["llm_api_key"] == "***"
    assert masked["has_llm_api_key"] is True
    await svc.update({"llm_model": "m2"})
    assert cfg.llm_model == "m2"
    assert calls == ["m2"]
    await svc.update({"target_min": "30"})
    assert cfg.target_min == 30
    assert calls == ["m2"]  # non-credential change does not reconfigure
    with pytest.raises(InvalidInputError):
        await svc.update({"db_path": "/etc/passwd"})
    with pytest.raises(InvalidInputError):
        await svc.update({"target_min": "abc"})


async def test_chat_service_tool_call_roundtrip(env):
    cfg = AgentConfig.load(_env={})

    class FakeSearch:
        async def run(self, question, emit=None):
            return {"ranked": [{"arxiv_id": "a1", "title": "T", "authors": [], "year": 2024,
                                "abstract": "A", "quality_score": None}], "total": 1}

    class FakeScoring:
        async def rescore(self, criterion, papers, emit=None):
            return {}

    llm = ScriptedLLM([
        'Let me search.\n[TOOL:search_papers] {"query": "diffusion"} [/TOOL]',
        "Here are the results.",
    ])
    svc = ChatService(llm, cfg, FakeSearch(), FakeScoring(), env["papers"])
    events: list[dict] = []

    async def emit(e):
        events.append(e)

    await svc.run([{"role": "user", "content": "find papers"}], [], emit)
    types = [e["type"] for e in events]
    assert "text_delta" in types
    assert "tool_call" in types
    assert "tool_result" in types
    assert types[-1] == "done"
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["result"]["papers"][0]["arxiv_id"] == "a1"


def test_chat_service_parse_tool_calls():
    svc = ChatService.__new__(ChatService)
    calls = svc.parse_tool_calls('x [TOOL:search_papers] {"query": "q"} [/TOOL] y')
    assert calls[0][0] == "search_papers"
    assert calls[0][1] == {"query": "q"}
    assert ChatService.parse_tool_calls("no tools") == []
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/services/test_misc_services.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现五个 service 文件**

`backend/app/services/subscription_service.py`：

```python
"""Subscription CRUD service."""

from __future__ import annotations

from ..errors import InvalidInputError, NotFoundError
from ..infra.db.repositories import SubscriptionsRepo


class SubscriptionService:
    def __init__(self, repo: SubscriptionsRepo):
        self.repo = repo

    async def list_all(self) -> list[dict]:
        return await self.repo.list_all()

    async def get(self, sub_id: int) -> dict:
        for sub in await self.repo.list_all():
            if sub["id"] == sub_id:
                return sub
        raise NotFoundError("订阅不存在")

    async def create(self, keywords: list[str], categories: list[str],
                     frequency: str = "daily") -> int:
        return await self.repo.create(keywords, categories, frequency)

    async def update(self, sub_id: int, data: dict) -> None:
        clean: dict = {}
        if data.get("keywords") is not None:
            clean["keywords"] = data["keywords"]
        if data.get("categories") is not None:
            clean["categories"] = data["categories"]
        if data.get("frequency") is not None:
            clean["frequency"] = data["frequency"]
        if data.get("enabled") is not None:
            clean["enabled"] = 1 if data["enabled"] else 0
        if not clean:
            raise InvalidInputError("没有提供可更新的字段")
        if not await self.repo.update(sub_id, clean):
            raise NotFoundError("订阅未找到")

    async def delete(self, sub_id: int) -> None:
        if not await self.repo.delete(sub_id):
            raise NotFoundError("订阅未找到")
```

`backend/app/services/scheduler.py`：

```python
"""Daily subscription scheduler."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from ..infra.db.repositories import PapersRepo, SubscriptionsRepo
from ..infra.sources.base import PaperProvider

logger = logging.getLogger(__name__)


class SubscriptionScheduler:
    def __init__(self, subscriptions: SubscriptionsRepo, papers: PapersRepo,
                 provider: PaperProvider):
        self.subscriptions = subscriptions
        self.papers = papers
        self.provider = provider

    async def check_all(self) -> dict[str, int]:
        results: dict[str, int] = {}
        subs = await self.subscriptions.active()
        now = datetime.now(timezone.utc).isoformat()
        for sub in subs:
            keywords = sub.get("keywords", [])
            clean_keywords = [
                kw.replace('"', "").strip() for kw in keywords
                if kw.replace('"', "").strip()
            ]
            if not clean_keywords:
                continue
            query = " OR ".join(f'ti:"{kw}" OR abs:"{kw}"' for kw in clean_keywords)
            try:
                result = await self.provider.search(query, limit=50, lane="recent")
                new_count = 0
                for paper in result.hits:
                    try:
                        await self.papers.save_metadata(paper.to_dict())
                        new_count += 1
                    except Exception:
                        pass
                await self.subscriptions.mark_run(sub["id"], now)
                results[str(sub["id"])] = new_count
            except Exception:
                logger.exception("subscription check failed for %s", sub.get("id"))
                results[str(sub["id"])] = 0
        return results

    async def run_forever(self) -> None:
        """Check subscriptions daily at 07:00 (local time)."""
        while True:
            now = datetime.now()
            next_run = now.replace(hour=7, minute=0, second=0, microsecond=0)
            if next_run <= now:
                next_run = next_run + timedelta(days=1)
            await asyncio.sleep((next_run - now).total_seconds())
            try:
                await self.check_all()
            except Exception:
                logger.exception("subscription scheduler run failed")
```

`backend/app/services/export_service.py`：

```python
"""Export service: fetch papers and format them."""

from __future__ import annotations

from ..domain import export as export_domain
from ..errors import InvalidInputError, NotFoundError
from ..infra.db.repositories import PapersRepo


class ExportService:
    def __init__(self, papers: PapersRepo):
        self.papers = papers

    async def export(self, ids: list[str], fmt: str) -> tuple[str, str]:
        found = await self.papers.get_many(ids)
        ordered = [found[aid] for aid in ids if aid in found]
        if not ordered:
            raise NotFoundError("未找到指定论文")
        try:
            return export_domain.export_papers(ordered, fmt)
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc
```

`backend/app/services/settings_service.py`：

```python
"""Settings service: validation, persistence and runtime reconfiguration."""

from __future__ import annotations

import time
from typing import Awaitable, Callable

from ..config import AgentConfig
from ..errors import InvalidInputError
from ..infra.db.repositories import SettingsRepo
from ..infra.llm.openai_compat import OpenAICompatClient
from ..infra.llm.base import LLMError

_ALLOWED_SETTINGS = {
    "llm_api_key", "llm_base_url", "llm_model", "llm_timeout_seconds",
    "llm_max_retries", "llm_provider", "quality_scoring_enabled",
    "quality_top_n", "target_min", "target_max", "max_iterations",
}

_CREDENTIAL_KEYS = {
    "llm_api_key", "llm_base_url", "llm_model",
    "llm_timeout_seconds", "llm_max_retries", "llm_provider",
}

ReconfigureFn = Callable[[AgentConfig], Awaitable[None]]


class SettingsService:
    def __init__(self, config: AgentConfig, repo: SettingsRepo, reconfigure: ReconfigureFn):
        self.config = config
        self.repo = repo
        self.reconfigure = reconfigure

    async def get_masked(self) -> dict:
        settings = await self.repo.all()
        masked: dict = {}
        for k, v in settings.items():
            if "api_key" in k.lower() or "token" in k.lower() or "secret" in k.lower():
                masked[k] = "***"
                masked[f"has_{k}"] = bool(v)
            else:
                masked[k] = v
        if "has_llm_api_key" not in masked:
            masked["has_llm_api_key"] = bool(self.config.llm_api_key)
        if "llm_model" not in masked:
            masked["llm_model"] = self.config.llm_model
        return masked

    async def update(self, body: dict) -> None:
        if not isinstance(body, dict):
            raise InvalidInputError("请求体必须是 JSON 对象")
        bad_keys = set(body) - _ALLOWED_SETTINGS
        if bad_keys:
            raise InvalidInputError(f"不允许的配置项: {sorted(bad_keys)}")
        converted: dict = {}
        for key, value in body.items():
            try:
                converted[key] = AgentConfig._convert_value(key, str(value))
            except ValueError as exc:
                raise InvalidInputError(f"配置值类型错误 ({key}): {exc}") from exc
        for key, value in converted.items():
            await self.repo.set(key, str(value))
            if hasattr(self.config, key):
                setattr(self.config, key, value)
        if _CREDENTIAL_KEYS & set(body.keys()):
            await self.reconfigure(self.config)

    async def test_llm(self, api_key: str = "", base_url: str | None = None,
                       model: str | None = None) -> dict:
        key = api_key or self.config.llm_api_key
        if not key:
            raise InvalidInputError("未配置 API Key")

        class _TestConfig:
            llm_api_key = key
            llm_base_url = base_url or self.config.llm_base_url or "https://api.deepseek.com/v1"
            llm_model = model or self.config.llm_model or "deepseek-chat"
            llm_timeout_seconds = 30
            llm_max_retries = 1

        test_config = _TestConfig()
        client = OpenAICompatClient(test_config)
        start = time.time()
        try:
            response = await client.chat(
                [{"role": "user", "content": "Hello"}], temperature=0.1
            )
        except LLMError:
            raise
        elapsed_ms = int((time.time() - start) * 1000)
        return {
            "ok": True,
            "model": test_config.llm_model,
            "elapsed_ms": elapsed_ms,
            "response": response[:200],
        }
```

`backend/app/services/chat_service.py`：

```python
"""Chat service: streaming chat with pseudo tool-calling (same protocol as v0.1)."""

from __future__ import annotations

import json
import re

from ..config import AgentConfig
from ..domain.prompts import CHAT_SYSTEM_PROMPT
from ..events import Emitter
from ..infra.db.repositories import PapersRepo
from ..infra.llm.base import LLMClient
from .scoring_service import ScoringService
from .search_service import SearchService

MAX_TOOL_ROUNDS = 3

_TOOL_RE = re.compile(
    r"\[TOOL:([^\]]+)\]\s*(\{(?:[^{}]|\{[^{}]*\})*\})\s*\[/TOOL\]",
    re.DOTALL,
)


class ChatService:
    def __init__(
        self,
        llm: LLMClient,
        config: AgentConfig,
        search: SearchService,
        scoring: ScoringService,
        papers: PapersRepo,
    ):
        self.llm = llm
        self.config = config
        self.search = search
        self.scoring = scoring
        self.papers = papers

    # ── Tool parsing ─────────────────────────────────────────────────────

    @staticmethod
    def parse_tool_calls(text: str) -> list[tuple[str, dict, tuple[int, int]]]:
        results: list[tuple[str, dict, tuple[int, int]]] = []
        for m in _TOOL_RE.finditer(text):
            name = m.group(1).strip()
            try:
                args = json.loads(m.group(2))
            except json.JSONDecodeError:
                continue
            if isinstance(args, dict):
                results.append((name, args, m.span()))
        return results

    @staticmethod
    def build_paper_context(paper_dicts: dict[str, dict]) -> str:
        if not paper_dicts:
            return ""
        lines = ["\n## 当前上下文中的论文\n"]
        for aid, p in paper_dicts.items():
            authors = p.get("authors", [])
            if isinstance(authors, list):
                author_str = ", ".join(
                    a.get("name", a) if isinstance(a, dict) else str(a)
                    for a in authors[:3]
                )
                if len(authors) > 3:
                    author_str += " et al."
            else:
                author_str = str(authors)
            lines.append(f"- [{aid}] {p.get('title', '')} ({p.get('year', '')}) - {author_str}")
            abstract = (p.get("abstract", "") or "")[:150]
            if abstract:
                lines.append(f"  摘要: {abstract}...")
        return "\n".join(lines)

    # ── Streaming run ────────────────────────────────────────────────────

    async def run(self, messages: list[dict], arxiv_ids: list[str], emit: Emitter) -> None:
        try:
            system_content = CHAT_SYSTEM_PROMPT
            if arxiv_ids:
                paper_dicts = await self.papers.get_many(arxiv_ids)
                context_block = self.build_paper_context(paper_dicts)
                if context_block:
                    system_content += context_block

            full_messages = [{"role": "system", "content": system_content}]
            full_messages.extend(messages)

            for _ in range(MAX_TOOL_ROUNDS):
                full_text = ""
                try:
                    async for chunk in self.llm.chat_stream(full_messages, temperature=0.7):
                        full_text += chunk
                        await emit({"type": "text_delta", "content": chunk})
                except Exception as exc:
                    await emit({"type": "error", "message": f"LLM 调用失败: {exc}"})
                    return

                tool_calls = self.parse_tool_calls(full_text)
                if not tool_calls:
                    await emit({"type": "done"})
                    return

                assistant_text = full_text
                for _, _, span in reversed(tool_calls):
                    assistant_text = assistant_text[: span[0]] + assistant_text[span[1]:]
                assistant_text = assistant_text.strip() or "我来帮你处理。"
                full_messages.append({"role": "assistant", "content": assistant_text})

                for tool_name, args, _span in tool_calls:
                    await emit({"type": "tool_call", "tool": tool_name, "args": args})
                    result = await self._execute_tool(tool_name, args)
                    await emit({"type": "tool_result", "tool": tool_name, "result": result})
                    full_messages.append(
                        {"role": "tool", "content": json.dumps(result, ensure_ascii=False)}
                    )

            await emit({"type": "done"})
        except Exception as exc:
            await emit({"type": "error", "message": str(exc)})

    async def _execute_tool(self, tool_name: str, args: dict) -> dict:
        if tool_name == "search_papers":
            query = args.get("query", "")
            if not query:
                return {"error": "query is required"}
            result = await self.search.run(query)
            papers = []
            for p in result.get("ranked", [])[:15]:
                papers.append({
                    "arxiv_id": p.get("arxiv_id", ""),
                    "title": p.get("title", ""),
                    "authors": p.get("authors", []),
                    "year": p.get("year"),
                    "abstract": (p.get("abstract", "") or "")[:300],
                    "quality_score": p.get("quality_score"),
                })
            return {"papers": papers, "total": len(papers)}

        if tool_name == "analyze_papers":
            arxiv_ids = args.get("arxiv_ids", [])
            criterion = args.get("criterion", "overall quality")
            if not arxiv_ids:
                return {"error": "arxiv_ids is required"}
            paper_dicts = await self.papers.get_many(arxiv_ids)
            candidates = [paper_dicts[aid] for aid in arxiv_ids if aid in paper_dicts]
            if not candidates:
                return {"error": "no cached papers found for the given IDs"}
            scores = await self.scoring.rescore(criterion, candidates)
            results = []
            for aid in arxiv_ids:
                if aid in scores:
                    s = scores[aid]
                    results.append({
                        "arxiv_id": aid,
                        "quality_score": s.get("quality_score"),
                        "reasoning": s.get("quality_reasoning", ""),
                        "novelty": s.get("quality_novelty"),
                        "rigor": s.get("quality_rigor"),
                        "impact": s.get("quality_impact"),
                    })
            return {"scores": results, "criterion": criterion}

        return {"error": f"unknown tool: {tool_name}"}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/services/test_misc_services.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/services backend/tests/services/test_misc_services.py
git commit -m "feat(services): subscription, scheduler, export, settings, chat"
```

---

### Task 12: services/container — AppServices 装配

**Files:**
- Create: `backend/app/services/container.py`
- Create: `backend/tests/services/test_container.py`

**Interfaces:**
- Produces: `AppServices`：属性 `config, db, llm, provider, papers, search_repo, preferences, profile_repo, settings_repo, subscriptions_repo, reclog, stats_repo, scoring, search, profile, recommend, subscriptions, scheduler, chat, export, settings`；`classmethod async create(config: AgentConfig) -> AppServices`；`async reconfigure(config: AgentConfig) -> None`（重建 `llm/scoring/search/chat`）；`async close() -> None`。

- [ ] **Step 1: 写失败的测试**

`backend/tests/services/test_container.py`：

```python
import pytest

from app.config import AgentConfig
from app.services.container import AppServices


@pytest.fixture
async def services(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "t.db"), _env={})
    svc = await AppServices.create(cfg)
    yield svc
    await svc.close()


async def test_container_wires_everything(services):
    assert services.search is not None
    assert services.scoring is not None
    assert services.chat is not None
    assert services.scheduler is not None
    assert services.settings.reconfigure.__self__ is services


async def test_reconfigure_rebuilds_llm_dependent_services(services):
    old_llm = services.llm
    old_search = services.search
    services.config.llm_model = "new-model"
    await services.reconfigure(services.config)
    assert services.llm is not old_llm
    assert services.search is not old_search
    assert services.search.scoring is services.scoring


async def test_reconfigure_keeps_provider_and_repos(services):
    provider = services.provider
    papers = services.papers
    await services.reconfigure(services.config)
    assert services.provider is provider
    assert services.papers is papers
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/services/test_container.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 container.py**

`backend/app/services/container.py`：

```python
"""AppServices container: assembles every service and supports reconfiguration."""

from __future__ import annotations

from ..config import AgentConfig
from ..infra.db.database import Database, migrate_legacy_db
from ..infra.db.repositories import (
    PapersRepo, PreferencesRepo, ProfileRepo, RecLogRepo,
    SearchRepo, SettingsRepo, StatsRepo, SubscriptionsRepo,
)
from ..infra.llm import create_llm_client
from ..infra.llm.base import LLMClient
from ..infra.sources.arxiv import ArxivProvider
from ..infra.sources.base import PaperProvider
from .chat_service import ChatService
from .export_service import ExportService
from .profile_service import ProfileService
from .recommend_service import RecommendService
from .scheduler import SubscriptionScheduler
from .scoring_service import ScoringService
from .search_service import SearchService
from .settings_service import SettingsService
from .subscription_service import SubscriptionService


class AppServices:
    def __init__(
        self,
        config: AgentConfig,
        db: Database,
        llm: LLMClient,
        provider: PaperProvider,
    ):
        self.config = config
        self.db = db
        self.llm = llm
        self.provider = provider

        self.papers = PapersRepo(db)
        self.search_repo = SearchRepo(db)
        self.preferences = PreferencesRepo(db)
        self.profile_repo = ProfileRepo(db)
        self.settings_repo = SettingsRepo(db)
        self.subscriptions_repo = SubscriptionsRepo(db)
        self.reclog = RecLogRepo(db)
        self.stats_repo = StatsRepo(db)

        self.scoring = ScoringService(llm, config, self.papers)
        self.search = SearchService(
            config, llm, provider, self.papers, self.search_repo, self.scoring
        )
        self.profile = ProfileService(self.preferences, self.profile_repo, self.papers)
        self.recommend = RecommendService(
            config, self.papers, self.profile_repo, self.preferences,
            self.subscriptions_repo, self.reclog, provider,
        )
        self.subscriptions = SubscriptionService(self.subscriptions_repo)
        self.scheduler = SubscriptionScheduler(self.subscriptions_repo, self.papers, provider)
        self.chat = ChatService(llm, config, self.search, self.scoring, self.papers)
        self.export = ExportService(self.papers)
        self.settings = SettingsService(config, self.settings_repo, self.reconfigure)

    @classmethod
    async def create(cls, config: AgentConfig) -> "AppServices":
        migrate_legacy_db(config.db_path)
        db = Database(config.db_path)
        await db.connect()
        llm = create_llm_client(config)
        provider = ArxivProvider()
        return cls(config, db, llm, provider)

    async def reconfigure(self, config: AgentConfig) -> None:
        """Rebuild LLM-dependent services after credential/model changes."""
        self.config = config
        self.llm = create_llm_client(config)
        self.scoring = ScoringService(self.llm, config, self.papers)
        self.search = SearchService(
            config, self.llm, self.provider, self.papers,
            self.search_repo, self.scoring,
        )
        self.chat = ChatService(self.llm, config, self.search, self.scoring, self.papers)

    async def close(self) -> None:
        await self.db.close()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/services/test_container.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/container.py backend/tests/services/test_container.py
git commit -m "feat(services): AppServices container with reconfigure"
```

---

### Task 13: api 薄路由 + SSE 封装 + main.py

**Files:**
- Create: `backend/app/api/__init__.py`（空）、`backend/app/api/deps.py`、`backend/app/api/schemas.py`、`backend/app/api/sse.py`
- Create: `backend/app/api/routes/__init__.py`、`search.py`、`papers.py`、`recommend.py`、`subscriptions.py`、`settings.py`、`export.py`、`stats.py`、`chat.py`
- Modify: `backend/app/main.py`（整体替换）
- Create: `backend/tests/api/__init__.py`（空）、`backend/tests/api/test_api.py`

**Interfaces:**
- Produces:
  - `api.deps.get_services(request) -> AppServices`
  - `api.sse.sse_stream(run)`（`run: Callable[[Emitter], Awaitable[None]]`）、`api.sse.SSE_HEADERS`
  - `main.create_app(config: AgentConfig | None = None) -> FastAPI`；模块级 `app = create_app()`；`/api/health` 返回 `{"status": "ok", "version": "0.2.0"}`。
  - `AppError` → 对应 `status_code` 的 `{"detail": message}`；`LLMError` → 502 `{"detail": ...}`。

- [ ] **Step 1: 写失败的 API 测试**

`backend/tests/api/test_api.py`：

```python
import pytest
from fastapi.testclient import TestClient

from app.config import AgentConfig
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    cfg = AgentConfig.load(db_path=str(tmp_path / "t.db"), _env={"LLM_MODEL": "m1"})
    app = create_app(cfg)
    with TestClient(app) as c:
        yield c


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": "0.2.0"}


def test_settings_get_masked(client):
    res = client.get("/api/settings")
    assert res.status_code == 200
    body = res.json()
    assert "has_llm_api_key" in body
    assert body["llm_model"] == "m1"


def test_settings_put_rejects_unknown_key(client):
    res = client.put("/api/settings", json={"db_path": "/etc/passwd"})
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert detail


def test_settings_put_and_get(client):
    res = client.put("/api/settings", json={"target_min": 25})
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert client.get("/api/settings").json()["target_min"] == "25"


def test_subscriptions_crud(client):
    res = client.post("/api/subscriptions", json={"keywords": ["diffusion"], "categories": ["cs.CL"]})
    assert res.status_code == 200
    sid = res.json()["id"]
    assert client.get("/api/subscriptions").json()[0]["id"] == sid
    assert client.put(f"/api/subscriptions/{sid}", json={"enabled": False}).status_code == 200
    assert client.delete(f"/api/subscriptions/{sid}").status_code == 200
    assert client.delete(f"/api/subscriptions/{sid}").status_code == 404


def test_missing_paper_404(client):
    res = client.get("/api/papers/does-not-exist")
    assert res.status_code == 404
    assert res.json()["detail"]


def test_export_404_when_no_papers(client):
    res = client.post("/api/export", json={"ids": ["missing"], "format": "json"})
    assert res.status_code == 404


def test_stats(client):
    res = client.get("/api/stats")
    assert res.status_code == 200
    assert set(res.json()) == {"total_searches", "total_likes", "total_bookmarks", "total_cached_papers"}


def test_recommend_cold_start_endpoint_shape(client):
    res = client.get("/api/recommend?limit=5")
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_preference_records_event(client):
    res = client.post("/api/papers/x1/preference", json={"event_type": "like", "value": 1.0})
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert client.get("/api/stats").json()["total_likes"] == 1


def test_search_history_endpoint(client):
    res = client.get("/api/search/history")
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_clear_preferences(client):
    client.post("/api/papers/x1/preference", json={"event_type": "like"})
    res = client.post("/api/settings/clear-preferences")
    assert res.status_code == 200
    assert res.json()["deleted"] == 1
    assert client.get("/api/stats").json()["total_likes"] == 0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && python -m pytest tests/api/test_api.py -v`
Expected: FAIL（`ModuleNotFoundError` 或 `version != 0.2.0`）

- [ ] **Step 3: 实现 api 层**

`backend/app/api/__init__.py`：空文件。

`backend/app/api/deps.py`：

```python
"""Typed accessors for app-level services."""

from __future__ import annotations

from fastapi import Request

from ..services.container import AppServices


def get_services(request: Request) -> AppServices:
    return request.app.state.services
```

`backend/app/api/schemas.py`：

```python
"""Pydantic request schemas for the API layer."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

_EventType = Literal[
    "like", "dislike", "bookmark", "view", "click_pdf", "export", "scroll_visible",
]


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
    titles: list[dict]


class ExportRequest(BaseModel):
    ids: list[str] = Field(max_length=500)
    format: Literal["bibtex", "csv", "json"]


class PreferenceRequest(BaseModel):
    event_type: _EventType
    value: float = 1.0
    duration_ms: int | None = Field(default=None, ge=0)


class SubscriptionCreate(BaseModel):
    keywords: list[str] = []
    categories: list[str] = []
    frequency: str = "daily"


class SubscriptionUpdate(BaseModel):
    keywords: list[str] | None = None
    categories: list[str] | None = None
    frequency: str | None = None
    enabled: bool | None = None


class TestLLMRequest(BaseModel):
    api_key: str = ""
    base_url: str | None = None
    model: str | None = None


class ChatRequest(BaseModel):
    messages: list[dict]
    arxiv_ids: list[str] = []
```

`backend/app/api/sse.py`：

```python
"""Server-Sent Events helper with heartbeats."""

from __future__ import annotations

import asyncio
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
        if not task.done():
            task.cancel()
```

`backend/app/api/routes/search.py`：

```python
"""Search routes: /api/search*"""

import asyncio
import json

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from ...errors import InvalidInputError, NotFoundError
from ...events import Emitter
from ..deps import get_services
from ..schemas import (
    QualityScoreRequest,
    SearchMoreRequest,
    SearchRequest,
    TranslateTitlesRequest,
)
from ..sse import SSE_HEADERS, sse_stream

router = APIRouter()


@router.post("/search")
async def search(req: SearchRequest, request: Request):
    services = get_services(request)
    return await services.search.run(req.question)


@router.post("/search/stream")
async def search_stream(req: SearchRequest, request: Request):
    services = get_services(request)

    async def run(emit: Emitter) -> None:
        result = await services.search.run(req.question, emit)
        await emit({
            "type": "result",
            "ranked": result["ranked"],
            "total": result["total"],
            "iterations": result["iterations"],
            "query": result["final_query"],
        })

    return StreamingResponse(
        sse_stream(run), media_type="text/event-stream", headers=SSE_HEADERS
    )


@router.post("/search/ai")
async def search_ai(req: SearchRequest, request: Request):
    """Compatibility alias — same full pipeline as /search."""
    services = get_services(request)
    return await services.search.run(req.question)


@router.post("/search/ai/stream")
async def search_ai_stream(req: SearchRequest, request: Request):
    """Compatibility alias — same full pipeline as /search/stream."""
    return await search_stream(req, request)


@router.post("/search/more")
async def search_more(req: SearchMoreRequest, request: Request):
    services = get_services(request)
    return await services.search.search_more(req.question, req.page)


@router.post("/search/quality-score")
async def quality_score(req: QualityScoreRequest, request: Request):
    services = get_services(request)
    found = await services.papers.get_many(req.arxiv_ids)
    papers_list = [found[aid] for aid in req.arxiv_ids if aid in found]
    if not papers_list:
        raise NotFoundError("未找到指定论文")
    scores = await services.scoring.rescore(req.question, papers_list)
    ranked = []
    for paper in papers_list:
        aid = paper.get("arxiv_id", "")
        if aid in scores:
            paper.update(scores[aid])
        ranked.append(paper)
    ranked.sort(
        key=lambda x: (x.get("quality_score") is not None, x.get("quality_score") or 0.0),
        reverse=True,
    )
    for paper in ranked:
        try:
            await services.papers.save_metadata(paper)
        except Exception:
            pass
    return {"ranked": ranked, "total": len(ranked)}


@router.get("/search/history")
async def search_history(request: Request, limit: int = Query(default=10, ge=1, le=100)):
    services = get_services(request)
    return await services.search_repo.list_history(limit)


@router.post("/search/translate-titles")
async def translate_titles(req: TranslateTitlesRequest, request: Request):
    services = get_services(request)
    try:
        return await services.search.translate_titles(req.titles)
    except Exception as exc:
        raise InvalidInputError(f"翻译失败: {exc}") from exc
```

`backend/app/api/routes/papers.py`：

```python
"""Paper routes: /api/papers/*"""

from fastapi import APIRouter, Request

from ...errors import NotFoundError
from ..deps import get_services
from ..schemas import PreferenceRequest

router = APIRouter()


@router.get("/papers/{arxiv_id}")
async def get_paper(arxiv_id: str, request: Request):
    services = get_services(request)
    paper = await services.papers.get(arxiv_id)
    if not paper:
        raise NotFoundError("论文未找到")
    return paper


@router.post("/papers/{arxiv_id}/preference")
async def record_preference(arxiv_id: str, req: PreferenceRequest, request: Request):
    services = get_services(request)
    await services.profile.record_preference(
        arxiv_id, req.event_type, req.value, req.duration_ms
    )
    return {"ok": True}


@router.get("/papers/{arxiv_id}/similar")
async def get_similar_papers(arxiv_id: str, request: Request):
    services = get_services(request)
    paper = await services.papers.get(arxiv_id)
    if not paper:
        raise NotFoundError("论文未找到")
    category = paper.get("primary_category", "")
    similar = [
        p for p in await services.papers.get_by_category(category, 6)
        if p.get("arxiv_id") != arxiv_id
    ][:5]
    return {"similar": similar}
```

`backend/app/api/routes/recommend.py`：

```python
"""Recommendation routes: /api/recommend*"""

from fastapi import APIRouter, Query, Request

from ..deps import get_services

router = APIRouter()


@router.get("/recommend")
async def recommend(request: Request, limit: int = Query(default=20, ge=1, le=100)):
    services = get_services(request)
    return await services.recommend.recommend(limit, save_log=False)


@router.post("/recommend/refresh")
async def recommend_refresh(request: Request, limit: int = Query(default=20, ge=1, le=100)):
    services = get_services(request)
    return await services.recommend.recommend(limit, save_log=True)
```

`backend/app/api/routes/subscriptions.py`：

```python
"""Subscription routes: /api/subscriptions*"""

from fastapi import APIRouter, Request

from ..deps import get_services
from ..schemas import SubscriptionCreate, SubscriptionUpdate

router = APIRouter()


@router.get("/subscriptions")
async def get_subscriptions(request: Request):
    return await get_services(request).subscriptions.list_all()


@router.get("/subscriptions/{sub_id}")
async def get_subscription(sub_id: int, request: Request):
    return await get_services(request).subscriptions.get(sub_id)


@router.post("/subscriptions")
async def create_subscription(req: SubscriptionCreate, request: Request):
    sub_id = await get_services(request).subscriptions.create(
        req.keywords, req.categories, req.frequency
    )
    return {"id": sub_id}


@router.put("/subscriptions/{sub_id}")
async def update_subscription(sub_id: int, req: SubscriptionUpdate, request: Request):
    await get_services(request).subscriptions.update(sub_id, req.model_dump())
    return {"ok": True}


@router.delete("/subscriptions/{sub_id}")
async def delete_subscription(sub_id: int, request: Request):
    await get_services(request).subscriptions.delete(sub_id)
    return {"ok": True}
```

`backend/app/api/routes/settings.py`：

```python
"""Settings routes: /api/settings*"""

from fastapi import APIRouter, Request

from ..deps import get_services
from ..schemas import TestLLMRequest

router = APIRouter()


@router.get("/settings")
async def get_settings(request: Request):
    return await get_services(request).settings.get_masked()


@router.put("/settings")
async def put_settings(request: Request):
    services = get_services(request)
    body = await request.json()
    await services.settings.update(body)
    return {"ok": True}


@router.post("/settings/test-llm")
async def test_llm(req: TestLLMRequest, request: Request):
    services = get_services(request)
    return await services.settings.test_llm(req.api_key, req.base_url, req.model)


@router.post("/settings/clear-preferences")
async def clear_preferences(request: Request):
    services = get_services(request)
    deleted = await services.profile.clear()
    return {"ok": True, "deleted": deleted}
```

`backend/app/api/routes/export.py`：

```python
"""Export routes: /api/export"""

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..deps import get_services
from ..schemas import ExportRequest

router = APIRouter()


@router.post("/export")
async def export_papers(req: ExportRequest, request: Request):
    services = get_services(request)
    content, mime_type = await services.export.export(req.ids, req.format)
    return Response(
        content=content,
        media_type=mime_type,
        headers={"Content-Disposition": f'attachment; filename="papers.{req.format}"'},
    )
```

`backend/app/api/routes/stats.py`：

```python
"""Statistics routes: /api/stats"""

from fastapi import APIRouter, Request

from ..deps import get_services

router = APIRouter()


@router.get("/stats")
async def get_stats(request: Request):
    return await get_services(request).stats_repo.stats()
```

`backend/app/api/routes/chat.py`：

```python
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
```

`backend/app/api/routes/__init__.py`：

```python
from . import chat, export, papers, recommend, search, settings, stats, subscriptions

all_routers = [
    search.router, papers.router, recommend.router, subscriptions.router,
    settings.router, export.router, stats.router, chat.router,
]

__all__ = ["all_routers"]
```

`backend/app/main.py` 全部内容替换为：

```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd backend && python -m pytest tests/api/test_api.py -v`
Expected: 12 passed

- [ ] **Step 5: Commit**

```bash
git add backend/app/api backend/app/main.py backend/tests/api
git commit -m "feat(api): thin routes, SSE helper with heartbeat, new app wiring"
```

---

### Task 14: 删除旧模块与旧测试，全量回归

**Files:**
- Delete: `backend/app/agent/`、`backend/app/llm/`、`backend/app/db/`、`backend/app/sources/`、`backend/app/recommender/`、`backend/app/routes/`、`backend/app/export/`、`backend/app/subscription/`
- Delete: `backend/tests/test_agent.py`、`test_api.py`、`test_arxiv.py`、`test_db.py`、`test_llm.py`、`test_ranking.py`、`test_recommender.py`
- (`backend/tests/test_config.py` 已在 Task 1 重写，保留)

- [ ] **Step 1: 删除旧代码与旧测试**

```bash
cd backend
rm -rf app/agent app/llm app/db app/sources app/recommender app/routes app/export app/subscription
rm -f tests/test_agent.py tests/test_api.py tests/test_arxiv.py tests/test_db.py tests/test_llm.py tests/test_ranking.py tests/test_recommender.py
```

- [ ] **Step 2: 确认没有残留引用**

Run: `cd backend && grep -rn "app\.agent\|app\.llm\|app\.db\|app\.routes\|app\.recommender\|app\.sources\|app\.export\|app\.subscription\|from \.\.llm\|from \.\.agent\|from \.\.db\|from \.\.routes" app tests`
Expected: 无输出（exit 1）

- [ ] **Step 3: 全量测试**

Run: `cd backend && python -m pytest tests -q`
Expected: 全部 passed（约 70+ 用例），0 failed

- [ ] **Step 4: 用现有数据库做一次真实验证（不删数据）**

```bash
cd backend
python -c "
import asyncio
from app.config import AgentConfig
from app.services.container import AppServices

async def main():
    cfg = AgentConfig.load()
    print('db_path =', cfg.db_path)
    svc = await AppServices.create(cfg)
    n = await svc.papers.count()
    s = await svc.papers.get_random_scored(1)
    print('cached papers =', n, 'scored sample =', bool(s))
    await svc.close()

asyncio.run(main())
"
```

Expected: 打印新路径（仓库根 `data/paperagent.db`，旧库已自动复制），`cached papers` > 0，`scored sample = True`（若旧库有评分）。

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "refactor: remove legacy modules and superseded tests"
```

---

### Task 15: 前端 / Docker / README 微调 + 最终验证

**Files:**
- Modify: `frontend/Dockerfile`
- Modify: `docker-compose.yml`
- Modify: `.env.example`
- Create: `frontend/.env.example`
- Modify: `README.md`（行为与结构同步）

- [ ] **Step 1: frontend/Dockerfile 支持构建时注入 API URL**

在 `frontend/Dockerfile` 的 build 阶段加：

```dockerfile
FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=$VITE_API_URL
COPY . .
RUN npm run build
```

（其余 nginx 阶段不变。）

- [ ] **Step 2: docker-compose.yml 透传构建参数与 DB_PATH**

```yaml
services:
  backend:
    build: ./backend
    ports:
      - "8000:8000"
    env_file:
      - path: .env
        required: false
    volumes:
      - ./data:/app/data
    environment:
      - PYTHONUNBUFFERED=1
      - DB_PATH=/app/data/paperagent.db
    restart: unless-stopped

  frontend:
    build:
      context: ./frontend
      args:
        VITE_API_URL: ${VITE_API_URL:-http://localhost:8000}
    ports:
      - "3000:3000"
    depends_on:
      - backend
    restart: unless-stopped
```

- [ ] **Step 3: 清理 .env.example 并新增前端示例**

`.env.example` 删除 `CHROMA_PATH=...` 一行，其余不变；新增 `frontend/.env.example`：

```text
VITE_API_URL=http://localhost:8000
```

- [ ] **Step 4: README 同步**

更新 README 中以下内容（保持其余部分不变）：

1. 首段/功能列表：明确默认搜索为完整流水线（LLM 意图分析 → 生成 arXiv 检索式 → 迭代校准 → 多路召回 + RRF → LLM 评分排序），删除「ChromaDB」相关提及；
2. 技术栈表：前端版本改为 `React 19`，后端行改为 `Python 3.11+ / FastAPI / SQLite`（去掉 ChromaDB）；
3. 环境变量表：删除 `CHROMA_PATH`；`MAX_ITERATIONS` 默认值 5；注明 `DB_PATH` 默认 `<repo>/data/paperagent.db`，`VITE_API_URL` 用于前端构建；
4. 项目结构块替换为新目录（`api/ services/ domain/ infra/` 说明）；
5. 「项目状态」/版本徽章更新到 `0.2.0`、`alpha`。

- [ ] **Step 5: 最终验证**

Run: `cd backend && python -m pytest tests -q`
Expected: 全部 passed

Run: `cd frontend && npm run lint && npm run build`
Expected: lint 无 error，tsc+vite build 成功

- [ ] **Step 6: Commit**

```bash
git add frontend/Dockerfile frontend/.env.example docker-compose.yml .env.example README.md
git commit -m "chore: docker/env wiring and README sync for v0.2.0"
```

---

## 计划自检记录

- **Spec 覆盖**：§3 目录/依赖 → Task 2–13；§4 检索流水线（意图/检索式/迭代校准/多路/RRF/评分/排序/落库/SSE/心跳/按需重评/search more）→ Task 8–9、13；§5 数据层（迁移/repo/save_metadata 不写 quality/TTL/DB 路径/legacy 复制/依赖清理/缓存上限）→ Task 1、7；§6 画像+推荐冷启动 → Task 4、10；§7 其余模块 → Task 11；§8 错误处理/日志 → Task 1、13；§9 测试 → 各任务 + Task 14；§10 前端/Docker/README → Task 15；§11 实施顺序 → Task 1–15 顺序一致。
- **占位符扫描**：全部代码块均为完整实现，无 TBD/TODO/占位。
- **类型一致性**：Repo 方法名（`save_metadata`/`update_quality_scores`/`list_events`/`list_history`/`list_all`/`active`/`mark_run`/`save_batch`/`recent`/`stats`/`list_all`/`reset`）在各 service 与测试中一致；`ScoringService.score/rescore` 返回扁平 `quality_*` 字段，与 `SearchService` 合并逻辑、`quality-score` 路由、清理端点一致；`Emitter` 全程为显式参数。
