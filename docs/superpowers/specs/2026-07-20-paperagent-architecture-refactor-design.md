# PaperAgent 架构重构设计（v0.2.0）

**Date**: 2026-07-20
**Status**: Approved（设计已确认，待实施）

## 1. 背景与目标

PaperAgent 当前（v0.1.0）后端职责混杂：路由层直接写业务逻辑、`SearchAgent` 同时承担编排/持久化/SSE 回调且持有实例状态、`agent/ranking.py` 混合纯函数与 LLM 调用、`db/sqlite.py` 单类包含 7 张表。同时存在若干功能缺口与真实缺陷：

- README 承诺的「LLM 生成检索式 + 迭代校准」未实现（`_broaden_query`/`_narrow_query` 为死代码，`max_iterations`/`target_min`/`target_max` 未使用）；
- 默认搜索 `quality_scoring(enabled=False)`，从不打分；
- `search()` 直接把自然语言问题当作 arXiv `search_query`，中文输入基本不可用；
- `db.cache_paper` 的 `ON CONFLICT DO UPDATE` 会把已缓存的 `quality_score` 覆盖为 NULL（数据丢失）；
- 推荐冷启动只取有评分的本地缓存，新库返回空列表；
- `signals.py` 的权重与时间衰减是死代码，画像构建忽略事件类型；
- ChromaDB 依赖已安装但 `vector_store` 永远是 `None`；
- DB 路径相对 CWD 导致 `data/` 与 `backend/data/` 双库分裂；
- 配置项 `quality_cache_days`、`paper_cache_max`、`retrieval_lane_limit` 未使用。

**本次重构目标（按用户确认的范围）**：

1. 后端按清晰分层重写：`api → services → domain`，`infra` 提供实现；
2. 默认搜索走完整 Agent 流水线（意图 → 检索式 → 迭代校准 → 多路召回 → RRF → LLM 评分排序）；
3. 修复：缓存评分丢失、推荐冷启动、画像信号权重；
4. 其余模块（chat / subscription / export / settings / stats）仅按新分层迁移，行为不变；
5. 删除 ChromaDB（及未使用的 `arxiv` 依赖）；
6. 保留并兼容现有 SQLite 数据；技术栈不变（FastAPI + SQLite + React）；前端小改即可。

## 2. 非目标

- 不新增数据源（Semantic Scholar / PubMed 等），仅保留 provider 扩展点；
- 不实现订阅推送通知、每日新论文邮件等新功能；
- 不把 chat 的伪 tool-calling 升级为原生 function calling（行为保持不变）；
- 不重写前端架构。

## 3. 目录结构与依赖规则

```
backend/app/
├── main.py                  # create_app()：lifespan 装配 AppServices、CORS、日志中间件、注册路由
├── config.py                # AgentConfig（保留字段与 env > SQLite > 默认值 加载顺序，修正默认值）
├── events.py                # 事件辅助：emit 显式传参回调（不再有实例状态）
├── api/
│   ├── deps.py              # 从 request.app.state 取 services 的类型化 getter
│   ├── schemas.py           # 请求/响应 pydantic 模型
│   └── routes/              # search / papers / recommend / subscriptions / settings /
│                            # export / stats / chat / health —— 薄壳，零业务逻辑
├── services/
│   ├── container.py         # AppServices 容器：装配 + reconfigure(config)
│   ├── search_service.py    # 检索流水线编排（唯一入口 run(question, emit)）
│   ├── scoring_service.py   # 含金量评分：TTL 复用、分批并发、持久化
│   ├── recommend_service.py
│   ├── profile_service.py
│   ├── subscription_service.py
│   ├── scheduler.py         # 订阅每日 07:00 调度（原 SubscriptionTracker）
│   ├── chat_service.py
│   ├── export_service.py
│   └── settings_service.py
├── domain/                  # 纯逻辑，零 IO，可独立单测
│   ├── models.py            # Paper、SearchResult、QualityScore 等 dataclass
│   ├── fusion.py            # RRF + BM25 + hashed cosine + term coverage
│   ├── profile.py           # 信号权重 + 时间衰减画像计算
│   ├── scoring.py           # 评分 prompt 构造 + LLM 输出解析/校验（clamp 0-10）
│   ├── query.py             # arXiv 查询语法校验/规范化/转义
│   └── export.py            # BibTeX / CSV / JSON 格式化
└── infra/
    ├── llm/
    │   ├── base.py          # LLMClient Protocol + LLMError
    │   └── openai_compat.py # DeepSeek/OpenAI-compatible 客户端（chat / chat_stream / 重试）
    ├── sources/
    │   ├── base.py          # PaperProvider Protocol + RetrievalCapabilities
    │   ├── arxiv.py         # 现有实现（3.1s 节流 + Atom XML 解析）
    │   └── normalizer.py    # PaperRecord 等统一模型
    └── db/
        ├── database.py      # 连接 + 迁移执行
        ├── schema.py        # DDL + 增量迁移列表
        └── repositories.py  # 按表拆分的 Repository
```

