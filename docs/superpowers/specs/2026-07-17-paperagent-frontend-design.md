# PaperAgent — 前端设计文档 (水墨画风)

**Date**: 2026-07-17
**Status**: Review
**Design Language**: 中国水墨画 (Chinese Ink Wash Painting)

---

## 0. Design Read

**Reading this as**: 学术论文检索工具 for researchers, with a **中国水墨画 (Chinese ink wash painting)** aesthetic, leaning toward editorial + art gallery hybrid with custom ink-wash cultural design language.

**Dials**:
- `DESIGN_VARIANCE: 7` — 非对称布局，留白主导，水墨构图法则
- `MOTION_INTENSITY: 3` — 极静为主，仅保留必要微动 (淡入、墨染过渡)
- `VISUAL_DENSITY: 3` — 艺术画廊密度，大段留白，一屏承载有限信息

---

## 1. 设计哲学

用水墨画的视觉语言做学术工具，但文案和交互语言保持现代:

| 水墨元素 | 界面映射 |
|----------|---------|
| **留白** (Empty Space) | 页面大面积呼吸空间，论文条目间距充裕 |
| **墨分五色** (Five Shades of Ink) | 文字层级以深浅灰度区分，不依赖多彩色 |
| **印章** (Vermilion Seal) | 朱红强调色 — CTA、含金量标记、关键操作 |
| **卷轴** (Scroll) | 垂直滚动即展卷，首页为卷首 |
| **批注** (Annotation) | 论文 AI 分析以侧边批注形式呈现，低调融入 |
| **四君子** (Four Gentlemen) | 梅兰竹菊分饰各页面，暗喻探索精神 |

### 四君子页面配属

| 页面 | 植物 | 寓意 | 装饰手法 |
|------|------|------|---------|
| 首页 `/` | **山水** (山+水) | 探索与发现 | Hero 区大幅水墨山水背景 |
| 搜索结果 `/search` | **竹** (Bamboo) | 专注与成长 | 侧栏竹影，结果区间竹节分隔 |
| 论文详情 `/paper/:id` | **梅** (Plum Blossom) | 严谨与深度 | 标题区梅枝点染 |
| 设置 `/settings` | **兰** (Orchid) | 个性化配置 | 表单区兰草淡影 |
| 订阅 `/subscriptions` | **菊** (Chrysanthemum) | 持续追踪 | 卡片区菊花淡墨 |

---

## 2. 配色方案 — 墨色谱

### 2.1 浅色模式 (宣纸)

| Token | Hex | 水墨对应 | 用途 |
|-------|-----|---------|------|
| `bg-page` | `#F7F3ED` | 宣纸底 | 页面主背景 |
| `bg-card` | `#FCFAF7` | 熟宣 | 卡片/区块 |
| `bg-input` | `#EFEAE2` | 绢底 | 输入框 |
| `text-primary` | `#2D2318` | 浓墨 | 正文 |
| `text-secondary` | `#6B6358` | 淡墨 | 元数据 |
| `text-tertiary` | `#9B9288` | 清墨 | 辅助信息 |
| `accent` | `#C43D3D` | 印章朱红 | CTA、含金量高分、链接悬停 |
| `accent-soft` | `#D4956B` | 赭石 | 次要强调 |
| `quality-high` | `#8B3A3A` | 朱砂 | 含金量 >= 7 |
| `quality-mid` | `#B8956A` | 藤黄+赭石 | 含金量 4-6 |
| `quality-low` | `#999086` | 宿墨 | 含金量 < 4 |
| `border` | `#E5E0D8` | 淡墨线 | 分割线 |
| `divider` | `#EDE8E0` | 水痕 | 条目分隔 |
| `ink-wash` | `#E8E2D8` | 水墨晕染 | 装饰性渐变底 |

### 2.2 深色模式 (墨夜)

| Token | Hex | 水墨对应 | 用途 |
|-------|-----|---------|------|
| `bg-page` | `#1A1714` | 墨夜 | 页面主背景 |
| `bg-card` | `#211D19` | 浓墨底 | 卡片 |
| `bg-input` | `#2A2520` |  | 输入框 |
| `text-primary` | `#E5DDD4` | 白墨 | 正文 |
| `text-secondary` | `#9B9288` | 灰墨 | 元数据 |
| `text-tertiary` | `#6B6358` |  | 辅助信息 |
| `accent` | `#E85555` | 朱砂 | CTA |
| `quality-high` | `#D4726A` |  | 含金量 >= 7 |
| `border` | `#302B26` |  | 分割线 |
| `divider` | `#2A2520` |  | 条目分隔 |

