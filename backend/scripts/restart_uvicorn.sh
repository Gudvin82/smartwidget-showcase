#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/widget/backend}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8002}"
LOG_FILE="${LOG_FILE:-/var/log/widget_uvicorn.log}"
PY_BIN="${PY_BIN:-$APP_DIR/venv/bin/python}"
PATTERN="uvicorn main:app --host ${HOST} --port ${PORT}"

echo "[restart] app_dir=${APP_DIR} host=${HOST} port=${PORT}"

if [[ ! -d "${APP_DIR}" ]]; then
  echo "[restart] ERROR: app dir not found: ${APP_DIR}" >&2
  exit 1
fi

# Prefer systemd unit when available to avoid double-run conflicts.
# Avoid pipelines with grep -q under pipefail (can produce false negatives via SIGPIPE).
if command -v systemctl >/dev/null 2>&1 && systemctl cat widget.service >/dev/null 2>&1; then
  echo "[restart] using systemd unit: widget.service"
  systemctl daemon-reload || true
  systemctl restart widget.service
  sleep 1
  systemctl --no-pager --full status widget.service | sed -n '1,10p'
  echo "[restart] ok (systemd)"
  exit 0
fi

if [[ ! -x "${PY_BIN}" ]]; then
  echo "[restart] ERROR: python not executable: ${PY_BIN}" >&2
  exit 1
fi

old_pids="$(pgrep -f "${PATTERN}" || true)"
if [[ -n "${old_pids}" ]]; then
  echo "[restart] stopping old pids: ${old_pids}"
  pkill -f "${PATTERN}" || true
  sleep 1
fi

cd "${APP_DIR}"
nohup "${PY_BIN}" -m uvicorn main:app --host "${HOST}" --port "${PORT}" > "${LOG_FILE}" 2>&1 &
sleep 1

new_pids="$(pgrep -f "${PATTERN}" || true)"
if [[ -z "${new_pids}" ]]; then
  echo "[restart] ERROR: uvicorn failed to start, tail log:" >&2
  tail -n 80 "${LOG_FILE}" || true
  exit 1
fi

echo "[restart] started pids: ${new_pids}"
echo "[restart] ok"
