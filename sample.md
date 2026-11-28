# PageIndex 技术文档

## 第一章：项目概述

PageIndex 是一个无向量、基于推理的 RAG 系统。它的核心理念是用 LLM 推理替代向量相似度搜索，实现更精准的文档检索。

### 1.1 核心特点

- 无向量数据库：使用文档结构和 LLM 推理进行检索
- 无分块：文档按自然段落组织，而非人工分块
- 上下文感知：检索依赖完整上下文
- 人类式检索：模拟专家浏览和提取知识的方式

### 1.2 技术架构

系统由五个核心模块组成：PDF 索引引擎、Markdown 索引引擎、检索工具、客户端 API 和工具函数库。

## 第二章：核心流程

### 2.1 索引构建流程

索引构建分为以下步骤：

1. 从 PDF 逐页提取文本
2. 检测文档中的目录(TOC)
3. 根据目录信息构建层级树结构
4. 为每个节点添加 ID、摘要和文本内容

### 2.2 检索流程

检索流程如下：

1. 获取文档的树结构索引
2. LLM 通过推理在树中导航
3. 定位到最相关的文档页面
4. 提取页面内容并生成答案

## 第三章：API 接口

### 3.1 PageIndexClient

PageIndexClient 是核心客户端类，提供以下方法：

- `index(file_path)` — 索引一个文档（PDF 或 Markdown）
- `get_document(doc_id)` — 获取文档元数据
- `get_document_structure(doc_id)` — 获取文档的树结构
- `get_page_content(doc_id, pages)` — 获取指定页面的内容

### 3.2 配置参数

系统支持以下配置参数：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| model | gpt-4o | 使用的 LLM 模型 |
| toc_check_page_num | 20 | 目录检测页数 |
| max_page_num_each_node | 10 | 每个节点最大页数 |
| max_token_num_each_node | 20000 | 每个节点最大 token 数 |

## 第四章：使用示例

### 4.1 基本 PDF 索引

```python
from pageindex import PageIndexClient

client = PageIndexClient(api_key="your-key")
doc_id = client.index("/path/to/document.pdf")
print(client.get_document_structure(doc_id))
```

### 4.2 Markdown 索引

```python
doc_id = client.index("/path/to/document.md")
print(client.get_document(doc_id))
```

## 第五章：性能评测

在 FinanceBench 基准测试中，基于 PageIndex 的 Mafin 2.5 系统达到了 98.7% 的准确率，显著优于传统向量 RAG 方案。

测试环境：使用 GPT-4o 模型，在 200 份金融文档上进行评测。评测指标包括准确率、召回率和响应时间。
