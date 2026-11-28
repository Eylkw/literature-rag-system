# demo-cqh / PageIndex 项目全面梳理

本文档基于当前 `demo-cqh` 代码和上游开源项目 <https://github.com/VectifyAI/PageIndex.git> 梳理，适合用于项目复盘、求职介绍、后续继续优化和技术风险排查。

参考来源：

- 上游 GitHub：<https://github.com/VectifyAI/PageIndex>
- 上游 README：<https://raw.githubusercontent.com/VectifyAI/PageIndex/main/README.md>
- 上游 requirements：<https://raw.githubusercontent.com/VectifyAI/PageIndex/main/requirements.txt>
- 当前 demo 路线图：`PRACTICALIZATION_ROADMAP.md`
- 当前 demo 产品边界：`PRODUCT_BOUNDARY.md`
- 当前 demo 部署说明：`DEPLOYMENT.md`

## 1. 原开源项目业务背景

### 1.1 项目定位

PageIndex 的原始定位是 **Vectorless, Reasoning-based RAG**，也就是“不依赖向量数据库、不做固定 chunk 切分、用文档结构和大模型推理完成检索”的 RAG 框架。

传统 RAG 通常把长文档切成 chunk，再用 embedding 做相似度检索。PageIndex 的核心判断是：长文档检索真正需要的是“相关性”和“可解释路径”，而不是只看文本相似度。因此它先把 PDF 或 Markdown 生成类似目录的层级树，再让模型沿着树结构定位相关章节和页码。

### 1.2 原项目核心功能

原版 PageIndex 主要提供以下能力：

| 能力 | 说明 | 代表位置 |
|---|---|---|
| PDF 结构索引 | 识别目录、章节标题、章节起止页，生成树结构 | `pageindex/page_index.py` |
| Markdown 结构索引 | 按 `#` 标题层级生成树节点，支持摘要 | `pageindex/page_index_md.py` |
| 文档工作区 | 把索引结果保存为 JSON，并维护轻量 `_meta.json` | `pageindex/client.py` |
| 证据读取工具 | 获取文档元数据、树结构、指定页或行内容 | `pageindex/retrieve.py` |
| Agentic RAG 示例 | 将 `get_document`、`get_document_structure`、`get_page_content` 作为 Agent 工具 | `examples/agentic_vectorless_rag_demo.py` |

原项目强调两个步骤：

1. 生成文档的 Table-of-Contents 风格树索引。
2. 基于树索引做推理式检索，定位相关章节和页码。

### 1.3 原项目适用场景

PageIndex 原生适合处理结构明显、篇幅较长、需要追溯引用的专业文档：

- 金融年报、SEC filing、投研材料、财报说明。
- 法律、监管、合规文件。
- 学术论文、教材、技术手册。
- 行业白皮书、咨询报告、政策文件。
- 任何超过 LLM 上下文窗口、但又需要按章节和页码定位证据的长文档。

不适合直接拿原版裸用的场景：

- 海量文档库的高并发检索服务。
- OCR 质量不稳定且无人复核的扫描件归档。
- 需要完整权限体系、审计、归档和生产运维的企业系统。
- 需要模型直接给出不可复核结论的自动决策系统。

## 2. 当前 Demo 技术栈

### 2.1 编程语言和运行环境

| 类别 | 技术 |
|---|---|
| 后端语言 | Python |
| 前端语言 | HTML、CSS、原生 JavaScript |
| 数据格式 | JSON、JSONL、SQLite、Markdown |
| 脚本 | Bash |
| 部署 | Gunicorn、Nginx、systemd、Docker、Docker Compose |
| 本地端口 | 前端 `3200`，后端 `3201` |

### 2.2 后端框架和库

当前 `requirements.txt`：

