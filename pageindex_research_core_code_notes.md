# PageIndex 文献查找核心代码与实现注解

本文档说明 `demo-cqh` 中 `pageindex` 项目哪些代码可以直接用于“用户输入问题后，系统自动查找相关文献证据”的需求，并给出如何满足以下目标：

1. **可信度高，不能胡编乱造**：回答必须绑定文献、页码/行号、章节路径和原文片段；没有证据就返回没有找到。
2. **信息全，不能漏**：需要时跨全部文献库搜索，多文档、多证据返回。
3. **用户没有说明准确还是全面时，系统自动判断**：根据问题意图和当前是否选中文献自动选择“单文献精确搜索”或“整体全面搜索”。

参考上游 PageIndex 公开说明：PageIndex 的核心思路是先生成文档树状结构索引，再基于树结构做推理式检索；它强调可追踪页码/章节引用，不依赖向量库和人工切块。见：

- <https://github.com/VectifyAI/PageIndex>
- <https://raw.githubusercontent.com/VectifyAI/PageIndex/main/examples/tutorials/doc-search/description.md>
- <https://raw.githubusercontent.com/VectifyAI/PageIndex/main/examples/tutorials/tree-search/README.md>

## 1. 当前项目已有能力

`demo-cqh` 已经具备实现文献查找系统的大部分基础设施：

| 能力 | 位置 | 作用 |
|---|---|---|
| PDF / Markdown 建索引 | `pageindex/client.py` | 上传文献后生成 `doc_id`、文档描述、树结构、页文本 |
| Markdown 结构解析 | `pageindex/page_index_md.py` | 把 Markdown 标题层级转成树结构，节点带 `line_num`、`text`、`summary` |
| PDF 目录/章节索引 | `pageindex/page_index.py` | 识别目录、章节标题、章节起止页，生成树结构 |
| 获取元数据/结构/页内容 | `pageindex/retrieve.py` | 给 Agent 或后端提供可信证据入口 |
| 文献列表和工作区持久化 | `backend/app.py` | 从 `workspace/_meta.json` 和单文档 JSON 中读取索引 |
| 单文献页码检索 | `POST /api/retrieve` | 按页码/行号拿原文，适合用户已知页码 |
| 单文献关键词检索 | `POST /api/keyword-search` | 在当前文献里找关键词命中 |
| 问题式 Research 检索 | `POST /api/research` | 按问题在单文献或全部文献中查找相关证据 |
| 前端 Research 面板 | `frontend/index.html` | 已有“单文献精确搜索”和“整体全面搜索”按钮 |

## 2. 核心数据流

推荐把系统拆成五步：

```text
上传文献
  -> PageIndexClient.index()
  -> workspace/{doc_id}.json + workspace/_meta.json
  -> 用户输入问题
  -> 自动判断 precise / comprehensive
  -> /api/research 返回文献、章节路径、页码/行号、原文片段
  -> LLM 只基于返回证据生成回答和引用
```

这个流程的关键点是：**检索阶段只返回证据，不直接让模型自由编答案**。最终回答模型必须拿 `documents[].matches[]` 里的片段回答。

## 3. 索引入口：`PageIndexClient`

文件：`pageindex/client.py`

### 可复用代码

```python
from pageindex import PageIndexClient

client = PageIndexClient(workspace="/home/pyt/demo-cqh/workspace")
doc_id = client.index("/path/to/paper.pdf")

metadata = client.get_document(doc_id)
structure = client.get_document_structure(doc_id)
content = client.get_page_content(doc_id, "5-7")
```

### 注解

- `PageIndexClient.__init__()` 会读取模型配置，并加载 `workspace` 中已经存在的文献索引。
- `index(file_path)` 是文献入库入口：
  - PDF 会调用 `page_index()` 生成章节树，并额外缓存每一页的文本。
  - Markdown 会调用 `md_to_tree()` 生成标题树和节点摘要。
  - 建完索引后，会写入 `workspace/{doc_id}.json` 和 `workspace/_meta.json`。
- `get_document(doc_id)` 返回文献名、描述、类型、页数/行数，适合先确认文献是否可用。
- `get_document_structure(doc_id)` 返回不带大段正文的树结构，适合让系统判断相关章节。
- `get_page_content(doc_id, pages)` 返回指定页码或行号范围的原文，是最终引用证据的基础。

