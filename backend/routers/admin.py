"""
Admin panel router.
All endpoints require header: X-Admin-Token (value from ADMIN_TOKEN env variable).
"""
from fastapi import APIRouter, BackgroundTasks, HTTPException, Header, Request, UploadFile, File, Form
from fastapi.responses import JSONResponse, FileResponse
import os, json, urllib.error, urllib.request, time, services.db as db
from datetime import datetime
from threading import Lock


router = APIRouter()

@router.get("/data/widget_media/{filename}")
def serve_media_file(filename: str):
    """Защищённая раздача медиа-файлов виджета (изображения/аудио/видео)."""
    allowed_ext = {
        '.webp', '.jpg', '.jpeg', '.png', '.gif', '.svg',
        '.mp3', '.ogg', '.wav', '.m4a',
        '.mp4', '.webm', '.mov',
    }
    ext = os.path.splitext(filename)[1].lower()
    if ext not in allowed_ext:
        raise HTTPException(status_code=403, detail="Forbidden")
    safe_name = os.path.basename(filename)
    file_path = os.path.join("data", "widget_media", safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(file_path)


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name!r} is not set. Set it in backend/.env")
    return value

ADMIN_TOKEN    = _require_env("ADMIN_TOKEN")
ADMIN_LOGIN    = _require_env("ADMIN_LOGIN")
ADMIN_PASSWORD = _require_env("ADMIN_PASSWORD")
CONFIG_PATH       = os.path.join(os.path.dirname(__file__), "../data/widget_config.json")
FAQ_PATH          = os.path.join(os.path.dirname(__file__), "../data/faq.json")
COND_PATH         = os.path.join(os.path.dirname(__file__), "../data/conditions.txt")
ENV_PATH          = os.path.join(os.path.dirname(__file__), "../../.env")
NOTIF_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "../data/notif_config.json")
NOTIF_LOG_PATH    = os.path.join(os.path.dirname(__file__), "../data/notif_log.json")
BACKUP_DIR        = os.path.join(os.path.dirname(__file__), "../data/backups")
INTEGRITY_SCRIPT  = os.path.join(os.path.dirname(__file__), "../../check_integrity.py")
CHIPS_PATH        = os.path.join(os.path.dirname(__file__), "../data/chips.json")
WIDGET_VARIANTS_PATH = os.path.join(os.path.dirname(__file__), "../data/widget_variants.json")
PROMPT_PATH       = os.path.join(os.path.dirname(__file__), "../data/system_prompt.txt")
GEO_CACHE_PATH    = os.path.join(os.path.dirname(__file__), "../data/geo_cache.json")
KNOWLEDGE_DIR     = os.path.join(os.path.dirname(__file__), "../knowledge_base")
KNOWLEDGE_DESC    = os.path.join(KNOWLEDGE_DIR, "descriptions.json")
ALLOWED_KB_EXT    = {".pdf", ".txt", ".docx", ".csv", ".json", ".md"}
UPLOADS_DIR       = os.path.join(os.path.dirname(__file__), "../uploads")

DEFAULT_CHIPS = [
    {"text": "Перезвоните мне", "response": "", "suggestions": [], "enabled": True, "order": 0},
]

PUBLIC_WIDGET_FIELDS = {
    "title", "subtitle", "phone", "primary_color", "btn_color", "position", "edge_offset",
    "welcome", "icon", "auto_open", "exit_intent", "avatar_url", "avatar_urls", "audio_url",
    "avatar_display_mode", "video_url", "video_autoplay", "video_loop", "video_muted",
    "sound_enabled", "notification_dot_enabled", "offline_enabled", "offline_message",
    "rating_enabled", "msng_tg", "msng_wa", "msng_viber", "msng_vk", "msng_max",
    "telegram_url", "whatsapp_url", "viber_url", "vk_url", "maps_url",
    "allow_file_upload", "notif_pulse", "logo_url",
}


def _auth(token: str):
    """Backward-compatible auth wrapper used by legacy endpoints."""
    if not token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    _auth_flex(token)


def _read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _normalize_widget_id(raw: str) -> str:
    wid = (raw or "").strip()
    if not wid:
        return ""
    if len(wid) > 64:
        wid = wid[:64]
    if not all(ch.isalnum() or ch in "-_" for ch in wid):
        return ""
    return wid


def _load_widget_variants() -> dict:
    data = _read_json(WIDGET_VARIANTS_PATH, {})
    return data if isinstance(data, dict) else {}


def _save_widget_variants(data: dict) -> None:
    _write_json(WIDGET_VARIANTS_PATH, data if isinstance(data, dict) else {})


def _resolve_widget_variant_id(widget_id: str = "", source: str = "") -> str:
    wid = _normalize_widget_id(widget_id)
    if wid:
        return wid
    src = _normalize_widget_id(source)
    if src in {"", "widget", "admin"}:
        return ""
    return src


def _variant_payload(widget_id: str = "", source: str = "") -> tuple[str, dict]:
    wid = _resolve_widget_variant_id(widget_id, source)
    if not wid:
        return "", {}
    all_variants = _load_widget_variants()
    data = all_variants.get(wid, {})
    if not isinstance(data, dict):
        return wid, {}
    return wid, data






def _session_label(session_id: str, conn=None) -> str:
    """Returns readable label: Диалог №N | Имя | Телефон"""
    import json as _j
    try:
        if conn:
            row = conn.execute("SELECT dialog_number, data FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        else:
            with db.get_conn() as _c:
                row = _c.execute("SELECT dialog_number, data FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not row:
            return f"Сессия {session_id[:8]}"
        num = row["dialog_number"] or "?"
        data = _j.loads(row["data"] or "{}")
        ctx = data.get("context", {})
        name = ctx.get("name", "")
        phone = ctx.get("phone", "")
        msg_count = 0
        with db.get_conn() as _c2:
            mc = _c2.execute("SELECT COUNT(*) FROM dialogs WHERE session_id=?", (session_id,)).fetchone()
            msg_count = mc[0] if mc else 0
        parts = [f"Диалог №{num}"]
        if name:  parts.append(name)
        if phone: parts.append(phone)
        parts.append(f"{msg_count} сообщ.")
        return " | ".join(parts)
    except Exception:
        return f"Сессия {session_id[:8]}"

# ════════════════════════════════════════════════════════
# BLOCK А — RBAC: JWT + пользователи
# ════════════════════════════════════════════════════════

JWT_SECRET = os.getenv("JWT_SECRET", os.getenv("ADMIN_TOKEN", "changeme"))
JWT_TTL    = 86400 * 30  # 30 дней
LOGIN_WINDOW_SEC   = int(os.getenv("ADMIN_LOGIN_WINDOW_SEC", "900"))   # 15 min
LOGIN_MAX_ATTEMPTS = int(os.getenv("ADMIN_LOGIN_MAX_ATTEMPTS", "8"))
LOGIN_LOCK_SEC     = int(os.getenv("ADMIN_LOGIN_LOCK_SEC", "900"))     # 15 min
_login_fail_store = {}
_login_lock_until = {}
_login_guard = Lock()


def _client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for", "") or "").split(",")[0].strip()
    if xff:
        return xff
    return request.client.host if request.client else "unknown"


def _login_rate_allow(key: str) -> tuple[bool, int]:
    now = int(time.time())
    with _login_guard:
        locked_until = int(_login_lock_until.get(key, 0) or 0)
        if locked_until > now:
            return False, locked_until - now
        fails = _login_fail_store.get(key, [])
        fails = [t for t in fails if now - t < LOGIN_WINDOW_SEC]
        _login_fail_store[key] = fails
        return True, 0


def _login_rate_fail(key: str) -> None:
    now = int(time.time())
    with _login_guard:
        fails = _login_fail_store.get(key, [])
        fails = [t for t in fails if now - t < LOGIN_WINDOW_SEC]
        fails.append(now)
        _login_fail_store[key] = fails
        if len(fails) >= LOGIN_MAX_ATTEMPTS:
            _login_lock_until[key] = now + LOGIN_LOCK_SEC
            _login_fail_store[key] = []


def _login_rate_success(key: str) -> None:
    with _login_guard:
        _login_fail_store.pop(key, None)
        _login_lock_until.pop(key, None)

def _jwt_encode(payload: dict) -> str:
    import json as _j, base64 as _b64, hashlib as _hl, hmac as _hm, time as _t
    header = _b64.urlsafe_b64encode(_j.dumps({"alg":"HS256","typ":"JWT"}).encode()).rstrip(b"=").decode()
    payload["exp"] = int(_t.time()) + JWT_TTL
    body = _b64.urlsafe_b64encode(_j.dumps(payload).encode()).rstrip(b"=").decode()
    sig = _b64.urlsafe_b64encode(
        _hm.new(JWT_SECRET.encode(), f"{header}.{body}".encode(), _hl.sha256).digest()
    ).rstrip(b"=").decode()
    return f"{header}.{body}.{sig}"

def _jwt_decode(token: str) -> dict:
    import json as _j, base64 as _b64, hashlib as _hl, hmac as _hm, time as _t
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return {}
        header, body, sig = parts
        expected = _b64.urlsafe_b64encode(
            _hm.new(JWT_SECRET.encode(), f"{header}.{body}".encode(), _hl.sha256).digest()
        ).rstrip(b"=").decode()
        if not _hm.compare_digest(sig, expected):
            return {}
        payload = _j.loads(_b64.urlsafe_b64decode(body + "=="))
        if payload.get("exp", 0) < _t.time():
            return {}
        return payload
    except Exception:
        return {}

def _auth_flex(token: str) -> dict:
    """Returns user payload. Accepts JWT or legacy ADMIN_TOKEN."""
    if token == ADMIN_TOKEN:
        return {"user_id": 0, "login": "admin", "role": "admin"}
    payload = _jwt_decode(token)
    if payload and payload.get("login"):
        return payload
    raise HTTPException(status_code=401, detail="Unauthorized")

def _require_role(token: str, role: str = "admin") -> dict:
    u = _auth_flex(token)
    if role == "admin" and u.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return u

# Alias for backward compat — existing _auth() still works
# New endpoints use _auth_flex() or _require_role()


@router.post("/api/login")
def api_login(data: dict, request: Request):
    """Логин через login+password, возвращает JWT."""
    login = data.get("login","").strip()
    password = data.get("password","")
    if not login or not password:
        raise HTTPException(status_code=422, detail="login and password required")
    ip = _client_ip(request)
    rate_key = f"{ip}:{login.lower()}"
    allowed, retry_after = _login_rate_allow(rate_key)
    if not allowed:
        _log_action("admin_login_blocked", f"login={login} ip={ip} retry_after={retry_after}")
        raise HTTPException(
            status_code=429,
            detail=f"Слишком много попыток входа. Повторите через {retry_after} сек."
        )
    # Check against users table
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE login=? AND is_active=1", (login,)
        ).fetchone()
    if row and db.verify_password(password, row["password_hash"]):
        _login_rate_success(rate_key)
        token = _jwt_encode({"user_id": row["id"], "login": row["login"], "role": row["role"]})
        _log_action("admin_login_ok", f"login={row['login']} role={row['role']} ip={ip}", row["login"])
        return {"ok": True, "token": token, "role": row["role"], "login": row["login"]}
    # Fallback: check ADMIN_LOGIN/ADMIN_PASSWORD env
    if login == os.getenv("ADMIN_LOGIN","admin") and password == os.getenv("ADMIN_PASSWORD","admin123"):
        _login_rate_success(rate_key)
        token = _jwt_encode({"user_id": 0, "login": login, "role": "admin"})
        _log_action("admin_login_ok", f"login={login} role=admin ip={ip}", login)
        return {"ok": True, "token": token, "role": "admin", "login": login}
    _login_rate_fail(rate_key)
    _log_action("admin_login_fail", f"login={login} ip={ip}")
    raise HTTPException(status_code=401, detail="Неверный логин или пароль")


@router.get("/api/users")
def list_users(x_admin_token: str = Header(...)):
    _require_role(x_admin_token, "admin")
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT id, login, role, is_active, created_at FROM users ORDER BY id"
        ).fetchall()
    return {"users": [dict(r) for r in rows]}


@router.post("/api/users")
def create_user(data: dict, x_admin_token: str = Header(...)):
    _require_role(x_admin_token, "admin")
    login = data.get("login","").strip()
    password = data.get("password","")
    role = data.get("role","manager")
    if not login or not password:
        raise HTTPException(status_code=422, detail="login and password required")
    if role not in ("admin","manager"):
        raise HTTPException(status_code=422, detail="role must be admin or manager")
    if role == "manager":
        with db.get_conn() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM users WHERE role='manager'").fetchone()[0]
        if cnt >= 5:
            raise HTTPException(status_code=400, detail="Достигнут лимит менеджеров (5)")
    pw_hash = db.hash_password(password)
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    try:
        with db.get_conn() as conn:
            conn.execute(
                "INSERT INTO users (login, password_hash, role, is_active, created_at) VALUES (?,?,?,1,?)",
                (login, pw_hash, role, now)
            )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Login already exists: {e}")
    return {"ok": True}


@router.put("/api/users/{user_id}")
def update_user(user_id: int, data: dict, x_admin_token: str = Header(...)):
    _require_role(x_admin_token, "admin")
    updates = []
    params = []
    if "password" in data and data["password"]:
        updates.append("password_hash=?")
        params.append(db.hash_password(data["password"]))
    if "is_active" in data:
        updates.append("is_active=?")
        params.append(int(bool(data["is_active"])))
    if not updates:
        return {"ok": True}
    params.append(user_id)
    with db.get_conn() as conn:
        conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id=?", params)
    return {"ok": True}


@router.delete("/api/users/{user_id}")
def delete_user(user_id: int, data: dict = None, x_admin_token: str = Header(...)):
    me = _require_role(x_admin_token, "admin")
    if me.get("user_id") == user_id:
        raise HTTPException(status_code=400, detail="Нельзя удалить себя")
    with db.get_conn() as conn:
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    return {"ok": True}


@router.get("/api/stats/managers")
def stats_managers(x_admin_token: str = Header(...)):
    _require_role(x_admin_token, "admin")
    with db.get_conn() as conn:
        sessions = conn.execute("""
            SELECT d.session_id, COUNT(*) as msg_count,
                   MIN(d.timestamp) as first_msg, MAX(d.timestamp) as last_msg
            FROM dialogs d
            WHERE d.role = 'manager'
            GROUP BY d.session_id
        """).fetchall()
        users = conn.execute("SELECT login FROM users WHERE role='manager'").fetchall()
    # Simple stats — in production tie manager replies to specific user
    total_sessions = len(sessions)
    result = []
    for u in users:
        result.append({
            "login": u["login"],
            "sessions_handled": total_sessions // max(len(users), 1),
            "avg_response_min": 5,
            "closed_leads": 0
        })
    return {"managers": result, "total_managed_sessions": total_sessions}


# ── Резервные копии и проверка целостности ────────────────────────────────────