| 依赖 | 作用 |
|---|---|
| `flask>=3.0.0` | REST API 服务 |
| `litellm>=1.83.7` | OpenAI 兼容模型调用、token 统计 |
| `pymupdf>=1.26.0` | PDF 页面渲染、原页图片、OCR 前渲染 |
| `PyPDF2>=3.0.1` | PDF 文本层读取、元数据读取 |
| `python-dotenv>=1.0.1` | `.env` 环境变量 |
| `pyyaml>=6.0` | `pageindex/config.yaml` 配置读取 |
| `pycryptodome>=3.20.0` | 安全相关依赖 |
| `rapidocr>=3.8.1`、`onnxruntime>=1.26.0` | 图片型 PDF OCR |
| `gunicorn>=22.0.0` | 生产 WSGI 服务 |

原版上游 `requirements.txt` 主要是 `litellm`、`pymupdf`、`PyPDF2`、`python-dotenv`、`pyyaml`，并把 `openai-agents` 作为 Agent 示例的可选依赖。当前 demo 额外增加了 Flask、OCR、Gunicorn、安全和部署相关依赖。

### 2.3 外部 API 和模型接口

| API/接口 | 用途 |
|---|---|
| OpenAI-compatible Chat Completions | 通过 LiteLLM 调用大模型生成目录、树结构、摘要和判断 |
| DashScope 兼容接口 | README 中示例使用 `OPENAI_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1` |
| REST API | 当前 demo 自建 `/api/*` 后端接口，服务前端和测试 |

关键配置：

- `OPENAI_API_KEY`
- `OPENAI_API_BASE` / `OPENAI_BASE_URL`
- `MODEL`
- `PAGEINDEX_API_TOKEN`
- `PAGEINDEX_ALLOWED_ORIGINS`
- `PAGEINDEX_LOGIN_ENABLED`

当前用户明确要求暂时做“免登录 demo”，因此登录能力保留为可选配置，默认不强制启用。

### 2.4 核心算法和设计模式

| 类别 | 当前实现 |
|---|---|
| 树索引算法 | PDF 通过 LLM 识别目录/章节/页码，Markdown 通过标题层级解析 |
| Vectorless RAG | 不依赖向量库，靠文档结构、原文页/行、关键词和推理排序 |
| 查询扩展 | Research 对中文、英文、领域词做切词和同义扩展 |
| 多源打分 | 区分原文页命中、结构摘要命中、元数据命中、文献名称命中 |
| 跨文档排序 | 按文献名优先、原文证据优先、结构线索、查询词覆盖率、最高片段相关性排序 |
| 证据约束回答 | 只基于返回 citations 生成回答，无证据返回 insufficient evidence |
| 任务队列 | 内存队列 + `_jobs.json` 持久化，支持失败重试和服务重启恢复 |
| 版本管理 | 重建索引生成新版本，旧版本隐藏但不物理删除 |
| 数据同步 | `_meta.json`、单文档 JSON、SQLite 元数据三者同步 |
| 权限模式 | 默认匿名免登录，可选 API Token、登录会话、项目空间隔离 |
| 审计模式 | 上传、拒绝、重复、隐藏、重建索引、登录等动作写入 JSONL |
| 验收闭环 | 固定样本验收、人工 Research 用例、基准集复跑、回归评测脚本 |

## 3. 项目整体架构

### 3.1 分层架构

当前 demo 可以按五层理解：

```text
前端 UI 层
  frontend/index.html
  - 上传、文献列表、Research、快速查词、证据回答、验收报告、覆盖报告

后端 API / 应用服务层
  backend/app.py
  - 路由、身份、上传校验、任务队列、检索聚合、报告生成

PageIndex 核心索引层
  pageindex/client.py
  pageindex/page_index.py
  pageindex/page_index_md.py
  pageindex/retrieve.py
  pageindex/ocr.py
  - PDF/Markdown 建树、OCR、页内容读取、结构读取

存储层
  workspace/*.json
  workspace/_meta.json
  workspace/_metadata.db
  workspace/_files/
  workspace/_jobs.json
  workspace/_hidden.json
  workspace/_audit_log.jsonl
  - 索引结构、元数据、受控原文件、任务、审计、隐藏状态

评测与运维层
  backend/run_regression_evaluation.py
  backend/manual_research_cases.json
  deploy/*
  Dockerfile
  docker-compose.yml
  - 回归评测、健康检查、WSGI、Nginx、systemd、日志轮转、容器化
```