### 为什么对可信度有用

`PageIndexClient` 的输出不是“模型猜测的答案”，而是结构化证据入口。只要最终回答强制引用 `doc_id + doc_name + page/line + snippet`，就能降低胡编乱造风险。

## 4. 证据读取工具：`retrieve.py`

文件：`pageindex/retrieve.py`

### 关键函数

```python
def get_document(documents: dict, doc_id: str) -> str:
    """返回文献元数据。"""

def get_document_structure(documents: dict, doc_id: str) -> str:
    """返回去掉 text 字段的树结构，节省 token。"""

def get_page_content(documents: dict, doc_id: str, pages: str) -> str:
    """按页码/行号返回原文内容。"""
```

### 注解

- `_parse_pages("5-7,10")` 会解析用户给的页码范围。
- `_get_pdf_page_content()` 优先读索引时缓存的 `pages`，没有缓存才回退到 PDF 文件。
- `_get_md_page_content()` 把 Markdown 的“页码”解释为标题节点的 `line_num`。
- `get_document_structure()` 会移除 `text` 字段，只保留标题、摘要、节点 ID、位置等结构信息，适合做第一轮定位。

### 适合放进 Agent 的工具

上游示例 `examples/agentic_vectorless_rag_demo.py` 也是把这三个函数作为 Agent 工具：

```python
get_document()
get_document_structure()
get_page_content(pages)
```

推荐系统提示词要求：

```text
先调用 get_document 确认文献状态；
再调用 get_document_structure 找相关章节；
最后只调用 get_page_content 获取小范围原文；
回答只能基于工具返回内容，不能补充无证据内容。
```

## 5. 后端 Research 检索：最接近你需求的现成代码

文件：`backend/app.py`

### 5.1 文献列表与载入

```python
def _document_list(workspace):
    ...
    for doc_id, entry in _load_meta(workspace).items():
        item = {"doc_id": doc_id, **entry}
        item["available"] = doc_file.exists()
        documents.append(item)
    documents.sort(key=lambda item: item.get("updated_at", 0), reverse=True)
    return documents

def _load_document(workspace, doc_id):
    path = Path(workspace) / f"{doc_id}.json"
    if not path.exists():
        return None
    return _read_json(path)
```

注解：

- `_document_list()` 用于“整体全面搜索”，会列出文献库里所有可见文献。
- `_load_document()` 读取完整索引文件，其中包含 `structure`、`pages`、`doc_description` 等字段。
- 如果要跨文献库检索，必须依赖这两个函数。

### 5.2 问题切词

```python
TERM_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")

def _unique_terms(query):
    query = _compact_text(query)
    terms = []
    for raw in TERM_RE.findall(query):
        term = raw.lower()
        if len(term) < 2:
            continue
        terms.append(term)
        has_cjk = re.search(r"[\u4e00-\u9fff]", term)
        if has_cjk and len(term) > 4:
            terms.extend(term[index : index + 2] for index in range(len(term) - 1))
            terms.extend(term[index : index + 3] for index in range(len(term) - 2))
    ...
    return unique or ([query.lower()] if query else [])
```

注解：

- 英文、数字、中文都会被提取为检索词。
- 对较长中文词额外切 2 字、3 字片段，能提高召回率。
- 这段逻辑适合“信息全”的初筛，但不是语义理解，只是词面匹配。

建议优化：

- 保留这段作为低成本召回。
- 如果需要更强语义匹配，可以增加 LLM 查询改写：把用户问题扩展成 5-10 个同义关键词，再复用 `_research_search()`。

### 5.3 证据单元生成

```python
def _iter_research_units(doc):
    doc_type = doc.get("type")
    structure = doc.get("structure", [])
    if doc_type == "pdf" and doc.get("pages"):
        for page in doc.get("pages", []):
            ...
            framework = _find_framework_for_location(structure, page_num, doc_type)
            yield {
                "location": page_num,
                "line": line_number,
                "location_label": f"第 {page_num} 页 · 第 {line_number} 行",
                "title": framework[-1] if framework else "",
                "framework": framework,
                "text": text,
            }
    yield from _iter_structure_units(structure, doc_type)
```

注解：

