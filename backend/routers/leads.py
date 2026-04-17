from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
import services.db as db
import services.telegram as telegram
from datetime import datetime
import sqlite3
import random, string
import os, json
import urllib.request, urllib.error
from datetime import timedelta

def esc(s): return str(s or "").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

router = APIRouter()


def gen_booking_id():
    return ''.join(random.choices(string.digits, k=8))


def _post_json(url: str, payload: dict, timeout: int = 5, extra_headers: Optional[dict] = None) -> tuple[bool, str]:
    try:
        data = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        urllib.request.urlopen(req, timeout=timeout)
        return True, ""
    except Exception as e:
        return False, str(e)


def _post_json_retry(url: str, payload: dict, timeout: int = 5, attempts: int = 3, extra_headers: Optional[dict] = None) -> tuple[bool, str]:
    last_err = ""
    for i in range(attempts):
        ok, err = _post_json(url, payload, timeout=timeout, extra_headers=extra_headers)
        if ok:
            return True, ""
        last_err = err
        if i < attempts - 1:
            try:
                import time as _t
                _t.sleep(0.4 * (2 ** i))
            except Exception:
                pass
    return False, last_err


def _find_recent_duplicate_booking(session_id: str, name: str, phone: str, within_seconds: int = 180) -> Optional[str]:
    clean_name = (name or "").strip().lower()
    clean_phone = _normalize_phone(phone)
    if not session_id or not clean_phone:
        return None
    try:
        with db.get_conn() as conn:
            rows = conn.execute(
                """
                SELECT booking_id, name, phone, created_at
                FROM bookings
                WHERE session_id=? AND phone=?
                ORDER BY rowid DESC
                LIMIT 20
                """,
                (session_id, clean_phone),
            ).fetchall()
        now = datetime.now()
        for r in rows:
            r_name = (r["name"] or "").strip().lower()
            if clean_name and r_name and clean_name != r_name:
                continue
            ts = r["created_at"] or ""
            dt = None
            for fmt in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
                try:
                    dt = datetime.strptime(ts, fmt)
                    break
                except Exception:
                    pass
            if dt and abs((now - dt).total_seconds()) <= within_seconds:
                return r["booking_id"]
    except Exception:
        return None
    return None


def _send_to_crm(bid: str, name: str, phone: str, comment: str, ts: str):
    """Отправляет заявку в webhook и CRM-системы."""
    payload = {
        "booking_id": bid,
        "name": name,
        "phone": phone,
        "comment": comment,
        "created_at": ts,
    }
    leads_webhook = os.getenv("LEADS_WEBHOOK_URL", "").strip()
    if leads_webhook and not db.crm_dispatch_is_done("leads_webhook", bid):
        ok, err = _post_json_retry(
            leads_webhook, payload,
            extra_headers={"X-Idempotency-Key": f"lead-{bid}"}
        )
        db.crm_dispatch_mark("leads_webhook", bid, ok, err)

    b24_url = os.getenv("B24_WEBHOOK_URL", "").strip()
    if b24_url and not db.crm_dispatch_is_done("bitrix24", bid):
        b24_payload = {
            "fields": {
                "TITLE": f"Заявка #{bid} — {name}",
                "NAME": name,
                "PHONE": [{"VALUE": phone, "VALUE_TYPE": "WORK"}],
                "COMMENTS": comment or "",
                "SOURCE_ID": "WEB",
            }
        }
        ok, err = _post_json_retry(
            b24_url.rstrip("/") + "/crm.lead.add.json",
            b24_payload,
            extra_headers={"X-Idempotency-Key": f"b24-{bid}"}
        )
        db.crm_dispatch_mark("bitrix24", bid, ok, err)

    amo_domain = os.getenv("AMO_DOMAIN", "").strip()
    amo_token = os.getenv("AMO_TOKEN", "").strip()
    if amo_domain and amo_token and not db.crm_dispatch_is_done("amocrm", bid):
        amo_payload = [{
            "name": f"Заявка #{bid} — {name}",
            "custom_fields_values": [
                {"field_code": "PHONE", "values": [{"value": phone}]},
                {"field_code": "COMMENTS", "values": [{"value": comment or ""}]},
            ]
        }]
        try:
            data = json.dumps(amo_payload).encode()
            url = f"https://{amo_domain}/api/v4/leads"
            req = urllib.request.Request(
                url, data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {amo_token}",
                    "X-Idempotency-Key": f"amo-{bid}",
                },
                method="POST"
            )
            urllib.request.urlopen(req, timeout=5)
            db.crm_dispatch_mark("amocrm", bid, True, "")
        except Exception as e:
            db.crm_dispatch_mark("amocrm", bid, False, str(e))


