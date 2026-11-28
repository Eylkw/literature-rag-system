# -*- coding: utf-8 -*-
"""修复验证：用完整 client.index() 流程处理之前失败的文件"""
import os, sys, shutil, traceback
sys.stdout.reconfigure(encoding='utf-8')
os.chdir(r"D:\demo\demo-cqh")

from pageindex.client import PageIndexClient
from pageindex.utils import extract_pdf_page_texts, _pdf_pages_have_text

print("=" * 60)
print("STEP 1: 验证 extract_pdf_page_texts 修复（EOF 兜底）")
print("=" * 60)
for name in ["250530.pdf", "后生元对畜禽和宠物健康的调控作用研究进展.pdf", "上海市宠物疫病发生特点及防治建议.pdf"]:
    fp = os.path.join(r"D:\demo\demo-cqh\uploads", name)
    try:
        pages = extract_pdf_page_texts(fp)
        ok = _pdf_pages_have_text(pages)
        parser = pages[0].get('parser') if pages else '?'
        print(f"[{'OK' if ok else 'EMPTY'}] {name}: {len(pages)}页 文本{'有' if ok else '无'} parser={parser}")
    except Exception as e:
        print(f"[FAIL] {name}: {type(e).__name__}: {e}")

print()
print("=" * 60)
print("STEP 2: 完整建索引流程（临时workspace）")
print("=" * 60)
test_ws = r"D:\demo\demo-cqh\workspace_test"
if os.path.exists(test_ws):
    shutil.rmtree(test_ws)

for name in ["250530.pdf", "后家庭时代的_以宠代育__数字媒介驱动下的宠物经济兴起与青年家庭观念重构.pdf"]:
    fp = os.path.join(r"D:\demo\demo-cqh\uploads", name)
    print(f"\n--- 处理: {name} ---")
    try:
        client = PageIndexClient(workspace=test_ws)
        doc_id = client.index(str(fp))
        meta = client.get_document(doc_id)
        structure = client.get_document_structure(doc_id)
        import json
        meta_j = json.loads(meta)
        struct_j = json.loads(structure)
        print(f"[OK] 索引完成! doc_id={doc_id[:8]}... 节点数={len(struct_j)}")
        for node in struct_j[:4]:
            print(f"  - {node.get('title')} [start {node.get('start_index')}]")
    except Exception as e:
        print(f"[FAIL] {type(e).__name__}: {e}")
        traceback.print_exc()
