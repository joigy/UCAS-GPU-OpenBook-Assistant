#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
if [[ -x "$PWD/.venv/bin/python" ]]; then
  PY="$PWD/.venv/bin/python"
elif command -v python3.12 >/dev/null; then
  PY=python3.12
else
  PY=python3
fi
if ! "$PY" -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  echo "请先安装 Python 3.12，安装步骤见 README.md。"
  exit 1
fi
PORT="${GPU_EXAM_PORT:-18765}"
if [[ "$PORT" != <1024-65535> ]]; then echo "本机端口无效。";exit 1;fi
if /usr/bin/curl --noproxy '*' -fsS -m 2 "http://127.0.0.1:$PORT/api/health" 2>/dev/null | /usr/bin/grep -q '"service":"gpu-exam-rag"'; then
  /usr/bin/open "http://127.0.0.1:$PORT/"
  exit 0
fi
exec "$PY" -B server.py --open --port "$PORT"