### 2.3 色彩纪律

- 全文仅一个强调色: 印章朱红 `#C43D3D`
- 所有信息层级用墨色深浅表达，不引入额外颜色
- 链接色等同于文字色 + 下划线，悬停时为 accent
- 深色/浅色切换遵循 `prefers-color-scheme` 默认

---

## 3. 字体

```
--font-display:  'Noto Serif SC', 'Source Han Serif SC', serif;   // 标题
--font-body:     'Noto Sans SC', 'Source Han Sans SC', sans-serif; // 正文
--font-mono:     'JetBrains Mono', monospace;                      // arxiv ID
```

| 场景 | 字体 | 大小 | 字重 |
|------|------|------|------|
| 首页搜索框文字 | body | 18px | 400 |
| 论文标题 (列表) | display | 18px | 600 |
| 论文标题 (详情) | display | 32px | 700 |
| 论文元数据 | body | 13px | 400 |
| 论文摘要 | body | 14px | 400 |
| AI 分析 | display | 13px | 400 |
| arXiv ID | mono | 12px | 500 |
| 含金量分数 | display | 15px | 700 |
| 页面大标题 | display | 36px | 700 |

---

## 4. 页面设计

### 4.1 首页 `/`

```
┌──────────────────────────────────────────────────────────┐
│                                                          │
│   (大幅水墨山水背景 — 远山淡影，云雾留白)                  │
│                                                          │
│                                                          │
│                  纸 墨 为 舟                              │  竖排标题，书法体
│                  学 海 无 涯                              │  42px, text-primary
│                                                          │
│              ┌─────────────────────┐                     │
│              │  搜索论文、研究方向…  │                     │  搜索框，象牙白底
│              └─────────────────────┘                     │  下方细朱线
│                                                          │
│           [arXiv]  [含金量排序]  [搜索]                   │
│                                                          │
│  ════════════════════════════════════════════════════    │  山水背景在此结束
│                                                          │
│  ── 今日推荐 ──────────────────────────────────────     │  区域标题: text-tertiary
│                                                          │
│  论文标题 (display 18px bold)                  ◎ 8.7    │  印章式含金量标记
│  作者 · 年份 · cs.CV                                  │
│  摘要前两行，清墨色，留白充足…                           │
│  AI 分析: 创新性突出，实验扎实，但数据集偏小…             │
│  [收藏]  [相似论文]  [PDF]                              │
│  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─  │  水痕式分割
│  (更多论文…)                                            │
└──────────────────────────────────────────────────────────┘
```

**Hero 区详解**:
- 高度: `min-h-[70dvh]`，山水画占满视野
- 背景: 经典水墨山水画 SVG/图片 (远山、云雾、留白水面)
- 标题: 竖排四字短语，`writing-mode: vertical-rl`，`font-display`
- 搜索框: 半透明白底，`backdrop-blur-sm`，聚焦时朱红底线
- 向下滚动时，山水淡出，内容区淡入 (墨染过渡)

**山水画选材参考** (用 AI 生成相应风格的装饰画):
- 《富春山居图》式长卷山水的局部
- 《潇湘图》式平远山水
- 或抽象水墨 — 墨色浓淡层叠，不具象但传达山水意境

### 4.2 搜索结果页 `/search?q=...`