**依赖规则**：仅允许 `api → services → domain`、`services → infra`；`domain` 不 import 任何 `infra/services/api`。`config.py`、`events.py` 被各层引用。

**兼容性契约**：

- 所有 `/api/*` 路径保持兼容（`/api/search/ai*` 保留为同一流水线的兼容别名）；
- SSE 事件格式保持 `event: <type>` + JSON `{type: ...}`，类型为 `stage` / `log` / `result` / `error`；`logger` 消息放 `message` 字段；`result` 载荷保持 `{ranked, total, iterations, query}`；
- 推荐条目结构保持 `{paper, reason, strategy, score}`；
- 论文对象字段保持现有命名（`arxiv_id`、`quality_score`、`quality_reasoning` 等）。

**并发/状态模型**：

- 所有 service 无实例状态；每次请求创建/复用的只是无状态对象或 DB repository；
- 流水线事件通过 `emit: Callable[[dict], Awaitable[None]]` 作为参数逐层传递，彻底移除 `SearchAgent._on_event` 实例属性；
- 并发安全由"无共享可变状态 + aiosqlite 单连接串行"保证。

**装配与重新配置**：

- `lifespan` 中构造 `AppServices(config, db, llm, provider, ...)` 挂到 `app.state.services`；
- `AppServices.reconfigure(config)` 诊断 LLM 相关字段变更时原子重建 LLM 客户端以及依赖它的 service（scoring/search/chat），替代现在 settings 路由里手动 `new SearchAgent` 的逻辑。

## 4. 核心检索流水线（`SearchService.run`）

单一入口：`await search_service.run(question, emit=noop) -> SearchResult`。非流式、流式、chat 工具共用同一实现。

流程：

1. **意图分析**（LLM，JSON 输出）：提取 `keywords_en`（英文检索关键词）、`categories`（arXiv 分类，如 `cs.CL`）、可选 `year_from`、`summary`。失败降级：直接以问题原文作为关键词（不中断）。
2. **生成 arXiv 检索式**（LLM）：必须使用字段前缀语法（`all:` / `ti:` / `abs:` / `cat:`，支持 `AND`/`OR`/引号短语）。`domain/query.py` 校验查询语法（字段前缀白名单、括号/引号配对、去控制字符）；非法或 LLM 失败时降级为 `all:"<已转义的关键词>"`。
3. **迭代校准**（真正实现）：
   - 循环最多 `max_iterations`（默认 5）轮；每轮 `provider.search(query, limit=retrieval_lane_limit, lane="relevance")` 取 `total`；
   - `target_min ≤ total ≤ target_max` → 结束；
   - `total < target_min` → 调 `_broaden`（LLM，broaden prompt）放宽检索式；
   - `total > target_max` → 调 `_narrow`（LLM，narrow prompt）收窄检索式；
   - LLM 失败 / 查询未变化 → 提前结束，保留"命中数最接近目标区间"的查询作为最终查询；
   - 每轮记录 `history: [{iteration, query, total, action}]` 并发出 `log`/`stage` 事件。
