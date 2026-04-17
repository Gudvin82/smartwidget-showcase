#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/widget/backend}"
OUT_ROOT="${OUT_ROOT:-/var/backups/smartwidget_daily}"
KEEP_DAYS="${KEEP_DAYS:-14}"

ts="$(date +%Y%m%d_%H%M%S)"
dst="${OUT_ROOT}/${ts}"

mkdir -p "${dst}"

echo "[backup] creating: ${dst}"
cp -a "${APP_DIR}/data" "${dst}/data"
cp -a "${APP_DIR}/static" "${dst}/static"
cp -a /etc/systemd/system/widget.service "${dst}/widget.service"
cp -a /etc/caddy/Caddyfile "${dst}/Caddyfile"

if command -v md5sum >/dev/null 2>&1; then
  (cd "${APP_DIR}/static" && md5sum admin.html demo.html widget.js widget.css > "${dst}/static_md5.txt")
fi

echo "[backup] pruning backups older than ${KEEP_DAYS} days"
find "${OUT_ROOT}" -mindepth 1 -maxdepth 1 -type d -mtime +"${KEEP_DAYS}" -print -exec rm -rf {} +

echo "[backup] done: ${dst}"