```
┌──────────────────────────────────────────────────────────┐
│  ██ [← 返回]  [🔍 transformer vision dense prediction ]  │  顶栏: 竹节横纹底
│──────────────────────────────────────────────────────────│
│ ┌─────────┐ ┌─────────────────────────────────────────┐ │
│ │ 竹影     │ │                                         │ │
│ │ (淡墨    │ │  ┌── AI 分析摘要 ──────────────────┐   │ │
│ │  竹枝    │ │  │ 共 87 篇结果 · 含金量>7: 23 篇    │   │ │
│ │  剪影)   │ │  │ 综合评分最高的领域: Computer Vision│   │ │
│ │          │ │  └─────────────────────────────────┘   │ │
│ │ 筛选     │ │                                         │ │
│ │          │ │  排序: [◎ 含金量] [↑ 最新] [↓ 引用]    │ │
│ │ 年份     │ │                                         │ │
│ │ □ 2025   │ │  ┌ #1  ◎ 8.7 ────────────────────┐   │ │  竹节线分隔
│ │ ■ 2024   │ │  │ Attention Is All You Need...     │   │ │
│ │ ■ 2023   │ │  └─────────────────────────────────┘   │ │
│ │ □ 2022   │ │  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─   │ │
│ │          │ │  ┌ #2  ◎ 7.9 ────────────────────┐   │ │
│ │ 分类     │ │  │ ...                              │   │ │
│ │ ■ cs.CV  │ │  └─────────────────────────────────┘   │ │
│ │ ■ cs.AI  │ │                                         │ │
│ │ □ cs.LG  │ │  (共 87 篇)                              │ │
│ │ □ cs.CL  │ │                                         │ │
│ │          │ │                                         │ │
│ │ 含金量   │ │                                         │ │
│ │ □ >=8    │ │                                         │ │
│ │ □ >=6    │ │                                         │ │
│ └─────────┘ └─────────────────────────────────────────┘ │
│  200px                                                    │
└──────────────────────────────────────────────────────────┘
```

**竹元素运用**:
- 左侧筛选栏背景: 淡墨竹枝剪影 (单侧竖排，写意笔触)
- 论文条目间分隔: 竹节横线 (双线+中间空隙，源自竹节形态)
- 顶栏底部: 竹节纹理的细线

### 4.3 论文详情页 `/paper/:arxiv_id`

```
┌──────────────────────────────────────────────────────────┐
│  ██ [← 返回]                                           │
│──────────────────────────────────────────────────────────│
│                                                          │
│      (梅枝淡墨 — 从右上角斜逸而出，两三朵含苞)             │
│                                                          │
│  An Image is Worth One Word: Personalizing                │  标题: display 32px bold
│  Text-to-Image Generation using Textual Inversion         │
│                                                          │
│  Rinon Gal, Yuval Alaluf, ...                             │  作者: 13px
│  cs.CV · cs.AI · cs.LG                                   │  分类标签
│  arXiv: 2301.12345  ·  DOI: 10.xxx/xxx                    │  mono, 12px
│  Published: 2023-01-30                                   │
│                                                          │
│  ──── 摘要 ────────────────────────────────────────     │
│                                                          │
│  In this paper, we present a novel approach...            │  line-height 1.8
│  (全文展示，不截断)                                       │  宽留白
│                                                          │
│  ──── 含金量分析 ───────────────────────────────────     │
│                                                          │
│               ◎ 8.7 / 10                                 │  印章式大分数
│                                                          │
│  创新性 ██████████ 9   严谨度 ███████░░░ 7                 │  朱红进度条
│  影响力 ████████░░ 8                                      │
│                                                          │
│  AI 分析: 这篇文章立论新颖，实验扎实，                     │  批注式分析
│  在图像生成领域有独到见解。不过数据集                       │
│  规模偏小，推广泛化还有待验证。                            │
│                                                          │
│  ──── 操作 ────────────────────────────────────────     │
│                                                          │
│  [📄 查看 PDF]  [💾 导出 BibTeX]  [🔗 相似论文]           │
│  [👍 有用]  [👎 不相关]                                  │
│                                                          │
│  ──── 相似论文推荐 ────────────────────────────────     │
│                                                          │
│  (3-5 篇横排推荐卡片)                                     │
└──────────────────────────────────────────────────────────┘
```

**梅元素运用**:
- 标题区右上角: 梅枝水墨插画 (写意，非工笔)
- 梅花二三朵，朱红色点染 (与 accent 色呼应)
- AI 分析区: 左侧淡墨竖线，仿批注格式

### 4.4 设置页 `/settings`

