# -*- coding: utf-8 -*-
"""诊断脚本：1) 检查上传PDF是否损坏 2) 测试模型调用"""
import os, sys, traceback

sys.stdout.reconfigure(encoding='utf-8')
os.chdir(r"D:\demo\demo-cqh")

print("=" * 60)
print("STEP 1: 用 pymupdf 检查上传的 PDF 文件")
print("=" * 60)
import pymupdf
test_files = [
    r"D:\demo\demo-cqh\uploads\250530.pdf",
    r"D:\demo\demo-cqh\uploads\后家庭时代的_以宠代育__数字媒介驱动下的宠物经济兴起与青年家庭观念重构.pdf",
    r"D:\demo\demo-cqh\uploads\宠物现象.pdf",
    r"D:\demo\demo-cqh\uploads\基于语料库的英译中国国防白皮书情态动词研究_卢昊涵.pdf",
    r"D:\demo\demo-cqh\uploads\甜菜碱对宠物犬血液指标和粪便微生物的影响.pdf",
]
for fp in test_files:
    try:
        doc = pymupdf.open(fp)
        pages = len(doc)
        # 尝试提取第一页文本
        try:
            t = doc[0].get_text()[:60].replace("\n", " ")
        except Exception as e:
            t = f"<提取文本失败: {e}>"
        print(f"[OK] {os.path.basename(fp)}: {pages} 页 | 首页文本: {t}")
        doc.close()
    except Exception as e:
        print(f"[FAIL] {os.path.basename(fp)}: {type(e).__name__}: {e}")

print()
print("=" * 60)
print("STEP 2: 测试 deepseek-v4-flash-0731 模型调用")
print("=" * 60)
from dotenv import load_dotenv
load_dotenv(r"D:\demo\demo-cqh\.env")
print(f"OPENAI_API_BASE = {os.getenv('OPENAI_API_BASE')}")
print(f"MODEL = {os.getenv('MODEL')}")
print(f"API_KEY 前缀 = {str(os.getenv('OPENAI_API_KEY'))[:8]}...")

from pageindex.utils import ConfigLoader
opt = ConfigLoader().load()
print(f"ConfigLoader 实际使用的 model = {opt.model}")
print(f"ConfigLoader 实际使用的 retrieve_model = {opt.retrieve_model}")

try:
    import litellm
    from litellm import completion
    resp = completion(
        model=opt.model,
        messages=[{"role": "user", "content": "请只回复两个字：正常"}],
        max_tokens=20,
        timeout=60,
    )
    print(f"[OK] 模型调用成功! 回复: {resp.choices[0].message.content}")
except Exception as e:
    print(f"[FAIL] 模型调用失败: {type(e).__name__}: {e}")
    traceback.print_exc()
