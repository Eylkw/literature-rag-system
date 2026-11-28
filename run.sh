#!/bin/bash
# PageIndex Demo 启动脚本
# 用法: bash run.sh

echo "============================================"
echo "  PageIndex Demo — 无向量推理式 RAG 系统"
echo "============================================"
echo ""

# 激活虚拟环境
source /home/pyt/venv/bin/activate

# 加载环境变量
export $(grep -v '^#' /home/pyt/demo-cqh/.env | xargs)

# 运行 demo
cd /home/pyt/demo-cqh
python demo.py