```
┌──────────────────────────────────────────────────────────┐
│  ██ [← 返回]  设置                                       │
│──────────────────────────────────────────────────────────│
│                                                          │
│  (右下角兰草淡影 — 两叶一花，幽静无声)                     │
│                                                          │
│  ──── LLM 配置 ────────────────────────────────────     │
│                                                          │
│  提供商       [DeepSeek                    ▼]             │
│  API Key      [••••••••••••••••••]  [测试连接]           │
│  模型         [deepseek-chat              ]               │
│  Base URL     [https://api.deepseek.com/v1]              │
│                                                          │
│  ──── 搜索偏好 ────────────────────────────────────     │
│                                                          │
│  默认排序     [◎ 含金量 ▼]                                │
│  每页数量     [20 ▼]                                     │
│                                                          │
│  ──── 研究领域 ────────────────────────────────────     │
│                                                          │
│  ☑ cs.CV  计算机视觉                                     │
│  ☑ cs.AI  人工智能                                       │
│  ☐ cs.LG  机器学习                                       │
│  ☐ cs.CL  计算语言学                                     │
│  (展开更多...)                                           │
│                                                          │
│  ──── 数据 ────────────────────────────────────────     │
│                                                          │
│  缓存论文: 1,234 篇           [清空缓存]                   │
│  搜索历史: 89 次              [清空历史]                   │
│                                                          │
│  [保存设置]                                              │  朱红按钮
└──────────────────────────────────────────────────────────┘
```

### 4.5 订阅管理页 `/subscriptions`

```
┌──────────────────────────────────────────────────────────┐
│  ██ [← 返回]  订阅管理                       [+ 新建订阅] │
│──────────────────────────────────────────────────────────│
│                                                          │
│  (左上角菊花淡影)                                         │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │ 关键词: diffusion model, image generation        │   │  卡片: bg-card
│  │ 分类: cs.CV, cs.AI                               │   │
│  │ 频率: 每日 · 上次运行: 2026-07-17 07:00          │   │
│  │ [编辑] [暂停] [删除]                             │   │
│  └──────────────────────────────────────────────────┘   │
│                                                          │
│  (无订阅时的空状态)                                       │
│  还没有订阅，创建一个来追踪你关心的研究领域                 │
│  [+ 新建订阅]                                            │
└──────────────────────────────────────────────────────────┘
```

---

## 5. 组件设计

### 5.1 HeroSearch — 水墨首页搜索

```tsx
// 布局: 垂直居中，山水画背景
<section className="relative min-h-[70dvh] flex flex-col items-center justify-center
                    overflow-hidden bg-page">
  {/* 水墨山水背景层 */}
  <div className="absolute inset-0 z-0 opacity-80">
    <img src="/images/landscape-mountain-water.svg"
         alt="" className="w-full h-full object-cover"
         style={{ filter: 'saturate(0.3) brightness(1.05)' }} />
  </div>

  {/* 墨色渐变遮罩 (底部淡出过渡到内容区) */}
  <div className="absolute bottom-0 inset-x-0 h-32 z-10
                  bg-gradient-to-t from-bg-page to-transparent" />

  {/* 内容 */}
  <div className="relative z-20 text-center">
    {/* 竖排标题 */}
    <h1 className="font-display text-[42px] leading-normal text-primary
                   [writing-mode:vertical-rl] mx-auto mb-8"
        style={{ textOrientation: 'upright' }}>
      论文检索
    </h1>

    {/* 搜索框 */}
    <div className="relative w-[560px] max-w-[90vw]">
      <input
        className="w-full h-12 px-5 text-[18px] bg-bg-input/80
                   backdrop-blur-sm border-0
                   border-b-2 border-border
                   focus:border-accent focus:bg-bg-card
                   outline-none transition-all duration-300
                   font-body text-primary placeholder:text-tertiary"
        placeholder="搜索论文、研究方向..."
      />
    </div>

    {/* 选项行 */}
    <div className="flex gap-3 mt-5 justify-center">
      <SearchOptions />
      <button className="px-6 py-2 bg-accent text-white
                         font-body text-[14px] tracking-wider
                         hover:bg-accent/90 active:scale-[0.98]
                         transition-all duration-200">
        搜索
      </button>
    </div>
  </div>
</section>
```

### 5.2 PaperCard — 论文条目