- PDF 会按“页 + 行”拆成可检索证据，返回 `第 X 页 · 第 Y 行`。
- 同时用 `_find_framework_for_location()` 找该页属于哪个章节路径。
- Markdown 会从树结构节点取 `title + summary + text`。
- `framework` 是章节路径，例如 `["Root", "Child"]`，回答时应作为引用上下文。

为什么对可信度有用：

- 每条命中都带 `location_label` 和章节路径，回答可以显示“来自哪篇文献、哪一页/哪一行、哪个章节”。

### 5.4 打分和排序

```python
def _score_research_text(text, query, terms):
    text = _compact_text(text)
    lowered = text.lower()
    lowered_query = query.lower()
    score = 0
    matched_terms = []

    if lowered_query and lowered_query in lowered:
        score += 100 + len(lowered_query)
        matched_terms.append(query)

    for term in terms:
        if term and term in lowered:
            score += 10 + min(len(term), 12)
            matched_terms.append(term)

    return score, matched_terms
```

注解：

- 完整问题原文命中权重最高。
- 拆分关键词命中权重较低。
- 这是一个可解释的关键词评分，不会引入模型幻觉。

局限：

- 它不是语义检索，问法变化太大时可能漏召回。
- 推荐在它前面加“查询改写/关键词扩展”，或者在它后面加“LLM 证据相关性复核”。

### 5.5 单文献/全库搜索

```python
def _research_search(workspace, query, mode, doc_id=None, per_doc_limit=8, doc_limit=20):
    if mode == "single":
        doc_ids = [doc_id]
    else:
        doc_ids = [item["doc_id"] for item in _document_list(workspace)]

    documents = []
    for candidate_doc_id in doc_ids:
        doc = _load_document(workspace, candidate_doc_id)
        matches = _research_document(doc, query, per_doc_limit=per_doc_limit)
        ...
        documents.append({
            "doc_id": candidate_doc_id,
            "doc_name": doc.get("doc_name") or candidate_doc_id,
            "doc_description": doc.get("doc_description", ""),
            "match_count": len(matches),
            "score": score,
            "matches": matches,
        })
```

注解：

- `mode="single"`：只查当前文献，适合“准确、引用、当前文献内定位”。
- `mode="all"`：查整个文献库，适合“全面、不遗漏、找所有相关文献”。
- `per_doc_limit` 控制每篇文献最多返回多少条证据。
- `doc_limit` 控制最多返回多少篇文献。

### 5.6 Research API

```python
@app.route("/api/research", methods=["POST", "OPTIONS"])
def research():
    data = request.get_json(silent=True) or {}
    query = _compact_text(data.get("query") or "")
    mode = str(data.get("mode") or "all").strip().lower()
    doc_id = data.get("doc_id")

    mode_aliases = {
        "all": "all",
        "comprehensive": "all",
        "single": "single",
        "precise": "single",
    }
    mode = mode_aliases.get(mode)
    ...
    documents, total_matches = _research_search(...)
    return jsonify({
        "query": query,
        "mode": mode,
        "total_documents": len(documents),
        "total_matches": total_matches,
        "documents": documents,
    })
```

注解：

- 这是当前最适合接“用户问题”的接口。
- 它已经支持 `precise -> single`、`comprehensive -> all` 的别名。
- 现在还没有真正的 `auto` 模式，但很容易加。

## 6. 前端已有入口

文件：`frontend/index.html`

### 现有 Research 面板

```html
<label class="mode-option">
  <input type="radio" name="researchMode" value="single" checked>
  单文献精确搜索
</label>
<label class="mode-option">
  <input type="radio" name="researchMode" value="all">
  整体全面搜索
</label>
<textarea id="researchInput" placeholder="输入问题、主题或要查找的内容"></textarea>
<button id="researchBtn">Research</button>
```

### 现有调用代码

```javascript
const data = await requestJson(`${API}/api/research`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ mode, doc_id: currentDocId, query })
});
```

注解：

- 前端已经能把用户问题发给 `/api/research`。
- 当前需要用户手动选“单文献精确搜索”或“整体全面搜索”。
- 若要满足“用户不说明时系统自己判断”，可以把默认模式改成 `auto`，由后端判断。

## 7. 自动判断准确/全面的推荐策略