### 3.2 主要数据流

#### 文档入库

```text
用户上传 PDF/Markdown
  -> /api/upload 或 /api/batch-upload
  -> 文件大小、扩展名、头部魔数、内容格式校验
  -> 保存到 uploads，计算 hash/size
  -> 检查重复文献
  -> PageIndexClient.index()
  -> PDF: 文本抽取/OCR -> LLM 生成树结构 -> 缓存页面文本
  -> Markdown: 标题解析 -> 树结构 -> 可选摘要
  -> 写入 workspace/{doc_id}.json 和 _meta.json
  -> 复制到 workspace/_files 受控目录
  -> 同步 SQLite 元数据
  -> 返回 doc_id、meta、structure
```

#### Research 检索

```text
用户输入问题
  -> /api/research
  -> 单文献或全库模式判断
  -> 文献名称优先匹配
  -> 原文页/行、结构摘要、元数据三类证据单元检索
  -> 查询词覆盖率、来源优先级、正文/目录行降权等排序
  -> 返回 documents[].matches[]
  -> 每条 match 带文献、页码/行号、章节路径、片段、命中来源、相关性解释
```

#### 证据回答

```text
用户点击证据回答
  -> /api/evidence-answer
  -> 复用 Research 检索链路
  -> 只从 page/structure 来源生成 citations
  -> 有 citations：生成基于证据的回答
  -> 无 citations：返回“未找到可支持结论的证据”
  -> 前端展示答案、证据、可信度卡片并可导出报告
```

#### 可信度验收

```text
当前文献库
  -> /api/index-coverage 检查索引覆盖、空白页、OCR 复核状态
  -> /api/acceptance-test/run 抽固定样本跑三层检索
  -> /api/manual-research-evaluation/run 跑人工标注 Research 用例
  -> /api/acceptance-baseline 保存/复跑基准集
  -> backend/run_regression_evaluation.py 离线回归
```

### 3.3 模块划分和职责

| 模块 | 职责 | 关键文件/函数 |
|---|---|---|
| PageIndex 客户端 | 对外封装索引、读取结构、读取页内容 | `pageindex/client.py:53`、`pageindex/client.py:231` |
| PDF 树构建 | 目录检测、目录转 JSON、页码映射、无目录树生成 | `pageindex/page_index.py:104`、`:273`、`:576`、`:1130` |
| Markdown 树构建 | 解析标题、忽略代码块、构建层级树、摘要 | `pageindex/page_index_md.py` |
| 内容读取 | 按页码/行号读取证据，结构去正文 | `pageindex/retrieve.py:75`、`:96`、`:106` |
| OCR | 扫描型 PDF 渲染为图片并用 OCR 抽取文本 | `pageindex/ocr.py` |
| 上传与存储 | 文件校验、hash、受控文件目录、重复检测 | `backend/app.py:485`、`:567`、`:1324` |
| 元数据 | SQLite 表、JSON 镜像、业务字段更新 | `backend/app.py:824`、`:954`、`:1131` |
| 权限和审计 | 可选登录、API token、项目空间、审计日志 | `backend/app.py:4615`、`:433` |
| 检索 | 快速查词、Research、多文档排序、可信度证据 | `backend/app.py:3421`、`:5220`、`:5469` |
| 证据回答 | citations 生成、无证据拒答、回答策略 | `backend/app.py:4311`、`:5371` |
| 任务队列 | 批量上传、重试、重建索引、任务持久化 | `backend/app.py:4449`、`:4752`、`:5003` |
| 验收评测 | 固定样本、人工用例、基准集、覆盖报告 | `backend/app.py:2209`、`:5414`、`:5451` |
| 前端交互 | API 封装、上传、Research、报告导出、验收 UI | `frontend/index.html:3227`、`:3493`、`:4527`、`:4782` |
| 部署运维 | WSGI、Nginx、systemd、日志轮转、容器化、健康检查 | `DEPLOYMENT.md`、`deploy/*` |

