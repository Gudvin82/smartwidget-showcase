#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${1:-/var/www/widget/backend}"
MODE="${2:-universal}"
ORIGINS="${3:-}"
ENV_FILE="$APP_DIR/.env"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[cors] env not found: $ENV_FILE" >&2
  exit 1
fi

if [[ "$MODE" == "universal" ]]; then
  VALUE="*"
elif [[ "$MODE" == "strict" ]]; then
  if [[ -z "$ORIGINS" ]]; then
    echo "[cors] strict mode requires origins list as 3rd arg" >&2
    echo "[cors] example: $0 /var/www/widget/backend strict https://a.com,https://b.com" >&2
    exit 1
  fi
  VALUE="$ORIGINS"
else
  echo "[cors] mode must be universal|strict" >&2
  exit 1
fi

TS="$(date +%Y%m%d_%H%M%S)"
BACKUP="/var/backups/smartwidget/backend_env_before_cors_${TS}.env"
mkdir -p /var/backups/smartwidget
cp "$ENV_FILE" "$BACKUP"

if grep -q '^CORS_ALLOW_ORIGINS=' "$ENV_FILE"; then
  sed -i "s|^CORS_ALLOW_ORIGINS=.*|CORS_ALLOW_ORIGINS=${VALUE}|" "$ENV_FILE"
else
  printf '\nCORS_ALLOW_ORIGINS=%s\n' "$VALUE" >> "$ENV_FILE"
fi

echo "[cors] backup=$BACKUP"
grep -n '^CORS_ALLOW_ORIGINS=' "$ENV_FILE"
echo "[cors] done"
