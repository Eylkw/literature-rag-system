"""
PageIndex Web Demo — 交互式无向量推理 RAG 系统
启动: source /home/pyt/venv/bin/activate && cd /home/pyt/demo-cqh && python app.py
访问: http://localhost:5000
"""
import os
import sys
import json
import asyncio
import concurrent.futures
import uuid
from datetime import datetime

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

sys.path.insert(0, os.path.dirname(__file__))

from flask import Flask, render_template_string, request, jsonify
from pageindex import PageIndexClient
from pageindex.page_index_md import md_to_tree
from pageindex.utils import ConfigLoader, print_tree

app = Flask(__name__)

WORKSPACE = os.path.join(os.path.dirname(__file__), "workspace")
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

clients = {}

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PageIndex Demo - 无向量推理式 RAG</title>
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #e2e8f0; min-height: 100vh; }
.header { background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%); padding: 24px 40px; border-bottom: 1px solid #334155; display: flex; align-items: center; justify-content: space-between; }
.header h1 { font-size: 22px; font-weight: 700; background: linear-gradient(135deg, #60a5fa, #a78bfa); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.header .subtitle { font-size: 13px; color: #94a3b8; margin-top: 2px; }
.container { max-width: 1200px; margin: 0 auto; padding: 30px 40px; }
.panel { background: #1e293b; border-radius: 12px; border: 1px solid #334155; padding: 24px; margin-bottom: 24px; }
.panel h2 { font-size: 16px; font-weight: 600; color: #f1f5f9; margin-bottom: 16px; display: flex; align-items: center; gap: 8px; }
.panel h2 .icon { font-size: 18px; }
.row { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.row-full { display: grid; grid-template-columns: 1fr; gap: 24px; }

/* Upload Area */
.upload-area { border: 2px dashed #475569; border-radius: 10px; padding: 40px; text-align: center; cursor: pointer; transition: all 0.3s; }
.upload-area:hover { border-color: #60a5fa; background: rgba(96,165,250,0.05); }
.upload-area.dragover { border-color: #60a5fa; background: rgba(96,165,250,0.1); }
.upload-area .icon { font-size: 36px; margin-bottom: 12px; }
.upload-area p { color: #94a3b8; font-size: 14px; }
.upload-area .hint { font-size: 12px; color: #64748b; margin-top: 8px; }

/* Buttons */
.btn { padding: 10px 20px; border-radius: 8px; border: none; font-size: 14px; font-weight: 500; cursor: pointer; transition: all 0.2s; }
.btn-primary { background: #3b82f6; color: white; }
.btn-primary:hover { background: #2563eb; }
.btn-primary:disabled { background: #1e40af; opacity: 0.5; cursor: not-allowed; }
.btn-secondary { background: #334155; color: #e2e8f0; }
.btn-secondary:hover { background: #475569; }

/* Status */
.status { padding: 12px 16px; border-radius: 8px; font-size: 13px; margin-top: 12px; }
.status-info { background: rgba(59,130,246,0.1); border: 1px solid rgba(59,130,246,0.2); color: #93c5fd; }
.status-success { background: rgba(34,197,94,0.1); border: 1px solid rgba(34,197,94,0.2); color: #86efac; }
.status-error { background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.2); color: #fca5a5; }

/* Tree */
.tree-container { max-height: 500px; overflow-y: auto; padding: 8px; }
.tree-node { margin-left: 0; }
.tree-node .node-header { display: flex; align-items: center; gap: 8px; padding: 6px 10px; border-radius: 6px; cursor: pointer; transition: background 0.2s; font-size: 13px; }
.tree-node .node-header:hover { background: rgba(96,165,250,0.1); }
.tree-node .node-header .arrow { color: #64748b; font-size: 10px; transition: transform 0.2s; width: 14px; }
.tree-node .node-header .arrow.expanded { transform: rotate(90deg); }
.tree-node .node-id { color: #60a5fa; font-size: 11px; font-family: monospace; min-width: 36px; }
.tree-node .node-title { color: #e2e8f0; }
.tree-node .node-summary { color: #94a3b8; font-size: 12px; margin-left: 38px; padding: 4px 10px 8px; }
.tree-children { margin-left: 20px; }

/* Metadata */
.meta-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.meta-item { background: #0f172a; padding: 12px 16px; border-radius: 8px; }
.meta-item .label { font-size: 11px; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; }
.meta-item .value { font-size: 15px; color: #f1f5f9; margin-top: 4px; word-break: break-all; }

/* Query */
.query-input { width: 100%; padding: 14px 18px; border-radius: 10px; border: 1px solid #334155; background: #0f172a; color: #e2e8f0; font-size: 14px; outline: none; transition: border-color 0.2s; }
.query-input:focus { border-color: #3b82f6; }
.query-result { background: #0f172a; border-radius: 10px; padding: 18px; margin-top: 16px; white-space: pre-wrap; font-size: 13px; line-height: 1.8; color: #cbd5e1; max-height: 400px; overflow-y: auto; }
.tag { display: inline-block; background: rgba(96,165,250,0.15); color: #60a5fa; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-family: monospace; }

/* Spinner */
.spinner { display: inline-block; width: 16px; height: 16px; border: 2px solid #475569; border-top-color: #3b82f6; border-radius: 50%; animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

/* Scrollbar */
::-webkit-scrollbar { width: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: #334155; border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: #475569; }

.hidden { display: none; }
</style>
</head>
<body>

<div class="header">
  <div>
    <h1>PageIndex Demo</h1>
    <div class="subtitle">无向量、基于推理的 RAG 系统 | Vectorless Reasoning-based RAG</div>
  </div>
  <div style="text-align:right;">
    <span class="tag" id="statusTag">等待上传文档</span>
  </div>
</div>

<div class="container">

  <!-- Step 1: Upload -->
  <div class="row">
    <div class="panel">
      <h2><span class="icon">1</span> 上传文档</h2>
      <div class="upload-area" id="uploadArea">
        <div class="icon">+</div>
        <p>点击或拖拽上传文件</p>
        <div class="hint">支持 PDF、Markdown (.md) 文件</div>
      </div>
      <input type="file" id="fileInput" accept=".pdf,.md,.markdown" style="display:none">
      <div id="uploadStatus"></div>
      <div style="margin-top:12px;">
        <button class="btn btn-secondary" id="useSampleBtn">使用内置示例文档</button>
      </div>
    </div>

    <div class="panel">
      <h2><span class="icon">i</span> 文档信息</h2>
      <div id="metaArea">
        <div style="color:#64748b; font-size:13px; text-align:center; padding:40px 0;">上传文档后将显示元数据</div>
      </div>
    </div>
  </div>

  <!-- Step 2: Tree Structure -->
  <div class="panel" id="treePanel" style="display:none;">
    <h2><span class="icon">2</span> 树结构索引 <span style="font-size:12px; color:#64748b; font-weight:400;">— PageIndex 自动生成的层级目录</span></h2>
    <div class="tree-container" id="treeContainer"></div>
  </div>

  <!-- Step 3: Query -->
  <div class="panel" id="queryPanel" style="display:none;">
    <h2><span class="icon">3</span> 检索内容</h2>
    <div style="display:flex; gap:10px;">
      <input class="query-input" id="queryInput" placeholder="输入行号范围，如 1-10 或 3,8,12">
      <button class="btn btn-primary" id="queryBtn" style="white-space:nowrap;">检索</button>
    </div>
    <div id="queryResult"></div>
  </div>

</div>

<script>
let currentDocId = null;

const uploadArea = document.getElementById('uploadArea');
const fileInput = document.getElementById('fileInput');
const useSampleBtn = document.getElementById('useSampleBtn');

uploadArea.addEventListener('click', () => fileInput.click());
uploadArea.addEventListener('dragover', e => { e.preventDefault(); uploadArea.classList.add('dragover'); });
uploadArea.addEventListener('dragleave', () => uploadArea.classList.remove('dragover'));
uploadArea.addEventListener('drop', e => {
    e.preventDefault();
    uploadArea.classList.remove('dragover');
    if (e.dataTransfer.files.length) uploadFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener('change', e => { if (e.target.files.length) uploadFile(e.target.files[0]); });
useSampleBtn.addEventListener('click', () => indexSample());
document.getElementById('queryBtn').addEventListener('click', doQuery);
document.getElementById('queryInput').addEventListener('keydown', e => { if (e.key === 'Enter') doQuery(); });

function setStatus(html) { document.getElementById('uploadStatus').innerHTML = html; }
function updateTag(text, color) {
    const tag = document.getElementById('statusTag');
    tag.textContent = text;
    tag.style.background = color || 'rgba(96,165,250,0.15)';
    tag.style.color = color ? '#fff' : '#60a5fa';
}

function uploadFile(file) {
    const ext = file.name.split('.').pop().toLowerCase();
    if (!['pdf', 'md', 'markdown'].includes(ext)) {
        setStatus('<div class="status status-error">不支持的文件格式，请上传 PDF 或 Markdown 文件</div>');
        return;
    }
    const formData = new FormData();
    formData.append('file', file);
    setStatus('<div class="status status-info"><span class="spinner"></span> 正在上传并索引...</div>');
    updateTag('索引中...', 'rgba(59,130,246,0.3)');

    fetch('/api/upload', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                setStatus('<div class="status status-error">' + data.error + '</div>');
                updateTag('索引失败', 'rgba(239,68,68,0.3)');
            } else {
                setStatus('<div class="status status-success">索引完成! 文档: ' + data.doc_name + '</div>');
                currentDocId = data.doc_id;
                showMeta(data.meta);
                showTree(data.structure);
                updateTag('就绪 | ' + data.doc_name, 'rgba(34,197,94,0.2)');
            }
        })
        .catch(err => {
            setStatus('<div class="status status-error">上传失败: ' + err + '</div>');
            updateTag('上传失败', 'rgba(239,68,68,0.3)');
        });
}

function indexSample() {
    setStatus('<div class="status status-info"><span class="spinner"></span> 正在索引内置示例文档...</div>');
    updateTag('索引中...', 'rgba(59,130,246,0.3)');
    fetch('/api/index-sample', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                setStatus('<div class="status status-error">' + data.error + '</div>');
                updateTag('索引失败', 'rgba(239,68,68,0.3)');
            } else {
                setStatus('<div class="status status-success">示例文档索引完成!</div>');
                currentDocId = data.doc_id;
                showMeta(data.meta);
                showTree(data.structure);
                updateTag('就绪 | 示例文档', 'rgba(34,197,94,0.2)');
            }
        });
}

function showMeta(meta) {
    const area = document.getElementById('metaArea');
    area.innerHTML = `
        <div class="meta-grid">
            <div class="meta-item"><div class="label">文档名称</div><div class="value">${meta.doc_name || '-'}</div></div>
            <div class="meta-item"><div class="label">类型</div><div class="value">${meta.type || '-'}</div></div>
            <div class="meta-item"><div class="label">行数/页数</div><div class="value">${meta.line_count || meta.page_count || '-'}</div></div>
            <div class="meta-item"><div class="label">状态</div><div class="value">${meta.status || '-'}</div></div>
        </div>
        ${meta.doc_description ? '<div class="meta-item" style="margin-top:12px;"><div class="label">文档描述 (LLM 生成)</div><div class="value">' + meta.doc_description + '</div></div>' : ''}
    `;
}

function showTree(structure) {
    document.getElementById('treePanel').style.display = '';
    document.getElementById('queryPanel').style.display = '';
    const container = document.getElementById('treeContainer');
    container.innerHTML = renderTreeNodes(structure, true);
}

function renderTreeNodes(nodes, expanded) {
    if (!nodes || !nodes.length) return '';
    let html = '';
    for (const node of nodes) {
        const hasChildren = node.nodes && node.nodes.length > 0;
        const summary = node.summary || node.prefix_summary || '';
        const summaryShort = summary.length > 100 ? summary.substring(0, 100) + '...' : summary;
        html += `<div class="tree-node">
            <div class="node-header" onclick="this.querySelector('.arrow').classList.toggle('expanded');this.nextElementSibling.classList.toggle('hidden');">
                <span class="arrow ${expanded ? 'expanded' : ''}">&#9654;</span>
                <span class="node-id">[${node.node_id || '?'}]</span>
                <span class="node-title">${node.title}</span>
                ${node.start_index ? '<span class="tag" style="margin-left:4px;">页 ' + node.start_index + '-' + node.end_index + '</span>' : ''}
                ${node.line_num ? '<span class="tag" style="margin-left:4px;">行 ' + node.line_num + '</span>' : ''}
            </div>
            ${summaryShort ? '<div class="node-summary">' + summaryShort + '</div>' : ''}
            ${hasChildren ? '<div class="tree-children ' + (expanded ? '' : 'hidden') + '">' + renderTreeNodes(node.nodes, false) + '</div>' : ''}
        </div>`;
    }
    return html;
}

function doQuery() {
    if (!currentDocId) { alert('请先上传文档'); return; }
    const pages = document.getElementById('queryInput').value.trim();
    if (!pages) { alert('请输入行号范围'); return; }
    const resultDiv = document.getElementById('queryResult');
    resultDiv.innerHTML = '<div class="query-result"><span class="spinner"></span> 检索中...</div>';

    fetch('/api/retrieve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ doc_id: currentDocId, pages: pages })
    })
    .then(r => r.json())
    .then(data => {
        if (data.error) {
            resultDiv.innerHTML = '<div class="query-result" style="color:#fca5a5;">错误: ' + data.error + '</div>';
        } else {
            let html = '';
            for (const item of data.content) {
                html += '<div style="margin-bottom:12px; padding:12px; background:#1e293b; border-radius:8px; border-left:3px solid #3b82f6;">';
                html += '<div style="font-size:11px; color:#60a5fa; margin-bottom:6px;">行/页 ' + item.page + '</div>';
                html += '<div style="font-size:13px; color:#cbd5e1; white-space:pre-wrap; line-height:1.6;">' + escapeHtml(item.content) + '</div>';
                html += '</div>';
            }
            resultDiv.innerHTML = '<div class="query-result">' + (html || '无内容') + '</div>';
        }
    });
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
</script>
</body>
</html>
"""


def get_or_create_client():
    """每个请求创建一个新的 client 或复用已有的"""
    return PageIndexClient(workspace=WORKSPACE)


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "没有文件"}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "文件名为空"}), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".pdf", ".md", ".markdown"):
        return jsonify({"error": "不支持的文件格式"}), 400

    save_path = os.path.join(UPLOAD_DIR, file.filename)
    file.save(save_path)

    try:
        client = get_or_create_client()
        doc_id = client.index(save_path)
        meta = json.loads(client.get_document(doc_id))
        structure = json.loads(client.get_document_structure(doc_id))
        return jsonify({
            "doc_id": doc_id,
            "doc_name": meta.get("doc_name", ""),
            "meta": meta,
            "structure": structure,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/index-sample", methods=["POST"])
def index_sample():
    sample_path = os.path.join(os.path.dirname(__file__), "sample.md")
    if not os.path.exists(sample_path):
        return jsonify({"error": "示例文件不存在"}), 404

    try:
        client = get_or_create_client()
        doc_id = client.index(sample_path)
        meta = json.loads(client.get_document(doc_id))
        structure = json.loads(client.get_document_structure(doc_id))
        return jsonify({
            "doc_id": doc_id,
            "doc_name": meta.get("doc_name", ""),
            "meta": meta,
            "structure": structure,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/retrieve", methods=["POST"])
def retrieve():
    data = request.json
    doc_id = data.get("doc_id")
    pages = data.get("pages")

    if not doc_id or not pages:
        return jsonify({"error": "缺少参数"}), 400

    try:
        client = get_or_create_client()
        content = json.loads(client.get_page_content(doc_id, pages))
        return jsonify({"content": content})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("  PageIndex Web Demo")
    print("  访问: http://localhost:5000")
    print("=" * 50 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=False)