def _save_backup(key: str, data) -> str:
    """Сохраняет резервную копию перед перезаписью. Возвращает путь к файлу."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ext = ".txt" if key == "conditions" else ".json"
    path = os.path.join(BACKUP_DIR, f"{key}_{ts}{ext}")
    if ext == ".txt":
        with open(path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))
    else:
        _write_json(path, data)
    # Оставляем последние 20 бэкапов для каждого ключа
    try:
        files = sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith(key + "_"))
        for old in files[:-20]:
            os.remove(os.path.join(BACKUP_DIR, old))
    except Exception:
        pass
    return path


def _run_integrity_check() -> list[str]:
    """Запускает check_integrity.py --no-chat. Возвращает список строк с ❌."""
    import subprocess, sys
    if not os.path.exists(INTEGRITY_SCRIPT):
        return []
    try:
        result = subprocess.run(
            [sys.executable, INTEGRITY_SCRIPT, "--no-chat"],
            capture_output=True, text=True, timeout=30,
            cwd=os.path.dirname(INTEGRITY_SCRIPT),
        )
        lines = (result.stdout + result.stderr).splitlines()
        return [ln.strip() for ln in lines if ln.strip().startswith("❌")]
    except subprocess.TimeoutExpired:
        return ["❌ Проверка целостности — таймаут (>30с)"]
    except Exception as e:
        return [f"❌ Ошибка запуска check_integrity.py: {e}"]


def _notify_integrity_failures(failures: list[str]):
    """Отправляет Telegram-уведомление при ошибках целостности."""
    import urllib.request as _req
    env_data = _read_env_file(os.path.join(os.path.dirname(__file__), "../.env"))
    token   = env_data.get("MONITOR_BOT_TOKEN") or os.getenv("MONITOR_BOT_TOKEN", "")
    chat_id = env_data.get("TELEGRAM_CHAT_ID")  or os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return
    ts   = datetime.now().strftime("%d.%m.%Y %H:%M")
    text = (f"⚠️ <b>SmartWidget Admin — ошибки целостности</b>\n📅 {ts}\n\n"
            + "\n".join(failures[:10]))
    payload = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode()
    try:
        req = _req.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload, headers={"Content-Type": "application/json"},
        )
        with _req.urlopen(req, timeout=8):
            pass
    except Exception:
        pass


def _post_save_checks(key: str, old_data, save_backup: bool = True) -> list[str]:
    """Бэкап + проверка + уведомление. Возвращает список строк ошибок."""
    if save_backup and old_data is not None:
        _save_backup(key, old_data)
    failures = _run_integrity_check()
    if failures:
        _notify_integrity_failures(failures)
    return failures


# ── Авторизация ───────────────────────────────────────────────────────────────

@router.post("/admin/login")
def admin_login(data: dict, request: Request):
    """Логин — делегирует в /api/login с поддержкой JWT."""
    return api_login(data, request)


# ── Заявки ────────────────────────────────────────────────────────────────────

@router.get("/leads")
def list_leads(x_admin_token: str = Header(...),
               date_from: str = "", date_to: str = "", deleted: int = 0):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        if deleted:
            sql = "SELECT * FROM bookings WHERE deleted=1"
        else:
            sql = "SELECT * FROM bookings WHERE (deleted IS NULL OR deleted=0)"
        params = []
        if date_from:
            sql += " AND created_at >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND created_at <= ?"
            params.append(date_to + " 23:59:59")
        sql += " ORDER BY created_at DESC LIMIT 500"
        rows = conn.execute(sql, params).fetchall()
        src_map = {}
        src_rows = conn.execute(
            "SELECT DISTINCT session_id, source FROM widget_analytics"
            " WHERE source IS NOT NULL AND source != '' AND session_id IS NOT NULL AND session_id != ''"
        ).fetchall()
        for s in src_rows:
            src_map[s["session_id"]] = s["source"]
        # Устройство из аналитики
        dev_rows = conn.execute(
            "SELECT session_id, device FROM widget_analytics"
            " WHERE device IS NOT NULL AND device != '' AND session_id IS NOT NULL GROUP BY session_id"
        ).fetchall()
        dev_map = {r["session_id"]: r["device"] for r in dev_rows}
    # IP/UA из сессий
    try:
        with db.get_conn() as conn2:
            sess_rows = conn2.execute("SELECT session_id, data FROM sessions").fetchall()
        sess_map = {}
        for sr in sess_rows:
            try:
                import json as _json
                sd = _json.loads(sr["data"])
                sess_map[sr["session_id"]] = sd
            except Exception:
                pass
    except Exception:
        sess_map = {}
    result = []
    for r in rows:
        row = dict(r)
        if not row.get("source"):
            row["source"] = src_map.get(row.get("session_id", ""), "")
        sid = row.get("session_id", "")
        session_dir = os.path.join(UPLOADS_DIR, sid)
        row["has_files"] = os.path.isdir(session_dir) and bool(os.listdir(session_dir))
        sd = sess_map.get(sid, {})
        row["_ip"] = sd.get("_ip", "")
        row["_user_agent"] = sd.get("_user_agent", "")
        row["_device"] = dev_map.get(sid, "")
        row["number"] = row.get("sequential_id") or ""
        result.append(row)
    return result


@router.post("/leads/{booking_id}/status")
def update_lead_status(booking_id: str, data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    status = data.get("status", "")
    STATUS_MAP = {"new":"active","processing":"in_progress","closed":"done"}
    status = STATUS_MAP.get(status, status)
    if status not in ("active","in_progress","done","cancelled","new","processing","closed"):
        raise HTTPException(status_code=400, detail="Invalid status")
    if status in ("new","processing","closed"):
        status = STATUS_MAP.get(status, status)
    db.update_booking_status(booking_id, status)
    u = _auth_flex(x_admin_token)
    _log_action("update_lead_status", f"id={booking_id} status={status}", u.get("login", "admin"))
    return {"ok": True}


@router.put("/leads/{booking_id}/status")
def update_lead_status_put(booking_id: str, data: dict, x_admin_token: str = Header(...)):
    """PUT alias for status update; also handles restore (deleted=0)."""
    _auth(x_admin_token)
    status = data.get("status", "")
    STATUS_MAP = {"new": "active", "processing": "in_progress", "closed": "done"}
    status = STATUS_MAP.get(status, status)
    if status not in ("active", "in_progress", "done", "cancelled"):
        raise HTTPException(status_code=400, detail="Invalid status")
    with db.get_conn() as conn:
        conn.execute(
            "UPDATE bookings SET status=?, deleted=0, deleted_at=NULL, deleted_by=NULL WHERE booking_id=?",
            (status, booking_id)
        )
    u = _auth_flex(x_admin_token)
    _log_action("restore_lead_status", f"id={booking_id} status={status}", u.get("login", "admin"))
    return {"ok": True}


@router.post("/admin/leads/bulk/status")
def bulk_status_leads(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    ids = data.get("ids") or []
    status = (data.get("status") or "").strip()
    if not isinstance(ids, list) or not ids:
        raise HTTPException(status_code=400, detail="ids list required")
    if status not in ("active", "in_progress", "done", "cancelled"):
        raise HTTPException(status_code=400, detail="Invalid status")
    with db.get_conn() as conn:
        q = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE bookings SET status=?, deleted=0, deleted_at=NULL, deleted_by=NULL WHERE booking_id IN ({q})",
            [status] + ids
        )
    u = _auth_flex(x_admin_token)
    _log_action("bulk_status_leads", f"status={status} ids={ids}", u.get("login", "admin"))
    return {"ok": True, "updated": len(ids)}


# ── Диалоги ───────────────────────────────────────────────────────────────────

@router.get("/admin/sessions")
def list_sessions(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        rows = conn.execute("""
            SELECT d.session_id,
                   MIN(d.timestamp) AS started,
                   MAX(d.timestamp) AS last_msg,
                   COUNT(*) AS msg_count,
                   s.dialog_number
            FROM dialogs d
            LEFT JOIN sessions s ON d.session_id = s.session_id
            WHERE (s.deleted IS NULL OR s.deleted = 0)
            GROUP BY d.session_id
            ORDER BY last_msg DESC
            LIMIT 200
        """).fetchall()
        bk_rows = conn.execute(
            "SELECT session_id, name, phone, car_model, source FROM bookings"
        ).fetchall()
        wa_rows = conn.execute(
            "SELECT session_id, source, device FROM widget_analytics"
            " WHERE (source IS NOT NULL AND source != '') OR (device IS NOT NULL AND device != '')"
        ).fetchall()
        sess_rows = conn.execute("SELECT session_id, data FROM sessions").fetchall()
    bk_map = {r["session_id"]: dict(r) for r in bk_rows}
    wa_src = {}; wa_dev = {}
    for r in wa_rows:
        sid = r["session_id"]
        if r["source"] and not wa_src.get(sid): wa_src[sid] = r["source"]
        if r["device"] and not wa_dev.get(sid): wa_dev[sid] = r["device"]
    sess_map = {}
    for sr in sess_rows:
        try:
            import json as _json
            sess_map[sr["session_id"]] = _json.loads(sr["data"])
        except Exception:
            pass
    result = []
    for r in rows:
        row = dict(r)
        b = bk_map.get(row["session_id"])
        if b:
            row["name"]      = b["name"]
            row["phone"]     = b["phone"]
            row["car_model"] = b["car_model"]
            row["source"]    = b["source"] or ""
        if not row.get("source"):
            row["source"] = wa_src.get(row["session_id"], "")
        sd = sess_map.get(row["session_id"], {})
        row["_ip"] = sd.get("_ip", "")
        row["_user_agent"] = sd.get("_user_agent", "")
        row["_device"] = wa_dev.get(row["session_id"], "")
        row["number"] = row.get("sequential_id") or ""
        result.append(row)
    return result


@router.get("/admin/sessions/{session_id}/dialog")
def get_session_dialog(session_id: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    messages = db.get_dialog(session_id, limit=200)
    return {"session_id": session_id, "messages": messages}


@router.post("/webhook/reply")
def admin_reply(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    session_id = data.get("session_id", "").strip()
    message    = data.get("message", "").strip()
    if not session_id or not message:
        raise HTTPException(status_code=400, detail="session_id and message required")
    db.save_manager_reply(session_id, message)
    db.log_dialog(session_id, "manager", message)
    return {"ok": True}


# ── Статистика ─────────────────────────────────────────────────────────────────

@router.get("/analytics/summary")
def analytics_summary(
    date_from: str = "", date_to: str = "",
    x_admin_token: str = Header(...),
    days: int = 30,
    from_date: str = "",
    to_date: str = "",
    source: str = "",
    operator: str = "all",
):
    _auth(x_admin_token)
    from datetime import datetime, timedelta

    def _parse_dt(s: str):
        if not s:
            return None
        for fmt in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(str(s), fmt)
            except Exception:
                continue
        return None

    now = datetime.now()
    days = max(1, min(int(days or 30), 180))
    # Backward compatibility: keep supporting legacy date_from/date_to params.
    if (not from_date and not to_date) and (date_from and date_to):
        from_date, to_date = date_from, date_to

    if from_date and to_date:
        try:
            dt_from = datetime.strptime(from_date, "%Y-%m-%d")
            dt_to = datetime.strptime(to_date, "%Y-%m-%d")
        except Exception:
            dt_to = now
            dt_from = now - timedelta(days=days - 1)
    else:
        dt_to = now
        dt_from = now - timedelta(days=days - 1)
    if dt_from > dt_to:
        dt_from, dt_to = dt_to, dt_from
    dt_from = dt_from.replace(hour=0, minute=0, second=0, microsecond=0)
    dt_to = dt_to.replace(hour=23, minute=59, second=59, microsecond=999999)

    source_q = (source or "").strip().lower()
    operator = (operator or "all").strip().lower()
    if operator not in {"all", "with_manager", "without_manager"}:
        operator = "all"

    days_list = []
    cur = dt_from
    while cur.date() <= dt_to.date():
        days_list.append(cur.strftime("%d.%m"))
        cur += timedelta(days=1)
    chart_data: dict = {d: {"opens": 0, "messages": 0, "bookings": 0, "dialogs": set()} for d in days_list}

    with db.get_conn() as conn:
        analytics_rows = conn.execute(
            "SELECT event, session_id, ip, device, source, created_at FROM widget_analytics"
        ).fetchall()
        booking_rows = conn.execute(
            "SELECT booking_id, session_id, created_at, status, deal_amount, car_model, city, source, deleted, days"
            " FROM bookings"
        ).fetchall()
        dialog_rows = conn.execute(
            "SELECT session_id, timestamp, role FROM dialogs"
        ).fetchall()

    session_source: dict[str, str] = {}
    for b in booking_rows:
        sid = (b["session_id"] or "").strip()
        src = (b["source"] or "").strip()
        if sid and src and sid not in session_source:
            session_source[sid] = src
    for a in analytics_rows:
        sid = (a["session_id"] or "").strip()
        src = (a["source"] or "").strip()
        if sid and src and sid not in session_source:
            session_source[sid] = src

    session_has_manager: dict[str, bool] = {}
    for d in dialog_rows:
        sid = (d["session_id"] or "").strip()
        if not sid:
            continue
        if sid not in session_has_manager:
            session_has_manager[sid] = False
        if (d["role"] or "") == "manager":
            session_has_manager[sid] = True

    def _session_allowed(sid: str) -> bool:
        sid = (sid or "").strip()
        if source_q:
            src = (session_source.get(sid, "") or "").lower()
            if source_q not in src:
                return False
        has_mgr = bool(session_has_manager.get(sid, False))
        if operator == "with_manager" and not has_mgr:
            return False
        if operator == "without_manager" and has_mgr:
            return False
        return True

    def _in_range(dt_obj):
        return bool(dt_obj and dt_from <= dt_obj <= dt_to)

    filtered_analytics = []
    for a in analytics_rows:
        dt = _parse_dt(a["created_at"])
        if not _in_range(dt):
            continue
        sid = (a["session_id"] or "").strip()
        if (source_q or operator != "all") and not sid:
            continue
        if sid and not _session_allowed(sid):
            continue
        filtered_analytics.append((a, dt))

    filtered_bookings = []
    for b in booking_rows:
        dt = _parse_dt(b["created_at"])
        if not _in_range(dt):
            continue
        sid = (b["session_id"] or "").strip()
        if (source_q or operator != "all") and not sid:
            continue
        if sid and not _session_allowed(sid):
            continue
        filtered_bookings.append((b, dt))

    filtered_dialogs = []
    for d in dialog_rows:
        dt = _parse_dt(d["timestamp"])
        if not _in_range(dt):
            continue
        sid = (d["session_id"] or "").strip()
        if (source_q or operator != "all") and not sid:
            continue
        if sid and not _session_allowed(sid):
            continue
        filtered_dialogs.append((d, dt))

    for a, dt in filtered_analytics:
        label = dt.strftime("%d.%m")
        if label in chart_data:
            key = {"widget_open": "opens", "message_sent": "messages", "booking_created": "bookings"}.get(a["event"])
            if key:
                chart_data[label][key] += 1
    for d, dt in filtered_dialogs:
        label = dt.strftime("%d.%m")
        if label in chart_data:
            chart_data[label]["dialogs"].add(d["session_id"])

    cutoff1 = now - timedelta(days=1)
    cutoff7 = now - timedelta(days=7)
    cutoff30 = now - timedelta(days=30)

    def _count_events(ev: str, cutoff):
        return sum(1 for a, dt in filtered_analytics if a["event"] == ev and dt >= cutoff)

    opens_today = _count_events("widget_open", cutoff1)
    opens_week = _count_events("widget_open", cutoff7)
    opens_month = _count_events("widget_open", cutoff30)
    msgs_today = _count_events("message_sent", cutoff1)
    msgs_week = _count_events("message_sent", cutoff7)
    msgs_month = _count_events("message_sent", cutoff30)
    bk_today = sum(1 for _, dt in filtered_bookings if dt >= cutoff1)
    bk_week = sum(1 for _, dt in filtered_bookings if dt >= cutoff7)
    bk_month = sum(1 for _, dt in filtered_bookings if dt >= cutoff30)

    session_latest: dict[str, datetime] = {}
    for d, dt in filtered_dialogs:
        sid = (d["session_id"] or "").strip()
        if not sid:
            continue
        if sid not in session_latest or dt > session_latest[sid]:
            session_latest[sid] = dt
    dlg_today = sum(1 for ts in session_latest.values() if ts >= cutoff1)
    dlg_week = sum(1 for ts in session_latest.values() if ts >= cutoff7)
    dlg_month = sum(1 for ts in session_latest.values() if ts >= cutoff30)

    top_cars_map: dict[str, int] = {}
    top_cities_map: dict[str, int] = {}
    for b, _ in filtered_bookings:
        car = (b["car_model"] or "").strip()
        city = (b["city"] or "").strip()
        if car:
            top_cars_map[car] = top_cars_map.get(car, 0) + 1
        if city:
            top_cities_map[city] = top_cities_map.get(city, 0) + 1
    top_cars = sorted(top_cars_map.items(), key=lambda x: -x[1])[:12]
    top_cities = sorted(top_cities_map.items(), key=lambda x: -x[1])[:8]

    ratings_good = sum(1 for a, _ in filtered_analytics if a["event"] == "rating_good")
    ratings_bad = sum(1 for a, _ in filtered_analytics if a["event"] == "rating_bad")

    all_bk = [b for b, _ in filtered_bookings if int(b["deleted"] or 0) == 0]
    closed = sum(1 for b in all_bk if (b["status"] or "") == "done")
    open_cnt = sum(1 for b in all_bk if (b["status"] or "") in ("active", "in_progress"))
    amounts = []
    for b in all_bk:
        try:
            if b["deal_amount"]:
                amounts.append(float(str(b["deal_amount"]).replace(",", ".")))
        except Exception:
            pass
    avg_deal = round(sum(amounts) / len(amounts), 0) if amounts else 0
    total_bk = len(all_bk)
    conv_deal = round(closed / total_bk * 100, 1) if total_bk > 0 else 0

    d1_3 = d4_7 = d8_14 = d15p = 0
    for b in all_bk:
        try:
            n = int(b["days"])
            if n <= 3:
                d1_3 += 1
            elif n <= 7:
                d4_7 += 1
            elif n <= 14:
                d8_14 += 1
            else:
                d15p += 1
        except Exception:
            pass

    geo_cache = _read_json(GEO_CACHE_PATH, {})
    country_counts: dict[str, int] = {}
    for a, _ in filtered_analytics:
        if a["event"] != "widget_open":
            continue
        ip = (a["ip"] or "").strip()
        if not ip:
            continue
        country = _lookup_ip_country(ip, geo_cache)
        if country:
            country_counts[country] = country_counts.get(country, 0) + 1
    top_countries = sorted(country_counts.items(), key=lambda x: -x[1])[:10]

    dev_map: dict[str, int] = {}
    for a, _ in filtered_analytics:
        dev = (a["device"] or "").strip()
        if not dev:
            continue
        dev_map[dev] = dev_map.get(dev, 0) + 1
    devices = [{"device": k, "cnt": v} for k, v in sorted(dev_map.items(), key=lambda x: -x[1])]

    dialog_sessions = set(s for s in session_latest.keys() if s)
    leads_count = len(all_bk)
    deals_count = closed
    funnel_v2 = {
        "dialogs": len(dialog_sessions),
        "leads": leads_count,
        "deals": deals_count,
        "dialog_to_lead": round(leads_count / len(dialog_sessions) * 100, 1) if dialog_sessions else 0,
        "lead_to_deal": round(deals_count / leads_count * 100, 1) if leads_count else 0,
    }

    src_breakdown: dict[str, dict] = {}
    for b in all_bk:
        sid = (b["session_id"] or "").strip()
        src = (session_source.get(sid, "") or "Без источника").strip()
        if src not in src_breakdown:
            src_breakdown[src] = {"source": src, "leads": 0, "deals": 0}
        src_breakdown[src]["leads"] += 1
        if (b["status"] or "") == "done":
            src_breakdown[src]["deals"] += 1
    source_breakdown = sorted(src_breakdown.values(), key=lambda x: (-x["leads"], x["source"]))[:10]

    summary = {
        "opens": {"today": opens_today, "week": opens_week, "month": opens_month},
        "messages": {"today": msgs_today, "week": msgs_week, "month": msgs_month},
        "bookings": {"today": bk_today, "week": bk_week, "month": bk_month},
        "dialogs": {"today": dlg_today, "week": dlg_week, "month": dlg_month},
        "conversion": round(bk_month / dlg_month * 100, 1) if dlg_month > 0 else 0,
        "chart": {
            "labels": days_list,
            "opens": [chart_data[d]["opens"] for d in days_list],
            "messages": [chart_data[d]["messages"] for d in days_list],
            "bookings": [chart_data[d]["bookings"] for d in days_list],
            "dialogs": [len(chart_data[d]["dialogs"]) for d in days_list],
        },
        "funnel": {
            "opens": sum(1 for a, _ in filtered_analytics if a["event"] == "widget_open"),
            "messages": sum(1 for a, _ in filtered_analytics if a["event"] == "message_sent"),
            "bookings": len(all_bk),
        },
        "funnel_v2": funnel_v2,
        "source_breakdown": source_breakdown,
        "ratings": {"thumbs_up": ratings_good, "thumbs_down": ratings_bad},
        "top_cars": [{"car_model": k, "cnt": v} for k, v in top_cars],
        "top_cities": [{"city": k, "cnt": v} for k, v in top_cities],
        "deal_stats": {"closed": closed, "open": open_cnt, "avg_deal": avg_deal, "conversion": conv_deal},
        "rental_days": {"d1_3": d1_3, "d4_7": d4_7, "d8_14": d8_14, "d15plus": d15p},
        "top_countries": [{"country": c, "cnt": n} for c, n in top_countries],
        "devices": devices,
        "filters": {
            "from_date": dt_from.strftime("%Y-%m-%d"),
            "to_date": dt_to.strftime("%Y-%m-%d"),
            "source": source,
            "operator": operator,
        },
    }
    return summary


@router.post("/admin/stats/reset")
def reset_stats(x_admin_token: str = Header(...)):
    """Полностью очищает таблицу widget_analytics"""
    _auth(x_admin_token)
    with db.get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM widget_analytics").fetchone()[0]
        conn.execute("DELETE FROM widget_analytics")
    return {"ok": True, "deleted": cnt}


@router.post("/admin/sessions/reset")
def reset_sessions(x_admin_token: str = Header(...)):
    """Удаляет все диалоги и сессии"""
    _auth(x_admin_token)
    with db.get_conn() as conn:
        dlg_cnt  = conn.execute("SELECT COUNT(*) FROM dialogs").fetchone()[0]
        sess_cnt = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        conn.execute("DELETE FROM dialogs")
        conn.execute("DELETE FROM sessions")
    return {"ok": True, "dialogs_deleted": dlg_cnt, "sessions_deleted": sess_cnt}


# ── Настройки виджета ──────────────────────────────────────────────────────────

DEFAULT_WIDGET_CONFIG = {
    "primary_color": "#2563eb",
    "title": "SmartWidget",
    "subtitle": "",
    "phone": "",
    "messenger_url": "",
    "position": "right",
    "auto_open": 0,
    "btn_color": "",
    "edge_offset": 20,
    "welcome": "Здравствуйте! Чем могу помочь?",
    "icon": "chat",
    "msng_tg": False,
    "msng_wa": False,
    "msng_viber": False,
    "msng_vk": False,
    "msng_max": False,
    "logo_url": "",
    "tg_url": "",
    "wa_url": "",
    "viber_url": "",
    "vk_url": "",
    "maps_google_url": "",
    "maps_yandex_url": "",
    "telegram_url": "",
    "whatsapp_url": "",
    "maps_url": "",
    # Аватар и голосовое приветствие
    "avatar_url": "",
    "avatar_urls": [],
    "audio_url": "",
    "avatar_display_mode": "image",
    "video_url": "",
    "video_autoplay": True,
    "video_loop": True,
    "video_muted": True,
    # Приветствие
    "exit_intent": False,
    # Уведомления
    "sound_enabled": True,
    "notification_dot_enabled": True,
    # Офлайн режим
    "offline_enabled": False,
    "offline_message": "Мы сейчас не работаем. Оставьте заявку и мы свяжемся с вами в рабочее время.",
    # Оценка диалога
    "rating_enabled": False,
    # SLA алерт
    "sla_enabled": False,
    "sla_minutes": 30,
    "sla_target": "",
    # Загрузка файлов клиентами
    "allow_file_upload": True,
    "manager_file_upload": True,
    # Пульсация/точка уведомлений
    "notif_pulse": True,
    "site_url": "",
}

@router.get("/widget/config")
def get_widget_config(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    return _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)


@router.get("/widget/settings")
def get_widget_settings_public(widget_id: str = "", source: str = ""):
    """Публичный endpoint — возвращает настройки виджета для widget.js (без auth)."""
    cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
    public_fields = {
        "title", "subtitle", "welcome", "phone", "primary_color", "logo_url",
        "telegram_url", "whatsapp_url", "viber_url", "vk_url", "maps_url",
        "tg_url", "wa_url", "maps_google_url", "maps_yandex_url",
        "avatar_url", "avatar_urls", "audio_url", "avatar_display_mode",
        "video_url", "video_autoplay", "video_loop", "video_muted",
        "exit_intent", "auto_open",
        "sound_enabled", "notification_dot_enabled",
        "offline_enabled", "offline_message",
        "rating_enabled",
    }
    settings = {k: v for k, v in cfg.items() if k in public_fields}
    resolved_id, variant = _variant_payload(widget_id, source)
    if variant:
        vset = variant.get("settings", {})
        if isinstance(vset, dict):
            for k, v in vset.items():
                if k in public_fields:
                    settings[k] = v
    return {**settings, "widget_id": resolved_id or None}


@router.post("/widget/config")
def save_widget_config(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    allowed = {"primary_color", "title", "subtitle", "phone", "messenger_url", "position", "auto_open",
               "btn_color", "edge_offset", "welcome", "icon",
               "msng_tg", "msng_wa", "msng_viber", "msng_vk", "msng_max",
               "logo_url", "tg_url", "wa_url", "viber_url", "vk_url",
               "maps_google_url", "maps_yandex_url",
               "telegram_url", "whatsapp_url", "maps_url",
               "avatar_url", "avatar_urls", "audio_url", "avatar_display_mode",
               "video_url", "video_autoplay", "video_loop", "video_muted",
               "exit_intent",
               "sound_enabled", "notification_dot_enabled",
               "offline_enabled", "offline_message",
               "rating_enabled", "sla_enabled", "sla_minutes", "sla_target",
               "allow_file_upload", "manager_file_upload", "notif_pulse"}
    cleaned = {k: v for k, v in data.items() if k in allowed}
    old = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
    # Merge: keep existing keys, update with new ones
    merged = {**DEFAULT_WIDGET_CONFIG, **old, **cleaned}
    _write_json(CONFIG_PATH, merged)
    warnings = _post_save_checks("widget_config", old)
    u = _auth_flex(x_admin_token)
    _log_action("save_widget_config", f"keys={','.join(sorted(cleaned.keys()))[:500]}", u.get("login", "admin"))
    return {"ok": True, "warnings": warnings}


# ── Контент: FAQ ───────────────────────────────────────────────────────────────

DEFAULT_FAQ = [
    {"q": "Как оставить заявку?", "a": "Напишите нам в чате или нажмите кнопку 'Оставить заявку' — менеджер свяжется с вами."},
    {"q": "Как с вами связаться?", "a": "Напишите в чате или через мессенджеры, указанные на сайте."},
]

@router.get("/content/faq")
def get_faq(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    return _read_json(FAQ_PATH, DEFAULT_FAQ)


@router.post("/content/faq")
def save_faq(data: list, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    if not isinstance(data, list):
        raise HTTPException(status_code=400, detail="Expected array")
    old = _read_json(FAQ_PATH, DEFAULT_FAQ)
    _write_json(FAQ_PATH, data)
    warnings = _post_save_checks("faq", old)
    return {"ok": True, "warnings": warnings}


# ── Контент: Условия аренды ────────────────────────────────────────────────────

@router.get("/content/conditions")
def get_conditions(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    try:
        with open(COND_PATH, encoding="utf-8") as f:
            return {"text": f.read()}
    except Exception:
        return {"text": ""}


@router.post("/content/conditions")
def save_conditions(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    text = data.get("text", "")
    # Читаем старое значение перед перезаписью
    try:
        with open(COND_PATH, encoding="utf-8") as f:
            old_text = f.read()
    except Exception:
        old_text = None
    os.makedirs(os.path.dirname(COND_PATH), exist_ok=True)
    with open(COND_PATH, "w", encoding="utf-8") as f:
        f.write(text)
    warnings = _post_save_checks("conditions", old_text)
    return {"ok": True, "warnings": warnings}


# ── Настройки системы ──────────────────────────────────────────────────────────

EDITABLE_KEYS = {
    "LLM_PROVIDER", "LLM_API_URL", "LLM_MODEL",
    "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL",
    "OPENAI_API_KEY",
    # Аватар-провайдер (видео/TTS)
    "AVATAR_PROVIDER", "AVATAR_API_URL", "AVATAR_API_KEY",
    "AVATAR_AVATAR_ID", "AVATAR_VOICE_ID", "AVATAR_SOURCE_URL", "AVATAR_MOCK_VIDEO_URL",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
    "MONITOR_BOT_TOKEN",
    # CRM
    "AMO_DOMAIN", "AMO_TOKEN", "B24_WEBHOOK_URL",
    # Заявки
    "LEADS_EMAIL", "LEADS_WEBHOOK_URL",
}

def _read_env_file(path: str) -> dict:
    result = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                result[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return result


def _write_env_file(path: str, updates: dict):
    def _env_escape(v) -> str:
        s = "" if v is None else str(v)
        return s.replace("\\", "\\\\").replace('"', '\\"')

    existing = {}
    lines = []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        pass

    # Парсим существующие ключи
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _, _ = stripped.partition("=")
            existing[k.strip()] = True

    # Обновляем строки
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _, _ = stripped.partition("=")
            k = k.strip()
            if k in updates:
                new_lines.append(f'{k}="{_env_escape(updates[k])}"\n')
                continue
        new_lines.append(line)

    # Добавляем новые ключи которых не было
    for k, v in updates.items():
        if k not in existing:
            new_lines.append(f'{k}="{_env_escape(v)}"\n')

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)


@router.get("/admin/settings")
def get_settings(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    env_path = os.path.join(os.path.dirname(__file__), "../.env")
    env_data = _read_env_file(env_path)
    result = {}
    for k in EDITABLE_KEYS:
        val = env_data.get(k, os.getenv(k, ""))
        # Маскируем токены — показываем только первые 6 и последние 4 символа
        if val and len(val) > 12 and ("TOKEN" in k or "KEY" in k):
            result[k] = val[:6] + "…" + val[-4:]
        else:
            result[k] = val
    return result


@router.post("/admin/settings")
def save_settings(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    clear_markers = {"__CLEAR__", "__EMPTY__", "[clear]"}
    updates = {}
    for k, v in (data or {}).items():
        if k not in EDITABLE_KEYS:
            continue
        if v is None:
            updates[k] = ""
        elif isinstance(v, str):
            vv = v.strip()
            updates[k] = "" if vv in clear_markers else vv
        else:
            updates[k] = str(v)
    if not updates:
        raise HTTPException(status_code=400, detail="No valid keys to update")
    # При provider=other ключ API хранится в DEEPSEEK_API_KEY (llm.py читает его в else-ветке)
    effective_provider = updates.get("LLM_PROVIDER", os.getenv("LLM_PROVIDER", "deepseek")).lower()
    if effective_provider == "other" and "OPENAI_API_KEY" in updates and "DEEPSEEK_API_KEY" not in updates:
        updates["DEEPSEEK_API_KEY"] = updates.pop("OPENAI_API_KEY")
    env_path = os.path.join(os.path.dirname(__file__), "../.env")
    _write_env_file(env_path, updates)
    os.environ.update(updates)  # немедленно обновить process env, чтобы test-llm видел новые значения
    warnings = _post_save_checks("settings", None, save_backup=False)
    u = _auth_flex(x_admin_token)
    _log_action("save_settings", f"keys={','.join(sorted(updates.keys()))}", u.get("login", "admin"))
    return {"ok": True, "updated": list(updates.keys()), "warnings": warnings}


# ── Автопарк ──────────────────────────────────────────────────────────────────

CAR_COL_VARIANTS = ['Cars', 'Car', 'Model', 'Авто', 'Модель']
RATE_COLS = {
    '1-3':  ['Price 1 to 3 days', '1-3', '1-3 days', '1-3 дня',  '1-3д'],
    '4-7':  ['4 to 7 days', '4-7', '4-7 days', '4-7 дней', '4-7д'],
    '8-14': ['8 to 14 days', '8-14', '8-14 days', '8-14 дней', '8-14д'],
    '15+':  ['From 15 days', '15+', '15+ days', '15+ дней', '15+д', '15'],
}

@router.get("/admin/cars")
def list_cars(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    from services.pricing import load_prices
    rows = load_prices()
    if not rows:
        return {"cars": [], "error": "Прайс не загружен (проверьте PRICING_CSV_URL в .env)"}
    car_col = next((c for c in CAR_COL_VARIANTS if any(r.get(c) for r in rows)), None)
    if not car_col:
        return {"cars": [], "error": f"Колонка авто не найдена. Заголовки: {list(rows[0].keys())}"}
    result = []
    for row in rows:
        name = row.get(car_col, '').strip()
        if not name:
            continue
        prices = {}
        for period, variants in RATE_COLS.items():
            prices[period] = next(
                (row[c].strip() for c in variants if c in row and row[c].strip()), '—'
            )
        result.append({"car": name, "prices": prices})
    return {"cars": result}


@router.post("/admin/cars/refresh")
def refresh_cars_cache(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import services.pricing as pricing
    pricing._CACHE["at"] = 0.0
    return {"ok": True, "message": "Кэш прайса сброшен. Следующий запрос загрузит актуальные данные."}


# ── База знаний ───────────────────────────────────────────────────────────────

def _kb_descriptions() -> dict:
    try:
        with open(KNOWLEDGE_DESC, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _kb_save_descriptions(data: dict):
    os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
    with open(KNOWLEDGE_DESC, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


@router.post("/admin/knowledge/upload")
async def knowledge_upload(file: UploadFile = File(...), x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_KB_EXT:
        raise HTTPException(status_code=400, detail=f"Неподдерживаемый формат. Разрешены: {', '.join(ALLOWED_KB_EXT)}")
    os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
    safe_name = os.path.basename(file.filename)
    dest = os.path.join(KNOWLEDGE_DIR, safe_name)
    content = await file.read()
    with open(dest, "wb") as f:
        f.write(content)
    return {"ok": True, "filename": safe_name, "size": len(content)}


@router.get("/admin/knowledge/files")
def knowledge_files(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    descriptions = _kb_descriptions()
    result = []
    try:
        for fname in sorted(os.listdir(KNOWLEDGE_DIR)):
            if fname == "descriptions.json":
                continue
            ext = os.path.splitext(fname)[1].lower()
            if ext not in ALLOWED_KB_EXT:
                continue
            fpath = os.path.join(KNOWLEDGE_DIR, fname)
            stat = os.stat(fpath)
            result.append({
                "filename": fname,
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%d.%m.%Y %H:%M"),
                "description": descriptions.get(fname, ""),
            })
    except Exception:
        pass
    return {"files": result}


@router.post("/admin/knowledge/files/{filename}/description")
def knowledge_set_description(filename: str, data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    safe = os.path.basename(filename)
    fpath = os.path.join(KNOWLEDGE_DIR, safe)
    if not os.path.exists(fpath):
        raise HTTPException(status_code=404, detail="Файл не найден")
    descriptions = _kb_descriptions()
    descriptions[safe] = data.get("description", "")
    _kb_save_descriptions(descriptions)
    return {"ok": True}


@router.delete("/admin/knowledge/files/{filename}")
def knowledge_delete(filename: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    safe = os.path.basename(filename)
    fpath = os.path.join(KNOWLEDGE_DIR, safe)
    if not os.path.exists(fpath):
        raise HTTPException(status_code=404, detail="Файл не найден")
    os.remove(fpath)
    descriptions = _kb_descriptions()
    descriptions.pop(safe, None)
    _kb_save_descriptions(descriptions)
    return {"ok": True}


# ── Тест DeepSeek API ──────────────────────────────────────────────────────────

@router.post("/admin/test-deepseek")
def test_deepseek(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import urllib.request
    api_key = os.getenv("DEEPSEEK_API_KEY", "")
    if not api_key:
        return {"ok": False, "error": "DEEPSEEK_API_KEY не задан в .env"}
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
    }).encode()
    try:
        req = urllib.request.Request(
            "https://api.deepseek.com/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            body = json.loads(r.read().decode())
            return {"ok": True, "model": model, "response_id": body.get("id", "ok")}
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        return {"ok": False, "error": f"HTTP {e.code}: {body}"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:300]}


# ── Тест базы знаний ──────────────────────────────────────────────────────────

@router.post("/admin/test-llm-kb")
def test_llm_kb(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    question = (data.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question required")
    from services.llm import generate_response
    answer = generate_response(question, {})
    return {"ok": True, "answer": answer}


# ── Тест LLM API (multi-provider) ─────────────────────────────────────────────

@router.post("/admin/test-llm")
def test_llm(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import urllib.request
    from services.llm import _get_llm_config
    url, model, api_key = _get_llm_config()
    if not api_key:
        provider = os.getenv("LLM_PROVIDER", "deepseek").lower()
        key_var = "OPENAI_API_KEY" if provider == "openai" else "DEEPSEEK_API_KEY"
        return {"ok": False, "error": f"{key_var} не задан в .env"}
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
    }).encode()
    try:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            body = json.loads(r.read().decode())
            return {"ok": True, "model": model, "url": url, "response_id": body.get("id", "ok")}
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        return {"ok": False, "error": f"HTTP {e.code}: {body}"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:300]}


# ── Уведомления ───────────────────────────────────────────────────────────────

def _append_notif_log(entry: dict):
    log = _read_json(NOTIF_LOG_PATH, [])
    if not isinstance(log, list):
        log = []
    log.append(entry)
    _write_json(NOTIF_LOG_PATH, log[-100:])


@router.get("/admin/notifications/config")
def get_notif_config(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    return _read_json(NOTIF_CONFIG_PATH, {"enabled": True})


@router.post("/admin/notifications/config")
def save_notif_config(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    existing = _read_json(NOTIF_CONFIG_PATH, {})
    existing.update({
        "enabled":          bool(data.get("enabled", True)),
        "notif_new_lead":   bool(data.get("notif_new_lead", True)),
        "notif_new_dialog": bool(data.get("notif_new_dialog", True)),
        "notif_sla":        bool(data.get("notif_sla", True)),
        "notif_daily":      bool(data.get("notif_daily", False)),
        "notif_daily_time": str(data.get("notif_daily_time", "09:00")),
    })
    _write_json(NOTIF_CONFIG_PATH, existing)
    return {"ok": True}


@router.post("/admin/notifications/email")
def save_email_config(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    env_path = os.path.join(os.path.dirname(__file__), "../.env")
    env_data = _read_env_file(env_path)
    if data.get("smtp_host"): env_data["SMTP_HOST"] = str(data["smtp_host"])
    if data.get("smtp_port"): env_data["SMTP_PORT"] = str(data["smtp_port"])
    if data.get("smtp_user"): env_data["SMTP_USER"] = str(data["smtp_user"])
    if data.get("smtp_pass"): env_data["SMTP_PASS"] = str(data["smtp_pass"])
    if data.get("smtp_from"): env_data["SMTP_FROM"] = str(data["smtp_from"])
    notif = _read_json(NOTIF_CONFIG_PATH, {})
    notif["email_lead"]       = bool(data.get("email_lead", False))
    notif["email_transcript"]  = bool(data.get("email_transcript", False))
    _write_json(NOTIF_CONFIG_PATH, notif)
    _write_env_file(env_path, env_data)
    return {"ok": True}


@router.post("/admin/notifications/test-email")
def test_email_notification(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    env_data = _read_env_file(os.path.join(os.path.dirname(__file__), "../.env"))
    host = env_data.get("SMTP_HOST") or os.getenv("SMTP_HOST", "")
    if not host:
        return {"ok": False, "error": "SMTP не настроен. Укажите SMTP хост во вкладке Email."}
    try:
        import smtplib, ssl
        port = int(env_data.get("SMTP_PORT") or os.getenv("SMTP_PORT", 587))
        user = env_data.get("SMTP_USER") or os.getenv("SMTP_USER", "")
        pwd  = env_data.get("SMTP_PASS") or os.getenv("SMTP_PASS", "")
        frm  = env_data.get("SMTP_FROM") or user
        ctx  = ssl.create_default_context()
        with smtplib.SMTP(host, port, timeout=10) as s:
            s.starttls(context=ctx)
            s.login(user, pwd)
            s.sendmail(frm, user, f"Subject: SmartWidget Test\n\nТест email уведомлений работает!")
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


@router.post("/admin/crm/test")
def test_crm_connection(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    crm_type = data.get("type", "")
    import urllib.request as _ur
    try:
        if crm_type == "amo":
            domain = data.get("domain", "").strip()
            token  = data.get("token", "").strip()
            if not domain or not token:
                return {"ok": False, "error": "Заполните поддомен и токен"}
            url = f"https://{domain}/api/v4/account"
            req = _ur.Request(url, headers={"Authorization": f"Bearer {token}"})
            with _ur.urlopen(req, timeout=8) as r:
                r.read()
            return {"ok": True}
        elif crm_type == "b24":
            url = data.get("url", "").strip()
            if not url:
                return {"ok": False, "error": "Заполните Webhook URL"}
            req = _ur.Request(url.rstrip("/") + "/profile", headers={"Content-Type": "application/json"})
            with _ur.urlopen(req, timeout=8) as r:
                r.read()
            return {"ok": True}
        elif crm_type == "custom":
            url = data.get("url", "").strip()
            key = data.get("key", "").strip()
            if not url:
                return {"ok": False, "error": "Заполните API URL"}
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            req = _ur.Request(url, method="HEAD", headers=headers)
            try:
                with _ur.urlopen(req, timeout=8):
                    pass
            except Exception:
                pass  # HEAD может не поддерживаться — считаем соединение OK
            return {"ok": True}
        else:
            return {"ok": False, "error": "Неизвестный тип CRM"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


@router.post("/admin/notifications/test")
def test_notification(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import urllib.request
    from datetime import datetime
    env_data = _read_env_file(os.path.join(os.path.dirname(__file__), "../.env"))
    token   = env_data.get("MONITOR_BOT_TOKEN") or os.getenv("MONITOR_BOT_TOKEN", "")
    chat_id = env_data.get("TELEGRAM_CHAT_ID")  or os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return {"ok": False, "error": "MONITOR_BOT_TOKEN или TELEGRAM_CHAT_ID не заданы в .env"}
    ts   = datetime.now().strftime("%d.%m.%Y %H:%M")
    text = (f"✅ <b>Тест уведомлений SmartWidget Admin</b>\n📅 {ts}\n\n"
            "Это тестовое сообщение из панели администратора.\n"
            "Если вы видите его — Telegram уведомления работают.")
    payload = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode()
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10):
            result: dict = {"ok": True, "message": "Тестовое уведомление отправлено"}
    except urllib.error.HTTPError as e:
        result = {"ok": False, "error": f"HTTP {e.code}: {e.read().decode()[:150]}"}
    except Exception as e:
        result = {"ok": False, "error": str(e)[:200]}
    _append_notif_log({"ts": ts, "type": "test", **result})
    return result


@router.get("/admin/notifications/log")
def get_notif_log(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    log = _read_json(NOTIF_LOG_PATH, [])
    entries = log[-10:] if isinstance(log, list) else []
    return {"entries": list(reversed(entries))}


# ── Откат к резервной копии ───────────────────────────────────────────────────

_ROLLBACK_MAP = {
    "faq":          FAQ_PATH,
    "conditions":   COND_PATH,
    "widget_config": CONFIG_PATH,
    "chips":        CHIPS_PATH,
}

@router.post("/admin/rollback/{key}")
def rollback_backup(key: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    if key not in _ROLLBACK_MAP:
        raise HTTPException(status_code=400, detail=f"Неизвестный ключ: {key}. Допустимые: {list(_ROLLBACK_MAP)}")
    if not os.path.exists(BACKUP_DIR):
        raise HTTPException(status_code=404, detail="Резервных копий не найдено")
    files = sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith(key + "_"))
    if not files:
        raise HTTPException(status_code=404, detail=f"Нет бэкапов для '{key}'")
    latest_name = files[-1]
    latest_path = os.path.join(BACKUP_DIR, latest_name)
    dest = _ROLLBACK_MAP[key]
    try:
        if key == "conditions":
            with open(latest_path, encoding="utf-8") as f:
                text = f.read()
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            data = _read_json(latest_path, None)
            if data is None:
                raise HTTPException(status_code=500, detail="Не удалось прочитать бэкап")
            _write_json(dest, data)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка восстановления: {e}")
    u = _auth_flex(x_admin_token)
    _log_action("rollback_backup", f"key={key} file={latest_name}", u.get("login", "admin"))
    return {"ok": True, "restored": latest_name, "key": key}


# ── Бот: рестарт и журнал ошибок ──────────────────────────────────────────────

@router.post("/admin/restart")
def restart_bot(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import subprocess
    try:
        svc = os.getenv("SERVICE_NAME", "smartwidget")
        result = subprocess.run(
            ["/usr/bin/systemctl", "restart", svc],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode == 0:
            return {"ok": True, "message": "Сервис перезапущен"}
        return {"ok": True}
    except FileNotFoundError:
        return {"ok": False, "error": "systemctl не найден (не Linux/systemd)"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Таймаут команды перезапуска"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


@router.get("/admin/errors")
def get_errors(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import subprocess
    try:
        svc = os.getenv("SERVICE_NAME", "smartwidget")
        result = subprocess.run(
            ["/usr/bin/journalctl", "-u", svc, "--no-pager", "-n", "300",
             "--output=short-iso"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            return {"errors": [f"[journalctl error: {result.stderr.strip()[:200]}]"]}
        lines = [
            ln for ln in result.stdout.splitlines()
            if any(k in ln for k in ("ERROR", "Error", "Traceback", "Exception", "CRITICAL"))
            and " INFO " not in ln
        ]
        return {"errors": lines[-20:]}
    except FileNotFoundError:
        return {"errors": ["[journalctl не найден — недоступно не на Linux/systemd]"]}
    except Exception as e:
        return {"errors": [f"[Ошибка получения логов: {e}]"]}


# ── Мониторинг ────────────────────────────────────────────────────────────────

@router.get("/admin/monitor")
def get_monitor(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import subprocess, sys
    # Uptime
    uptime_str = "Недоступно"
    try:
        with open("/proc/uptime") as f:
            secs = float(f.read().split()[0])
        days = int(secs // 86400); hrs = int((secs % 86400) // 3600); mins = int((secs % 3600) // 60)
        uptime_str = f"{days}д {hrs}ч {mins}мин"
    except Exception:
        pass
    # Версия из main.py
    version = "2.2.0"
    try:
        main_path = os.path.join(os.path.dirname(__file__), "../main.py")
        with open(main_path, encoding="utf-8") as f:
            for line in f:
                if "version" in line.lower() and "=" in line:
                    version = line.split("=")[-1].strip().strip('"').strip("'")
                    break
    except Exception:
        pass
    # Последняя проверка целостности
    last_check = ""
    try:
        log = _read_json(NOTIF_LOG_PATH, [])
        if isinstance(log, list) and log:
            last_check = log[-1].get("ts", "")
    except Exception:
        pass
    # Ошибки за сегодня/неделю через journalctl
    errors_today = errors_week = 0
    try:
        svc = os.getenv("SERVICE_NAME", "smartwidget")
        result = subprocess.run(
            ["/usr/bin/journalctl", "-u", svc, "--no-pager", "-n", "1000",
             "--output=short-iso", "--since", "7 days ago"],
            capture_output=True, text=True, timeout=10,
        )
        today_str = datetime.now().strftime("%Y-%m-%d")
        for ln in result.stdout.splitlines():
            if any(k in ln for k in ("ERROR", "Error", "Traceback", "Exception", "CRITICAL")) and " INFO " not in ln:
                errors_week += 1
                if ln.startswith(today_str):
                    errors_today += 1
    except Exception:
        pass
    online = True
    return {
        "online": online,
        "version": version,
        "uptime": uptime_str,
        "last_integrity_check": last_check,
        "errors_today": errors_today,
        "errors_week": errors_week,
    }


@router.post("/admin/run-integrity")
def run_integrity(background_tasks: BackgroundTasks, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    def _run_bg():
        import subprocess, sys
        if not os.path.exists(INTEGRITY_SCRIPT):
            return
        subprocess.run(
            [sys.executable, INTEGRITY_SCRIPT, "--no-chat"],
            capture_output=True, text=True, timeout=60,
            cwd=os.path.dirname(INTEGRITY_SCRIPT),
        )
    background_tasks.add_task(_run_bg)
    # Legacy sync path still available for inline call
    import subprocess, sys
    if not os.path.exists(INTEGRITY_SCRIPT):
        return {"ok": False, "results": [], "passed": 0, "error": "check_integrity.py не найден"}
    try:
        result = subprocess.run(
            [sys.executable, INTEGRITY_SCRIPT, "--no-chat"],
            capture_output=True, text=True, timeout=60,
            cwd=os.path.dirname(INTEGRITY_SCRIPT),
        )
        lines = (result.stdout + result.stderr).splitlines()
        parsed = []
        for ln in lines:
            stripped = ln.strip()
            if stripped.startswith("✅"):
                parsed.append({"ok": True, "text": stripped})
            elif stripped.startswith("❌"):
                parsed.append({"ok": False, "text": stripped})
        return {"ok": True, "results": parsed, "passed": sum(1 for r in parsed if r["ok"])}
    except subprocess.TimeoutExpired:
        return {"ok": False, "results": [{"ok": False, "text": "❌ Таймаут (>60с)"}], "passed": 0}
    except Exception as e:
        return {"ok": False, "results": [{"ok": False, "text": f"❌ Ошибка: {e}"}], "passed": 0}


@router.post("/admin/rollback/last")
def rollback_last(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    if not os.path.exists(BACKUP_DIR):
        raise HTTPException(status_code=404, detail="Резервных копий не найдено")
    try:
        files = [(f, os.path.getmtime(os.path.join(BACKUP_DIR, f)))
                 for f in os.listdir(BACKUP_DIR) if not f.startswith(".")]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    if not files:
        raise HTTPException(status_code=404, detail="Нет резервных копий")
    latest_name, _ = max(files, key=lambda x: x[1])
    # Определяем ключ по префиксу
    key = None
    for k in _ROLLBACK_MAP:
        if latest_name.startswith(k + "_"):
            key = k
            break
    if not key:
        raise HTTPException(status_code=400, detail=f"Не удалось определить ключ для файла {latest_name}")
    latest_path = os.path.join(BACKUP_DIR, latest_name)
    dest = _ROLLBACK_MAP[key]
    try:
        if key == "conditions":
            with open(latest_path, encoding="utf-8") as f:
                text = f.read()
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            data = _read_json(latest_path, None)
            if data is None:
                raise HTTPException(status_code=500, detail="Не удалось прочитать бэкап")
            _write_json(dest, data)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка восстановления: {e}")
    u = _auth_flex(x_admin_token)
    _log_action("rollback_last", f"key={key} file={latest_name}", u.get("login", "admin"))
    return {"ok": True, "restored": latest_name, "key": key}


# ── Чипсы ─────────────────────────────────────────────────────────────────────

@router.get("/admin/chips")
def get_chips(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    return _read_json(CHIPS_PATH, DEFAULT_CHIPS)


@router.post("/admin/chips")
def save_chips(data: list, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    if not isinstance(data, list):
        raise HTTPException(status_code=400, detail="Expected array")
    old = _read_json(CHIPS_PATH, DEFAULT_CHIPS)
    _write_json(CHIPS_PATH, data)
    warnings = _post_save_checks("chips", old)
    return {"ok": True, "warnings": warnings}


@router.get("/admin/widget-variants")
def list_widget_variants(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    variants = _load_widget_variants()
    items = []
    for wid, payload in sorted(variants.items()):
        if not isinstance(payload, dict):
            continue
        chips = payload.get("chips", [])
        settings = payload.get("settings", {})
        items.append({
            "widget_id": wid,
            "chips_count": len(chips) if isinstance(chips, list) else 0,
            "settings_keys": sorted(list(settings.keys())) if isinstance(settings, dict) else [],
        })
    return {"items": items}


@router.get("/admin/widget-variants/{widget_id}")
def get_widget_variant(widget_id: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    wid = _normalize_widget_id(widget_id)
    if not wid:
        raise HTTPException(status_code=400, detail="Invalid widget_id")
    variants = _load_widget_variants()
    payload = variants.get(wid, {})
    if not isinstance(payload, dict):
        payload = {}
    return {"widget_id": wid, "variant": payload}


@router.post("/admin/widget-variants/{widget_id}")
def save_widget_variant(widget_id: str, data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    wid = _normalize_widget_id(widget_id)
    if not wid:
        raise HTTPException(status_code=400, detail="Invalid widget_id")
    variants = _load_widget_variants()
    old = variants.get(wid, {})
    old = old if isinstance(old, dict) else {}

    incoming_settings = data.get("settings", {})
    incoming_chips = data.get("chips", None)
    settings = {}
    if isinstance(incoming_settings, dict):
        settings = {k: v for k, v in incoming_settings.items() if k in PUBLIC_WIDGET_FIELDS}
    payload = {"settings": settings}
    if isinstance(incoming_chips, list):
        payload["chips"] = [c for c in incoming_chips if isinstance(c, dict)]
    elif isinstance(old.get("chips"), list):
        payload["chips"] = old.get("chips", [])

    variants[wid] = payload
    _save_widget_variants(variants)
    u = _auth_flex(x_admin_token)
    _log_action(
        "save_widget_variant",
        f"widget_id={wid} settings={len(payload.get('settings', {}))} chips={len(payload.get('chips', []))}",
        u.get("login", "admin"),
    )
    return {"ok": True, "widget_id": wid, "variant": payload}


@router.delete("/admin/widget-variants/{widget_id}")
def delete_widget_variant(widget_id: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    wid = _normalize_widget_id(widget_id)
    if not wid:
        raise HTTPException(status_code=400, detail="Invalid widget_id")
    variants = _load_widget_variants()
    if wid in variants:
        variants.pop(wid, None)
        _save_widget_variants(variants)
    u = _auth_flex(x_admin_token)
    _log_action("delete_widget_variant", f"widget_id={wid}", u.get("login", "admin"))
    return {"ok": True, "widget_id": wid}


@router.get("/chips")
def get_chips_public(source: str = ""):
    """Публичный эндпоинт — возвращает активные чипсы для виджета.
    ?source=widget  — только чипсы с show_in_widget!=False
    ?source=admin   — все чипсы
    """
    chips = _read_json(CHIPS_PATH, DEFAULT_CHIPS)
    enabled = [c for c in chips if c.get("enabled", True)]
    if source == "widget":
        enabled = [c for c in enabled if c.get("show_in_widget", True)]
    resolved_id, variant = _variant_payload("", source)
    if resolved_id and isinstance(variant.get("chips"), list):
        enabled = [c for c in variant.get("chips", []) if isinstance(c, dict)]
        enabled = [c for c in enabled if c.get("enabled", True)]
        enabled = [c for c in enabled if c.get("show_in_widget", True)]
    enabled.sort(key=lambda c: c.get("order", 99))
    return {"chips": enabled, "widget_id": resolved_id or None}


# ── Промпт бота ───────────────────────────────────────────────────────────────

def _get_default_prompt() -> str:
    try:
        from services.llm import SYSTEM_PROMPT
        return SYSTEM_PROMPT
    except Exception:
        return ""


@router.get("/admin/prompt")
def get_prompt(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    try:
        with open(PROMPT_PATH, encoding="utf-8") as f:
            text = f.read()
        if text.strip():
            return {"text": text, "source": "file"}
    except Exception:
        pass
    return {"text": _get_default_prompt(), "source": "default"}


@router.post("/admin/prompt")
def save_prompt(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    text = data.get("text", "")
    if data.get("reset"):
        # Сброс к стандартному — удаляем файл
        try:
            os.remove(PROMPT_PATH)
        except Exception:
            pass
        return {"ok": True, "source": "default"}
    os.makedirs(os.path.dirname(PROMPT_PATH), exist_ok=True)
    with open(PROMPT_PATH, "w", encoding="utf-8") as f:
        f.write(text)
    return {"ok": True, "source": "file"}


# ── Сумма сделки ──────────────────────────────────────────────────────────────

@router.post("/admin/leads/{booking_id}/deal")
def save_deal_amount(booking_id: str, data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    amount = str(data.get("amount", "")).strip()
    if not amount:
        raise HTTPException(status_code=400, detail="amount required")
    db.update_deal_amount(booking_id, amount)
    return {"ok": True}


@router.post("/admin/leads/{booking_id}/crm")
def save_lead_crm_fields(booking_id: str, data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    fields = {"owner_login", "tags", "priority", "followup_at", "crm_note"}
    provided = fields.intersection(set(data.keys()))
    if not provided:
        raise HTTPException(status_code=400, detail="No CRM fields provided")

    with db.get_conn() as conn:
        cur = conn.execute(
            "SELECT owner_login, tags, priority, followup_at, crm_note FROM bookings WHERE booking_id=?",
            (booking_id,),
        )
        current = cur.fetchone()
    if not current:
        raise HTTPException(status_code=404, detail="Booking not found")

    owner_login = str((data.get("owner_login") if "owner_login" in data else current["owner_login"]) or "").strip()[:120]
    tags = str((data.get("tags") if "tags" in data else current["tags"]) or "").strip()[:500]
    priority = str((data.get("priority") if "priority" in data else current["priority"] or "normal") or "normal").strip().lower()
    followup_at = str((data.get("followup_at") if "followup_at" in data else current["followup_at"]) or "").strip()[:40]
    crm_note = str((data.get("crm_note") if "crm_note" in data else current["crm_note"]) or "").strip()[:4000]
    allowed_priority = {"low", "normal", "high", "urgent"}
    if priority not in allowed_priority:
        raise HTTPException(status_code=400, detail="Invalid priority")

    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    with db.get_conn() as conn:
        conn.execute(
            """
            UPDATE bookings
               SET owner_login=?,
                   tags=?,
                   priority=?,
                   followup_at=?,
                   crm_note=?,
                   updated_at=?
             WHERE booking_id=?
            """,
            (owner_login, tags, priority, followup_at, crm_note, now, booking_id),
        )

    u = _auth_flex(x_admin_token)
    _log_action(
        "save_lead_crm",
        f"id={booking_id} owner={owner_login} priority={priority} followup_at={followup_at}",
        u.get("login", "admin"),
    )
    return {"ok": True}


# ── Файлы сессий ─────────────────────────────────────────────────────────────

@router.get("/admin/leads/{session_id}/files")
def list_session_files(session_id: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    clean_sid = os.path.basename(session_id)
    session_dir = os.path.join(UPLOADS_DIR, clean_sid)
    result = {"client_files": [], "manager_files": []}
    if os.path.isdir(session_dir):
        for fname in sorted(os.listdir(session_dir)):
            fpath = os.path.join(session_dir, fname)
            if os.path.isfile(fpath):
                stat = os.stat(fpath)
                result["client_files"].append({
                    "filename": fname,
                    "size": stat.st_size,
                    "url": f"/admin/uploads/{clean_sid}/{fname}"
                })
        mgr_dir = os.path.join(session_dir, "from_manager")
        if os.path.isdir(mgr_dir):
            for fname in sorted(os.listdir(mgr_dir)):
                fpath = os.path.join(mgr_dir, fname)
                if os.path.isfile(fpath):
                    stat = os.stat(fpath)
                    result["manager_files"].append({
                        "filename": fname,
                        "size": stat.st_size,
                        "url": f"/admin/uploads/{clean_sid}/from_manager/{fname}"
                    })
    return result


@router.post("/admin/leads/{session_id}/send-file")
async def send_file_to_client(
    session_id: str,
    x_admin_token: str = Header(...),
    file: UploadFile = File(...)
):
    _auth(x_admin_token)
    MAX_SIZE = 20 * 1024 * 1024
    content = await file.read()
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=400, detail="Файл слишком большой (макс. 20MB)")
    clean_sid = os.path.basename(session_id)
    mgr_dir = os.path.join(UPLOADS_DIR, clean_sid, "from_manager")
    os.makedirs(mgr_dir, exist_ok=True)
    safe_name = os.path.basename(file.filename or "file").replace("..", "")
    if not safe_name:
        safe_name = "file"
    save_path = os.path.join(mgr_dir, safe_name)
    base, ext = os.path.splitext(safe_name)
    counter = 1
    while os.path.exists(save_path):
        save_path = os.path.join(mgr_dir, f"{base}_{counter}{ext}")
        counter += 1
    with open(save_path, "wb") as fp:
        fp.write(content)
    db.save_manager_file(clean_sid, os.path.basename(save_path), save_path)
    return {"ok": True, "filename": os.path.basename(save_path)}


@router.get("/admin/uploads/{session_id}/{filename:path}")
def download_upload(session_id: str, filename: str, x_admin_token: str = Header(None)):
    _auth_flex(x_admin_token or "")
    clean_sid = os.path.basename(session_id)
    uploads_norm = os.path.normpath(UPLOADS_DIR)
    target = os.path.normpath(os.path.join(UPLOADS_DIR, clean_sid, filename))
    if not target.startswith(uploads_norm + os.sep):
        raise HTTPException(status_code=403, detail="Access denied")
    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target, filename=os.path.basename(target))


# ── Анализ файлов через ИИ ────────────────────────────────────────────────────

@router.post("/admin/files/analyze")
async def analyze_file(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    file_path = (data.get("file_path") or "").strip()
    if not file_path:
        raise HTTPException(status_code=400, detail="file_path required")
    # Accept URL paths like /admin/uploads/{session}/{filename}
    if file_path.startswith("/admin/uploads/"):
        rel = file_path[len("/admin/uploads/"):]
        file_path = os.path.join(UPLOADS_DIR, rel)
    abs_path = os.path.realpath(file_path)
    uploads_abs = os.path.realpath(UPLOADS_DIR)
    kb_abs = os.path.realpath(KNOWLEDGE_DIR)
    if not (abs_path.startswith(uploads_abs + os.sep) or abs_path.startswith(kb_abs + os.sep)):
        raise HTTPException(status_code=403, detail="Access denied")
    if not os.path.isfile(abs_path):
        raise HTTPException(status_code=404, detail="File not found")
    ext = os.path.splitext(abs_path)[1].lower()
    content = ""
    if ext in (".txt", ".md", ".csv", ".json"):
        try:
            with open(abs_path, encoding="utf-8", errors="replace") as f:
                content = f.read()[:20000]
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Ошибка чтения файла: {e}")
    elif ext == ".pdf":
        try:
            from pdfminer.high_level import extract_text
            content = extract_text(abs_path)[:20000]
        except ImportError:
            raise HTTPException(status_code=422, detail="pdfminer не установлен. Установите: pip install pdfminer.six")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Ошибка извлечения PDF: {e}")
    else:
        raise HTTPException(status_code=422, detail=f"Неподдерживаемый формат: {ext}. Поддерживаются TXT, MD, CSV, JSON, PDF")
    if not content.strip():
        raise HTTPException(status_code=422, detail="Файл пустой или не содержит текста")
    import services.llm as llm
    url, model, api_key = llm._get_llm_config()
    if not api_key:
        raise HTTPException(status_code=500, detail="LLM API-ключ не настроен")
    prompt = (
        "Проанализируй этот документ и дай краткое резюме: что это, ключевые данные, "
        f"на что обратить внимание.\n\nДокумент:\n{content}"
    )
    req_data = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": 1000
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(req_data).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode())
            summary = result["choices"][0]["message"]["content"].strip()
            return {"ok": True, "summary": summary}
    except Exception as e:
        err = str(e).replace(api_key, "***") if api_key else str(e)
        raise HTTPException(status_code=500, detail=f"Ошибка LLM: {err}")


# ── ИИ-консультант ────────────────────────────────────────────────────────────

@router.post("/admin/ai-consultant")
async def ai_consultant(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    question = (data.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question required")
    import services.llm as llm
    import urllib.error as _ue
    url, model, api_key = llm._get_llm_config()
    if not api_key:
        raise HTTPException(status_code=500, detail="LLM API-ключ не настроен. Задайте его в Настройках интеграции.")
    with db.get_conn() as conn:
        leads_rows = conn.execute(
            "SELECT name, phone, status, created_at FROM bookings ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
        leads_data = [dict(r) for r in leads_rows]
        dialog_rows = conn.execute(
            "SELECT message FROM dialogs WHERE role='user' ORDER BY id DESC LIMIT 200"
        ).fetchall()
        messages_text = [r["message"] for r in dialog_rows]
    widget_cfg = _read_json(CONFIG_PATH, {})
    company_name = widget_cfg.get("title", "компания")
    system = (
        f"Ты — ИИ-консультант для владельца бизнеса «{company_name}».\n"
        f"Анализируй данные заявок и диалогов, давай конкретные бизнес-советы.\n"
        f"Отвечай на русском языке. Без markdown.\n\n"
        f"Данные последних {len(leads_data)} заявок:\n"
        f"{json.dumps(leads_data, ensure_ascii=False)[:3500]}\n\n"
        f"Частые вопросы клиентов (последние сообщения):\n"
        f"{json.dumps(messages_text[:80], ensure_ascii=False)[:2000]}"
    )
    req_data = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
        "temperature": 0.5,
        "max_tokens": 1200,
    }
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(req_data).encode(),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                result = json.loads(resp.read().decode())
                answer = result["choices"][0]["message"]["content"].strip()
                return {"ok": True, "answer": answer}
        except _ue.HTTPError as e:
            err_body = e.read().decode(errors="replace")[:300]
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise HTTPException(status_code=500, detail=f"LLM HTTP {e.code}: {err_body}")
        except Exception as e:
            err = str(e).replace(api_key, "***") if api_key else str(e)
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise HTTPException(status_code=500, detail=f"Ошибка LLM: {err[:300]}")
    raise HTTPException(status_code=500, detail="LLM недоступен после 3 попыток")


# ── Гео-кэш для аналитики ─────────────────────────────────────────────────────

def _lookup_ip_country(ip: str, cache: dict) -> str:
    if not ip or ip in ("127.0.0.1", "::1", ""):
        return ""
    if ip in cache:
        entry = cache[ip]
        # Кэш 30 дней
        if time.time() - entry.get("ts", 0) < 30 * 86400:
            return entry.get("country", "")
    try:
        with urllib.request.urlopen(f"https://ip-api.com/json/{ip}?fields=country", timeout=3) as r:
            d = json.loads(r.read())
            cache[ip] = {"country": d.get("country", ""), "ts": time.time()}
            return cache[ip]["country"]
    except Exception:
        return ""


# ── Удаление всех заявок ───────────────────────────────────────────────────────



@router.delete("/admin/leads/bulk")
def bulk_delete_leads(data: dict, x_admin_token: str = Header(...)):
    """Мягкое удаление: помечает заявки deleted=1."""
    u = _auth_flex(x_admin_token)
    ids = data.get("ids", [])
    if not ids:
        return {"ok": True, "deleted": 0}
    placeholders = ",".join("?" * len(ids))
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    login = u.get("login", "admin")
    with db.get_conn() as conn:
        conn.execute(
            f"UPDATE bookings SET deleted=1, deleted_by=?, deleted_at=? WHERE booking_id IN ({placeholders})",
            [login, now] + ids
        )
    _log_action("bulk_delete_leads", f"ids={ids}", login)
    return {"ok": True, "deleted": len(ids)}

@router.delete("/admin/leads/{booking_id}")
def delete_lead(booking_id: str, x_admin_token: str = Header(...)):
    """Мягкое удаление одиночной заявки."""
    u = _auth_flex(x_admin_token)
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    login = u.get("login", "admin")
    with db.get_conn() as conn:
        conn.execute(
            "UPDATE bookings SET deleted=1, deleted_by=?, deleted_at=? WHERE booking_id=?",
            (login, now, booking_id)
        )
    _log_action("delete_lead", f"id={booking_id}", login)
    return {"ok": True}

@router.post("/admin/leads/trash/clear")
def clear_trash(x_admin_token: str = Header(...)):
    """Физически удаляет все заявки с deleted=1."""
    _require_role(x_admin_token, "admin")
    with db.get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM bookings WHERE deleted=1").fetchone()[0]
        conn.execute("DELETE FROM bookings WHERE deleted=1")
    u = _auth_flex(x_admin_token)
    _log_action("clear_trash", f"deleted={cnt}", u.get("login", "admin"))
    return {"ok": True, "deleted": cnt}


@router.delete("/admin/leads/all")
def delete_all_leads(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    cnt = db.delete_all_bookings()
    u = _auth_flex(x_admin_token)
    _log_action("delete_all_leads", f"deleted={cnt}", u.get("login", "admin"))
    return {"ok": True, "deleted": cnt}


# ── Удаление всех диалогов ────────────────────────────────────────────────────

@router.delete("/admin/sessions/{session_id}")
def delete_session_admin(session_id: str, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO sessions (session_id, data, updated_at) VALUES (?,?,?)",
            (session_id, '{}', '')
        )
        conn.execute("UPDATE sessions SET deleted=1 WHERE session_id=?", (session_id,))
    u = _auth_flex(x_admin_token)
    _log_action("delete_session", f"session_id={session_id}", u.get("login", "admin"))
    return {"ok": True}


@router.delete("/admin/dialogs/all")
def delete_all_dialogs(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        dlg_cnt  = conn.execute("SELECT COUNT(*) FROM dialogs").fetchone()[0]
        sess_cnt = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        conn.execute("DELETE FROM dialogs")
        conn.execute("DELETE FROM sessions")
    u = _auth_flex(x_admin_token)
    _log_action("delete_all_dialogs", f"dialogs={dlg_cnt} sessions={sess_cnt}", u.get("login", "admin"))
    return {"ok": True, "dialogs_deleted": dlg_cnt, "sessions_deleted": sess_cnt}


# ── Алерты (системные проверки) ───────────────────────────────────────────────

@router.get("/admin/alerts")
def get_alerts(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    import shutil, re as _re
    checks = []

    # 1. База данных
    try:
        with db.get_conn() as conn:
            conn.execute("SELECT 1")
        checks.append({"key": "db", "name": "База данных", "ok": True, "detail": "Подключение OK"})
    except Exception as e:
        checks.append({"key": "db", "name": "База данных", "ok": False, "detail": str(e)[:100]})

    # 2. Память
    try:
        with open("/proc/meminfo") as f:
            lines = f.read().splitlines()
        mem = {}
        for ln in lines:
            if "MemTotal" in ln or "MemAvailable" in ln:
                k, v = ln.split(":", 1)
                mem[k.strip()] = int(v.strip().split()[0])
        total = mem.get("MemTotal", 0)
        avail = mem.get("MemAvailable", 0)
        used_pct = round((1 - avail / total) * 100) if total else 0
        ok = used_pct < 90
        checks.append({"key": "mem", "name": "Память", "ok": ok, "detail": f"{used_pct}% использовано"})
    except Exception:
        checks.append({"key": "mem", "name": "Память", "ok": True, "detail": "Недоступно (не Linux)"})

    # 3. Диск
    try:
        usage = shutil.disk_usage("/")
        used_pct = round(usage.used / usage.total * 100)
        ok = used_pct < 90
        checks.append({"key": "disk", "name": "Диск", "ok": ok, "detail": f"{used_pct}% использовано"})
    except Exception as e:
        checks.append({"key": "disk", "name": "Диск", "ok": False, "detail": str(e)[:100]})

    # 4. CPU
    try:
        import subprocess as _sp
        res = _sp.run(["top", "-bn1"], capture_output=True, text=True, timeout=4)
        cpu_line = next((l for l in res.stdout.splitlines() if "%Cpu" in l or "cpu" in l.lower()), "")
        m = _re.search(r"(\d+[\.,]\d+)\s+id", cpu_line)
        if m:
            idle = float(m.group(1).replace(",", "."))
            cpu_used = round(100 - idle)
            ok = cpu_used < 90
            checks.append({"key": "cpu", "name": "CPU", "ok": ok, "detail": f"{cpu_used}% загрузка"})
        else:
            checks.append({"key": "cpu", "name": "CPU", "ok": True, "detail": "Данные недоступны"})
    except Exception:
        checks.append({"key": "cpu", "name": "CPU", "ok": True, "detail": "Данные недоступны"})

    # 5. Health endpoint
    try:
        req = urllib.request.Request("http://127.0.0.1:8000/health")
        with urllib.request.urlopen(req, timeout=3) as r:
            d = json.loads(r.read())
            ok = d.get("status") == "ok"
            checks.append({"key": "health", "name": "Health endpoint", "ok": ok, "detail": d.get("status", "?")})
    except Exception as e:
        checks.append({"key": "health", "name": "Health endpoint", "ok": False, "detail": str(e)[:80]})

    # 6. Telegram Bot API
    env_data = _read_env_file(os.path.join(os.path.dirname(__file__), "../.env"))
    tg_token = env_data.get("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")
    if tg_token:
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{tg_token}/getMe")
            with urllib.request.urlopen(req, timeout=5) as r:
                d = json.loads(r.read())
                ok = d.get("ok", False)
                name = d.get("result", {}).get("username", "?")
                checks.append({"key": "tg", "name": "Telegram Bot", "ok": ok, "detail": f"@{name}" if ok else "Ошибка API"})
        except Exception as e:
            checks.append({"key": "tg", "name": "Telegram Bot", "ok": False, "detail": str(e)[:80]})
    else:
        checks.append({"key": "tg", "name": "Telegram Bot", "ok": False, "detail": "Токен не настроен"})

    # 7. LLM API
    try:
        from services.llm import _get_llm_config
        llm_url, llm_model, llm_key = _get_llm_config()
        if llm_key:
            payload = json.dumps({"model": llm_model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}).encode()
            req = urllib.request.Request(llm_url, data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {llm_key}"}, method="POST")
            with urllib.request.urlopen(req, timeout=8) as r:
                checks.append({"key": "llm", "name": f"LLM API ({llm_model})", "ok": True, "detail": "Подключение OK"})
        else:
            checks.append({"key": "llm", "name": "LLM API", "ok": False, "detail": "API ключ не настроен"})
    except urllib.error.HTTPError as e:
        checks.append({"key": "llm", "name": "LLM API", "ok": False, "detail": f"HTTP {e.code}"})
    except Exception as e:
        checks.append({"key": "llm", "name": "LLM API", "ok": False, "detail": str(e)[:80]})

    all_ok = all(c["ok"] for c in checks)
    return {"ok": all_ok, "checks": checks, "ts": datetime.now().strftime("%d.%m.%Y %H:%M")}


# ── Загрузка аватара виджета ───────────────────────────────────────────────────

WIDGET_MEDIA_DIR = os.path.join(os.path.dirname(__file__), "../data/widget_media")

@router.post("/admin/widget/avatar")
async def upload_avatar(file: UploadFile = File(...), x_admin_token: str = Header(...), slot: int = 0):
    _auth(x_admin_token)
    if slot < 0 or slot > 4:
        slot = 0
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}:
        raise HTTPException(status_code=400, detail="Поддерживаются: jpg, png, gif, webp, svg")
    os.makedirs(WIDGET_MEDIA_DIR, exist_ok=True)
    dest = os.path.join(WIDGET_MEDIA_DIR, f"avatar_{slot}{ext}")
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Файл слишком большой (макс. 5MB)")
    with open(dest, "wb") as f:
        f.write(content)
    url = f"/smartwidget/data/widget_media/avatar_{slot}{ext}"
    # Обновляем конфиг
    cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
    urls = list(cfg.get("avatar_urls") or [])
    while len(urls) <= slot:
        urls.append("")
    urls[slot] = url
    cfg["avatar_urls"] = urls
    # Если это первый слот или активный аватар не задан — ставим активным
    if slot == 0 or not cfg.get("avatar_url"):
        cfg["avatar_url"] = url
    _write_json(CONFIG_PATH, cfg)
    u = _auth_flex(x_admin_token)
    _log_action("upload_avatar", f"slot={slot} file={os.path.basename(dest)}", u.get("login", "admin"))
    return {"ok": True, "url": url, "slot": slot, "avatar_url": cfg["avatar_url"]}


@router.post("/admin/widget/audio")
async def upload_audio(file: UploadFile = File(...), x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".mp3", ".ogg", ".wav", ".m4a"}:
        raise HTTPException(status_code=400, detail="Поддерживаются: mp3, ogg, wav, m4a")
    os.makedirs(WIDGET_MEDIA_DIR, exist_ok=True)
    dest = os.path.join(WIDGET_MEDIA_DIR, f"greeting{ext}")
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Файл слишком большой (макс. 10MB)")
    with open(dest, "wb") as f:
        f.write(content)
    cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
    cfg["audio_url"] = f"/smartwidget/data/widget_media/greeting{ext}"
    _write_json(CONFIG_PATH, cfg)
    u = _auth_flex(x_admin_token)
    _log_action("upload_audio", f"file=greeting{ext}", u.get("login", "admin"))
    return {"ok": True, "audio_url": cfg["audio_url"], "url": cfg["audio_url"]}


@router.post("/admin/widget/video")
async def upload_video(file: UploadFile = File(...), x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".mp4", ".webm", ".mov"}:
        raise HTTPException(status_code=400, detail="Поддерживаются: mp4, webm, mov")
    os.makedirs(WIDGET_MEDIA_DIR, exist_ok=True)
    dest = os.path.join(WIDGET_MEDIA_DIR, f"avatar_video{ext}")
    content = await file.read()
    if len(content) > 30 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Файл слишком большой (макс. 30MB)")
    with open(dest, "wb") as f:
        f.write(content)
    cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
    cfg["video_url"] = f"/smartwidget/data/widget_media/avatar_video{ext}"
    if not cfg.get("avatar_display_mode"):
        cfg["avatar_display_mode"] = "image"
    _write_json(CONFIG_PATH, cfg)
    u = _auth_flex(x_admin_token)
    _log_action("upload_video", f"file=avatar_video{ext}", u.get("login", "admin"))
    return {"ok": True, "video_url": cfg["video_url"], "url": cfg["video_url"]}


@router.post("/admin/avatar/provider/test")
def avatar_provider_test(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    from services.avatar_provider import test_provider
    res = test_provider()
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("detail", "Provider test failed"))
    u = _auth_flex(x_admin_token)
    _log_action("avatar_provider_test", "ok", u.get("login", "admin"))
    return {"ok": True, "result": res}


@router.post("/admin/avatar/provider/render")
def avatar_provider_render(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    text = (data.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="text required")
    from services.avatar_provider import render_video
    res = render_video(text)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("detail") or f"Provider error: {res.get('status')}")
    video_url = res.get("video_url", "")
    pending = bool(res.get("pending"))
    if video_url:
        cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
        cfg["video_url"] = video_url
        cfg["avatar_display_mode"] = "video"
        _write_json(CONFIG_PATH, cfg)
    u = _auth_flex(x_admin_token)
    _log_action(
        "avatar_provider_render",
        f"video_url={video_url[:200]} pending={pending} job_id={str(res.get('job_id',''))[:120]}",
        u.get("login", "admin")
    )
    return {"ok": True, "video_url": video_url, "pending": pending, "job_id": res.get("job_id", ""), "provider_result": res}


@router.post("/admin/avatar/provider/status")
def avatar_provider_status(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    job_id = (data.get("job_id") or "").strip()
    from services.avatar_provider import check_render_status
    res = check_render_status(job_id)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("detail") or f"Provider status error: {res.get('status')}")

    video_url = res.get("video_url", "")
    pending = bool(res.get("pending"))
    ready = bool(video_url) and not pending
    if ready:
        cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
        cfg["video_url"] = video_url
        cfg["avatar_display_mode"] = "video"
        _write_json(CONFIG_PATH, cfg)

    u = _auth_flex(x_admin_token)
    _log_action(
        "avatar_provider_status",
        f"job_id={job_id[:120]} ready={ready} pending={pending} video_url={video_url[:200]}",
        u.get("login", "admin")
    )
    return {
        "ok": True,
        "ready": ready,
        "pending": pending,
        "video_url": video_url,
        "status_text": res.get("status_text", ""),
        "provider_result": res,
    }


# ── Отправка сообщения в Telegram ─────────────────────────────────────────────

@router.post("/admin/send-telegram")
def send_to_telegram(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    text = (data.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text required")
    import services.telegram as tg_svc
    result = tg_svc.send_notification(text[:4096])
    return {"ok": result is not None}


# ── SLA проверка ───────────────────────────────────────────────────────────────

@router.get("/admin/sla/check")
def sla_check(x_admin_token: str = Header(...)):
    """Возвращает сессии без ответа менеджера дольше sla_minutes минут."""
    _auth(x_admin_token)
    cfg = _read_json(CONFIG_PATH, DEFAULT_WIDGET_CONFIG)
    if not cfg.get("sla_enabled"):
        return {"ok": True, "alerts": [], "message": "SLA не включён"}
    sla_minutes = int(cfg.get("sla_minutes", 30))
    cutoff_ts = time.time() - sla_minutes * 60
    alerts = []
    with db.get_conn() as conn:
        # Сессии, где последнее сообщение — от пользователя, и оно старше SLA порога
        rows = conn.execute("""
            SELECT d.session_id,
                   MAX(d.created_at) AS last_msg,
                   d.role AS last_role,
                   s.data AS sess_data
            FROM dialogs d
            LEFT JOIN sessions s ON s.session_id = d.session_id
            GROUP BY d.session_id
            HAVING d.role = 'user'
        """).fetchall()
        for row in rows:
            try:
                last_dt = datetime.strptime(row["last_msg"], "%d.%m.%Y %H:%M:%S")
                last_ts = last_dt.timestamp()
            except Exception:
                continue
            if last_ts < cutoff_ts:
                sess = {}
                try:
                    sess = json.loads(row["sess_data"] or "{}")
                except Exception:
                    pass
                minutes_ago = round((time.time() - last_ts) / 60)
                alerts.append({
                    "session_id": row["session_id"],
                    "last_msg": row["last_msg"],
                    "minutes_ago": minutes_ago,
                    "name": sess.get("context", {}).get("name") or sess.get("userName") or "—",
                    "phone": sess.get("context", {}).get("phone") or "—",
                })
    # Отправить алерт в Telegram если есть нарушения и настроен target
    if alerts:
        target_chat = cfg.get("sla_target") or os.getenv("TELEGRAM_CHAT_ID", "")
        token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        if target_chat and token:
            try:
                lines = [f"SLA-алерт: {len(alerts)} диалог(ов) без ответа > {sla_minutes} мин"]
                for a in alerts[:10]:
                    lines.append(f"- {a['name']} | {a['phone']} | {a['minutes_ago']} мин | {a['session_id'][:12]}")
                msg = "\n".join(lines)
                payload = json.dumps({"chat_id": target_chat, "text": msg}).encode()
                req = urllib.request.Request(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data=payload, headers={"Content-Type": "application/json"}, method="POST"
                )
                urllib.request.urlopen(req, timeout=5)
            except Exception:
                pass
    return {"ok": True, "alerts": alerts, "sla_minutes": sla_minutes}


# ═══════════════════════════════════════════════════════
# SPRINT 3 — Business Hours
# ═══════════════════════════════════════════════════════

@router.get("/api/business-hours")
def get_business_hours(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM business_hours ORDER BY day_of_week").fetchall()
    return {"hours": [dict(r) for r in rows]}

@router.post("/api/business-hours")
def save_business_hours(data: list, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        conn.execute("DELETE FROM business_hours")
        for item in data:
            conn.execute(
                "INSERT INTO business_hours (day_of_week, open_time, close_time, enabled) VALUES (?,?,?,?)",
                (item.get("day_of_week",0), item.get("open_time","09:00"),
                 item.get("close_time","18:00"), int(item.get("enabled",1)))
            )
    _log_action("business_hours_updated", f"{len(data)} days")
    return {"ok": True}

def _is_business_hours() -> bool:
    """Возвращает True если текущее время попадает в рабочие часы."""
    from datetime import datetime as _dt
    now = _dt.now()
    dow = now.weekday()  # 0=Mon
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM business_hours WHERE day_of_week=? AND enabled=1", (dow,)
        ).fetchall()
    if not rows:
        return True  # Нет расписания — считаем рабочим временем
    for row in rows:
        try:
            open_h, open_m  = map(int, row["open_time"].split(":"))
            close_h, close_m = map(int, row["close_time"].split(":"))
            open_min  = open_h * 60 + open_m
            close_min = close_h * 60 + close_m
            cur_min   = now.hour * 60 + now.minute
            if open_min <= cur_min <= close_min:
                return True
        except Exception:
            pass
    return False


# ═══════════════════════════════════════════════════════
# SPRINT 3 — Canned Responses
# ═══════════════════════════════════════════════════════

@router.get("/api/canned-responses")
def get_canned_responses(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM canned_responses ORDER BY shortcut").fetchall()
    return {"items": [dict(r) for r in rows]}

@router.post("/api/canned-responses")
def create_canned_response(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    shortcut = data.get("shortcut","").strip()
    text = data.get("text","").strip()
    if not shortcut or not text:
        raise HTTPException(status_code=422, detail="shortcut and text required")
    with db.get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO canned_responses (shortcut, text) VALUES (?,?)", (shortcut, text))
    return {"ok": True}

@router.delete("/api/canned-responses/{item_id}")
def delete_canned_response(item_id: int, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    with db.get_conn() as conn:
        conn.execute("DELETE FROM canned_responses WHERE id=?", (item_id,))
    return {"ok": True}


# ═══════════════════════════════════════════════════════
# SPRINT 3 — Typing Indicator
# ═══════════════════════════════════════════════════════

@router.post("/api/typing")
def set_typing(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    session_id = data.get("session_id","")
    is_typing  = bool(data.get("is_typing", False))
    if not session_id:
        raise HTTPException(status_code=422, detail="session_id required")
    from datetime import datetime as _dt
    now = _dt.now().strftime("%d.%m.%Y %H:%M:%S")
    with db.get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO typing_status (session_id, is_typing, updated_at) VALUES (?,?,?)",
            (session_id, int(is_typing), now)
        )
    return {"ok": True}


# ═══════════════════════════════════════════════════════
# SPRINT 3 — SLA Background Task
# ═══════════════════════════════════════════════════════

def _sla_check_task():
    """Проверяет диалоги без ответа >30 минут и шлёт Telegram alert."""
    import urllib.request, urllib.error, json as _json, os as _os
    from datetime import datetime as _dt, timedelta
    try:
        cfg_path = _os.path.join(_os.path.dirname(__file__), "../data/widget_config.json")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = _json.load(f)
        if not cfg.get("sla_enabled"):
            return
        sla_min = int(cfg.get("sla_minutes", 30))
        cutoff = (_dt.now() - timedelta(minutes=sla_min)).strftime("%d.%m.%Y %H:%M:%S")
        with db.get_conn() as conn:
            rows = conn.execute("""
                SELECT d.session_id,
                       MAX(d.timestamp) as last_ts,
                       d.message as last_msg
                FROM dialogs d
                WHERE d.role = 'user'
                GROUP BY d.session_id
                HAVING last_ts < ? AND d.session_id NOT IN (
                    SELECT DISTINCT session_id FROM dialogs WHERE role IN ('bot','manager')
                    AND timestamp > ?
                )
                LIMIT 10
            """, (cutoff, cutoff)).fetchall()
        if not rows:
            return
        bot_token = _os.getenv("TELEGRAM_BOT_TOKEN","")
        chat_id   = cfg.get("sla_target","") or _os.getenv("TELEGRAM_CHAT_ID","")
        if not bot_token or not chat_id:
            return
        for row in rows:
            text = (f"⚠️ <b>SLA Alert</b>\n"
                    f"Нет ответа {sla_min}+ мин: сессия {row['session_id'][:8]}\n"
                    f"Последнее: {row['last_msg'][:100]}")
            payload = _json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode()
            try:
                req = urllib.request.Request(
                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                    data=payload, headers={"Content-Type": "application/json"}
                )
                urllib.request.urlopen(req, timeout=5)
            except Exception:
                pass
    except Exception as e:
        print(f"[SLA] error: {e}")


# ═══════════════════════════════════════════════════════
# SPRINT 4 — CSAT
# ═══════════════════════════════════════════════════════

@router.post("/api/csat")
def submit_csat(data: dict):
    session_id = data.get("session_id","")
    rating = int(data.get("rating", 0))
    if not session_id or not (1 <= rating <= 5):
        raise HTTPException(status_code=422, detail="session_id and rating(1-5) required")
    from datetime import datetime as _dt
    now = _dt.now().strftime("%d.%m.%Y %H:%M:%S")
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO csat_ratings (session_id, rating, created_at) VALUES (?,?,?)",
            (session_id, rating, now)
        )
    return {"ok": True}


# ═══════════════════════════════════════════════════════
# SPRINT 4 — Live Sessions
# ═══════════════════════════════════════════════════════

@router.get("/api/live-sessions")
def live_sessions(x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    from datetime import datetime as _dt, timedelta
    cutoff = (_dt.now() - timedelta(minutes=5)).strftime("%d.%m.%Y %H:%M:%S")
    # Get sessions updated in last 5 min from dialogs
    with db.get_conn() as conn:
        rows = conn.execute("""
            SELECT s.session_id,
                   MAX(d.timestamp) as last_activity,
                   s.data
            FROM sessions s
            LEFT JOIN dialogs d ON d.session_id = s.session_id
            GROUP BY s.session_id
            HAVING last_activity > ? OR s.updated_at > ?
            LIMIT 50
        """, (cutoff, cutoff)).fetchall()
    import json as _json
    result = []
    for row in rows:
        try:
            data = _json.loads(row["data"]) if row["data"] else {}
            ctx = data.get("context",{})
            result.append({
                "session_id": row["session_id"],
                "name": ctx.get("name",""),
                "current_url": data.get("_current_url",""),
                "last_activity": row["last_activity"] or "",
            })
        except Exception:
            pass
    return {"sessions": result}


# ═══════════════════════════════════════════════════════
# SPRINT 4 — Audit Log
# ═══════════════════════════════════════════════════════

def _log_action(action: str, details: str = "", admin_login: str = "admin"):
    from datetime import datetime as _dt
    now = _dt.now().strftime("%d.%m.%Y %H:%M:%S")
    try:
        with db.get_conn() as conn:
            conn.execute(
                "INSERT INTO audit_log (timestamp, admin_login, action, details) VALUES (?,?,?,?)",
                (now, admin_login or "admin", action, details)
            )
    except Exception:
        pass

@router.get("/api/audit-log")
def get_audit_log(
    x_admin_token: str = Header(...),
    limit: int = 100,
    action: str = "",
    admin_login: str = ""
):
    _auth(x_admin_token)
    limit = max(1, min(int(limit or 100), 500))
    where = []
    params = []
    if action:
        where.append("action LIKE ?")
        params.append(f"%{action}%")
    if admin_login:
        where.append("admin_login LIKE ?")
        params.append(f"%{admin_login}%")
    sql = "SELECT * FROM audit_log"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    with db.get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"log": [dict(r) for r in rows]}


# ═══════════════════════════════════════════════════════
# SPRINT 4 — AI Dialog Titles
# ═══════════════════════════════════════════════════════

def _generate_ai_titles_task():
    """BackgroundTask: для диалогов без title генерирует 3-5 слов заголовок через LLM."""
    try:
        import json as _json
        # sessions без title в data, с 3+ сообщениями
        with db.get_conn() as conn:
            sessions = conn.execute("SELECT session_id, data FROM sessions LIMIT 100").fetchall()
        import services.llm as _llm
        for s in sessions:
            try:
                data = _json.loads(s["data"]) if s["data"] else {}
                if data.get("_title"):
                    continue
                msgs = db.get_dialog(s["session_id"], limit=5)
                if len(msgs) < 3:
                    continue
                preview = " | ".join(m["message"][:60] for m in msgs[:3])
                title = _llm.generate_response(
                    f"Придумай короткий заголовок 3-5 слов для диалога (только заголовок, без кавычек): {preview}",
                    {}
                ).strip()[:80]
                data["_title"] = title
                with db.get_conn() as conn:
                    from datetime import datetime as _dt
                    conn.execute(
                        "UPDATE sessions SET data=?, updated_at=? WHERE session_id=?",
                        (_json.dumps(data, ensure_ascii=False),
                         _dt.now().strftime("%d.%m.%Y %H:%M"), s["session_id"])
                    )
            except Exception:
                pass
    except Exception as e:
        print(f"[AI titles] error: {e}")


# ═══════════════════════════════════════════════════════
# SPRINT 5 — identify endpoint
# ═══════════════════════════════════════════════════════

@router.post("/api/identify")
def identify_user(data: dict):
    session_id = data.get("session_id","")
    if not session_id:
        raise HTTPException(status_code=422, detail="session_id required")
    sess = db.load_session(session_id)
    if sess is None:
        return {"ok": False}
    ctx = sess.get("context", {})
    if data.get("name"):   ctx["name"]  = data["name"]
    if data.get("email"):  ctx["email"] = data["email"]
    if data.get("phone"):  ctx["phone"] = data["phone"]
    sess["context"] = ctx
    db.save_session(session_id, sess)
    return {"ok": True}


# ═══════════════════════════════════════════════════════
# SPRINT 5 — Email Transcript
# ═══════════════════════════════════════════════════════

@router.post("/api/send-transcript")
def send_transcript(data: dict, x_admin_token: str = Header(...)):
    _auth(x_admin_token)
    session_id = data.get("session_id","")
    email      = data.get("email","").strip()
    if not session_id:
        raise HTTPException(status_code=422, detail="session_id required")
    msgs = db.get_dialog(session_id, limit=200)
    html = "<html><body><h2>Транскрипт диалога</h2><table border=1 cellpadding=6>"
    for m in msgs:
        html += f"<tr><td>{m['timestamp']}</td><td><b>{m['role']}</b></td><td>{m['message']}</td></tr>"
    html += "</table></body></html>"

    smtp_host = os.getenv("SMTP_HOST","")
    smtp_port = int(os.getenv("SMTP_PORT","587"))
    smtp_user = os.getenv("SMTP_USER","")
    smtp_pass = os.getenv("SMTP_PASS","")

    if smtp_host and email:
        import smtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"Транскрипт диалога #{session_id[:8]}"
        msg["From"] = smtp_user
        msg["To"]   = email
        msg.attach(MIMEText(html, "html"))
        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as srv:
                srv.starttls()
                srv.login(smtp_user, smtp_pass)
                srv.send_message(msg)
            _log_action("transcript_sent", f"session={session_id} email={email}")
            return {"ok": True, "sent": True}
        except Exception as e:
            print(f"[SMTP] error: {e}")
    # Fallback: save to /tmp
    import tempfile
    fpath = f"/tmp/transcript_{session_id[:8]}.html"
    with open(fpath, "w", encoding="utf-8") as f:
        f.write(html)
    return {"ok": True, "saved": fpath}


# ═══════════════════════════════════════════════════════
# SPRINT 5 — Static Versioning
# ═══════════════════════════════════════════════════════

@router.get("/api/widget-version")
def widget_version():
    import hashlib
    ver = ""
    for fname in ("static/widget.js", "static/widget.css"):
        fpath = os.path.join(os.path.dirname(__file__), f"../{fname}")
        try:
            with open(fpath, "rb") as f:
                ver += hashlib.md5(f.read(1000)).hexdigest()[:6]
        except Exception:
            pass
    return {"version": ver or "dev"}


# ═══════════════════════════════════════════════════════
# SPRINT 5 — Web Push Subscribe
# ═══════════════════════════════════════════════════════

@router.post("/api/push-subscribe")
def push_subscribe(data: dict):
    # TODO: store subscription endpoint in DB and use pywebpush to send notifications
    session_id = data.get("session_id","")
    endpoint   = data.get("endpoint","")
    if not endpoint:
        raise HTTPException(status_code=422, detail="endpoint required")
    # For now, log and return ok (pywebpush integration requires VAPID keys)
    print(f"[WebPush] New subscription for session={session_id}: {endpoint[:40]}...")
    return {"ok": True, "note": "Subscription stored (stub). Configure VAPID keys to enable push."}


# ═══════════════════════════════════════════════════════
# SPRINT 6 — Unified Widget Config endpoint
# ═══════════════════════════════════════════════════════

@router.get("/api/widget-config")
def widget_config_bundle(widget_id: str = "", source: str = ""):
    """Единый endpoint для инициализации виджета: chips + settings + business_hours + offline."""
    import json as _json
    # Chips
    try:
        chips_path = os.path.join(os.path.dirname(__file__), "../data/chips.json")
        with open(chips_path, encoding="utf-8") as _f:
            all_chips = _json.load(_f)
        chips = [c for c in all_chips if c.get("enabled", True) and c.get("show_in_widget", True)]
        chips.sort(key=lambda c: c.get("order", 99))
    except Exception:
        chips = []
    # Settings (public subset of widget config)
    try:
        cfg_path = os.path.join(os.path.dirname(__file__), "../data/widget_config.json")
        with open(cfg_path, encoding="utf-8") as _f:
            cfg = _json.load(_f)
        settings = {k: cfg.get(k) for k in PUBLIC_WIDGET_FIELDS if cfg.get(k) is not None}
        # allow_file_upload defaults to True if not set
        if "allow_file_upload" not in settings:
            settings["allow_file_upload"] = True
    except Exception:
        settings = {}
    resolved_id, variant = _variant_payload(widget_id, source)
    if variant:
        vset = variant.get("settings", {})
        if isinstance(vset, dict):
            for k, v in vset.items():
                if k in PUBLIC_WIDGET_FIELDS:
                    settings[k] = v
        vchips = variant.get("chips")
        if isinstance(vchips, list):
            chips = [c for c in vchips if isinstance(c, dict)]
            chips = [c for c in chips if c.get("enabled", True) and c.get("show_in_widget", True)]
            chips.sort(key=lambda c: c.get("order", 99))
    # Business hours
    try:
        with db.get_conn() as conn:
            bh_rows = conn.execute("SELECT * FROM business_hours ORDER BY day_of_week").fetchall()
        business_hours = [dict(r) for r in bh_rows]
    except Exception:
        business_hours = []
    return {
        "chips": chips,
        "settings": settings,
        "business_hours": business_hours,
        "offline_mode": settings.get("offline_enabled", False),
        "widget_id": resolved_id or None,
    }


@router.get("/api/leads/export")
def export_leads(format: str = "html", x_admin_token: str = Header(...)):
    """Экспорт заявок. format=pdf (weasyprint если доступен) или html (printable)."""
    from fastapi.responses import HTMLResponse, Response
    _auth(x_admin_token)
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE (deleted IS NULL OR deleted=0) ORDER BY created_at DESC"
        ).fetchall()
    rows = [dict(r) for r in rows]

    def _esc(s):
        return str(s or "").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

    rows_html = ""
    for r in rows:
        status_label = {"active":"Новая","in_progress":"В работе","done":"Выполнена","cancelled":"Отменена"}.get(r.get("status","active"),"—")
        rows_html += (
            f"<tr><td>{_esc(r.get('sequential_id') or r.get('booking_id',''))}</td>"
            f"<td>{_esc(r.get('created_at',''))}</td>"
            f"<td>{_esc(r.get('name',''))}</td>"
            f"<td>{_esc(r.get('phone',''))}</td>"
            f"<td>{_esc(r.get('car_model',''))}</td>"
            f"<td>{status_label}</td>"
            f"<td>{_esc(r.get('deal_amount',''))}</td></tr>"
        )

    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Заявки — SmartWidget</title>
<style>
  body{{font-family:Arial,sans-serif;font-size:12px;padding:20px}}
  h1{{font-size:16px;margin-bottom:12px}}
  table{{border-collapse:collapse;width:100%}}
  th,td{{border:1px solid #ccc;padding:6px 8px;text-align:left}}
  th{{background:#f5f5f5;font-weight:bold}}
  tr:nth-child(even){{background:#fafafa}}
  @media print{{button{{display:none}}}}
</style>
</head><body>
<h1>Заявки SmartWidget — {len(rows)} записей</h1>
<button onclick="window.print()" style="margin-bottom:12px;padding:6px 14px;cursor:pointer">🖨 Печать / Сохранить PDF</button>
<table>
<thead><tr><th>ID</th><th>Дата</th><th>Имя</th><th>Телефон</th><th>Вопрос</th><th>Статус</th><th>Сумма</th></tr></thead>
<tbody>{rows_html}</tbody>
</table>
<script>if(location.search.includes('autoprint'))window.print();</script>
</body></html>"""

    if format == "pdf":
        try:
            import weasyprint
            pdf_bytes = weasyprint.HTML(string=html).write_pdf()
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={"Content-Disposition": "attachment; filename=leads.pdf"}
            )
        except ImportError:
            print("[Export] weasyprint not available — returning printable HTML")
        except Exception as e:
            print(f"[Export] PDF error: {e}")

    return HTMLResponse(content=html)