4. **多路召回**：`relevance` + `recent` 两个 lane 用 `asyncio.gather` 并行请求（provider 内部节流锁负责串行化），每路 `limit=retrieval_lane_limit`。
5. **RRF 融合**：`domain.fusion.fuse(lexical_query, lane_docs, pool_max=3000)`。词法打分（BM25/hashed cosine/term coverage）的 query 用「原问题 + 英文关键词」，**不用**带字段前缀的 arXiv 语法串。取 Top `quality_top_n`。
6. **LLM 含金量评分（默认开启）**：交给 `scoring_service.score(question, candidates, emit)`：
   - 先查 `PapersRepo` 中已有评分：`quality_timestamp` 在 `quality_cache_days`（默认 90 天）内 → 直接复用，不调 LLM；
   - 剩余论文按 `quality_batch_size`（默认 25）分批、`quality_concurrency`（默认 3）并发评分，进度写 `log` 事件；
   - 单批超时/失败不终止流水线：该批论文无评分，排在已评分之后，按 `fusion_score` 排序；
   - 评分结果通过 `PapersRepo.update_quality_scores` 写库（唯一写评分入口）。
7. **排序输出**：`quality_score` DESC（None 最后），同分按 `fusion_score` DESC；重排 `rank`；用 `PapersRepo.save_metadata` 缓存论文元数据（**不触碰 quality 列**）；`SearchRepo.save_search` 保存历史。
8. **返回**：`{question, source, final_query, total, iterations, history, ranked}`（字段与现行一致）。

**SSE 封装**：`api/routes/search.py` 提供公共 `sse_response(run, emit)`，将后台 pipeline 事件队列转为 SSE 流；每 15 秒无事件时发送 `: heartbeat` 注释行防断连；异常统一转 `error` 事件。

**按需重评分**：`POST /api/search/quality-score` → `scoring_service.rescore(ids, question)`（忽略 TTL 强制重评，写库并返回按评分排序结果）。

**搜索更多**：`POST /api/search/more` 行为不变（复用 provider，直接搜）。

## 5. 数据层与迁移

**表结构**：现有 7 张表（`paper_cache` / `search_history` / `preference_events` / `user_profile` / `settings` / `subscription_configs` / `recommendation_log`）名称与列保持不变。新增：