class LeadRequest(BaseModel):
    session_id: str
    name: str
    phone: str
    comment: Optional[str] = ""


class CallbackRequest(BaseModel):
    session_id: str
    name: str
    phone: str
    comment: Optional[str] = ""


def _normalize_phone(phone: str) -> str:
    return ''.join(ch for ch in (phone or "") if ch.isdigit() or ch == '+')


def _validate_contact_payload(name: str, phone: str, comment: str = ""):
    clean_name = (name or "").strip()
    clean_phone = _normalize_phone(phone)
    if not clean_name or len(clean_name) < 2 or len(clean_name) > 80:
        raise HTTPException(status_code=422, detail="Некорректное имя")
    if not (7 <= len(''.join(ch for ch in clean_phone if ch.isdigit())) <= 15):
        raise HTTPException(status_code=422, detail="Некорректный телефон")
    if comment and len(comment) > 1000:
        raise HTTPException(status_code=422, detail="Комментарий слишком длинный")


@router.post("/lead")
def create_lead(req: LeadRequest):
    _validate_contact_payload(req.name, req.phone, req.comment or "")
    dup_bid = _find_recent_duplicate_booking(req.session_id, req.name, req.phone, within_seconds=180)
    if dup_bid:
        return {"ok": True, "booking_id": dup_bid, "duplicate": True}
    ts = datetime.now().strftime("%d.%m.%Y %H:%M")
    ctx = {"name": req.name, "phone": req.phone, "comment": req.comment}
    bid = gen_booking_id()
    for _attempt in range(5):
        try:
            db.save_booking(bid, req.session_id, ctx, "", "active")
            break
        except sqlite3.IntegrityError:
            bid = gen_booking_id()
    db.log_dialog(req.session_id, "user", f"[ФОРМА] {esc(req.name)} {esc(req.phone)}")
    tg_msg = (
        f"<b>📋 ЗАЯВКА С ФОРМЫ #{bid}</b>\n📅 {ts}\n\n"
        f"Имя: {esc(req.name)}\nТелефон: {esc(req.phone)}\n"
        f"Вопрос: {esc(req.comment) or 'не указан'}"
    )
    tg_msg_id = telegram.send_notification(tg_msg)
    if tg_msg_id:
        db.save_telegram_map(tg_msg_id, req.session_id)
    _send_to_crm(bid, req.name, req.phone, req.comment or "", ts)
    return {"ok": True, "booking_id": bid}


@router.post("/callback")
def create_callback(req: CallbackRequest):
    _validate_contact_payload(req.name, req.phone, req.comment or "")
    ts = datetime.now().strftime("%d.%m.%Y %H:%M")
    db.log_dialog(req.session_id, "user", f"[ЗВОНОК] {esc(req.name)} {esc(req.phone)}")
    tg_msg = (
        f"<b>📞 ОБРАТНЫЙ ЗВОНОК</b>\n📅 {ts}\n\n"
        f"Имя: {esc(req.name)}\nТелефон: {esc(req.phone)}\nКомментарий: {esc(req.comment) or 'не указан'}"
    )
    telegram.send_notification(tg_msg)
    return {"ok": True}


@router.get("/catalog")
def get_catalog():
    from services.pricing import get_all_cars
    items = get_all_cars()
    return {"items": [i.strip() for i in items if i.strip()]}
