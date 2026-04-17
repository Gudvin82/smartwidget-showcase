"""
Telegram Webhook роутер.
Когда менеджер отвечает на сообщение бота (reply) в Telegram —
ответ автоматически доставляется клиенту в виджет.
"""
from fastapi import APIRouter, Request, HTTPException, Header
from fastapi.responses import JSONResponse, FileResponse
import os, time as _time
from collections import defaultdict
import services.db as db
import services.telegram as telegram

_UPLOADS_DIR = os.path.join(os.path.dirname(__file__), "../uploads")

router = APIRouter()

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
ADMIN_TOKEN    = os.getenv("ADMIN_TOKEN")
if not ADMIN_TOKEN:
    raise RuntimeError("ADMIN_TOKEN not set in .env")

# Rate limit для /chat/poll: не более 1 запроса за 5 секунд на session_id
_POLL_RATE_WINDOW = 5  # секунды
_poll_rate_store: dict[str, float] = {}


@router.post("/telegram/webhook")
async def telegram_webhook(request: Request):
    """Принимает обновления от Telegram"""

    # Проверка секретного токена (опционально, но рекомендуется)
    if WEBHOOK_SECRET:
        secret_header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if secret_header != WEBHOOK_SECRET:
            raise HTTPException(status_code=403, detail="Invalid secret")

    try:
        update = await request.json()
    except Exception:
        return JSONResponse({"ok": True})

    message = update.get("message") or update.get("edited_message")
    if not message:
        return JSONResponse({"ok": True})

    # Проверяем: это ответ (reply) на одно из наших сообщений?
    reply_to = message.get("reply_to_message")
    if not reply_to:
        # Не reply — игнорируем (обычные сообщения в группе)
        return JSONResponse({"ok": True})

    replied_msg_id = reply_to.get("message_id")
    manager_text = message.get("text", "").strip()

    if not manager_text or not replied_msg_id:
        return JSONResponse({"ok": True})

    # Ищем session_id по telegram message_id
    session_id = db.get_session_by_telegram_msg(replied_msg_id)
    if not session_id:
        print(f"[Webhook] No session found for telegram_message_id={replied_msg_id}")
        return JSONResponse({"ok": True})

    # Сохраняем ответ менеджера для доставки в виджет
    db.save_manager_reply(session_id, manager_text)
    db.log_dialog(session_id, "manager", manager_text)

    print(f"[Webhook] Manager reply for session={session_id}: {manager_text[:50]}")
    return JSONResponse({"ok": True})


@router.get("/telegram/webhook/status")
def webhook_status():
    """Проверка статуса webhook (для отладки)"""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token:
        return {"error": "No BOT_TOKEN"}
    try:
        import urllib.request, json
        url = f"https://api.telegram.org/bot{token}/getWebhookInfo"
        with urllib.request.urlopen(url, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        return {"error": str(e)}


@router.post("/telegram/webhook/setup")
def setup_webhook(request: Request, x_admin_token: str = Header(...)):
    """
    Регистрирует webhook в Telegram.
    Вызывать один раз после деплоя.
    POST /telegram/webhook/setup
    Требует заголовок X-Admin-Token.
    """
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")

    host = os.getenv("SERVER_HOST", "")
    if not host:
        # Пробуем определить из заголовков запроса
        host = str(request.base_url).rstrip("/")

    webhook_url = f"{host}/telegram/webhook"
    ok = telegram.set_webhook(webhook_url)
    return {"ok": ok, "webhook_url": webhook_url}


@router.post("/chat/poll")
def poll_manager_replies(data: dict):
    """
    Long-poll эндпоинт для виджета.
    Виджет каждые 15 сек спрашивает: есть ли ответ менеджера?
    Возвращает список новых сообщений (может быть пустым).
    Rate limit: не более 1 запроса за 5 секунд на session_id.
    """
    session_id = data.get("session_id", "")
    if not session_id:
        raise HTTPException(status_code=422, detail="session_id required")
    _now = _time.time()
    last = _poll_rate_store.get(session_id, 0)
    if _now - last < _POLL_RATE_WINDOW:
        return {"replies": []}
    _poll_rate_store[session_id] = _now
    replies = db.get_pending_replies(session_id)
    files = db.get_pending_files(session_id)
    file_infos = [
        {"filename": f["filename"], "url": f"/chat/files/{session_id}/{f['filename']}"}
        for f in files
    ]
    # Check typing status
    is_manager_typing = False
    try:
        with db.get_conn() as _conn:
            row = _conn.execute(
                "SELECT is_typing, updated_at FROM typing_status WHERE session_id=?",
                (session_id,)
            ).fetchone()
            if row and row["is_typing"]:
                import time as _t2
                from datetime import datetime as _dt
                try:
                    ts = _dt.strptime(row["updated_at"], "%d.%m.%Y %H:%M:%S")
                    if (_dt.now() - ts).total_seconds() < 30:
                        is_manager_typing = True
                    else:
                        _conn.execute("UPDATE typing_status SET is_typing=0 WHERE session_id=?", (session_id,))
                except Exception:
                    pass
    except Exception:
        pass
    return {"replies": replies, "files": file_infos, "is_manager_typing": is_manager_typing}


@router.get("/chat/files/{session_id}/{filename}")
def download_manager_file(session_id: str, filename: str):
    """Скачать файл, отправленный менеджером клиенту."""
    clean_session = os.path.basename(session_id)
    clean_filename = os.path.basename(filename)
    file_path = os.path.join(_UPLOADS_DIR, clean_session, "from_manager", clean_filename)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(file_path, filename=clean_filename)


@router.post("/analytics/event")
def analytics_event(data: dict, request: Request):
    """Трекинг событий виджета"""
    from services.db import track_event
    event = data.get("event", "")
    session_id = data.get("session_id", "")
    source = data.get("source", "")
    ip = request.headers.get("X-Forwarded-For", getattr(request.client, "host", "") or "").split(",")[0].strip()
    ua = request.headers.get("User-Agent", "").lower()
    if "iphone" in ua or "ipad" in ua:
        device = "ios"
    elif "android" in ua:
        device = "android"
    elif any(x in ua for x in ("mobile", "tablet")):
        device = "mobile"
    elif ua:
        device = "desktop"
    else:
        device = ""
    if event in ("widget_open", "message_sent", "booking_created"):
        track_event(event, session_id, ip=ip, device=device, source=source)
    return {"ok": True}