## 4. 优化需求和每轮优化内容

下面按实际推进顺序整理。这里的“原版/优化前”不是否定原项目，而是说明原项目偏框架和示例，当前 demo 为了实用化补齐了产品、工程和验收能力。

| 阶段 | 用户需求/优化目标 | 原版或优化前问题 | 当前 Demo 优化内容 | 优化后效果 | 代表文件/API |
|---|---|---|---|---|---|
| 1 | 明确这个 demo 能干什么、适用哪些场合 | 原项目更像 PageIndex 框架和示例，没有明确内部文献库产品边界 | 新增产品边界，明确目标用户、适用场景、暂不覆盖场景、可信度原则 | 面试和交付时能讲清“这是可信文献检索 demo，不是万能聊天机器人” | `PRODUCT_BOUNDARY.md` |
| 2 | 提升 Research 检索实用性 | 原版主要展示单文档树检索和 Agent 工具，全库搜索、排序解释不足 | 增加全库 Research、查询切词/扩展、名称优先、原文/结构/元数据来源区分、跨文档排序 | 能在多篇报告中定位相关文献，并解释为什么排在前面 | `/api/research`、`backend/app.py:3421` |
| 3 | 不能胡编乱造，要有证据回答 | 原版 Agent 示例要求基于工具回答，但 demo 没有独立证据回答层 | 新增 `/api/evidence-answer`，只允许引用 citations，证据不足时拒答 | 回答可追溯到文献名、页码/行号、章节路径和片段 | `backend/app.py:4311`、`frontend/index.html:4422` |
| 4 | 搜索结果要能复核可信度 | 早期检索只返回命中，不能说明是否漏检、哪些文献没参与 | 增加 search_id、audit、coverage checklist、检索可信度卡片、零命中诊断 | 用户知道本次检索覆盖了哪些文献、是否有空白页/OCR 风险 | `backend/app.py:1663`、`frontend/index.html:3971` |
| 5 | 支持多文件上传和后台索引 | 同步上传索引耗时长，失败后状态不清晰 | 增加批量上传、任务状态、`_jobs.json` 持久化、失败重试、服务重启恢复 | 多文档入库更稳定，任务失败可追踪、可重试 | `/api/batch-upload`、`/api/jobs`、`backend/app.py:4449` |
| 6 | 避免重复索引和同名覆盖 | 重复上传会浪费模型调用，同名文件可能覆盖 | 增加 hash/size 判断、唯一上传路径、重复索引复用、同源重复默认隐藏 | 降低索引成本，保留审计链路，减少误覆盖 | `backend/app.py:532`、`:1324` |
| 7 | OCR 和空白页要可见 | 扫描件或空页会导致漏检，但用户不容易知道 | 增加 OCR fallback、`text_source=ocr`、索引覆盖报告、空白页标记、OCR 抽样复核 | 检索漏召回风险能被显式展示和处理 | `pageindex/ocr.py`、`/api/index-coverage` |
| 8 | 重建索引不能破坏旧证据 | 直接覆盖旧索引会破坏历史报告可追溯性 | 增加重建索引任务、版本号、lineage、旧版本隐藏而非删除 | 能重新索引，又保留旧版本和审计路径 | `/api/documents/<doc_id>/reindex`、`/versions` |
| 9 | demo 级 JSON 存储不够实用 | 只靠 `_meta.json` 难以维护业务字段、筛选和长期运行 | 增加 SQLite `_metadata.db`，保留 JSON 索引，可编辑业务元数据 | 文档标签、来源、上传人、分类、状态能结构化管理 | `backend/app.py:824`、`:1131` |
| 10 | 原文件存储要受控 | 原上传路径分散，不利于迁移和持久化 | 增加 `workspace/_files/<hash-prefix>/<hash>.ext` 受控文件目录 | 索引、原文件和元数据关联更稳定 | `backend/app.py:567`、`:647` |
| 11 | 补齐安全底线，但保持免登录 demo | 原始 demo API 开放，CORS/权限/审计不完整 | 增加可选 API token、可选登录、项目隔离、CORS 白名单、上传大小和格式校验、审计日志 | 本地仍免登录可演示，部署时可打开安全配置 | `backend/app.py:4615`、`README.md` |
| 12 | 明确删除/隐藏/归档策略 | 删除和隐藏容易混用，证据链可能被破坏 | 新增数据保留策略：隐藏不删除，重建保留谱系，审计只追加 | 更符合证据检索系统的可追溯原则 | `DATA_RETENTION_POLICY.md` |
| 13 | 建设评测闭环 | 改检索逻辑后缺少指标判断是否退化 | 增加固定样本验收、人工 Research 用例、基准集保存/复跑、回归脚本 | 能用召回率、准确率、误命中率、OCR 缺口率和延迟说明质量 | `/api/acceptance-test/run`、`backend/run_regression_evaluation.py` |
| 14 | 前端要能完整演示工作流 | 早期页面只适合基础上传和查询 | 增加 Research、快速查词、证据回答、报告导出、入库验收、索引覆盖、任务列表、会话状态 | 面试或演示时能完整展示“上传-检索-复核-导出-验收”闭环 | `frontend/index.html` |
| 15 | 具备部署说明和运维雏形 | 开发服务器不适合长期运行 | 新增 WSGI、Gunicorn、Nginx、systemd、logrotate、Docker Compose、健康检查 | 可以说明从 demo 到生产部署的路径 | `DEPLOYMENT.md`、`deploy/*`、`Dockerfile` |

