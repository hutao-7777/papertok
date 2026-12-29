<p align="center">
  <img src="title.png" alt="PaperAgent" width="560">
</p>

<p align="center">
  <strong>AI-powered academic paper search and intelligent recommendation.</strong>
</p>

<p align="center">
  输入一句研究问题，PaperAgent 自动生成检索式、迭代校准命中范围、LLM 含金量评分排序，
  <br>
  并学习你的阅读偏好持续推荐高质量论文。
  <br>
  面向开题、综述、跨学科选题和日常文献追踪的开源检索工作流。
</p>

<p align="center">
  <a href="#快速开始">快速开始</a>
  ·
  <a href="#功能">功能</a>
  ·
  <a href="#项目结构">项目结构</a>
  ·
  <a href="#工作流">工作流</a>
  ·
  <a href="#环境变量">环境变量</a>
</p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="https://fastapi.tiangolo.com/"><img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.139-009688?logo=fastapi&logoColor=white"></a>
  <a href="https://react.dev/"><img alt="React" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=white"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/License-Apache%202.0-blue.svg"></a>
  <a href="#项目状态"><img alt="Status" src="https://img.shields.io/badge/status-alpha-orange"></a>
  <a href="#项目状态"><img alt="Version" src="https://img.shields.io/badge/version-0.2.0-blue"></a>
</p>

<p align="center">
  <img src="detail.png" alt="PaperAgent首页截图" width="900">
</p>

## 为什么需要 PaperAgent

文献检索的难点在于判断检索是否完整、结果是否高质量，尤其是在跨学科术语、同义词和 arXiv 海量预印本并存时。PaperAgent 默认走完整的 Agent 检索流水线（LLM 意图分析 → 生成 arXiv 检索式 → 迭代校准 → 多路召回 + RRF 融合 → LLM 评分排序），对每篇论文打分并给出评分理由，让每一步都有迹可循。

PaperAgent 专注于第一轮候选文献发现和含金量评估，帮助研究者把检索过程、候选集和排序依据整理成可复查的数据。在此基础上，系统还会持续学习你的阅读偏好，从每日 arXiv 新论文中自动推送你可能感兴趣的内容。

## PaperAgent 会做什么

- **理解研究问题**：从中/英文自然语言描述生成 arXiv 检索查询，支持关键词扩展与同义词覆盖。
- **自动校准检索式**：根据命中数量自适应放宽或收窄查询，默认最多 5 轮迭代调整（可配置），直到命中数落在目标范围内。
- **多路召回与融合**：综合多组检索式独立查询，通过 RRF (Reciprocal Rank Fusion) 去重融合候选池。
- **LLM 含金量评分**：DeepSeek 对候选论文按创新性、严谨度、影响力三维度打分，并给出简短评分理由。
- **SSE 流式进度**：完整 Agent 检索流水线通过 Server-Sent Events 实时推送进度，前端可观测每一步的状态与日志。
- **智能推荐**：基于显式反馈（收藏/跳过）和隐式行为追踪（浏览时长、滚动深度），结合内容推荐与协同过滤，每日从 arXiv 新论文中推送个性化推荐。
- **关键词订阅追踪**：按研究领域关键词创建订阅，后台定时调度自动检索 arXiv 最新论文并通知。
- **结构化导出**：支持 BibTeX / CSV / JSON 三种格式导出文献列表。
- **四君子水墨画风**：山水、竹、梅、兰、菊五幅水墨装饰，暗色阅读体验。

## 快速开始

Docker 是推荐部署方式：

```bash
# 1. 配置 API Key
cp .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY

# 2. Docker Compose 启动
docker compose up --build
```

打开：

```text
前端: http://localhost:3000
后端: http://localhost:8000
API 文档: http://localhost:8000/docs
```

也可以 clone 仓库从源码启动，适合想查看或修改代码的用户：

```bash
git clone <your-repo-url> paperagent
cd paperagent

# 后端
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload    # http://localhost:8000

# 前端（新终端）
cd frontend
npm install
npm run dev                      # http://localhost:5173
```

## 最小配置

PaperAgent 至少需要一个 DeepSeek API Key。默认使用 DeepSeek 作为 LLM 服务商：

```bash
# .env
DEEPSEEK_API_KEY=your-deepseek-api-key
```

切换到其他 OpenAI-compatible 服务商（如 OpenAI、硅基流动等），修改 `LLM_BASE_URL` 和 `LLM_MODEL` 环境变量，并在代码中切换 `llm_provider` 即可。项目通过统一的 LLM 抽象层支持 DeepSeek / OpenAI / Anthropic 三种协议。

## 功能

