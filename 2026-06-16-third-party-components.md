# TextWeaver 第三方组件 / 开源依赖清单

> **日期**：2026-06-16
> **用途**：软件著作权登记申请附件，说明本项目所引用的开源组件及对应许可证，证明无著作权侵权风险
> **范围**：`backend/package.json` 与 `frontend/package.json` 中声明的全部 npm 依赖
> **生成依据**：仓库 `package.json` + 各组件官方开源协议（按主流公开版本归纳）

---

## 一、总体说明

本项目遵循主流开源协议，所有依赖均通过 npm 公共仓库分发，未做修改。涉及的许可证类型与数量：

| 许可证 | 含义 | 数量 |
| --- | --- | --- |
| MIT | 极宽松，可商用、修改、分发，保留版权声明即可 | 50+ |
| Apache-2.0 | 宽松，含专利授权条款 | 5 |
| BSD-2/3-Clause | 宽松，需保留版权与免责声明 | 5 |
| ISC | MIT 等价宽松 | 3 |
| BSD-3-Clause + MIT（Prisma 系） | 双授权 | 4 |
| MPL-2.0（nodejieba 原生模块） | Mozilla 公共许可证，文件级弱 copyleft | 1 |
| Python 生态（PageIndex） | 见第 4 节 | — |

> 所有许可证均允许商业闭源使用，不影响本项目软著登记与商业发行。

---

## 二、后端依赖（Node.js / TypeScript）

### 2.1 运行时依赖（dependencies）

| 组件 | 版本 | 许可证 | 用途 |
| --- | --- | --- | --- |
| `express` | ^4.18.2 | MIT | HTTP Web 框架，提供 API 路由 |
| `cors` | ^2.8.5 | MIT | 跨域资源共享中间件 |
| `dotenv` | ^16.3.1 | BSD-2 | 环境变量加载 |
| `jsonwebtoken` | ^9.0.3 | MIT | JWT 用户身份令牌签发与校验 |
| `bcrypt` | ^6.0.0 | MIT | 密码哈希 |
| `multer` | ^2.1.1 | MIT | multipart/form-data 文件上传中间件 |
| `@prisma/client` | ^7.7.0 | Apache-2.0 | Prisma ORM 客户端，类型安全数据访问 |
| `@prisma/adapter-pg` | ^7.7.0 | Apache-2.0 | Prisma PostgreSQL 适配器 |
| `prisma`（devDep） | ^7.7.0 | BSD-3 + MIT | 数据建模、迁移、客户端生成 |
| `pg` | ^8.20.0 | MIT | PostgreSQL Node.js 驱动 |
| `@types/pg` | ^8.20.0 | MIT | TypeScript 类型定义 |
| `langchain` | ^1.3.3 | MIT | LLM 编排框架 |
| `@langchain/core` | ^1.1.40 | MIT | LangChain 核心抽象 |
| `@langchain/community` | ^1.1.27 | MIT | LangChain 社区组件 |
| `@langchain/openai` | ^1.4.4 | MIT | LangChain OpenAI 兼容客户端 |
| `openai` | ^6.34.0 | Apache-2.0 | OpenAI 官方 SDK（经 vtok.ai 代理访问 DeepSeek） |
| `pdf-parse` | ^1.1.1 | MIT | PDF 文本抽取 |
| `mammoth` | ^1.12.0 | BSD-2 | Word（.docx）文本抽取 |
| `nodejieba` | ^3.5.8 | MPL-2.0 | 中文分词（"结巴"分词 Node 绑定） |
| `docx` | ^9.6.1 | MIT | .docx 文件生成（Word 导出） |
| `jszip` | ^3.10.1 | MIT | ZIP 压缩（.docx 内部 XML 打包） |
| `@alicloud/pop-core` | ^1.8.0 | Apache-2.0 | 阿里云 SDK 核心库 |
| `ali-oss` | ^6.23.0 | MIT | 阿里云 OSS 对象存储 SDK |

### 2.2 后端开发依赖（devDependencies）

| 组件 | 版本 | 许可证 | 用途 |
| --- | --- | --- | --- |
| `typescript` | ^5.3.3 | Apache-2.0 | TypeScript 编译器 |
| `ts-node-dev` | ^2.0.0 | MIT | 开发期热重启 TypeScript 执行 |
| `jest` | ^30.3.0 | MIT | 单元测试框架 |
| `ts-jest` | ^29.4.9 | MIT | Jest TypeScript 转换 |
| `supertest` | ^7.2.2 | MIT | HTTP 接口测试客户端 |
| `@types/*`（node/express/…） | — | MIT | TypeScript 类型定义集合 |

---

## 三、前端依赖（React / TypeScript / Vite）

### 3.1 运行时依赖（dependencies）

