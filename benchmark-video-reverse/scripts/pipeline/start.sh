#!/bin/bash
# 启动对标视频逆向工作台（后端 + 网页）
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-python3}
if [ ! -x "$PY" ]; then PY=$(command -v python3); fi
echo "后端启动中：http://127.0.0.1:8777"
exec "$PY" server/app.py --port 8777