| 模块 | 说明 |
| --- | --- |
| 自然语言搜索 | 输入研究问题，自动生成 arXiv 检索式并迭代校准，SSE 实时推送进度 |
| 含金量评分 | DeepSeek LLM 对每篇论文按创新性、严谨度、影响力三维打分并附理由 |
| 个性化推荐 | 显式反馈 + 隐式行为追踪 → 内容推荐 + 协同过滤 + 探索模式 |
| 关键词订阅 | 按领域关键词创建订阅，定时调度自动检索并通知 |
| 文献导出 | BibTeX / CSV / JSON 三种格式一键导出 |
| 水墨画风 UI | 四君子水墨装饰（山水/竹/梅/兰/菊），沉浸式学术阅读体验 |

## Web UI

PaperAgent 的网页界面主要包含以下页面：

| 页面 | 用途 |
| --- | --- |
| 首页 | 输入研究问题，发起搜索或浏览每日推荐 |
| 搜索结果 | 查看 LLM 含金量评分排序结果，按分数筛选，查看评分理由 |
| 论文详情 | 查看论文摘要、元数据、评分明细，收藏/跳过反馈 |
| 推荐流 | 浏览每日个性化推荐，基于偏好持续学习 |
| 订阅管理 | 创建/编辑/删除关键词订阅，查看订阅追踪状态 |
| 设置 | 配置 API Key、搜索参数、推荐偏好等 |


SSE 流式搜索过程中，前端会实时展示 Agent 的 6 步执行状态，包括检索式生成、arXiv API 查询、结果解析、多路融合、LLM 评分等每个环节的进度。

## 工作流

一次搜索包含 6 个步骤（Agent 循环）：

1. **Query Generation** — LLM 根据研究问题生成多组 arXiv 检索式。
2. **Source Search** — 并行请求 arXiv API，记录 HTTP 状态和命中数量。
3. **Result Parsing** — 解析 arXiv Atom XML 响应，规范化论文元数据。
4. **Query Refinement** — 若命中数过少或过多，LLM 调整检索式并进入下一轮迭代。
5. **Multi-Lane Fusion** — 综合多组检索式结果，RRF 去重融合候选池。
6. **Quality Scoring** — LLM 对候选论文逐篇评分（创新性/严谨度/影响力），输出排序结果。

在进入 LLM 打分前，系统会通过 RRF 融合多路召回结果并去重。候选池较大时，LLM 排序自动分批并发执行，默认批大小为 25、并发为 3。若某个批次失败，会按 3 → 2 → 1 降低并发重试；所有批次都失败时回退到本地预排序，不会使整次检索失败。

推荐引擎的工作流程：

1. **行为追踪** — 记录浏览时长、滚动深度、收藏/跳过等隐式与显式反馈。
2. **用户画像** — 基于浏览历史和反馈构建研究兴趣向量。
3. **混合推荐** — 内容推荐（论文相似度）+ 协同过滤（相似用户偏好）+ 冷启动探索。
4. **每日推送** — 定时从 arXiv 新论文中按画像匹配，推送 Top-N 推荐。

## 项目结构

```
paperagent/
├── backend/app/
│   ├── api/                薄路由层（8 组端点）+ SSE 封装 + 请求 schema
│   ├── services/           业务服务（检索流水线 / 评分 / 画像 / 推荐 / 订阅 / 聊天 / 导出 / 设置）
│   │   └── container.py    AppServices 容器：依赖装配与热重配置
│   ├── domain/             纯逻辑（模型 · 检索式校验 · RRF 融合 · 评分解码 · 画像权重 · 导出格式化）
│   ├── infra/              基础设施（SQLite 迁移/repo · LLM 客户端 · arXiv 数据源）
│   ├── config.py           多源配置加载（环境变量 > SQLite > 默认值）
│   └── main.py             create_app 工厂 + 中间件 + 生命周期
├── frontend/src/
│   ├── pages/              首页 / 搜索 / 论文详情 / 设置 / 订阅
│   ├── components/         布局 / 搜索栏 / 论文卡片 / 含金量印章 / 筛选
│   ├── hooks/              SSE / 搜索 / 推荐 / 防抖 / 无限滚动
│   └── lib/                API 客户端 · 类型定义 · 主题
├── docs/superpowers/specs/  设计文档
├── tests/                  E2E Playwright 测试
└── frontend/tests/         前端测试
```

## 技术栈

| 层 | 技术 |
|---|------|
| 后端 | Python 3.11+ / FastAPI / SQLite |
| 前端 | React 19 / TypeScript / Tailwind CSS 3 |
| LLM | DeepSeek（可切换 OpenAI / Anthropic） |
| 部署 | Docker Compose |

## 环境变量

大多数参数已有代码默认值，复制 `.env.example` 后通常只需要填写 `DEEPSEEK_API_KEY`。高级参数保持默认即可。