```sql
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

迁移以有序列表实现；现有库检测到旧表存在即记录 v1 已应用（不修改数据）。

**Repository 拆分**（单连接共享）：

| Repo | 职责 |
|---|---|
| `PapersRepo` | `save_metadata`（ON CONFLICT 只更新元数据列，**永不触碰 quality_\***）、`update_quality_scores`（唯一写评分入口）、`get` / `get_many`、`get_by_category`、`get_scored`、`prune(max, protected)` |
| `SearchRepo` | 保存 / 查询搜索历史 |
| `PreferencesRepo` | 记录事件、按条件查询、liked/bookmarked ids、清空全部 |
| `ProfileRepo` | 读写单行画像 |
| `SettingsRepo` | get / set / all |
| `SubscriptionsRepo` | 订阅 CRUD、active、mark_run |
| `RecLogRepo` | 批量写推荐日志、近期查询 |
| `StatsRepo` | 统计聚合 |

**修复的缺陷**：`save_metadata` 不再覆盖 `quality_*` 字段，元数据写入与评分写入彻底分离（检索、订阅、chat 缓存都只写元数据）。评分 TTL 由 `scoring_service` 依据 `quality_timestamp` 判断。

**DB 路径统一**：默认路径按仓库根解析为 `<repo>/data/paperagent.db`（`config.py` 内以 `backend/..` 绝对化，`DATA_DIR` 环境变量可覆盖）。启动时若新位置不存在而旧位置 `backend/data/paperagent.db` 存在，自动复制一次。Docker Compose 中 `DB_PATH=/app/data/paperagent.db`，与 `./data:/app/data` 挂载对齐。

**依赖清理**：移除 `chromadb`、`arxiv`（代码未使用）及 `db/chroma.py`、`CHROMA_PATH` 配置项。

**缓存上限**：`paper_cache_max` / `prune_cache` 在论文缓存写入后惰性执行（超过上限时裁剪最旧且未被 like/bookmark 的论文）。

## 6. 推荐与用户画像

**画像（`profile_service` + `domain/profile.py` 纯函数）**：使用 `SIGNAL_WEIGHTS` 与半衰期衰减（`compute_weight`）：

- `top_categories`：按事件权重（类型权重 × 时间衰减）对论文分类加权求和并归一化，取前 10；
- `top_keywords`：对正向事件（like/bookmark/view 等）论文标题+摘要加权词频，取前 30；
- `quality_threshold`：正向论文加权平均质量分，下限 5.0；
- `preferred_years`、`total_interactions`（事件总数）。

在 `POST /api/papers/{id}/preference` 记录事件后同步重建画像（纯 SQLite 操作，无 LLM 调用）。

**推荐（`recommend_service`）**：

- **冷启动**（互动 < 10）：优先取本地缓存中有新鲜评分的论文；若没有，则用订阅中的分类（无订阅则默认 `cs.AI`、`cs.CL`、`cs.LG`、`cs.CV`）向 arXiv `recent` lane 拉取最新约 50 篇，缓存元数据并推荐（reason：最新预印本），**不再返回空列表**；
- **内容推荐（60%）**：按画像分类权重从缓存取论文，叠加关键词命中评分，排除已 like/view/dislike 的论文；
- **协同过滤（30%）**：保持简化实现（同分类论文）；
- **探索（10%）**：非兴趣分类中的随机高评分论文；
- 交错、去重、写入 `recommendation_log`；
- `/api/papers/{id}/similar` 走 `PapersRepo` 同分类查询（不变）。

## 7. 其余模块迁移

- **chat**（`chat_service`）：逻辑同现行（伪 tool-calling 正则解析 `[TOOL:name]{json}[/TOOL]`，最多 3 轮），SSE 事件协议（`text_delta` / `tool_call` / `tool_result` / `done` / `error`）不变；`search_papers` 工具调用 `search_service.run()`；`analyze_papers` 调用 `scoring_service.rescore()`。
- **subscription**（`subscription_service` + `scheduler`）：CRUD 与调度行为不变（每日 07:00 遍历启用订阅 → 拼 `ti:/abs:` 查询 → provider `recent` 检索 → `PapersRepo.save_metadata` 缓存 → `mark_run`）。
- **export**（`export_service` + `domain/export.py`）：BibTeX / CSV / JSON 输出不变。
- **settings**（`settings_service`）：白名单校验、类型转换、写 `SettingsRepo`、更新运行时 config；凭证类字段变更时调 `services.reconfigure()`；读取时密钥打码 + `has_<key>` 标记不变。
- **papers / stats / recommend 路由**：薄壳化，分别调 `profile_service` / `StatsRepo` / `recommend_service`。

## 8. 错误处理与日志

- 统一 `logging`，请求中间件记录 `method path status duration`；不再 `print`。
- 业务异常：`LLMError` / `ProviderError` / `NotFoundError` / `ValidationError`，在 `main.py` 注册异常处理器统一映射 HTTP 状态码；路由不再各写 try/except 返回 `JSONResponse`。
- SSE 生成器统一兜底：异常 → `error` 事件；空闲 15s 发心跳注释。
- 版本号 `0.2.0`，`/api/health` 返回版本。

## 9. 测试策略

保留 pytest，重组为：

- `tests/domain/`：融合算法、arXiv 查询校验/降级、画像权重衰减、评分输出解析；
- `tests/services/`：fake LLM + fake provider 驱动检索流水线——放宽/收窄收敛、LLM 失败降级、评分部分失败、评分 TTL 复用、元数据写入不清空评分、冷启动兜底；
- `tests/api/`：TestClient + 临时 SQLite 覆盖关键路由；
- 现有后端测试迁移等价覆盖；E2E Playwright 脚本保留手工运行。

## 10. 前端小改与部署

- `frontend/Dockerfile` 支持 `ARG VITE_API_URL` 构建注入，`docker-compose.yml` 透传；开发环境 `.env` 可选 `VITE_API_URL`（`lib/api.ts` 已支持）；
- API 路径不变，前端业务代码基本零改（`/api/search/ai*` 保留兼容）；
- README 同步真实行为（完整流水线、删除 Chroma、`max_iterations=5`、React 19 等）。

## 11. 实施顺序

1. 新骨架 + `domain` 纯逻辑及单测；
2. `infra`：LLM 客户端、arXiv provider 接口化、DB 连接/迁移/各 Repo 及单测；
3. `services`：scoring → search（核心）→ profile/recommend → 其余，逐个配 fake 单测；
4. `api` 薄路由 + SSE 封装 + `main.py` 装配，删除旧模块；
5. 用现有 SQLite 数据验证迁移（数据完整、评分不被清空），全量 pytest 通过；
6. 前端微调 + Docker 配置 + README；手测全链路（中文问题迭代校准、评分、推荐冷启动、订阅、chat、导出）。