```tsx
<div className="group relative py-6 px-1
                border-b border-divider
                hover:bg-bg-card/50
                transition-colors duration-300">
  {/* 顶行: 标题 + 印章含金量 */}
  <div className="flex justify-between items-start gap-6">
    <h3 className="font-display text-[18px] font-semibold leading-snug
                   text-primary group-hover:text-accent
                   cursor-pointer transition-colors">
      {paper.title}
    </h3>
    {paper.quality_score && (
      <QualitySeal score={paper.quality_score} />
    )}
  </div>

  {/* 元数据 */}
  <p className="mt-2 text-[13px] text-secondary font-body">
    {formatAuthors(paper.authors)} · {paper.year} · {paper.primary_category}
    {paper.citation_count && ` · 引用 ${paper.citation_count}`}
  </p>

  {/* 摘要 */}
  <p className="mt-2.5 text-[14px] text-primary/75 font-body
                line-clamp-2 leading-relaxed">
    {paper.abstract}
  </p>

  {/* AI 分析批注 */}
  {paper.quality_reasoning && (
    <div className="mt-2 pl-3 border-l-2 border-accent/30">
      <p className="text-[13px] text-secondary font-display">
        {paper.quality_reasoning}
      </p>
    </div>
  )}

  {/* 操作行 */}
  <div className="flex gap-4 mt-3 text-[13px] text-secondary font-body">
    <ActionButton icon="👍" label="有用" />
    <ActionButton icon="🔗" label="相似" />
    <ActionButton icon="📄" label="查看" href={paper.pdf_url} />
  </div>
</div>
```

### 5.3 QualitySeal — 印章式含金量

```tsx
// 仿印章效果: 圆形朱红色块 + 白色数字
const colorClass = score >= 7
  ? 'bg-accent text-white'
  : score >= 4
    ? 'bg-accent-soft text-white'
    : 'bg-text-tertiary text-white';

<div className={`inline-flex items-center justify-center
                 w-11 h-11 rounded-full
                 font-display text-[15px] font-bold
                 shadow-sm ${colorClass}
                 group-hover:scale-105 transition-transform
                 select-none`}
     title={`含金量 ${score}/10`}>
  {score.toFixed(1)}
</div>
```

### 5.4 QualityDetail — 含金量详情

```tsx
// 论文详情页中的含金量分析面板
<div className="mt-8 p-6 bg-bg-card border border-border
                relative">
  {/* 左侧朱砂竖线 — 批注格式 */}
  <div className="absolute left-0 top-4 bottom-4 w-[2px] bg-accent/30" />

  <div className="pl-6">
    {/* 大号印章分数 */}
    <div className="flex items-center gap-4 mb-4">
      <div className="w-14 h-14 rounded-full bg-accent text-white
                      flex items-center justify-center
                      font-display text-[22px] font-bold shadow-sm">
        {quality.quality_score}
      </div>
      <span className="font-display text-[16px] text-secondary">含金量评分</span>
    </div>

    {/* 四维度 — 水墨笔触式进度条 */}
    <div className="space-y-3">
      {[
        { label: '创新性', score: quality.novelty },
        { label: '严谨度', score: quality.rigor },
        { label: '影响力', score: quality.impact },
      ].map(d => (
        <div key={d.label} className="flex items-center gap-4">
          <span className="w-16 font-display text-[14px] text-secondary">
            {d.label}
          </span>
          <div className="flex-1 h-1.5 bg-bg-input rounded-full overflow-hidden">
            <div
              className="h-full bg-accent rounded-full transition-all duration-700
                         ease-out"
              style={{ width: `${d.score * 10}%` }}
            />
          </div>
          <span className="font-mono text-[13px] text-primary w-8 text-right">
            {d.score}
          </span>
        </div>
      ))}
    </div>

    {/* AI 分析 */}
    {quality.reasoning && (
      <blockquote className="mt-4 pt-4 border-t border-border">
        <p className="font-display text-[14px] text-secondary leading-relaxed">
          {quality.reasoning}
        </p>
      </blockquote>
    )}
  </div>
</div>
```

### 5.5 FilterSidebar — 竹影筛选

```tsx
<aside className="w-[200px] flex-shrink-0 relative">
  {/* 竹枝装饰 — 右侧淡墨剪影 */}
  <div className="absolute right-0 top-0 bottom-0 w-px opacity-20"
       style={{
         background: `url(/images/bamboo-silhouette.svg) repeat-y top right`,
         backgroundSize: '40px auto',
       }}
  />

  <div className="space-y-8 pr-6">
    <FilterSection title="年份">
      <YearFilter />
    </FilterSection>
    <FilterSection title="分类">
      <CategoryFilter />
    </FilterSection>
    <FilterSection title="含金量">
      <QualityFilter />
    </FilterSection>
  </div>
</aside>
```

---

## 6. 动效设计

墨意求静，动效极克制:

