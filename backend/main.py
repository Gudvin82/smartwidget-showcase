from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import os


def _load_env_file() -> None:
    """Load backend/.env into process env before importing routers."""
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    try:
        with open(env_path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except Exception:
        pass


_load_env_file()

from routers import chat
from routers import webhook
from routers import leads
from routers import health
from routers import admin

__version__ = "2.2.0"

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
import time, collections


def _parse_origins(raw_value: str) -> list[str]:
    raw = (raw_value or "").strip()
    if not raw or raw == "*":
        return ["*"]
    origins = [v.strip() for v in raw.split(",") if v.strip()]
    return origins or ["*"]


ENABLE_API_DOCS = os.getenv("ENABLE_API_DOCS", "0").lower() in {"1", "true", "yes", "on"}
CORS_ALLOW_ORIGINS = _parse_origins(os.getenv("CORS_ALLOW_ORIGINS", "*"))

# === RATE LIMITER ===
_rate_store = collections.defaultdict(list)
_rate_req_count = [0]
RATE_LIMITS = {
    "/lead": (5, 60),       # 5 заявок в минуту
    "/callback": (5, 60),   # 5 звонков в минуту
    # /chat rate-limited by session_id inside chat router
}

class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Периодически чистим устаревшие записи (ключи без активности >1ч)
        _rate_req_count[0] += 1
        if _rate_req_count[0] % 500 == 0:
            _now = time.time()
            stale = [k for k, ts in list(_rate_store.items()) if not ts or _now - ts[-1] > 3600]
            for k in stale:
                _rate_store.pop(k, None)
        path = request.url.path
        for route, (limit, window) in RATE_LIMITS.items():
            if path.startswith(route):
                ip = request.headers.get('X-Forwarded-For', '').split(',')[0].strip() or (request.client.host if request.client else 'unknown')
                if ip in ("127.0.0.1", "::1"):
                    break
                key = f"{ip}:{route}"
                now = time.time()
                _rate_store[key] = [t for t in _rate_store[key] if now - t < window]
                if len(_rate_store[key]) >= limit:
                    return JSONResponse(
                        {"detail": "Слишком много запросов. Попробуйте через минуту."},
                        status_code=429
                    )
                _rate_store[key].append(now)
                break
        return await call_next(request)

class NoCacheStaticMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/"):
            if path.endswith(".html"):
                # HTML не кэшируем — всегда свежий
                response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            elif path.endswith((".js", ".css")):
                # JS/CSS кэшируем на 1 час — версионирование через ?v=
                response.headers["Cache-Control"] = "public, max-age=3600"
        return response

app = FastAPI(
    title="SmartWidget",
    docs_url="/docs" if ENABLE_API_DOCS else None,
    redoc_url="/redoc" if ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
)
app.add_middleware(NoCacheStaticMiddleware)
app.add_middleware(RateLimitMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=False,  # credentials=True несовместимо с allow_origins=*
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
# /data НЕ монтируем публично — только через защищённые роуты
# Аватары отдаём через отдельный безопасный эндпоинт (см. admin.py /data/widget_media/)
app.include_router(chat.router)
app.include_router(webhook.router)
app.include_router(leads.router)
app.include_router(health.router)
app.include_router(admin.router)

@app.on_event("startup")
def _startup():
    from routers.chat import _cleanup_sessions
    from services.db import cleanup_old_dialogs, init_users, assign_sequential_ids, assign_dialog_numbers
    _cleanup_sessions()
    cleanup_old_dialogs()
    init_users()
    assign_sequential_ids()
    assign_dialog_numbers()

@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self' data: blob: https:; "
        "img-src 'self' data: blob: https:; "
        "media-src 'self' data: blob: https:; "
        "connect-src 'self' https:; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
    )
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# SLA background scheduler (every 5 minutes)
import threading as _threading
def _sla_scheduler():
    import time as _time
    while True:
        _time.sleep(300)
        try:
            from routers.admin import _sla_check_task
            _sla_check_task()
        except Exception as _e:
            print(f"[SLA scheduler] {_e}")
_sla_thread = _threading.Thread(target=_sla_scheduler, daemon=True)
_sla_thread.start()

# AI titles background task (every 10 min)
def _ai_titles_scheduler():
    import time as _time
    _time.sleep(60)  # wait for startup
    while True:
        try:
            from routers.admin import _generate_ai_titles_task
            _generate_ai_titles_task()
        except Exception as _e:
            print(f"[AI titles] {_e}")
        _time.sleep(600)
_ai_thread = _threading.Thread(target=_ai_titles_scheduler, daemon=True)
_ai_thread.start()

@app.get("/")
def root():
    return {"status": "ok", "version": __version__}