## 5. 对比原版开源项目的价值变化

### 5.1 原版强项

- PageIndex 树结构索引思路清晰。
- 不依赖向量库，天然强调页码、章节、结构路径。
- 核心代码适合作为长文档检索底座。
- Agentic 示例简洁，能说明工具调用式文档 QA 流程。

### 5.2 当前 Demo 补齐的实用能力

| 维度 | 原版 | 当前 demo |
|---|---|---|
| 产品形态 | 框架、CLI、示例 | 可运行的前后端文献库 demo |
| 文档范围 | 偏单文档 | 单文档 + 全库 Research |
| 检索证据 | 工具返回页内容 | 命中片段、页/行、章节路径、来源类型、可信度审计 |
| 回答策略 | Agent 示例提示词约束 | 独立证据回答 API，证据不足拒答 |
| 入库能力 | 直接 index 文件 | 上传校验、批量任务、重复复用、受控文件目录 |
| 存储 | JSON workspace | JSON 索引 + SQLite 元数据 + 文件仓库 + 审计日志 |
| 可靠性 | 示例级 | 任务持久化、重试、重启恢复、重建版本 |
| 安全 | 原项目不主打 | 可选 token、可选登录、项目空间、CORS、审计 |
| 验收 | 无系统化闭环 | 固定样本、人工用例、基准集、回归脚本、覆盖报告 |
| 部署 | 本地运行 | Gunicorn/Nginx/systemd/Docker/healthcheck |

## 6. 入门功能、核心难点和高风险代码

### 6.1 入门功能

这些功能适合作为求职讲解的“先从业务闭环讲起”的部分：

1. 上传 PDF/Markdown，生成 PageIndex 树结构。
2. 查看文献列表、文献元数据、章节树。
3. 按页码或 Markdown 行号读取原文。
4. 单文献关键词搜索，返回页码/行号和片段。
5. 全库 Research，按问题找相关文献。
6. 结果内快速查词，缩小 Research 范围。
7. 打开 PDF 原页图片，配合高亮坐标复核。
8. 导出 Research 或验收报告。
9. 编辑业务元数据，例如标签、来源、分类、状态。
10. 运行入库验收和固定样本可信度验收。