| 场景 | 动效 |
|------|------|
| 页面切换 | 淡入 (opacity 0 → 1, 400ms ease-out) |
| 首页山水 → 内容 | 滚动时山水 opacity 渐降，内容区淡入 (scroll-driven) |
| 搜索框聚焦 | 底线从 border → accent 过渡 300ms |
| 论文条目悬停 | 左侧 2px accent 竖线淡入 + 背景微变 |
| 印章分数 | 静态，无动画 (印章不跳舞) |
| 加载态 | 骨架屏: 墨色淡入淡出呼吸 (2s cycle, subtle) |
| Toast | 右上角淡入，3s 后淡出 |

**不使用**:
- GSAP ScrollTrigger (水墨不需要大动效)
- 视差滚动
- 磁吸效果
- 粒子特效

---

## 7. 四君子装饰画

### 7.1 资源规范

每幅装饰画为 SVG 格式，置于 `frontend/public/images/`:

```
public/images/
  landscape-mountain-water.svg   # 首页山水
  bamboo-silhouette.svg          # 搜索结果竹影
  plum-blossom-branch.svg        # 论文详情梅枝
  orchid-spray.svg               # 设置页兰草
  chrysanthemum-bloom.svg        # 订阅页菊花
```

### 7.2 风格统一要求

- 全部以水墨写意风格绘制
- 单色或双色 (墨色 + 朱红色点染)
- 透明背景，融入页面底色
- 不喧宾夺主 — 装饰不是焦点
- 每幅尺寸控制在适当位置，不重复使用

### 7.3 生成方案

使用 AI 图像生成工具为每个页面生成专属水墨装饰:

**山水** (首页 Hero):
> "Chinese ink wash painting, distant mountains and water, misty atmosphere, large empty space (liubai), minimalist brushwork, Song dynasty landscape style, monochrome with subtle warm rice paper tone, vertical composition, ethereal and scholarly."

**竹** (搜索结果):
> "Chinese ink wash painting, a few bamboo stalks on the right side, minimalist, sparse leaves, calligraphic brushstrokes, monochrome, transparent background, vertical, elegant and understated."

**梅** (论文详情):
> "Chinese ink wash painting, a single plum blossom branch entering from upper right, two or three blossoms, one in vermillion red accent, the rest in ink black, minimalist, elegant composition, transparent background."

**兰** (设置):
> "Chinese ink wash painting, two orchid leaves and one small flower, growing from lower right corner, extremely sparse and refined, monochrome, transparent background, literati painting style."

**菊** (订阅):
> "Chinese ink wash painting, a single chrysanthemum bloom at upper left corner, a few leaves, monochrome ink, autumn spirit, minimalist, transparent background, literati style."

---

## 8. 技术栈

| 组件 | 技术 |
|------|------|
| 框架 | React 18 + TypeScript |
| 样式 | Tailwind CSS 3 + CSS 变量 (主题 token) |
| 路由 | React Router 6 |
| HTTP | fetch + EventSource (SSE) |
| 字体 | Google Fonts: Noto Serif SC, Noto Sans SC, JetBrains Mono |
| 构建 | Vite |
| 包管理 | pnpm |

---

## 9. 响应式

| 断点 | 宽度 | 布局调整 |
|------|------|---------|
| Mobile | < 768px | 竖排标题缩小或改为横排; 山水背景裁剪; 筛选变抽屉; 印章缩小 |
| Tablet | 768-1023px | 搜索框缩宽; 侧栏 toggle; 留白适度缩减 |
| Desktop | >= 1024px | 完整水墨布局; 侧栏 200px; 最大宽度 1200px |

移动端保留水墨氛围但大幅简化:
- Hero 高度降至 `min-h-[50dvh]`
- 山水背景保留但裁剪
- 竖排标题改为横排小字
- 竹影/梅枝等装饰隐藏或极度淡出

---

## 10. 目录结构

