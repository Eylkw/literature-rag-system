"""
PageIndex Demo — 展示无向量、基于推理的 RAG 系统核心功能

用法：
    source /home/pyt/venv/bin/activate
    cd /home/pyt/demo-cqh
    python demo.py

需要设置 OPENAI_API_KEY 环境变量（在 .env 文件或环境变量中）
"""
import os
import sys
import json
import asyncio
from dotenv import load_dotenv

# 加载 .env 文件
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# 通义千问兼容 OpenAI 接口，设置 base URL
if os.getenv("OPENAI_API_BASE"):
    os.environ["OPENAI_API_BASE"] = os.getenv("OPENAI_API_BASE")

sys.path.insert(0, os.path.dirname(__file__))

from pageindex import PageIndexClient
from pageindex.page_index_md import md_to_tree
from pageindex.utils import print_tree, print_json, ConfigLoader


SAMPLE_MD = os.path.join(os.path.dirname(__file__), "sample.md")
WORKSPACE = os.path.join(os.path.dirname(__file__), "workspace")


def demo_step(step_num, title):
    print("\n" + "=" * 60)
    print(f"  Step {step_num}: {title}")
    print("=" * 60)


def main():
    # 检查 API Key
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("CHATGPT_API_KEY")
    if not api_key:
        print("错误: 未设置 OPENAI_API_KEY")
        print("请执行以下命令之一设置 API Key：")
        print("  export OPENAI_API_KEY='your-key-here'")
        print("  或创建 /home/pyt/demo-cqh/.env 文件，内容为：OPENAI_API_KEY=your-key-here")
        sys.exit(1)

    # ============================================================
    # Step 1: Markdown 索引构建（底层 API 演示）
    # ============================================================
    demo_step(1, "Markdown 文档索引构建（底层 API）")

    print(f"\n正在解析文档: {SAMPLE_MD}")
    config = ConfigLoader().load({})
    print(f"使用模型: {config.model}")

    result = asyncio.run(md_to_tree(
        md_path=SAMPLE_MD,
        if_thinning=False,
        if_add_node_summary='yes',
        summary_token_threshold=200,
        model=config.model,
        if_add_doc_description='yes',
        if_add_node_text='yes',
        if_add_node_id='yes'
    ))

    print(f"\n文档名称: {result['doc_name']}")
    print(f"文档描述: {result.get('doc_description', 'N/A')}")
    print(f"总行数: {result.get('line_count', 'N/A')}")
    print(f"\n树形目录结构:")
    print_tree(result['structure'])

    # ============================================================
    # Step 2: PageIndexClient 高级 API 演示
    # ============================================================
    demo_step(2, "PageIndexClient 高级 API")

    client = PageIndexClient(workspace=WORKSPACE)
    print(f"模型: {client.model}")

    # 索引 Markdown 文件
    doc_id = client.index(SAMPLE_MD)
    print(f"\n文档索引完成! doc_id: {doc_id}")

    # ============================================================
    # Step 3: 查看文档元数据
    # ============================================================
    demo_step(3, "查看文档元数据")

    metadata = client.get_document(doc_id)
    metadata_obj = json.loads(metadata)
    print(f"\n{json.dumps(metadata_obj, indent=2, ensure_ascii=False)}")

    # ============================================================
    # Step 4: 获取文档树结构
    # ============================================================
    demo_step(4, "获取文档树结构索引")

    structure_json = client.get_document_structure(doc_id)
    structure = json.loads(structure_json)
    print(f"\n树结构节点数: {len(structure)}")
    print("\n树形视图:")
    print_tree(structure)

    print("\nJSON 结构（前500字符）:")
    structure_str = json.dumps(structure, indent=2, ensure_ascii=False)
    print(structure_str[:500] + "...")

    # ============================================================
    # Step 5: 检索页面内容
    # ============================================================
    demo_step(5, "检索指定行/页内容")

    # 对于 Markdown，用行号检索
    content_json = client.get_page_content(doc_id, "1-10")
    content = json.loads(content_json)
    print(f"\n检索行 1-10 的内容:")
    for item in content:
        print(f"  [行 {item['page']}] {item['content'][:80]}...")

    # ============================================================
    # Step 6: 检索特定章节内容
    # ============================================================
    demo_step(6, "检索特定章节内容")

    # 获取 API 接口相关的内容（第 42-60 行范围）
    content_json = client.get_page_content(doc_id, "42-60")
    content = json.loads(content_json)
    print(f"\nAPI 接口章节内容:")
    for item in content:
        text = item['content'].replace('\n', ' ')[:120]
        print(f"  [行 {item['page']}] {text}...")

    # ============================================================
    # 总结
    # ============================================================
    demo_step("总结", "PageIndex 工作原理回顾")
    print("""
    PageIndex 工作流程：
    1. 文档 → 提取层级树结构（类似智能目录）
    2. 每个节点包含标题、摘要、起止位置
    3. 查询时，LLM 在树结构中推理导航
    4. 定位到相关节点后，提取具体内容

    核心优势：
    - 不需要向量数据库
    - 不需要文本分块
    - 检索结果可追溯、可解释
    - 支持上下文感知检索

    输出文件位置:
    - 索引结构: /home/pyt/demo-cqh/workspace/
    """)


if __name__ == "__main__":
    main()