### 6.2 核心技术难点

| 难点 | 为什么难 | 当前处理 |
|---|---|---|
| PDF 结构化 | PDF 文本层不稳定，目录和真实页码可能不一致 | LLM 检测目录、转换结构、匹配 physical index |
| 无目录文档 | 没有 TOC 时章节需要从正文推断 | `process_no_toc` 分组页文本并生成树 |
| OCR 质量 | 扫描件识别可能漏字、错字、空页 | OCR fallback + `text_source=ocr` + 抽样复核 |
| 证据约束 | 模型容易补充无来源结论 | citations 白名单，没证据就拒答 |
| 多文档排序 | 命中文献名、元数据、目录、正文的价值不同 | 来源分层打分、查询词覆盖率、正文优先 |
| 漏检解释 | 零命中不等于真实不存在 | 审计报告记录检索范围、跳过文献、空白页和 OCR 风险 |
| 任务可靠性 | LLM 索引慢且容易失败 | 任务持久化、重试、恢复、状态展示 |
| 版本追溯 | 重建索引可能破坏历史证据链 | 版本号、lineage、旧版本隐藏 |
| 存储一致性 | JSON、SQLite、原文件要同步 | 启动时 sync，更新时 mirror |
| 免登录与安全兼容 | demo 要开箱即用，部署又要有安全边界 | 默认匿名，环境变量开启 token/login/project |

### 6.3 高风险代码片段

这些位置是后续继续实用化时最应该重点测试和 code review 的地方：

| 风险点 | 位置 | 风险说明 | 建议 |
|---|---|---|---|
| LLM 输出 JSON 解析 | `pageindex/utils.py:87`、`pageindex/page_index.py:273` | 模型可能返回非法 JSON、截断、字段缺失 | 增加 schema 校验、重试策略、失败样例日志 |
| TOC 和页码匹配 | `pageindex/page_index.py:341`、`:576`、`:1043` | 目录页码、物理页码、PDF 页码偏移容易错 | 增加更多 PDF 样本测试和人工修正入口 |
| OCR 页面渲染 | `pageindex/ocr.py` | 大 PDF 渲染占内存，OCR 慢且质量不稳定 | 限制页数/大小，增加异步进度和抽样质量报告 |
| 上传文件校验 | `backend/app.py:485`、`:5145` | 文件类型绕过、超大文件、坏 PDF、恶意文件 | 保持大小限制、魔数校验、隔离存储和审计 |
| 路径和受控存储 | `backend/app.py:567`、`:647` | 路径穿越、原文件丢失、hash 冲突虽低但需处理 | 所有新文件继续限制在 `demo-cqh`，生产环境用对象存储 |
| 重复文献判断 | `backend/app.py:1324` | 同名同大小不一定完全相同，历史索引缺 hash | 优先 hash，历史记录逐步补齐 hash |
| 后台任务队列 | `backend/app.py:4449` | 进程内队列在多 worker 下可能重复/丢任务 | 生产化应迁移到 Redis/RQ/Celery 或数据库队列 |
| 权限中间件 | `backend/app.py:4615` | 默认免登录适合 demo，但公网风险高 | 公网必须启用 token/login，并限制 CORS |
| SQLite 同步 | `backend/app.py:824`、`:1064`、`:1131` | JSON 和 DB 双写可能不一致 | 增加事务边界、迁移脚本、数据修复工具 |
| PDF 原页图片/高亮 | `backend/app.py:1249`、`:1268` | 坐标系、文本抽取、页码偏移可能导致高亮不准 | 用多种 PDF 测试，前端显示“高亮仅辅助” |
| 前端 token 传递 | `frontend/index.html:3227` | 页面图片请求如果把 token 放 URL，可能进日志 | 生产模式改为 cookie 或短期签名 URL |
| 前端大结果渲染 | `frontend/index.html:4385`、`:4527` | 全库命中很多时可能卡顿 | 分页、虚拟列表、服务端游标 |
| 部署密钥 | `.env`、`DEPLOYMENT.md` | API key、admin 密码泄露风险 | `.env` 不提交，部署时用 secret manager |

