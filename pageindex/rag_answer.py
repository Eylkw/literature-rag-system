# -*- coding: utf-8 -*-
"""
RAG 问答核心模块（独立于 Web 框架，Flask/FastAPI 均可调用）

流程：问题 → 检索相关页 → 拼接上下文 → 调用大模型生成回答 → 返回回答+证据页码
"""
import re
from typing import Optional

from .utils import llm_completion, ConfigLoader


def _extract_keywords(question: str) -> list[str]:
    """从问题中提取关键词（中文做2-gram切分，去停用词）。"""
    tokens = re.findall(r'[\u4e00-\u9fa5a-zA-Z0-9]+', question)
    stopwords = {'的', '了', '是', '在', '有', '和', '与', '或', '及', '等', '也', '都', '就', '还',
                 '什么', '怎么', '如何', '为什么', '哪些', '哪个', '多少', '吗', '呢', '吧', '啊',
                 '这篇', '这', '那', '文章', '主要', '讲了', '讲', '说', '问', '问题',
                 'the', 'a', 'an', 'is', 'are', 'was', 'were', 'of', 'to', 'in', 'for', 'and',
                 'or', 'with', 'on', 'at', 'by', 'from', 'as', 'it', 'this', 'that', 'what',
                 'how', 'why', 'when', 'where', 'who', 'which', 'do', 'does', 'did',
                 'document', 'paper', 'article', 'main', 'about', 'talk'}
    keywords = []
    for t in tokens:
        t = t.strip()
        if not t or t.lower() in stopwords:
            continue
        # 中文长词做2-gram切分，提高匹配率
        if re.match(r'^[\u4e00-\u9fa5]+$', t) and len(t) > 3:
            for i in range(len(t) - 1):
                gram = t[i:i+2]
                if gram not in stopwords and gram not in keywords:
                    keywords.append(gram)
        elif len(t) >= 2 and t not in keywords:
            keywords.append(t)
    return keywords if keywords else [question.strip()]


def _retrieve_relevant_pages(doc_info: dict, question: str, top_k: int = 3) -> list[dict]:
    """从文档中检索与问题最相关的 top_k 页；检索不到时降级取前 top_k 页。"""
    pages = doc_info.get('pages') or []
    if not pages:
        return []

    keywords = _extract_keywords(question)
    scored = []
    for page in pages:
        content = page.get('content', '') or ''
        score = 0
        matched_keywords = []
        for kw in keywords:
            count = content.count(kw)
            if count > 0:
                score += count
                matched_keywords.append(kw)
        if score > 0:
            scored.append({
                'page': page.get('page'),
                'content': content,
                'score': score,
                'matched_keywords': matched_keywords,
            })

    if scored:
        scored.sort(key=lambda x: x['score'], reverse=True)
        return scored[:top_k]

    # 降级：关键词没匹配到，取文档前 top_k 页（通常含摘要/引言）
    fallback = []
    for page in pages[:top_k]:
        fallback.append({
            'page': page.get('page'),
            'content': page.get('content', '') or '',
            'score': 0,
            'matched_keywords': ['(fallback: 取前几页)'],
        })
    return fallback


def _build_context(relevant_pages: list[dict], max_chars: int = 4000) -> str:
    """把相关页拼接成上下文文本，控制总长度。"""
    parts = []
    total = 0
    for p in relevant_pages:
        page_text = p.get('content', '') or ''
        # 每页最多取 2000 字符，避免单页过长
        if len(page_text) > 2000:
            page_text = page_text[:2000] + '...'
        segment = f"[第 {p['page']} 页]\n{page_text}"
        if total + len(segment) > max_chars:
            break
        parts.append(segment)
        total += len(segment)
    return '\n\n'.join(parts)


def _build_prompt(context: str, question: str) -> str:
    """构造 RAG 问答 prompt。"""
    return f"""你是一个严谨的文档问答助手。请严格基于以下文档内容回答用户的问题。

规则：
1. 只能使用文档中出现的信息，不要编造文档中没有的内容
2. 如果文档中没有足够信息回答，请明确说"根据文档内容无法回答该问题"
3. 回答要简洁准确，分点说明
4. 在回答末尾标注信息来自第几页

文档内容：
{context if context else '（未检索到相关内容）'}

用户问题：{question}

请基于以上文档内容回答："""


def rag_answer(
    documents: dict,
    doc_id: str,
    question: str,
    top_k: int = 3,
    model: Optional[str] = None,
) -> dict:
    """
    RAG 问答主函数。

    Args:
        documents: PageIndexClient.documents 字典
        doc_id: 文档 ID
        question: 用户问题
        top_k: 检索相关页的数量
        model: 覆盖默认模型（不传则用 ConfigLoader 的配置）

    Returns:
        {
            "answer": str,           # 大模型生成的回答
            "model": str,            # 实际使用的模型
            "question": str,         # 原始问题
            "evidences": list[dict], # 证据列表 [{"page": int, "snippet": str, "score": int}]
            "context_pages": list,   # 实际用于上下文的页码
        }
    """
    if model is None:
        opt = ConfigLoader().load()
        model = opt.model

    doc_info = documents.get(doc_id)
    if not doc_info:
        return {
            "answer": "错误：文献不存在或索引文件缺失。",
            "model": model,
            "question": question,
            "evidences": [],
            "context_pages": [],
        }

    # 1. 检索相关页
    relevant_pages = _retrieve_relevant_pages(doc_info, question, top_k=top_k)

    if not relevant_pages:
        return {
            "answer": "根据文档内容无法回答该问题：未检索到与问题相关的页面。",
            "model": model,
            "question": question,
            "evidences": [],
            "context_pages": [],
        }

    # 2. 拼接上下文
    context = _build_context(relevant_pages)
    context_pages = [p['page'] for p in relevant_pages]

    # 3. 构造证据列表（取每页前150字作为片段）
    evidences = []
    for p in relevant_pages:
        snippet = (p.get('content', '') or '')[:150].replace('\n', ' ')
        evidences.append({
            'page': p['page'],
            'snippet': snippet + ('...' if len(p.get('content', '')) > 150 else ''),
            'score': p['score'],
            'matched_keywords': p.get('matched_keywords', []),
        })

    # 4. 调用大模型生成回答
    prompt = _build_prompt(context, question)
    try:
        answer = llm_completion(model=model, prompt=prompt)
        answer = (answer or '').strip()
    except Exception as e:
        answer = f"模型调用失败：{e}"

    return {
        "answer": answer,
        "model": model,
        "question": question,
        "evidences": evidences,
        "context_pages": context_pages,
    }
