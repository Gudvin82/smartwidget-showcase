from fastapi import APIRouter, Request, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from typing import Optional
import services.llm as llm
import services.db as db
import services.telegram as telegram
import asyncio
import random, string, re, sqlite3, collections, time as _time, json, os
from datetime import datetime

CHIPS_PATH = os.path.join(os.path.dirname(__file__), "../data/chips.json")


def _load_custom_chips() -> list:
    try:
        with open(CHIPS_PATH, encoding="utf-8") as f:
            chips = json.load(f)
        return [c for c in chips if c.get("enabled", True) and c.get("response", "")]
    except Exception:
        return []


_chat_rate_store = collections.defaultdict(list)
_chat_rate_counter = [0]
_CHAT_RATE_LIMIT = 20
_CHAT_RATE_WINDOW = 60
_SHOWCASE_SANDBOX = os.getenv("SHOWCASE_SANDBOX", "0").lower() in ("1", "true", "yes", "on")

router = APIRouter()
_confirm_lock = asyncio.Lock()



def esc(s): return str(s or "").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")


def detect_language(text: str) -> str:
    if not text: return "не определён"
    cyr = sum(1 for c in text if "\u0400" <= c <= "\u04ff")
    lat = sum(1 for c in text if c.isalpha() and c.isascii())
    total = cyr + lat
    if total == 0: return "не определён"
    if cyr / total > 0.5: return "Русский"
    return "Иностранный"


SESSIONS = {}
_SESSION_LAST_SEEN = {}
_SESSION_TTL = 86400


def _cleanup_sessions():
    now = __import__('time').time()
    expired = [sid for sid, ts in _SESSION_LAST_SEEN.items() if now - ts > _SESSION_TTL]
    for sid in expired:
        SESSIONS.pop(sid, None)
        _SESSION_LAST_SEEN.pop(sid, None)
    if expired:
        print(f'[Sessions] Очищено {len(expired)} устаревших сессий')


_REQUEST_COUNT = [0]


class ChatRequest(BaseModel):
    session_id: str
    message: str

    def __init__(self, **data):
        if "message" in data and len(data["message"]) > 3000:
            data["message"] = data["message"][:3000]
        super().__init__(**data)


CONFIRM_YES = ["да","yes","угу","ага","верно","точно","подтверждаю","конечно",
    "давайте","давай","отправляй","yep","yup","правильно",
    "всё верно","все верно","го","send","договорились"]

CONFIRM_NO = ["нет","no","не верно","неверно","изменить","поменять",
    "ошибка","неправильно","отмена","cancel","не то","не так","исправить"]

_QUESTION_WORDS = ["когда","где","как","что","почему","зачем","сколько","какой","какая","какие","куда",
                   "who","what","when","where","how","why"]


def is_confirm(msg):
    m = msg.lower().strip().rstrip("!.,?")
    for w in CONFIRM_YES:
        if m == w or m.startswith(w + ","):
            return True
        if m.startswith(w + " "):
            rest = m[len(w):].strip()
            first_word = rest.split()[0] if rest.split() else ""
            if first_word not in _QUESTION_WORDS:
                return True
    return False


def is_deny(msg):
    m = msg.lower().strip().rstrip("!.,?")
    for w in CONFIRM_NO:
        if m == w or m.startswith(w + " ") or m.startswith(w + ","):
            return True
    return False


def validate_phone(phone: str) -> bool:
    digits = re.sub(r'\D', '', phone)
    if not (7 <= len(digits) <= 15):
        return False
    if len(set(digits)) < 2:
        return False
    if digits.startswith('00000'):
        return False
    return True