建议新增一个意图判断函数，输入 `query` 和当前是否有 `doc_id`，输出：

```json
{
  "mode": "single | all",
  "reason": "为什么这么选",
  "per_doc_limit": 8,
  "doc_limit": 20
}
```

### 7.1 规则优先，LLM 可选

推荐先用规则，因为稳定、便宜、可解释。

```python
COMPREHENSIVE_HINTS = [
    "全部", "所有", "全面", "汇总", "综述", "有哪些", "哪些文献",
    "比较", "对比", "趋势", "研究现状", "相关研究", "整体", "系统梳理",
]

PRECISE_HINTS = [
    "当前文献", "这篇", "该文", "原文", "引用", "页", "第几页",
    "具体", "定义", "数据是多少", "结论是什么", "证明", "出处",
]

def infer_research_mode(query: str, doc_id: str | None) -> dict:
    q = _compact_text(query)
    comprehensive_score = sum(1 for word in COMPREHENSIVE_HINTS if word in q)
    precise_score = sum(1 for word in PRECISE_HINTS if word in q)

    if comprehensive_score > precise_score:
        return {
            "mode": "all",
            "reason": "问题包含全面/汇总/多文献倾向，需要跨文献库召回。",
            "per_doc_limit": 10,
            "doc_limit": 50,
        }

    if doc_id and precise_score >= comprehensive_score:
        return {
            "mode": "single",
            "reason": "问题更像查当前文献中的具体事实或引用。",
            "per_doc_limit": 8,
            "doc_limit": 1,
        }

    return {
        "mode": "all",
        "reason": "未选中文献或意图不明确，默认跨文献库检索以避免漏文献。",
        "per_doc_limit": 8,
        "doc_limit": 20,
    }
```

### 7.2 自动模式接入 `/api/research`

可在 `backend/app.py` 的 `research()` 中把：

```python
mode = str(data.get("mode") or "all").strip().lower()
```

改成：

```python
raw_mode = str(data.get("mode") or "auto").strip().lower()
if raw_mode == "auto":
    inferred = infer_research_mode(query, doc_id)
    mode = inferred["mode"]
    per_doc_limit = inferred["per_doc_limit"]
    doc_limit = inferred["doc_limit"]
else:
    mode = mode_aliases.get(raw_mode)
    per_doc_limit = _safe_int(data.get("per_doc_limit"), default=8, min_value=1, max_value=30)
    doc_limit = _safe_int(data.get("doc_limit"), default=20, min_value=1, max_value=100)
```

并在返回 JSON 中增加：

```python
"decision": inferred if raw_mode == "auto" else {
    "mode": mode,
    "reason": "用户显式选择搜索模式。",
}
```

这样前端不需要用户强选模式，也可以展示系统为什么选择“准确”或“全面”。

## 8. 可信回答生成：必须基于证据

当前 `/api/research` 返回的是证据列表，还不是最终自然语言回答。建议再加一个“答案生成”步骤，但提示词必须强约束：

```text
你是文献问答助手。只能使用给定 evidence 回答。
如果 evidence 不足以回答，必须说“当前文献证据不足，无法确认”，不能猜测。
回答中每个关键结论都必须附引用：
[文献名, 页/行, 章节路径]
不要使用 evidence 之外的知识。
```

证据输入格式建议：

```json
{
  "query": "用户问题",
  "evidence": [
    {
      "doc_id": "...",
      "doc_name": "...",
      "location_label": "第 7 页 · 第 2 行",
      "framework": ["章节一", "小节二"],
      "snippet": "原文片段..."
    }
  ]
}
```

回答格式建议：

```markdown
## 结论
- ...

## 证据
1. `文献名`，第 X 页/行，章节：A > B：原文片段...

## 不确定或未覆盖
- 如果证据不足，在这里说明缺口。
```

这一步解决“可信度高不能胡编乱造”的关键不是模型多强，而是：**输入只有证据，输出必须引用证据，证据不足必须拒答**。

## 9. 全面性策略：避免漏文献

当系统判断为 `all` 或用户选择“整体全面搜索”时，推荐：

1. `doc_limit` 提高到 50 或 100。
2. `per_doc_limit` 提高到 10-20。
3. 查询词扩展：
   - 用户问题原文。
   - 抽取关键词。
   - 同义词或近义表达。
   - 中英文缩写。
