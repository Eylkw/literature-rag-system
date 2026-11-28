# 文献检索系统

面向学术文献的可信检索与问答系统（基于 PageIndex 树结构索引 + 证据溯源）。

技术栈：Python、Flask、FastAPI、PyMuPDF、LiteLLM、SQLite

## 项目简介

研一独立开发的文献检索系统，核心聚焦后端检索链路：PDF 文本与目录解析、多级树结构索引、关键词检索与 Research 全库召回、答案证据溯源，目标是让每个命中都能回到原文页码/章节路径核对，降低大模型幻觉。

前端为简易交互界面，项目重心放在检索链路设计与索引任务稳定性上。

## 核心功能

- 上传 PDF / Markdown，后台队列逐个索引，展示等待、索引中、完成、重复、失败等状态
- 同名或同 hash 文件复用已有索引，避免重复索引
- 生成 PageIndex 树结构，展示文档元数据与节点摘要
- 按页码或 Markdown 行号检索内容，返回命中片段与来源页/行
- 全库 Research 召回，答案附带文献名、页码、章节路径与原文片段
- 解析异常兜底与重试策略
- 可选登录、会话与项目空间隔离

## 本地运行

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置大模型密钥

复制 `.env.example` 为 `.env`，填入你自己的兼容 OpenAI 协议的 API Key（支持通义百炼等）：

```
OPENAI_API_KEY=你的密钥
OPENAI_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1
MODEL=你的模型名
```

> 本仓库不内置任何密钥，运行消耗调用方自己的大模型额度。

### 3. 启动服务

- 终端 1：`.\start-backend.ps1` 启动后端（端口 3203）
- 终端 2：`.\start-frontend.ps1` 启动前端（端口 3202）
- 浏览器打开 `http://localhost:3202`

## 界面预览

主界面：左侧文献库与上传入口，右侧按「文献准备 → 索引体检 → 开始检索 → 原文复核 → 报告导出 → 可信度检查」闭环推进，每一步都能回到原文验证。

![主界面](preview.png)