def detect_name_from_text(msg: str) -> str:
    lower = msg.lower().strip()
    STOP_WORDS = [
        "да","нет","ок","окей","хорошо","ладно","понял","понятно","спасибо","пожалуйста",
        "привет","здравствуйте","добрый","доброе","добрая","утро","день","вечер","ночь",
        "yes","no","ok","okay","hi","hello","thanks","thank","please","sure","great",
        "один","два","три","четыре","пять","шесть","семь","восемь","девять","десять",
        "хочу","нужно","нужна","нужен","можно","помогите",
        "want","need","can","could","would","help",
        "какой","какая","какие","сколько","когда","где","как","что","почему",
        "what","when","where","how","why","which","who",
        "заявка","вопрос","телефон","звонок","перезвон",
    ]
    import re as _re
    for pattern in [
        r"меня зовут\s+([А-ЯЁа-яёA-Za-z]+)",
        r"зовут\s+([А-ЯЁа-яёA-Za-z]+)",
        r"^я\s+([А-ЯЁа-яёA-Za-z]+)$",
        r"^это\s+([А-ЯЁа-яёA-Za-z]+)$",
        r"^имя[:\s]+([А-ЯЁа-яёA-Za-z]+)",
        r"^name[:\s]+([A-Za-z]+)",
    ]:
        m = _re.search(pattern, lower)
        if m:
            name = m.group(1).capitalize()
            if name.lower() not in STOP_WORDS and len(name) > 2 and name.replace(" ", "").isalpha():
                return name
    m = _re.match(r"^([А-ЯЁа-яёA-Za-z]{2,15})$", msg.strip())
    if m:
        name = m.group(1).capitalize()
        if name.lower() in STOP_WORDS:
            return None
        orig = msg.strip()
        is_capitalized = orig[0].isupper()
        is_cyrillic = bool(_re.match(r"^[А-ЯЁа-яё]{3,}$", orig))
        is_latin_name = bool(_re.match(r"^[A-Z][a-z]{1,14}$", orig))
        if is_capitalized or is_cyrillic or is_latin_name:
            if len(name) >= 3:
                return name
    return None


def gen_booking_id():
    return ''.join(random.choices(string.digits, k=8))


def get_timestamp():
    return datetime.now().strftime("%d.%m.%Y %H:%M")


def build_booking_summary(ctx, bid):
    return (
        f"Проверьте данные заявки:\n\n"
        f"📋 Заявка #{bid}\n"
        f"👤 Имя: {ctx.get('name','?')}\n"
        f"📞 Телефон: {ctx.get('phone','?')}\n"
        f"💬 Вопрос: {ctx.get('comment','не указан')}\n\n"
        f"Всё верно? Отправить заявку?"
    )


def _quick_chip_response(msg: str) -> dict | None:
    """Мгновенный ответ на стандартные чипсы без LLM."""
    lower = msg.lower().strip()

    # Перезвоните мне / обратный звонок
    if any(kw in lower for kw in ["перезвоните","перезвони","обратный звонок","callback","позвоните"]):
        return {
            "reply": "Оставьте ваш номер — менеджер перезвонит в ближайшее время!",
            "suggestions": [],
            "need_handoff": False,
            "action": "open_callback",
        }

    # Условия / о компании
    if any(kw in lower for kw in ["условия","о компании","как работаете","документы","что нужно","требовани"]):
        import os as _os
        _base = _os.path.dirname(__file__)
        for cpath in [
            _os.path.join(_base, "../data/conditions.txt"),
            _os.path.join(_base, "../knowledge_base/conditions.md"),
        ]:
            try:
                with open(cpath, encoding="utf-8") as f:
                    text = f.read().strip()
                if text:
                    text = re.sub(r'^#{1,3}\s+', '', text, flags=re.MULTILINE)
                    return {
                        "reply": text,
                        "suggestions": ["Оставить заявку", "Перезвоните мне"],
                        "need_handoff": False,
                    }
            except Exception:
                continue
        return None

    # Оставить заявку
    if any(kw in lower for kw in ["оставить заявку","подать заявку","записаться",
                                   "забронировать","сделать заявку","хочу заказать"]):
        return {
            "reply": "Конечно! Заполните форму — это займёт меньше минуты.",
            "suggestions": ["Перезвоните мне"],
            "need_handoff": False,
            "action": "open_form",
        }

    return None


def _detect_device_ua(ua: str) -> str:
    ul = ua.lower()
    if "iphone" in ul or "ipad" in ul: return "ios"
    if "android" in ul: return "android"
    if "mobile" in ul or "phone" in ul: return "mobile"
    return "desktop"


def _sandbox_generate_reply(msg: str, ctx: dict) -> str:
    lower = (msg or "").lower()
    if any(w in lower for w in ["цена", "стоимость", "price"]):
        return "В showcase-режиме точные цены отключены. Оставьте телефон, и менеджер свяжется с вами с актуальным предложением."
    if any(w in lower for w in ["срок", "когда", "when"]):
        return "Обычно отвечаем в течение рабочего дня. Для быстрого ответа оставьте заявку в чате."
    if ctx.get("missing_fields"):
        return "Готов помочь. Для продолжения укажите, пожалуйста, имя и номер телефона."
    return "Спасибо за сообщение. Это sandbox-режим демо: логика чата работает, внешние AI-интеграции отключены."


