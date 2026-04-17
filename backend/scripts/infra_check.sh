#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8002}"
SINCE="${SINCE:-60 min ago}"

echo "[infra] widget.service"
systemctl is-active widget.service
systemctl --no-pager status widget.service | sed -n '1,16p'

echo
echo "[infra] caddy.service"
systemctl is-active caddy.service
systemctl --no-pager status caddy.service | sed -n '1,16p'

echo
echo "[infra] http checks"
for p in /health /static/demo.html /static/admin.html /static/widget.js /api/widget-config; do
  code="$(curl -sS -o /dev/null -w '%{http_code}' "${BASE_URL}${p}" || true)"
  echo "${p} -> ${code}"
done

echo
echo "[infra] widget recent critical errors (${SINCE})"
journalctl -u widget.service --since "${SINCE}" --no-pager \
  | egrep -i "traceback|exception|address already in use|cleanup error|no such column|critical|error" || true

echo
echo "[infra] caddy recent errors (${SINCE})"
journalctl -u caddy --since "${SINCE}" --no-pager \
  | egrep -i "acme|dns|obtain|certificate|challenge failed|nxdomain|error" || true

echo
echo "[infra] done"
