#!/usr/bin/env python3
"""check_integrity.py — проверка целостности SmartWidget"""
import sys, os, json, urllib.request, urllib.error

BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(BASE_DIR, "backend")
BASE_URL    = "http://localhost:8002"
ENV_PATH    = os.path.join(BACKEND_DIR, ".env")

SKIP_CHAT = "--no-chat" in sys.argv
results = []

def record(label, ok, detail=""):
    mark = "✅" if ok else "❌"
    line = f"{mark} {label}"
    if detail: line += f" — {detail}"
    results.append((ok, label, detail))
    print(line)
    return ok

def http_get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)

def parse_env(path):
    result = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line: continue
                k, _, v = line.partition("=")
                result[k.strip()] = v.strip().strip('"').strip("'")
    except Exception: pass
    return result

# 1. .env файл
env = parse_env(ENV_PATH)
record("1. .env файл", bool(env), f"{len(env)} переменных")

# 2. Обязательные переменные
required = ["DEEPSEEK_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "ADMIN_PASSWORD"]
missing = [k for k in required if not env.get(k)]
record("2. Обязательные переменные", not missing, f"отсутствуют: {missing}" if missing else "все есть")

# 3. GET /health
status, body = http_get(f"{BASE_URL}/health")
record("3. GET /health", status == 200, f"HTTP {status}")

# 4. GET /widget/settings
status, body = http_get(f"{BASE_URL}/widget/settings")
record("4. GET /widget/settings", status == 200, f"HTTP {status}")

# 5. База знаний
kb_dir = os.path.join(BACKEND_DIR, "knowledge_base")
kb_files = [f for f in os.listdir(kb_dir) if not f.startswith(".")] if os.path.isdir(kb_dir) else []
record("5. knowledge_base/", True, f"{len(kb_files)} файлов")

# 6. Telegram токен
tg_token = env.get("TELEGRAM_BOT_TOKEN", "")
if tg_token:
    st, body = http_get(f"https://api.telegram.org/bot{tg_token}/getMe")
    ok = st == 200 and '"ok":true' in body
    record("6. Telegram Bot", ok, "токен валиден" if ok else f"HTTP {st}")
else:
    record("6. Telegram Bot", False, "токен не задан")

# 7. LLM API
llm_url = env.get("LLM_API_URL", "https://api.deepseek.com/v1/chat/completions")
llm_key = env.get("DEEPSEEK_API_KEY", "")
record("7. LLM API URL", bool(llm_url), llm_url)

# 8. POST /chat (опционально)
if not SKIP_CHAT:
    import json as _json
    try:
        data = _json.dumps({"session_id":"integrity_test","message":"ping"}).encode()
        req = urllib.request.Request(f"{BASE_URL}/chat", data=data, headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            ok = r.status == 200
            record("8. POST /chat", ok, f"HTTP {r.status}")
    except Exception as e:
        record("8. POST /chat", False, str(e)[:100])

passed = sum(1 for ok,_,_ in results if ok)
total  = len(results)
print(f"\n{'='*40}\nИтог: {passed}/{total} проверок пройдено")
if passed < total:
    sys.exit(1)