@router.post("/chat")
def chat_endpoint(req: ChatRequest, request: Request):
    rate_key = req.session_id if req.session_id else (
        request.client.host if request.client else "unknown"
    )
    _now = _time.time()
    _chat_rate_store[rate_key] = [t for t in _chat_rate_store[rate_key] if _now - t < _CHAT_RATE_WINDOW]
    if len(_chat_rate_store[rate_key]) >= _CHAT_RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Слишком много запросов. Попробуйте через минуту.")
    _chat_rate_store[rate_key].append(_now)
    _chat_rate_counter[0] += 1
    if _chat_rate_counter[0] % 100 == 0:
        _stale = [k for k, v in _chat_rate_store.items() if not v or _now - v[-1] > _CHAT_RATE_WINDOW * 10]
        for k in _stale: del _chat_rate_store[k]

    sid = req.session_id
    msg = req.message.strip()
    ip = request.client.host if request.client else ""
    ua = request.headers.get("user-agent", "")

    if sid not in SESSIONS:
        saved = db.load_session(sid)
        if saved:
            SESSIONS[sid] = saved
        else:
            SESSIONS[sid] = {
                "context": {}, "awaiting_confirm": False,
                "booking_id": None, "completed_bookings": []
            }

    _SESSION_LAST_SEEN[sid] = __import__('time').time()
    _REQUEST_COUNT[0] += 1
    db.track_event("message_sent", sid, ip=ip, device=_detect_device_ua(ua))
    if _REQUEST_COUNT[0] % 100 == 0:
        _cleanup_sessions()

    session = SESSIONS[sid]
    # Сохраняем IP и User-Agent при первом сообщении
    if ip and not session.get("_ip"):
        session["_ip"] = ip
    if ua and not session.get("_user_agent"):
        session["_user_agent"] = ua
    is_test = sid.startswith("test")

    db.log_dialog(sid, "user", msg)
    ctx = session["context"]
    if "hints" not in ctx:
        ctx["hints"] = []

    # Определяем язык клиента
    if not ctx.get("client_language"):
        cyr = sum(1 for c in msg if "\u0400" <= c <= "\u04ff")
        lat = sum(1 for c in msg if c.isalpha() and c.isascii())
        total = cyr + lat
        if total > 2:
            ctx["client_language"] = "Русский" if cyr / total > 0.5 else "Иностранный"

    # === БЫСТРЫЕ ОТВЕТЫ НА ЧИПСЫ (до LLM) ===
    if not session.get("awaiting_confirm"):
        for custom_chip in sorted(_load_custom_chips(), key=lambda c: c.get("order", 99)):
            if msg.strip().lower() == custom_chip["text"].strip().lower():
                reply = custom_chip.get("response", "")
                if reply:
                    db.log_dialog(sid, "bot", reply)
                    db.save_session(sid, session)
                    return {"reply": reply, "suggestions": custom_chip.get("suggestions", []), "need_handoff": False}
        _chip = _quick_chip_response(msg)
        if _chip:
            db.log_dialog(sid, "bot", _chip["reply"])
            db.save_session(sid, session)
            return _chip

    # === ОЖИДАЕМ ПОДТВЕРЖДЕНИЕ ===
    if session["awaiting_confirm"]:
        if is_confirm(msg):
            if session.get("confirm_processing"):
                bid = session["booking_id"]
                return {"reply": f"Заявка #{bid} уже обрабатывается, подождите секунду.", "suggestions": [], "need_handoff": False}
            session["confirm_processing"] = True
            bid = session["booking_id"]

            tg_header = f"<b>🆕 НОВАЯ ЗАЯВКА #{bid}</b>\n📅 {get_timestamp()}\n\n"
            if session.get("completed_bookings"):
                tg_header = f"<b>➕ ЗАЯВКА #{bid}</b>\n📅 {get_timestamp()}\n\n"

            _comment_ru = ctx.get("comment","не указан")
            if llm.detect_language(_comment_ru) == "foreign":
                _tr = llm.translate_to_russian(_comment_ru)
                if _tr:
                    _comment_ru += f" [Перевод]: {_tr}"
            tg_msg = (
                tg_header +
                f"Имя: {esc(ctx.get('name','?'))}\n"
                f"Телефон: {esc(ctx.get('phone','?'))}\n"
                f"Вопрос: {esc(_comment_ru)}\n"
                f"Язык: {ctx.get('client_language', 'не определён')}"
            )

            if not is_test:
                tg_msg_id = telegram.send_notification(tg_msg)
                if tg_msg_id:
                    db.save_telegram_map(tg_msg_id, sid)

            for _attempt in range(5):
                try:
                    db.save_booking(bid, sid, ctx, "", "active")
                    break
                except sqlite3.IntegrityError:
                    bid = gen_booking_id()
                    session["booking_id"] = bid

            session["completed_bookings"].append({
                "booking_id": bid,
                "name": ctx.get("name"),
                "phone": ctx.get("phone"),
                "comment": ctx.get("comment"),
                "timestamp": get_timestamp(),
            })
            session["awaiting_confirm"] = False
            session["confirm_processing"] = False

            saved = {k: ctx[k] for k in ("name","phone") if ctx.get(k)}
            session["context"] = saved
            db.save_session(sid, session)
            db.track_event("booking_created", sid)
            return {
                "reply": f"Заявка #{bid} принята! Менеджер свяжется с вами в ближайшее время.",
                "suggestions": ["Есть ещё вопросы?", "Перезвоните мне"],
                "need_handoff": False
            }

        elif is_deny(msg):
            session["awaiting_confirm"] = False
            session["confirm_processing"] = False
            return {"reply": "Хорошо, что нужно изменить? Напишите новые данные.", "suggestions": [], "need_handoff": False}

        else:
            bid = session["booking_id"]
            return {
                "reply": build_booking_summary(ctx, bid) + "\n\nОтветьте Да или Нет.",
                "suggestions": ["Да, всё верно", "Нет, изменить"],
                "need_handoff": False
            }

    # === СТАТУС ЗАЯВКИ ===
    lower_msg = msg.lower()
    _status_keywords = ["статус","что с","моя заявка","узнать","заявк","бронь"]
    status_match = re.search(r'#?(\d{8})\b', msg)
    if status_match and any(w in lower_msg for w in _status_keywords):
        bid_query = status_match.group(1)
        b = db.get_booking(bid_query)
        if b:
            status_txt = {"active":"принята и передана менеджеру","cancelled":"отменена","done":"выполнена"}.get(b.get("status","active"),"принята")
            return {"reply": f"Заявка #{bid_query}: статус — {status_txt}. Ожидайте звонка в рабочее время.", "suggestions": [], "need_handoff": False}
        return {"reply": f"Заявка #{bid_query} не найдена. Проверьте номер.", "suggestions": [], "need_handoff": False}

    # === ОТМЕНА ЗАЯВКИ ===
    cancel_match = re.search(r'(?:отмен|cancel)[а-я]*\s*#?(\d{8})', msg, re.IGNORECASE)
    if cancel_match or (any(w in lower_msg for w in ["отменить","отмена","cancel"]) and session.get("completed_bookings")):
        if cancel_match:
            bid_cancel = cancel_match.group(1)
        else:
            bid_cancel = session["completed_bookings"][-1]["booking_id"]
        db.update_booking_status(bid_cancel, "cancelled")
        if not is_test:
            cancel_data = next((b for b in session.get("completed_bookings",[]) if b["booking_id"]==bid_cancel), {})
            details = (
                f"Имя: {cancel_data.get('name','?')}\nТелефон: {cancel_data.get('phone','?')}"
            ) if cancel_data else "Данные не найдены"
            telegram.send_notification(f"<b>❌ ОТМЕНА ЗАЯВКИ #{bid_cancel}</b>\n📅 {get_timestamp()}\n\n{details}\n\nКлиент запросил отмену.")
        return {"reply": f"Запрос на отмену заявки #{bid_cancel} отправлен менеджеру.", "suggestions": [], "need_handoff": False}

    # === ПОВТОРНОЕ ДА ПОСЛЕ ПОДТВЕРЖДЁННОЙ ЗАЯВКИ ===
    completed = session.get("completed_bookings", [])
    if completed and is_confirm(msg) and not ctx.get("phone"):
        last_bid = completed[-1]["booking_id"]
        return {"reply": f"Заявка #{last_bid} уже подтверждена. Хотите оставить ещё одну?",
                "suggestions": ["Оставить заявку", "Перезвоните мне"], "need_handoff": False}

    # === ИЗВЛЕЧЕНИЕ ДАННЫХ ЧЕРЕЗ LLM ===
    extracted = llm.extract_booking_data(msg)

    # Имя — сначала Python детектор
    python_name = detect_name_from_text(msg)
    if python_name and not ctx.get("name"):
        ctx["name"] = python_name
    elif not python_name and extracted.get("name") and extracted["name"] not in ("None","null","") and not ctx.get("name"):
        ctx["name"] = extracted["name"]

    # Телефон
    if extracted.get("phone"):
        if validate_phone(extracted["phone"]):
            ctx["phone"] = extracted["phone"]
        else:
            return {"reply": "Укажите корректный номер телефона (минимум 7 цифр).", "suggestions": [], "need_handoff": False}

    # Комментарий/вопрос
    if extracted.get("comment") and extracted["comment"] not in ("None","null","") and not ctx.get("comment"):
        ctx["comment"] = extracted["comment"]

    # Если нет comment — берём само сообщение как вопрос (если оно содержательное)
    if not ctx.get("comment") and len(msg) > 5 and not any(w in msg.lower() for w in ["да","нет","ок","привет","здравствуй"]):
        ctx["comment"] = msg[:200]

    # === ПРОВЕРКА ГОТОВНОСТИ К ПОДТВЕРЖДЕНИЮ ===
    missing = []
    if not ctx.get("name"):  missing.append("ваше имя")
    if not ctx.get("phone"): missing.append("номер телефона")

    if not missing:
        bid = gen_booking_id()
        session["booking_id"] = bid
        session["awaiting_confirm"] = True
        db.save_session(sid, session)
        summary = build_booking_summary(ctx, bid)
        db.log_dialog(sid, "bot", summary)
        return {
            "reply": summary,
            "suggestions": ["Да, всё верно", "Нет, изменить"],
            "need_handoff": False
        }

    safe_ctx = {k: v for k, v in ctx.items() if not k.startswith("_")}
    safe_ctx["missing_fields"] = missing

    if _SHOWCASE_SANDBOX:
        reply = _sandbox_generate_reply(msg, safe_ctx)
    else:
        reply = llm.generate_response(msg, safe_ctx)
    reply = reply.replace("**","").replace("##","").replace("# ","")
    # Business hours check
    try:
        from routers.admin import _is_business_hours
        if not _is_business_hours():
            reply += "\n\n⏰ Сейчас нерабочее время. Ответим в рабочие часы — менеджер свяжется с вами в ближайшее время."
    except Exception:
        pass

    db.save_session(sid, session)
    suggestions = ["Оставить заявку", "Перезвоните мне"]
    db.log_dialog(sid, "bot", reply)
    return {"reply": reply, "suggestions": suggestions, "need_handoff": False}