### 必须配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 空 | DeepSeek API Key |

### 常用可选配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `LLM_MODEL` | `deepseek-v4-flash` | LLM 模型名称 |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | LLM API Base URL |
| `TARGET_MIN` | `20` | 目标结果数量下限 |
| `TARGET_MAX` | `200` | 目标结果数量上限 |
| `MAX_ITERATIONS` | `5` | 查询调整最大轮数 |

> `VITE_API_URL`（默认 `http://localhost:8000`）只在前端构建时注入，见 `frontend/.env.example`。

### 高级配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DB_PATH` | `<repo>/data/paperagent.db` | SQLite 数据库路径（旧库 `backend/data/paperagent.db` 会自动复制） |
| `LLM_TIMEOUT_SECONDS` | `180` | LLM 单次请求超时 |
| `LLM_MAX_RETRIES` | `3` | LLM 请求最大重试次数 |
| `RETRIEVAL_LANE_LIMIT` | `100` | 每路召回候选数量上限 |
| `QUALITY_TOP_N` | `50` | LLM 含金量评分候选数 |
| `QUALITY_BATCH_SIZE` | `25` | LLM 评分批大小 |
| `QUALITY_CONCURRENCY` | `3` | LLM 评分并发数 |
| `RECOMMEND_COLD_START_COUNT` | `10` | 冷启动推荐数量 |
| `RECOMMEND_DAILY_COUNT` | `20` | 每日推荐数量 |
| `PAPER_CACHE_MAX` | `10000` | 论文缓存上限 |
| `QUALITY_CACHE_DAYS` | `90` | 含金量评分缓存天数 |

## 数据源

| 数据源 | 状态 | API Key | 适合场景 | 说明 |
| --- | --- | --- | --- | --- |
| arXiv | 默认 | 不需要 | 预印本、CS、物理、数学、统计等 | 使用 arXiv 公共 API，返回摘要、分类和 PDF 链接。 |

当前版本专注 arXiv 数据源。计划在未来版本中支持 Semantic Scholar、PubMed、Crossref 等多源检索。

## LLM 服务商

PaperAgent 通过统一 LLM 抽象层支持 OpenAI-compatible 和 Anthropic Messages 协议。默认使用 DeepSeek。

| Provider | 协议 | 默认模型 |
| --- | --- | --- |
| DeepSeek | OpenAI Chat | `deepseek-v4-flash` |
| OpenAI | OpenAI Chat | `gpt-4o` |
| Anthropic | Anthropic Messages | `claude-sonnet-4-6` |
| Custom | OpenAI Chat | 用户自行填写 |

切换到其他服务商只需在代码中修改 `llm_provider` 并配置对应的 `LLM_BASE_URL` 和 `LLM_MODEL`。

## API 获取方式

### DeepSeek

1. 打开 [DeepSeek 开放平台](https://platform.deepseek.com/) 并注册账号。
2. 进入 API Keys 管理页面。
3. 创建并复制 API Key。
4. 在 `.env` 中填写 `DEEPSEEK_API_KEY`，或在 Web UI 设置页中填写。

### OpenAI（可选切换）

1. 打开 [OpenAI Platform](https://platform.openai.com/) 并注册账号。
2. 进入 API Keys 页面创建 Key。
3. 将 `llm_provider` 切换为 `openai`，配置 `LLM_BASE_URL` 和 `LLM_API_KEY`。

### Anthropic（可选切换）

1. 打开 [Anthropic Console](https://console.anthropic.com/) 并注册账号。
2. 进入 API Keys 页面创建 Key。
3. 将 `llm_provider` 切换为 `anthropic`，配置 `LLM_API_KEY`。

## 项目状态

PaperAgent 当前处于 alpha 阶段（v0.2.0，后端已重构为 `api → services → domain` + `infra` 四层）。arXiv 搜索、完整 Agent 检索流水线、LLM 含金量评分、个性化推荐、关键词订阅追踪、BibTeX/CSV/JSON 导出、SSE 流式进度推送和水墨画风 Web UI 均已可用于日常文献检索与候选集整理。

欢迎贡献：

- 新数据源适配器（Semantic Scholar、PubMed、Crossref 等）。
- 更稳健的查询生成与排序提示词。
- 更好的推荐算法与冷启动策略。
- 引用网络扩展与可视化。
- 测试、文档和错误诊断改进。

## 致谢

PaperAgent 的设计和实现参考了以下开源项目：

- [MingfengHong/paperseek](https://github.com/MingfengHong/paperseek)：LLM based Literature Search Agent，一个面向研究者的文献发现工具。PaperAgent 的整体项目结构、README 组织方式和 Agent 检索工作流设计均参考了该项目。

## 开源协议

PaperAgent 使用 [Apache License 2.0](LICENSE) 开源。
