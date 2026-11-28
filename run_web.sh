#!/bin/bash
set -e

echo "============================================"
echo "  PageIndex Web Demo"
echo "  URL: http://0.0.0.0:5000"
echo "============================================"
echo ""

source /home/pyt/venv/bin/activate
cd /home/pyt/demo-cqh
python app.py