UPLOADS_DIR = os.path.join(os.path.dirname(__file__), "../uploads")


@router.post("/chat/upload")
async def upload_files(
    session_id: str = Form(...),
    files: list[UploadFile] = File(...)
):
    MAX_SIZE = 20 * 1024 * 1024  # 20MB
    session_dir = os.path.join(UPLOADS_DIR, os.path.basename(session_id))
    os.makedirs(session_dir, exist_ok=True)

    results = []
    for f in files:
        content = await f.read()
        if len(content) > MAX_SIZE:
            results.append({"filename": f.filename, "ok": False, "error": "Файл слишком большой (макс. 20MB)"})
            continue
        safe_name = os.path.basename(f.filename or "file").replace("..", "")
        if not safe_name:
            safe_name = "file"
        save_path = os.path.join(session_dir, safe_name)
        base, ext = os.path.splitext(safe_name)
        counter = 1
        while os.path.exists(save_path):
            save_path = os.path.join(session_dir, f"{base}_{counter}{ext}")
            counter += 1
        with open(save_path, "wb") as fp:
            fp.write(content)
        caption = f"Файл от клиента #{session_id}\nФайл: {safe_name}"
        telegram.send_document(save_path, caption)
        results.append({"filename": os.path.basename(save_path), "ok": True})

    return {"ok": True, "files": results}


@router.post("/reset")
async def reset_session(data: dict):
    sid = data.get("session_id","")
    if sid and sid in SESSIONS:
        del SESSIONS[sid]
    db.delete_session(sid)
    return {"ok": True}


@router.post("/chat/reset")
async def reset_session_alias(data: dict):
    """Alias for backward compatibility with widget clients using /chat/reset."""
    return await reset_session(data)
