#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ ! -x .venv/bin/python ]]; then
 echo "Установите зависимости по инструкции README.md";exit 1
fi
if [[ ! -f frontend/dist/index.html || "${1:-}" = --build ]]; then
 npm --prefix frontend run build
fi
exec .venv/bin/python -m uvicorn realty.main:app --host 127.0.0.1 --port 8877 --no-access-log
