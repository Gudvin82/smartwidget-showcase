"""Отправка уведомлений в Telegram + webhook для ответов менеджера"""
import os, json, time, urllib.request, urllib.parse
from urllib.error import URLError


_LAST_NET_ERR_LOG_TS = 0.0


def _is_network_unreachable(exc: Exception) -> bool:
    if isinstance(exc, URLError):
        reason = getattr(exc, "reason", None)
        if hasattr(reason, "errno") and getattr(reason, "errno", None) == 101:
            return True
        text = str(reason or "").lower()
        if "network is unreachable" in text:
            return True
    return "network is unreachable" in str(exc).lower()


def _log_telegram_error(prefix: str, exc: Exception, cooldown_sec: int = 900) -> None:
    """
    Не засоряем логи одинаковой сетевой ошибкой на каждом лиде.
    Полный текст печатаем не чаще 1 раза в cooldown_sec.
    """
    global _LAST_NET_ERR_LOG_TS
    if _is_network_unreachable(exc):
        now = time.time()
        if now - _LAST_NET_ERR_LOG_TS >= cooldown_sec:
            _LAST_NET_ERR_LOG_TS = now
            print(f"{prefix} Network unreachable (muted for {cooldown_sec}s): {exc}")
        return
    print(f"{prefix} Exception: {exc}")

def send_notification(message: str, session_id: str = None) -> int | None:
    """
    Отправляет сообщение в Telegram.
    Возвращает message_id отправленного сообщения (для маппинга ответов).
    """
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        print("[Telegram] Missing credentials")
        return None

    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = {
            "chat_id": chat_id,
            "text": message,
            "parse_mode": "HTML"
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"}
        )

        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode())
            if result.get("ok"):
                msg_id = result["result"]["message_id"]
                print(f"[Telegram] Sent OK, message_id={msg_id}")
                return msg_id
            else:
                print(f"[Telegram] Error: {result}")
                return None
    except Exception as e:
        _log_telegram_error("[Telegram]", e)
        return None


def send_document(file_path: str, caption: str = None) -> int | None:
    """Отправляет файл в Telegram через sendDocument (multipart/form-data)."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("[Telegram] Missing credentials for sendDocument")
        return None
    try:
        filename = os.path.basename(file_path)
        with open(file_path, 'rb') as f:
            file_data = f.read()
        boundary = "SwBoundary987xyz"
        parts = []
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode()
        )
        if caption:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n".encode()
            )
        safe_name = filename.replace('"', '').replace('\r', '').replace('\n', '')
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{safe_name}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
            + file_data
            + f"\r\n--{boundary}--\r\n".encode()
        )
        body = b"".join(parts)
        url = f"https://api.telegram.org/bot{token}/sendDocument"
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode())
            if result.get("ok"):
                msg_id = result["result"]["message_id"]
                print(f"[Telegram] Document sent OK, message_id={msg_id}")
                return msg_id
            else:
                print(f"[Telegram] Error sending document: {result}")
                return None
    except Exception as e:
        _log_telegram_error("[Telegram] sendDocument", e)
        return None


def set_webhook(webhook_url: str) -> bool:
    """Регистрирует webhook в Telegram"""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        print("[Telegram] Missing BOT_TOKEN")
        return False

    try:
        url = f"https://api.telegram.org/bot{token}/setWebhook"
        data = {"url": webhook_url}
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode())
            print(f"[Telegram] setWebhook: {result}")
            return result.get("ok", False)
    except Exception as e:
        _log_telegram_error("[Telegram] setWebhook", e)
        return False


def delete_webhook() -> bool:
    """Удаляет webhook (для отладки)"""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        return False
    try:
        url = f"https://api.telegram.org/bot{token}/deleteWebhook"
        req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode())
            print(f"[Telegram] deleteWebhook: {result}")
            return result.get("ok", False)
    except Exception as e:
        _log_telegram_error("[Telegram] deleteWebhook", e)
        return False
