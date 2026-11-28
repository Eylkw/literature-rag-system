# -*- coding: utf-8 -*-
"""
PageIndex FastAPI 版后端
复用 backend/app.py 中的核心业务函数，只做 HTTP 路由层替换。
运行：uvicorn fastapi_main:app --reload --port 8000
文档：http://127.0.0.1:8000/docs
"""
import importlib.util
import sys
from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from pageindex.rag_answer import rag_answer

# ── 加载 backend/app.py（复用已有核心函数，不启动 Flask）──────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
APP_PATH = PROJECT_ROOT / "backend" / "app.py"
spec = importlib.util.spec_from_file_location("pageindex_backend", str(APP_PATH))
backend = importlib.util.module_from_spec(spec)
sys.modules["pageindex_backend"] = backend
spec.loader.exec_module(backend)

WORKSPACE = backend.DEFAULT_WORKSPACE  # 复用原有 workspace，和 Flask 版数据互通

app = FastAPI(title="PageIndex API (FastAPI)", version="1.0.0")


# ── 请求模型 ──────────────────────────────────────────────────────────────────
class KeywordSearchRequest(BaseModel):
    doc_id: Optional[str] = Field(None, description="单文档检索时必填")
    keyword: str = Field(..., description="检索关键词")
    mode: str = Field("single", description="single=单文档, all=全库")
    limit: int = Field(30, ge=1, le=5000, description="单文档返回条数")
    doc_limit: int = Field(100, ge=1, le=200, description="全库检索文献数上限")


class EvidenceAnswerRequest(BaseModel):
    query: str = Field(..., description="问题")
    mode: str = Field("all", description="single=单文档, all=全库")
    doc_id: Optional[str] = Field(None, description="单文档模式必填")
    per_doc_limit: int = Field(6, ge=1, le=20)
    doc_limit: int = Field(8, ge=1, le=50)
    citation_limit: int = Field(6, ge=1, le=20)


class ResearchRequest(BaseModel):
    query: str = Field(..., description="检索内容")
    mode: str = Field("all", description="single=单文档, all=全库")
    doc_id: Optional[str] = Field(None, description="单文档模式必填")
    per_doc_limit: int = Field(8, ge=1, le=30)
    doc_limit: int = Field(20, ge=1, le=100)


class RetrieveRequest(BaseModel):
    doc_id: str = Field(..., description="文献 ID")
    pages: str = Field(..., description="页码范围，如 4-7、3,8,12 或 10")


class RAGAnswerRequest(BaseModel):
    doc_id: str = Field(..., description="文献 ID")
    question: str = Field(..., description="用户问题")
    top_k: int = Field(3, ge=1, le=10, description="检索相关页数量")


# ── 1. 健康检查 ──────────────────────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"status": "ok", "service": "PageIndex FastAPI", "workspace": str(WORKSPACE)}


# ── 2. 文档列表 ──────────────────────────────────────────────────────────────
@app.get("/api/documents")
def list_documents():
    documents = backend._document_list(WORKSPACE)
    return {"count": len(documents), "documents": documents}


# ── 3. 文档详情（元数据 + 树结构）────────────────────────────────────────────
@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str):
    doc = backend._load_document(WORKSPACE, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文献不存在或索引文件缺失")
    from pageindex import PageIndexClient
    client = PageIndexClient(workspace=str(WORKSPACE))
    meta = backend._load_meta(WORKSPACE).get(doc_id, {})
    structure = client.get_document_structure(doc_id)
    import json
    return {
        "doc_id": doc_id,
        "meta": {**meta, "doc_id": doc_id},
        "structure": json.loads(structure),
    }


# ── 4. 关键词检索 ────────────────────────────────────────────────────────────
@app.post("/api/keyword-search")
def keyword_search(req: KeywordSearchRequest):
    if req.mode == "single":
        if not req.doc_id:
            raise HTTPException(status_code=400, detail="single 模式需要 doc_id")
        doc = backend._load_document(WORKSPACE, req.doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="文献不存在或索引文件缺失")
        results, total_count, source_counts = backend._keyword_search_with_count(
            doc, req.keyword, req.limit
        )
        return {
            "mode": "single",
            "doc_id": req.doc_id,
            "keyword": req.keyword,
            "total_count": total_count,
            "shown_count": len(results),
            "results": results,
        }
    else:
        search_result = backend._keyword_search_documents(
            WORKSPACE, req.keyword, per_doc_limit=req.limit, doc_limit=req.doc_limit
        )
        return {
            "mode": "all",
            "keyword": req.keyword,
            "searched_documents": search_result.get("searched_documents", 0),
            "total_matches": search_result.get("total_matches", 0),
            "documents": search_result.get("documents", []),
        }


# ── 5. 证据回答（检索 + 原文片段拼接）────────────────────────────────────────
@app.post("/api/evidence-answer")
def evidence_answer(req: EvidenceAnswerRequest):
    if req.mode == "single" and not req.doc_id:
        raise HTTPException(status_code=400, detail="single 模式需要 doc_id")
    if req.mode == "single":
        doc = backend._load_document(WORKSPACE, req.doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="文献不存在或索引文件缺失")
    result = backend._build_evidence_answer(
        WORKSPACE,
        query=req.query,
        mode=req.mode,
        doc_id=req.doc_id,
        per_doc_limit=req.per_doc_limit,
        doc_limit=req.doc_limit,
        citation_limit=req.citation_limit,
    )
    return result


# ── 6. Research 深度检索 ─────────────────────────────────────────────────────
@app.post("/api/research")
def research(req: ResearchRequest):
    if req.mode == "single" and not req.doc_id:
        raise HTTPException(status_code=400, detail="single 模式需要 doc_id")
    if req.mode == "single":
        doc = backend._load_document(WORKSPACE, req.doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="文献不存在或索引文件缺失")
    result = backend._research_search(
        WORKSPACE,
        query=req.query,
        mode=req.mode,
        doc_id=req.doc_id,
        per_doc_limit=req.per_doc_limit,
        doc_limit=req.doc_limit,
    )
    return {
        "query": req.query,
        "mode": req.mode,
        "searched_documents": result.get("searched_documents", 0),
        "total_matches": result.get("total_matches", 0),
        "documents": result.get("documents", []),
    }


# ── 7. 按页码/行号取原文 ─────────────────────────────────────────────────────
@app.post("/api/retrieve")
def retrieve(req: RetrieveRequest):
    doc = backend._load_document(WORKSPACE, req.doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文献不存在或索引文件缺失")
    from pageindex import PageIndexClient
    client = PageIndexClient(workspace=str(WORKSPACE))
    import json
    content = json.loads(client.get_page_content(req.doc_id, req.pages))
    if isinstance(content, dict) and content.get("error"):
        raise HTTPException(status_code=400, detail=content["error"])
    return {"doc_id": req.doc_id, "pages": req.pages, "content": content}


# ── 8. RAG 问答（检索相关页 → 大模型生成回答）─────────────────────────────────
@app.post("/api/rag-answer")
def rag_answer_endpoint(req: RAGAnswerRequest):
    doc = backend._load_document(WORKSPACE, req.doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文献不存在或索引文件缺失")
    # rag_answer 需要 documents dict 格式，构造一个单文档的 dict
    documents = {req.doc_id: doc}
    result = rag_answer(
        documents=documents,
        doc_id=req.doc_id,
        question=req.question,
        top_k=req.top_k,
    )
    return result


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