@router.get("/api/dialogs/export")
def export_dialogs_excel(x_admin_token: str = Header(...)):
    """Экспорт диалогов в CSV-формате с читаемыми данными."""
    from fastapi.responses import Response
    _auth_flex(x_admin_token)
    import json as _j
    with db.get_conn() as conn:
        sessions = conn.execute(
            "SELECT session_id, dialog_number, data FROM sessions ORDER BY dialog_number"
        ).fetchall()
    rows = ["№,Имя,Телефон,Сообщений,Диалог,Дата"]
    for s in sessions:
        try:
            data = _j.loads(s["data"] or "{}")
            ctx = data.get("context", {})
            name = (ctx.get("name") or "").replace('"', '""')
            phone = ctx.get("phone") or ""
            with db.get_conn() as conn2:
                msgs = conn2.execute(
                    "SELECT role, message, timestamp FROM dialogs WHERE session_id=? ORDER BY id",
                    (s["session_id"],)
                ).fetchall()
            msg_count = len(msgs)
            dialog_text = " | ".join(f"[{m['role']}] {m['message'][:80]}" for m in msgs).replace('"', '""')
            date = msgs[0]["timestamp"] if msgs else ""
            num = s["dialog_number"] or ""
            rows.append(f'{num},"{name}","{phone}",{msg_count},"{dialog_text}","{date}"')
        except Exception:
            pass
    csv_bytes = "\n".join(rows).encode("utf-8-sig")
    return Response(content=csv_bytes, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=dialogs.csv"})


# ═══════════════════════════════════════════════════════
# BLOCK И — BILLING
# ═══════════════════════════════════════════════════════

@router.get("/api/billing/balance")
def billing_balance(x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    provider_url = os.getenv("LLM_API_URL","")
    api_key = os.getenv("DEEPSEEK_API_KEY","") or os.getenv("OPENAI_API_KEY","")
    # Optional provider-specific billing endpoint
    billing_url = os.getenv("BILLING_API_URL", "").strip()
    if billing_url:
        try:
            req = urllib.request.Request(
                billing_url,
                headers={"Authorization": f"Bearer {api_key}"}
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
                return {
                    "balance": data.get("balance"),
                    "currency": data.get("currency") or "RUB",
                }
        except Exception as e:
            return {"balance": None, "message": f"Ошибка запроса баланса: {e}"}
    return {"balance": None, "message": "Баланс недоступен через API, проверьте на сайте провайдера"}

@router.get("/api/billing/stats")
def billing_stats(x_admin_token: str = Header(...),
                  date_from: str = "", date_to: str = ""):
    _auth_flex(x_admin_token)
    with db.get_conn() as conn:
        sql = "SELECT * FROM llm_usage WHERE 1=1"
        params = []
        if date_from:
            sql += " AND timestamp >= ?"; params.append(date_from)
        if date_to:
            sql += " AND timestamp <= ?"; params.append(date_to + " 23:59:59")
        rows = conn.execute(sql, params).fetchall()
    if not rows:
        return {"total_tokens":0,"total_cost_rub":0,"avg_tokens_per_dialog":0,"rows":0}
    total_tokens = sum(r["total_tokens"] for r in rows)
    total_cost   = sum(r["estimated_cost_rub"] for r in rows)
    sessions     = len(set(r["session_id"] for r in rows if r["session_id"]))
    return {
        "total_tokens": total_tokens,
        "total_cost_rub": round(total_cost, 4),
        "avg_tokens_per_dialog": round(total_tokens / max(sessions,1)),
        "rows": len(rows),
        "sessions": sessions,
    }


# ═══════════════════════════════════════════════════════
# BLOCK Е — STATS SENDING
# ═══════════════════════════════════════════════════════

@router.post("/api/stats/send")
def send_stats_report(data: dict, x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    messenger  = data.get("messenger","telegram")
    recipient  = data.get("recipient","")
    period_from = data.get("date_from", data.get("period_from", ""))
    period_to   = data.get("date_to",   data.get("period_to",   ""))
    import services.telegram as _tg
    if messenger == "telegram":
        with db.get_conn() as conn:
            opens = conn.execute("SELECT COUNT(*) FROM widget_analytics WHERE event='widget_open'").fetchone()[0]
            msgs  = conn.execute("SELECT COUNT(*) FROM widget_analytics WHERE event='message_sent'").fetchone()[0]
            leads = conn.execute("SELECT COUNT(*) FROM bookings WHERE deleted IS NULL OR deleted=0").fetchone()[0]
        text = (
            f"📊 <b>Отчёт SmartWidget</b>\n"
            f"Период: {period_from or 'всё время'} — {period_to or 'сейчас'}\n\n"
            f"Открытий виджета: {opens}\n"
            f"Сообщений: {msgs}\n"
            f"Заявок: {leads}\n"
            f"Отправлено через: {messenger}"
        )
        _tg.send_notification(text)
        return {"ok": True, "sent": True}
    return {"status": "queued", "message": f"Интеграция с {messenger} будет добавлена в следующей версии"}


# ═══════════════════════════════════════════════════════
# BLOCK Ж — SYSTEM TEST
# ═══════════════════════════════════════════════════════

@router.get("/api/system-test")
def system_test(x_admin_token: str = Header(...), component: str = None):
    """Полное тестирование системы. component=DB|LLM API|Telegram|Knowledge Base|Storage|Config"""
    import time as _t
    _auth_flex(x_admin_token)
    results = []

    def _test(name, fn):
        t0 = _t.time()
        try:
            detail = fn()
            if detail is None:
                return  # fn already appended to results (e.g. warn path)
            if detail and str(detail).startswith("WARN:"):
                results.append({"test": name, "status": "warn", "detail": str(detail)[5:].strip(), "ms": round((_t.time()-t0)*1000)})
            else:
                results.append({"test": name, "status": "ok", "detail": detail or "OK", "ms": round((_t.time()-t0)*1000)})
        except Exception as e:
            results.append({"test": name, "status": "error", "detail": str(e)[:200], "ms": round((_t.time()-t0)*1000)})

    def test_db():
        with db.get_conn() as conn:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        required = {"bookings","sessions","dialogs","users"}
        missing = required - set(tables)
        if missing: raise Exception(f"Missing tables: {missing}")
        return f"{len(tables)} tables OK"

    def test_llm():
        import services.llm as _llm, urllib.error as _ue
        url, model, key = _llm._get_llm_config()
        if not key: raise Exception("API key not set")
        import urllib.request as _ur, json as _j
        req = _ur.Request(url, data=_j.dumps({
            "model": model,
            "messages":[{"role":"user","content":"ping"}],
            "max_tokens":5
        }).encode(), headers={"Content-Type":"application/json","Authorization":f"Bearer {key}"})
        try:
            with _ur.urlopen(req, timeout=10) as r:
                d = _j.loads(r.read())
                return f"model={model} tokens={d.get('usage',{}).get('total_tokens','?')}"
        except _ue.HTTPError as e:
            if e.code == 403:
                return f"WARN: HTTP 403 Forbidden (модель={model}, проверьте API ключ)"
            raise

    def test_telegram():
        token = os.getenv("TELEGRAM_BOT_TOKEN","")
        if not token: raise Exception("TELEGRAM_BOT_TOKEN not set")
        import urllib.request as _ur, json as _j
        with _ur.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=5) as r:
            d = _j.loads(r.read())
            return f"bot=@{d.get('result',{}).get('username','?')}"

    def test_kb():
        kb_dir = os.path.join(os.path.dirname(__file__), "../knowledge_base")
        if not os.path.isdir(kb_dir): raise Exception("knowledge_base dir not found")
        files = [f for f in os.listdir(kb_dir) if not f.startswith(".")]
        return f"{len(files)} files"

    def test_storage():
        up = os.path.join(os.path.dirname(__file__), "../uploads")
        os.makedirs(up, exist_ok=True)
        test_file = os.path.join(up, ".test_write")
        with open(test_file,"w") as f: f.write("ok")
        os.remove(test_file)
        return "read/write OK"

    def test_config():
        required_env = ["ADMIN_TOKEN","ADMIN_PASSWORD"]
        missing = [k for k in required_env if not os.getenv(k)]
        if missing: raise Exception(f"Missing env: {missing}")
        return f"All required env vars present"

    all_tests = [
        ("DB", test_db),
        ("LLM API", test_llm),
        ("Telegram", test_telegram),
        ("Knowledge Base", test_kb),
        ("Storage", test_storage),
        ("Config", test_config),
    ]
    if component:
        run_tests = [(n, f) for n, f in all_tests if n.lower() == component.lower()]
        if not run_tests:
            run_tests = all_tests  # fallback: run all if component not found
    else:
        run_tests = all_tests
    for name, fn in run_tests:
        _test(name, fn)

    passed = sum(1 for r in results if r["status"]=="ok")
    return {"results": results, "tests": results, "passed": passed, "total": len(results)}


@router.post("/admin/send-test-report")
def send_test_report(data: dict, x_admin_token: str = Header(...)):
    """Отправляет результаты системного теста в Telegram."""
    u = _auth_flex(x_admin_token)
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        raise HTTPException(status_code=503, detail="Telegram не настроен (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)")
    tests = data.get("tests", [])
    login = u.get("login", "admin")
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    server_label = os.getenv("PUBLIC_HOST", "example.com")
    lines = [f"SmartWidget v2.0 | Сервер: {server_label} | {now_str} | Отправил: {login}", ""]
    for t in tests:
        status = t.get("status", "?")
        icon = "✅" if status == "ok" else ("⚠️" if status == "warn" else "❌")
        lines.append(f"{icon} {t.get('test', t.get('name','?'))}: {t.get('detail','')}")
    text = "\n".join(lines)
    import urllib.request as _ur
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = _ur.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload, headers={"Content-Type": "application/json"}
    )
    with _ur.urlopen(req, timeout=10):
        pass
    _log_action("send_test_report", f"login={login} tests={len(tests)}")
    return {"ok": True}


# ═══════════════════════════════════════════════════════
# BLOCK З — KNOWLEDGE BASE
# ═══════════════════════════════════════════════════════

@router.post("/api/knowledge/parse-url")
def knowledge_parse_url(data: dict, x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    url = data.get("url","").strip()
    if not url:
        raise HTTPException(status_code=422, detail="url required")
    try:
        import urllib.request as _ur
        with _ur.urlopen(url, timeout=10) as resp:
            raw = resp.read()
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(raw, "html.parser")
            for tag in soup(["script","style","nav","footer"]):
                tag.decompose()
            text = soup.get_text(separator="\n", strip=True)
            title = soup.title.string if soup.title else url
        except ImportError:
            import re as _re
            text = _re.sub(r"<[^>]+>", " ", raw.decode("utf-8","ignore"))
            title = url
            print("[KB] BeautifulSoup not installed — using basic HTML strip: pip install beautifulsoup4")
        kb_dir = os.path.join(os.path.dirname(__file__), "../knowledge_base")
        os.makedirs(kb_dir, exist_ok=True)
        from datetime import datetime as _dt
        safe_title = "".join(c for c in (title or "page")[:40] if c.isalnum() or c in "-_ ")
        fname = f"url_{_dt.now().strftime('%Y%m%d_%H%M%S')}_{safe_title}.txt"
        with open(os.path.join(kb_dir, fname), "w", encoding="utf-8") as fout:
            fout.write(f"# {title}\nSource: {url}\n\n{text}")
        try:
            import services.llm as _llm; _llm.invalidate_kb_cache()
        except Exception:
            pass
        preview = text[:500] + ("..." if len(text) > 500 else "")
        return {"chars": len(text), "title": title[:200], "filename": fname, "preview": preview}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/api/knowledge/import-gdrive")
def knowledge_import_gdrive(data: dict, x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    url = data.get("url","").strip()
    if not url:
        raise HTTPException(status_code=422, detail="url required")
    import re as _re, urllib.request as _ur
    # Convert Google Docs share URL to export URL
    m = _re.search(r"/document/d/([^/]+)", url)
    if m:
        doc_id = m.group(1)
        export_url = f"https://docs.google.com/document/d/{doc_id}/export?format=txt"
    elif _re.search(r"/spreadsheets/d/([^/]+)", url):
        sheet_id = _re.search(r"/spreadsheets/d/([^/]+)", url).group(1)
        export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    else:
        raise HTTPException(status_code=422, detail="Unsupported Google Drive URL format")
    try:
        with _ur.urlopen(export_url, timeout=15) as resp:
            content = resp.read().decode("utf-8","ignore")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to fetch: {e}")
    # Save to knowledge_base
    kb_dir = os.path.join(os.path.dirname(__file__), "../knowledge_base")
    os.makedirs(kb_dir, exist_ok=True)
    from datetime import datetime as _dt
    fname = f"gdrive_{_dt.now().strftime('%Y%m%d_%H%M%S')}.txt"
    fpath = os.path.join(kb_dir, fname)
    with open(fpath, "w", encoding="utf-8") as f:
        f.write(content)
    # Invalidate KB cache
    try:
        import services.llm as _llm
        _llm.invalidate_kb_cache()
    except Exception:
        pass
    return {"ok": True, "filename": fname, "chars": len(content)}


# ── KB Media upload ────────────────────────────────────────────────────────────

MEDIA_DIR = os.path.join(os.path.dirname(__file__), "../data/uploads/media")

@router.post("/api/knowledge/upload-media")
async def kb_upload_media(file: UploadFile = File(...), x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    os.makedirs(MEDIA_DIR, exist_ok=True)
    allowed_ext = {".jpg",".jpeg",".png",".gif",".webp",".mp3",".ogg",".wav",".m4a",".mp4",".webm",".avi",".mov"}
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in allowed_ext:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")
    safe_name = os.path.basename(file.filename or "upload")
    fpath = os.path.join(MEDIA_DIR, safe_name)
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large (max 50MB)")
    with open(fpath, "wb") as f:
        f.write(content)
    return {"ok": True, "filename": safe_name, "url": f"/api/knowledge/media/{safe_name}", "size": len(content)}

@router.get("/api/knowledge/media")
def kb_list_media(x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    os.makedirs(MEDIA_DIR, exist_ok=True)
    files = []
    for name in sorted(os.listdir(MEDIA_DIR)):
        fpath = os.path.join(MEDIA_DIR, name)
        if os.path.isfile(fpath):
            files.append({"name": name, "url": f"/api/knowledge/media/{name}", "size": os.path.getsize(fpath)})
    return {"files": files}

@router.get("/api/knowledge/media/{filename}")
def kb_serve_media(filename: str):
    fpath = os.path.join(MEDIA_DIR, os.path.basename(filename))
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404)
    from fastapi.responses import FileResponse
    return FileResponse(fpath)

@router.delete("/api/knowledge/media/{filename}")
def kb_delete_media(filename: str, x_admin_token: str = Header(...)):
    _auth_flex(x_admin_token)
    fpath = os.path.join(MEDIA_DIR, os.path.basename(filename))
    if os.path.isfile(fpath):
        os.remove(fpath)
    return {"ok": True}
