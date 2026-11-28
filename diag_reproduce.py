# -*- coding: utf-8 -*-
"""复现测试：用 PageIndexClient 直接处理失败的上传文件，抓取真实异常"""
import os, sys, traceback
sys.stdout.reconfigure(encoding='utf-8')
os.chdir(r"D:\demo\demo-cqh")

from pageindex.client import PageIndexClient
from pageindex.utils import extract_pdf_page_texts, _pdf_pages_have_text

print("=" * 60)
print("STEP A: 单独测试 extract_pdf_page_texts（auto模式）")
print("=" * 60)
for name in ["250530.pdf", "宠物现象.pdf", "后家庭时代的_以宠代育__数字媒介驱动下的宠物经济兴起与青年家庭观念重构.pdf"]:
    fp = os.path.join(r"D:\demo\demo-cqh\uploads", name)
    try:
        pages = extract_pdf_page_texts(fp)
        ok = _pdf_pages_have_text(pages)
        print(f"[{'OK' if ok else 'EMPTY'}] {name}: {len(pages)}页, 文本{'有' if ok else '无'}, parser={pages[0].get('parser') if pages else '?'}")
    except Exception as e:
        print(f"[FAIL] {name}: {type(e).__name__}: {e}")

print()
print("=" * 60)
print("STEP B: 用 pymupdf 提取后手动传 page_list 走完整建索引")
print("=" * 60)
import pymupdf
from pageindex.page_index import page_index_main
from pageindex.utils import ConfigLoader, count_tokens

fp = os.path.join(r"D:\demo\demo-cqh\uploads", "宠物现象.pdf")
doc = pymupdf.open(fp)
page_list = [
    (page.get_text() or "", count_tokens(page.get_text() or ""))
    for page in doc
]
doc.close()
print(f"已用 pymupdf 提取 {len(page_list)} 页文本")

opt = ConfigLoader().load({"if_add_node_summary": "no", "if_add_doc_description": "no", "if_add_node_text": "yes", "if_add_node_id": "yes"})
print(f"使用模型: {opt.model}")
try:
    result = page_index_main(doc=fp, opt=opt, page_list=page_list)
    print("[OK] 建索引成功!")
    print(f"树节点数: {len(result.get('structure', []))}")
    for node in result.get("structure", [])[:5]:
        print(f"  - {node.get('title')} [page {node.get('physical_index', node.get('start_index'))}]")
except Exception as e:
    print(f"[FAIL] 建索引失败: {type(e).__name__}: {e}")
    traceback.print_exc()
