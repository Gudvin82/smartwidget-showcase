#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8002}"
APP_DIR="${APP_DIR:-/var/www/widget/backend}"
SMOKE="${SMOKE:-$APP_DIR/scripts/smoke_e2e.sh}"
SINCE="${SINCE:-15 min ago}"

echo "[post-deploy] base_url=${BASE_URL}"
echo "[post-deploy] app_dir=${APP_DIR}"

fail() {
  echo "[post-deploy] FAIL: $*" >&2
  exit 1
}

check_http_200() {
  local url="$1"
  local code
  code="$(curl -sS -o /dev/null -w '%{http_code}' "$url" || true)"
  [[ "$code" == "200" ]] || fail "GET ${url} returned ${code}"
  echo "[post-deploy] OK ${url} -> 200"
}

check_http_200 "${BASE_URL}/health"
check_http_200 "${BASE_URL}/static/demo.html"
check_http_200 "${BASE_URL}/static/admin.html"
check_http_200 "${BASE_URL}/static/widget.js"
check_http_200 "${BASE_URL}/api/widget-config"

if [[ -x "${SMOKE}" ]]; then
  echo "[post-deploy] running smoke: ${SMOKE}"
  (cd "${APP_DIR}" && "${SMOKE}") || fail "smoke_e2e failed"
else
  fail "smoke script is missing or not executable: ${SMOKE}"
fi

echo "[post-deploy] checking recent service errors (since ${SINCE})"
if journalctl -u widget.service --since "${SINCE}" --no-pager \
  | egrep -i "traceback|exception|address already in use|cleanup error|no such column|critical" >/tmp/widget_recent_errors.txt; then
  echo "[post-deploy] recent errors found:"
  cat /tmp/widget_recent_errors.txt
  fail "widget.service has recent errors"
fi

echo "[post-deploy] OK"