4. 返回时按文献分组，不只返回最高分的一篇。
5. 对每篇文献显示 `match_count` 和 `score`，让用户知道覆盖范围。
6. 最终回答分成“已找到证据”和“未找到/证据不足”。

可以复用当前 `_research_search()` 的分页控制：

```python
documents, total_matches = _research_search(
    workspace,
    query=query,
    mode="all",
    per_doc_limit=15,
    doc_limit=80,
)
```

## 10. 准确性策略：避免误召回

当系统判断为 `single` 或用户选择“单文献精确搜索”时，推荐：

1. 只查当前 `doc_id`。
2. 返回更少、更靠前的证据，如 `per_doc_limit=5-8`。
3. 对命中片段再做一次 LLM 相关性复核：
   - 是否直接回答用户问题？
   - 是否只是关键词偶然出现？
   - 是否需要扩大页码范围读取上下文？
4. 使用 `get_page_content()` 扩大到相邻页或章节范围，拿到完整上下文。

可复用当前接口：

```python
documents, total_matches = _research_search(
    workspace,
    query=query,
    mode="single",
    doc_id=doc_id,
    per_doc_limit=8,
    doc_limit=1,
)
```

## 11. 建议最终接口设计

建议新增或改造 `/api/research` 支持：

```json
POST /api/research
{
  "query": "用户问题",
  "mode": "auto",
  "doc_id": "可选，当前选中文献",
  "answer": true
}
```

返回：

```json
{
  "query": "用户问题",
  "mode": "single",
  "decision": {
    "mode": "single",
    "reason": "问题更像查当前文献中的具体事实或引用。"
  },
  "total_documents": 1,
  "total_matches": 6,
  "documents": [
    {
      "doc_id": "...",
      "doc_name": "...",
      "doc_description": "...",
      "matches": [
        {
          "location_label": "第 7 页 · 第 2 行",
          "framework": ["章节"],
          "snippet": "原文片段"
        }
      ]
    }
  ],
  "answer": "只基于证据生成的答案..."
}
```

## 12. 哪些代码最应该发给别人

如果你要把核心代码给别人看，建议按以下顺序发：

1. `pageindex/client.py`
   - 说明如何上传文献、建立索引、保存工作区。
2. `pageindex/retrieve.py`
   - 说明如何获取文献元数据、树结构、页/行原文。
3. `backend/app.py` 中以下函数：
   - `_document_list()`
   - `_load_document()`
   - `_unique_terms()`
   - `_iter_research_units()`
   - `_score_research_text()`
   - `_research_document()`
   - `_research_search()`
   - `research()`
4. `frontend/index.html` 中 Research 面板和 `researchSearch()`。
5. `examples/agentic_vectorless_rag_demo.py`
   - 说明如何把 `get_document`、`get_document_structure`、`get_page_content` 交给 Agent 自动调用。

## 13. 当前实现的不足和优化优先级

| 优先级 | 问题 | 建议 |
|---|---|---|
| P0 | `/api/research` 还没有 `auto` 模式 | 增加 `infer_research_mode()` |
| P0 | Research 返回证据，但不生成最终答案 | 增加“只基于证据回答”的 answer 生成步骤 |
| P1 | 当前检索主要是关键词匹配 | 增加查询改写/同义词扩展 |
| P1 | 可能出现关键词命中但语义不相关 | 增加 LLM evidence rerank |
| P1 | 全面模式可能漏掉同义表达 | 多查询合并去重 |
| P2 | 前端默认要求用户选模式 | 改成默认自动判断，并显示判断理由 |

## 14. 推荐最小实现方案

如果只想快速满足你的三条需求，不需要重写 PageIndex，最小改造是：

1. 后端新增 `infer_research_mode(query, doc_id)`。
2. `/api/research` 支持 `mode="auto"`。
3. 搜索结果必须保留 `doc_name`、`location_label`、`framework`、`snippet`。
4. 新增 `generate_grounded_answer(query, documents)`，提示词要求只基于 evidence 回答。
5. 前端默认发送 `mode: "auto"`，展示系统选择理由。

这样可以复用已有索引、已有文献库、已有 Research 检索代码，同时补上“自动判断”和“可信回答”的关键闭环。
