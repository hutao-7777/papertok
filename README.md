# PaperAgent

**学术论文检索与智能推荐系统** — arxiv 数据源 · DeepSeek 含金量分析 · 个人偏好学习 · 中国水墨画风

## 快速开始

```bash
# 1. 配置 API Key
cp .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY

# 2. 启动
docker-compose up

# 前端: http://localhost:3000
# 后端: http://localhost:8000
```

## 功能

- 自然语言搜索 arxiv 论文 (6-step Agent 循环, SSE 流式进度)
- DeepSeek LLM 含金量自动评分排序 (创新性/严谨度/影响力)
- 基于浏览偏好智能推荐 (显式反馈 + 隐式行为追踪)
- 领域关键词订阅追踪
- BibTeX/CSV/JSON 文献导出
- 四君子水墨装饰 (山水/竹/梅/兰/菊)

## 技术栈

| 层 | 技术 |
|---|------|
| 后端 | Python 3.11+ / FastAPI / SQLite / ChromaDB |
| 前端 | React 18 / TypeScript / Tailwind CSS 3 |
| LLM | DeepSeek (可切换 OpenAI/Anthropic) |
| 部署 | Docker Compose |

## 项目结构

```
paperagent/
├── backend/app/
│   ├── llm/          LLM 抽象层 (DeepSeek chat + stream + 重试)
│   ├── sources/      arXiv 数据源 (XML 解析 + 节流 + 规范化)
│   ├── agent/        搜索 Agent 6-step 循环 + RRF 融合 + AI 评分
│   ├── recommender/  推荐引擎 (内容推荐 + 协同过滤 + 探索)
│   ├── db/           SQLite 7 表 + ChromaDB 向量
│   ├── routes/       13 API 端点 + SSE 流式搜索
│   ├── subscription/ 订阅追踪 + 定时调度
│   └── export/       BibTeX/CSV/JSON 导出
├── frontend/src/
│   ├── pages/        Home / Search / Detail / Settings / Subscriptions
│   ├── components/   布局 / 搜索 / 论文卡片 / 含金量印章 / 筛选
│   ├── hooks/        SSE / 搜索 / 推荐 / 防抖 / 无限滚动
│   └── lib/          API 客户端 · types · theme · utils
├── docs/superpowers/specs/  设计文档
└── tests/            E2E Playwright 测试
```

## License

MIT