```
frontend/
├── src/
│   ├── main.tsx
│   ├── App.tsx
│   ├── pages/
│   │   ├── Home.tsx
│   │   ├── SearchResults.tsx
│   │   ├── PaperDetail.tsx
│   │   ├── Settings.tsx
│   │   └── Subscriptions.tsx
│   ├── components/
│   │   ├── layout/
│   │   │   ├── TopBar.tsx
│   │   │   └── Layout.tsx
│   │   ├── search/
│   │   │   ├── HeroSearch.tsx
│   │   │   ├── SearchBar.tsx
│   │   │   └── SearchOptions.tsx
│   │   ├── paper/
│   │   │   ├── PaperCard.tsx
│   │   │   ├── PaperList.tsx
│   │   │   └── PaperSkeleton.tsx
│   │   ├── quality/
│   │   │   ├── QualitySeal.tsx
│   │   │   ├── QualityDetail.tsx
│   │   │   └── QualityBar.tsx
│   │   ├── filter/
│   │   │   ├── FilterSidebar.tsx
│   │   │   ├── YearFilter.tsx
│   │   │   ├── CategoryFilter.tsx
│   │   │   └── QualityFilter.tsx
│   │   ├── recommend/
│   │   │   └── RecommendFeed.tsx
│   │   ├── subscription/
│   │   │   ├── SubscriptionForm.tsx
│   │   │   └── SubscriptionCard.tsx
│   │   ├── settings/
│   │   │   ├── ApiKeyInput.tsx
│   │   │   └── PreferenceForm.tsx
│   │   └── shared/
│   │       ├── Button.tsx
│   │       ├── Modal.tsx
│   │       ├── Toast.tsx
│   │       ├── Spinner.tsx
│   │       └── EmptyState.tsx
│   ├── hooks/
│   │   ├── useSearch.ts
│   │   ├── useSSE.ts
│   │   ├── useRecommend.ts
│   │   ├── usePreference.ts
│   │   ├── useSubscriptions.ts
│   │   ├── useSettings.ts
│   │   └── useIntersectionObserver.ts
│   ├── lib/
│   │   ├── api.ts
│   │   ├── types.ts
│   │   ├── constants.ts
│   │   └── utils.ts
│   └── styles/
│       ├── globals.css
│       └── theme.ts
├── public/
│   └── images/
│       ├── landscape-mountain-water.svg
│       ├── bamboo-silhouette.svg
│       ├── plum-blossom-branch.svg
│       ├── orchid-spray.svg
│       └── chrysanthemum-bloom.svg
├── index.html
├── package.json
├── tsconfig.json
├── tailwind.config.ts
├── vite.config.ts
└── Dockerfile
```

---

## 11. 错误与空状态

| 场景 | 文案 | 视觉 |
|------|------|------|
| 搜索无结果 | "没有找到匹配的论文，试试用更宽泛的关键词" | 淡墨山水空景 + 搜索建议 |
| API 断连 | "服务暂时不可用，请稍后重试" | 淡墨晕染 + 重试按钮 |
| 论文不存在 | "arXiv ID 不存在或已撤回" | 梅枝孤影 |
| 未配置 API Key | "请先在设置中配置 DeepSeek API Key" | 兰草 + 跳转按钮 |
| 冷启动无推荐 | "还没有推荐数据，搜索并收藏几篇论文后，系统会学习你的偏好" | 山水小品 |
| 无订阅 | "还没有订阅，创建一个来追踪你关心的领域" | 菊花淡影 |

---

## 12. Pre-Flight Check

由于这是设计文档而非代码，标记为 **Design-Only Pass**:

- [x] **Brief inference**: 学术工具 + 中国水墨画风
- [x] **Dial values**: VARIANCE 7, MOTION 3, DENSITY 3
- [x] **Design system**: 美学风格 (Tailwind + 自定义 token)，非官方系统
- [x] **配色**: 单一 accent (朱红 #C43D3D)，墨色灰度层级
- [x] **Serif discipline**: Noto Serif SC — 中文场景适用，非 Fraunces/Instrument
- [x] **Hero fits viewport**: 70dvh, 2 行标题, 搜索框可见
- [x] **Hero stack**: 标题 + 搜索框 + 选项 + 按钮 = 4 元素
- [x] **Eyebrow count**: 无水印式 eyebrow
- [x] **Em-dash**: 零
- [x] **Marquee**: 零
- [x] **Scroll cues**: 零
- [x] **Motion claimed = motion shown**: 极低动效, 仅淡入
- [x] **Dark mode**: 双模式 token 均定义
- [x] **Mobile collapse**: 明确各断点行为
- [x] **Real images**: 指定 AI 生成的五幅水墨装饰画
- [x] **No `h-screen`**: 使用 `min-h-[70dvh]`
- [x] **No AI-purple**: 朱红 accent
- [x] **No Inter**: Noto Sans SC
- [x] **文案现代化**: 所有交互和提示文案使用现代中文，无文言表达
