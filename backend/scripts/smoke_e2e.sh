#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8002}"
LOGIN="${ADMIN_LOGIN:-admin}"
PASSWORD="${ADMIN_PASSWORD:-admin123}"
TMP_DIR="${TMP_DIR:-/tmp/smartwidget_smoke}"
mkdir -p "${TMP_DIR}"

echo "[smoke] base_url=${BASE_URL}"

fail() {
  echo "[smoke] FAIL: $*" >&2
  exit 1
}

json_get() {
  local path="$1"
  local out="$2"
  curl -fsS "${BASE_URL}${path}" -H "X-Admin-Token: ${TOKEN}" > "${out}" || fail "GET ${path}"
}

json_post() {
  local path="$1"
  local body="$2"
  local out="$3"
  curl -fsS -X POST "${BASE_URL}${path}" \
    -H "Content-Type: application/json" \
    -H "X-Admin-Token: ${TOKEN}" \
    -d "${body}" > "${out}" || fail "POST ${path}"
}

# 1) Health + static pages
curl -fsS "${BASE_URL}/health" > "${TMP_DIR}/health.json" || fail "health"
curl -fsSI "${BASE_URL}/static/demo.html" >/dev/null || fail "demo.html"
curl -fsSI "${BASE_URL}/static/admin.html" >/dev/null || fail "admin.html"

# 2) Login
LOGIN_PAYLOAD="$(python3 - <<PY
import json
print(json.dumps({"login": ${LOGIN@Q}, "password": ${PASSWORD@Q}}))
PY
)"
LOGIN_RESP="$(curl -fsS -X POST "${BASE_URL}/admin/login" -H "Content-Type: application/json" -d "${LOGIN_PAYLOAD}")" || fail "admin login"
TOKEN="$(python3 - <<PY
import json
import sys
try:
    obj=json.loads(${LOGIN_RESP@Q})
    print(obj.get("token",""))
except Exception:
    print("")
PY
)"
[[ -n "${TOKEN}" ]] || fail "token not found in login response"

# 3) Analytics summary endpoint
json_get "/analytics/summary?from_date=2026-04-01&to_date=2026-04-09&days=9&operator=all" "${TMP_DIR}/analytics.json"
grep -q '"funnel_v2"' "${TMP_DIR}/analytics.json" || fail "funnel_v2 missing"
grep -q '"filters"' "${TMP_DIR}/analytics.json" || fail "filters missing"

# 4) Audit log endpoint
json_get "/api/audit-log?limit=5" "${TMP_DIR}/audit.json"
grep -q '"log"' "${TMP_DIR}/audit.json" || fail "audit log payload invalid"

# 5) Avatar provider flows
json_post "/admin/avatar/provider/test" '{}' "${TMP_DIR}/avatar_test.json"
json_post "/admin/avatar/provider/render" '{"text":"Smoke test"}' "${TMP_DIR}/avatar_render.json"
grep -q '"ok":true' "${TMP_DIR}/avatar_render.json" || fail "avatar render failed"

# 6) Async status endpoint
json_post "/admin/avatar/provider/status" '{"job_id":"any"}' "${TMP_DIR}/avatar_status.json"
grep -q '"ok":true' "${TMP_DIR}/avatar_status.json" || fail "avatar status failed"

echo "[smoke] OK"
echo "[smoke] artifacts in ${TMP_DIR}"