## 7. 当前 Demo 的实用性判断

### 7.1 作为免登录 demo 是否可用

当前已经可以作为“内部文献可信检索 demo”使用，原因是它已经具备完整闭环：

```text
上传文献
  -> 自动索引
  -> 全库/单文献检索
  -> 返回可复核证据
  -> 证据回答
  -> 原页复核
  -> 报告导出
  -> 覆盖和可信度验收
```

对于求职展示，这个 demo 已经不只是“调接口查 PDF”，而是有明确工程化扩展：

- 有产品边界。
- 有工程架构。
- 有安全可选项。
- 有存储演进。
- 有任务可靠性。
- 有评测闭环。
- 有部署方案。

### 7.2 仍然不建议声称已生产可用的部分

当前仍应定位为 demo/PoC 到准实用阶段，而不是成熟生产系统：

- 任务队列仍是进程内队列，不适合多实例高并发。
- 检索仍以词面和结构线索为主，复杂语义召回还可以继续增强。
- OCR 质量只做到可标记和抽检，没有完整 OCR 质量评估系统。
- 登录/项目隔离是轻量实现，不等同企业级 IAM。
- SQLite 适合单机 demo，中大型团队应迁移到 PostgreSQL/MySQL。
- 前端是单文件原生实现，复杂团队协作时建议工程化。

## 8. 求职讲解建议

建议面试时按这条主线讲：

1. **业务问题**：长文档知识库检索不能只返回模型答案，必须能回到文献、页码和原文。
2. **原项目价值**：PageIndex 用树结构和推理检索替代向量库，适合专业长文档。
3. **我的扩展**：把原框架扩展成可演示、可验收、可部署的内部文献检索系统。
4. **关键技术**：PDF/Markdown 建树、证据单元、跨文档排序、证据回答、索引覆盖和回归评测。
5. **工程质量**：上传校验、任务持久化、重复复用、SQLite 元数据、审计、部署脚本。
6. **风险意识**：不夸大生产能力，清楚指出 OCR、队列、权限、存储和语义召回的下一步。

一句话版本：

> 这是一个基于 PageIndex 的可信文献检索 demo。我保留了原项目“无向量库、按文档树推理检索”的核心能力，并补齐了前后端、全库 Research、证据约束回答、索引任务可靠性、元数据存储、安全选项、评测闭环和部署方案，使它从开源框架示例变成一个可以演示内部文献库检索工作流的准实用项目。

## 9. 后续优化优先级

如果继续推进，建议优先做这些：

| 优先级 | 优化方向 | 原因 |
|---|---|---|
| P0 | 把任务队列从进程内迁到 Redis/RQ/Celery 或数据库队列 | 多 worker/容器部署时避免重复任务和状态不一致 |
| P0 | 增加索引 JSON schema 校验和损坏修复命令 | LLM 输出和历史索引都可能不稳定 |
| P1 | 增强语义召回：查询改写、多轮扩展、可选 reranker | 当前词面召回对复杂问法仍有限 |
| P1 | 前端工程化和结果分页 | 当前单文件前端已经较大，大结果渲染会有瓶颈 |
| P1 | SQLite 迁移到 PostgreSQL/MySQL | 多用户和长期运行需要更可靠的数据管理 |
| P2 | OCR 质量抽检自动化 | 扫描件是知识库检索最大漏检来源之一 |
| P2 | 权限体系产品化 | 当前轻量登录适合 demo，企业使用需要角色、项目、审计查询和密钥管理 |

