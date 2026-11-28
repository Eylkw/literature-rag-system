#!/usr/bin/env bash
set -euo pipefail

BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:3201}"
FRONTEND_URL="${FRONTEND_URL:-http://127.0.0.1:3200}"

curl -fsS "$BACKEND_URL/api/health" >/dev/null
curl -fsS "$BACKEND_URL/api/me" >/dev/null
curl -fsS "$FRONTEND_URL/" >/dev/null

echo "PageIndex healthcheck OK"