| 组件 | 版本 | 许可证 | 用途 |
| --- | --- | --- | --- |
| `react` | ^19.2.4 | MIT | UI 框架 |
| `react-dom` | ^19.2.4 | MIT | React DOM 渲染 |
| `react-router-dom` | ^7.14.1 | MIT | 客户端路由 |
| `@tanstack/react-query` | ^5.99.0 | MIT | 服务端状态管理 / 异步数据缓存 |
| `zustand` | ^5.0.12 | MIT | 轻量客户端状态管理 |
| `axios` | ^1.15.0 | MIT | HTTP 客户端 |
| `@xyflow/react` | ^12.10.2 | MIT | React Flow 节点画布（工作流画布核心） |
| `@dagrejs/dagre` | ^3.0.0 | MIT | 画布自动布局算法 |
| `@tiptap/react` | ^3.22.4 | MIT | TipTap 富文本编辑器内核 |
| `@tiptap/starter-kit` | ^3.22.4 | MIT | TipTap 基础工具包 |
| `@tiptap/markdown` | ^3.22.4 | MIT | Markdown 序列化 |
| `@tiptap/extension-*` | ^3.22.4 | MIT | 表格/图片/链接/对齐/下划线/字数/高亮等扩展 |
| `react-markdown` | ^10.1.0 | MIT | Markdown 渲染 |
| `remark-gfm` | ^4.0.1 | MIT | GitHub Flavored Markdown 解析 |
| `remark-math` | ^6.0.0 | MIT | 数学公式 Markdown 解析 |
| `rehype-katex` | ^7.0.1 | MIT | KaTeX 数学公式 HTML 渲染 |
| `katex` | ^0.16.47 | MIT | 数学公式排版引擎 |
| `mermaid` | ^11.15.0 | MIT | Mermaid 流程图 / 时序图渲染 |
| `chart.js` | ^4.5.1 | MIT | 图表绘制（chart-json 渲染） |
| `highlight.js` | ^11.11.1 | BSD-3 | 代码块语法高亮 |
| `marked` | ^18.0.2 | MIT | Markdown 解析（只读模式） |
| `lucide-react` | ^1.8.0 | ISC | 图标库 |
| `sonner` | ^2.0.7 | MIT | Toast 通知组件 |
| `@radix-ui/react-*`（7 个） | — | MIT | 无样式可访问 UI 原语（对话框、可折叠、分隔符、Label、Slot、Alert） |
| `class-variance-authority` | ^0.7.1 | Apache-2.0 | 组件变体类名生成 |
| `clsx` | ^2.1.1 | MIT | 类名拼接工具 |
| `tailwind-merge` | ^3.5.0 | MIT | TailwindCSS 类冲突合并 |

### 3.2 前端开发依赖（devDependencies）

| 组件 | 版本 | 许可证 | 用途 |
| --- | --- | --- | --- |
| `vite` | ^8.0.4 | MIT | 前端构建与开发服务器 |
| `@vitejs/plugin-react` | ^6.0.1 | MIT | Vite React 插件 |
| `typescript` | ~6.0.2 | Apache-2.0 | TypeScript 编译器 |
| `typescript-eslint` | ^8.58.0 | MIT | ESLint TypeScript 解析 |
| `eslint` | ^9.39.4 | MIT | 代码检查 |
| `eslint-plugin-react-hooks` | ^7.0.1 | MIT | React Hooks 规则检查 |
| `eslint-plugin-react-refresh` | ^0.5.2 | MIT | React Fast Refresh 规则检查 |
| `@eslint/js` | ^9.39.4 | MIT | ESLint 推荐规则集 |
| `globals` | ^17.4.0 | MIT | 全局变量定义 |
| `tailwindcss` | ^3.4.19 | MIT | 原子化 CSS 框架 |
| `postcss` | ^8.5.10 | MIT | CSS 后处理器 |
| `autoprefixer` | ^10.5.0 | MIT | PostCSS 自动前缀插件 |
| `@playwright/test` | ^1.59.1 | Apache-2.0 | 浏览器 E2E 测试 |
| `@types/*`（react/node/…） | — | MIT | TypeScript 类型定义 |

---

## 四、PageIndex 模块依赖（Python 子进程）

`PageIndex-main/` 为独立 Python 子进程（通过 `backend/scripts/pageindex_bridge.py` 调用），用于 PDF 章节结构解析。依赖见 `PageIndex-main/requirements.txt`：

| 组件 | 许可证 | 用途 |
| --- | --- | --- |
| `pypdf` | BSD-3 | PDF 文本与结构抽取 |
| `pdfplumber` | MIT | PDF 表格与文本抽取 |
| `openai`（Python SDK） | Apache-2.0 | 调用结构解析 LLM |
| `python-dotenv` | BSD-3 | 环境变量加载 |

---

## 五、外部服务（API 调用，非代码依赖）

| 服务 | 用途 | 计费属性 |
| --- | --- | --- |
| DeepSeek（经 vtok.ai 代理） | 大语言模型推理（内容生成、改稿、体例识别） | 按 Token 商业付费 |
| 阿里云 DashScope（通义千问 Embedding） | 文本向量编码 | 按 Token 商业付费 |
| 阿里云短信 | 注册验证码下发 | 按条数商业付费 |
| 阿里云 OSS（可选） | 文献/导出文件对象存储 | 按存储与流量付费 |

> 这些为商业服务调用，不涉及著作权问题。

---

## 六、合规声明

1. 本项目所引用的全部第三方组件均为合法开源软件，未对其源代码进行修改、混淆或去除版权声明。
2. 所有依赖的许可证（MIT / Apache-2.0 / BSD / ISC / MPL-2.0）均允许商业闭源使用，不构成对本项目软件著作权登记的障碍。
3. 唯一涉及 copyleft 的组件 `nodejieba`（MPL-2.0）为文件级弱 copyleft：仅需保持对该文件本身的修改开源，不影响项目整体商业闭源发行。
4. 本项目未静态链接 GPL / AGPL 许可证的代码。
5. 部分发到目标运行的组件（DeepSeek、DashScope）为商业 SaaS 服务，未分发服务端代码到本项目，不存在授权问题。

---

## 七、附：完整依赖树导出方法（供审核员核对）

如需核查完整依赖（含传递依赖），可在仓库根目录执行：

```bash
cd backend && npm install && npm list --all > ../backend-deps-tree.txt
cd ../frontend && npm install && npm list --all > ../frontend-deps-tree.txt
```

将生成的两个 `*-deps-tree.txt` 一并附在申请材料后即可。
