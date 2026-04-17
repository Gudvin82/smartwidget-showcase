#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8002}"
CHECKS=("${BASE_URL}/health" "${BASE_URL}/static/demo.html" "${BASE_URL}/static/admin.html" "${BASE_URL}/api/widget-config")
TIMEOUT="${TIMEOUT:-6}"
FAIL=0
MSG=""

append_fail() {
  local line="$1"
  FAIL=1
  if [[ -n "${MSG}" ]]; then
    MSG="${MSG}\n${line}"
  else
    MSG="${line}"
  fi
}

for url in "${CHECKS[@]}"; do
  code="$(curl -sS --max-time "${TIMEOUT}" -o /dev/null -w '%{http_code}' "${url}" || true)"
  if [[ "${code}" != "200" ]]; then
    append_fail "HTTP ${code} ${url}"
  fi
done

if ! systemctl is-active --quiet widget.service; then
  append_fail "widget.service is not active"
fi

if [[ "${FAIL}" -eq 0 ]]; then
  echo "[monitor] OK"
  exit 0
fi

echo "[monitor] FAIL"
printf '%b\n' "${MSG}"

TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}"
TELEGRAM_CHAT_ID="${TELEGRAM_CHAT_ID:-}"
if [[ -n "${TELEGRAM_BOT_TOKEN}" && -n "${TELEGRAM_CHAT_ID}" ]]; then
  text="🚨 SmartWidget monitor fail on $(hostname)\n$(printf '%b' "${MSG}")"
  curl -sS --max-time 10 -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
    -H "Content-Type: application/json" \
    -d "{\"chat_id\":\"${TELEGRAM_CHAT_ID}\",\"text\":\"${text//$'\n'/\\n}\"}" >/dev/null || true
fi

exit 1
