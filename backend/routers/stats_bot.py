"""
SmartWidget Stats Bot
"""
import os, sys, json, time, csv, io, urllib.request
from datetime import datetime, timedelta
from pathlib import Path

_base_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_base_dir))
env_path = _base_dir / ".env"
if env_path.exists():
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

import services.db as db

TOKEN = os.getenv("STATS_BOT_TOKEN")
ALLOWED_CHATS = {116137281, -1003743465590}  # авторизованные чаты
STATES = {}

def tg(method, data=None):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print(f"[StatsBot] {method} error: {e}")
        return {}

def send_msg(chat_id, text, keyboard=None, edit_msg_id=None):
    data = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if keyboard:
        data["reply_markup"] = {"inline_keyboard": keyboard}
    if edit_msg_id:
        data["message_id"] = edit_msg_id
        return tg("editMessageText", data)
    return tg("sendMessage", data)

def send_doc(chat_id, filename, content, caption=""):
    boundary = "----boundary"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"{filename}\"\r\n"
        f"Content-Type: text/csv\r\n\r\n{content}\r\n--{boundary}--\r\n"
    ).encode("utf-8")
    url = f"https://api.telegram.org/bot{TOKEN}/sendDocument"
    req = urllib.request.Request(url, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print(f"[StatsBot] sendDocument error: {e}")

MAIN_KB = [
    [{"text": "📊 Сегодня", "callback_data": "today"},
     {"text": "📅 Неделя", "callback_data": "week"}],
    [{"text": "📆 Этот месяц", "callback_data": "month"},
     {"text": "📋 Все заявки", "callback_data": "all"}],
    [{"text": "🔍 По номеру", "callback_data": "search_id"},
     {"text": "🔍 По телефону", "callback_data": "search_phone"}],
    [{"text": "💰 Выручка", "callback_data": "revenue"},
     {"text": "🚗 Топ авто", "callback_data": "top_cars"}],
    [{"text": "🏙️ Топ городов", "callback_data": "top_cities"},
     {"text": "📥 Экспорт CSV", "callback_data": "export"}],
    [{"text": "📊 Период", "callback_data": "period"},
     {"text": "🗑 Обнулить", "callback_data": "reset_confirm"}],
    [{"text": "📈 Аналитика", "callback_data": "analytics"},
     {"text": "🔄 Обновить", "callback_data": "refresh"},
     {"text": "💾 Сбросить прайс", "callback_data": "reload_prices"}],
]

def get_bookings(days=None, month=False, date_from=None, date_to=None):
    with db.get_conn() as conn:
        if month:
            cutoff = datetime.now().replace(day=1).strftime("%d.%m.%Y")
            rows = conn.execute(
                "SELECT * FROM bookings WHERE created_at >= ? ORDER BY created_at DESC",
                (cutoff,)).fetchall()
        elif days:
            cutoff = (datetime.now() - timedelta(days=days)).strftime("%d.%m.%Y")
            rows = conn.execute(
                "SELECT * FROM bookings WHERE created_at >= ? ORDER BY created_at DESC",
                (cutoff,)).fetchall()
        elif date_from and date_to:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE created_at >= ? AND created_at <= ? ORDER BY created_at DESC",
                (date_from, date_to + " 23:59")).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM bookings ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]

def format_bookings(bookings, title):
    if not bookings:
        return f"<b>{title}</b>\n\nЗаявок нет 🤷"
    total = len(bookings)
    rev = get_revenue(bookings)
    text = f"<b>{title}</b> — {total} шт. · 💰{rev:.0f}€\n\n"
    for b in bookings[:8]:
        icon = {"active":"🟢","cancelled":"🔴","done":"✅"}.get(b.get("status","active"),"🟢")
        bid_display = b.get('sequential_id') or b.get('booking_id','')
        text += (f"{icon} <b>#{bid_display}</b> {b.get('created_at','')[:11]}\n"
                 f"  🚗 {b.get('car_model','?')} · {b.get('days','?')}д · {b.get('city','?')}\n"
                 f"  👤 {b.get('name','?')} {b.get('phone','?')}\n"
                 f"  💰 {b.get('price_total','?')}€\n\n")
    if total > 8:
        text += f"...ещё {total-8}. Используйте Экспорт CSV."
    return text

def format_booking_detail(b):
    icon = {"active":"🟢","cancelled":"🔴","done":"✅"}.get(b.get("status","active"),"🟢")
    bid_display = b.get('sequential_id') or b.get('booking_id','')
    return (f"{icon} <b>Заявка #{bid_display}</b>\n"
            f"📅 {b.get('created_at','')}\n\n"
            f"🚗 {b.get('car_model','?')}\n"
            f"📍 {b.get('city','?')}\n"
            f"🗓 {b.get('dates','?')} ({b.get('days','?')} дн.)\n"
            f"👤 {b.get('name','?')}\n"
            f"📞 {b.get('phone','?')}\n"
            f"💰 {b.get('price_total','?')}€\n"
            f"Статус: {b.get('status','active')}")

def booking_kb(bid):
    return [
        [{"text": "✅ Принять", "callback_data": f"accept_{bid}"},
         {"text": "❌ Отменить", "callback_data": f"cancel_{bid}"}],
        [{"text": "💬 Ответить клиенту", "callback_data": f"reply_{bid}"}],
        [{"text": "◀️ Назад", "callback_data": "refresh"}],
    ]

def make_csv(bookings):
    out = io.StringIO()
    fields = ["booking_id","created_at","car_model","days","dates","city","name","phone","price_total","status"]
    w = csv.DictWriter(out, fieldnames=fields)
    w.writeheader()
    for b in bookings:
        w.writerow({k: b.get(k,"") for k in fields})
    return out.getvalue()

def get_revenue(bookings):
    total = 0
    for b in bookings:
        try:
            p = str(b.get("price_total","0")).replace("€","").strip()
            total += float(p) if p and p != "по договору" else 0
        except: pass
    return total

def get_top(bookings, field, n=5):
    counts = {}
    for b in bookings:
        v = b.get(field,"?") or "?"
        counts[v] = counts.get(v, 0) + 1
    return sorted(counts.items(), key=lambda x: x[1], reverse=True)[:n]

def is_allowed(chat_id):
    return chat_id in ALLOWED_CHATS

def handle_update(update):
    if "message" in update:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        text = msg.get("text","").strip()

        if not is_allowed(chat_id):
            send_msg(chat_id, "⛔ Доступ запрещён.")
            return

        state = STATES.get(chat_id)
        if state:
            action = state.get("action")

            if action == "search_id":
                STATES.pop(chat_id, None)
                bid = text.upper().replace("#","").strip()
                b = db.get_booking(bid)
                if b:
                    send_msg(chat_id, format_booking_detail(b), booking_kb(bid))
                else:
                    send_msg(chat_id, f"❌ Заявка #{bid} не найдена", MAIN_KB)

            elif action == "search_phone":
                STATES.pop(chat_id, None)
                phone = text.strip()
                with db.get_conn() as conn:
                    rows = conn.execute(
                        "SELECT * FROM bookings WHERE phone LIKE ? ORDER BY created_at DESC",
                        (f"%{phone}%",)).fetchall()
                bookings = [dict(r) for r in rows]
                send_msg(chat_id, format_bookings(bookings, f"🔍 По телефону: {phone}"), MAIN_KB)

            elif action == "reply":
                STATES.pop(chat_id, None)
                bid = state.get("booking_id")
                b = db.get_booking(bid) if bid else None
                if b:
                    session_id = b.get("session_id","")
                    if session_id:
                        db.save_manager_reply(session_id, text)
                        send_msg(chat_id, f"✅ Ответ отправлен клиенту по заявке #{bid}", MAIN_KB)
                    else:
                        send_msg(chat_id, "❌ Не найден session_id", MAIN_KB)
                else:
                    send_msg(chat_id, "❌ Заявка не найдена", MAIN_KB)

            elif action == "period_from":
                STATES[chat_id] = {"action": "period_to", "date_from": text}
                send_msg(chat_id, f"📅 Период с {text}\nВведите дату ДО (дд.мм.гггг):")

            elif action == "period_to":
                date_from = state.get("date_from","")
                date_to = text
                STATES.pop(chat_id, None)
                bookings = get_bookings(date_from=date_from, date_to=date_to)
                send_msg(chat_id, format_bookings(bookings, f"📊 {date_from} — {date_to}"), MAIN_KB)
            return

        if text in ["/start", "/menu", "/stats"]:
            send_msg(chat_id, "<b>SmartWidget — Управление заявками</b>\n\nВыберите действие:", MAIN_KB)
        elif msg["chat"]["type"] == "private":
            send_msg(chat_id, "Используйте кнопки меню 👇", MAIN_KB)
        # в группе — просто игнорируем обычные сообщения

    elif "callback_query" in update:
        cb = update["callback_query"]
        chat_id = cb["message"]["chat"]["id"]
        msg_id = cb["message"]["message_id"]
        data = cb.get("data","")

        if not is_allowed(chat_id):
            tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Доступ запрещён"})
            return

        tg("answerCallbackQuery", {"callback_query_id": cb["id"]})

        if data == "today":
            b = get_bookings(days=1)
            send_msg(chat_id, format_bookings(b, "📊 Сегодня"), MAIN_KB, msg_id)
        elif data == "week":
            b = get_bookings(days=7)
            send_msg(chat_id, format_bookings(b, "📅 За неделю"), MAIN_KB, msg_id)
        elif data == "month":
            b = get_bookings(month=True)
            m = datetime.now().strftime("%B %Y")
            send_msg(chat_id, format_bookings(b, f"📆 {m}"), MAIN_KB, msg_id)
        elif data in ["all", "refresh"]:
            b = get_bookings()
            send_msg(chat_id, format_bookings(b, "📋 Все заявки"), MAIN_KB, msg_id)
        elif data == "export":
            b = get_bookings()
            ts = datetime.now().strftime("%Y%m%d_%H%M")
            send_doc(chat_id, f"bookings_{ts}.csv", make_csv(b), f"Заявки SmartWidget — {len(b)} шт.")
        elif data == "search_id":
            STATES[chat_id] = {"action": "search_id"}
            send_msg(chat_id, "🔍 Введите номер заявки (например: A123):")
        elif data == "search_phone":
            STATES[chat_id] = {"action": "search_phone"}
            send_msg(chat_id, "🔍 Введите телефон или его часть:")
        elif data == "period":
            STATES[chat_id] = {"action": "period_from"}
            send_msg(chat_id, "📊 Введите дату С (дд.мм.гггг):")
        elif data == "revenue":
            b_all = get_bookings()
            b_month = get_bookings(month=True)
            b_week = get_bookings(days=7)
            b_today = get_bookings(days=1)
            m = datetime.now().strftime("%B %Y")
            txt = (f"💰 <b>Выручка</b>\n\n"
                   f"Сегодня: <b>{get_revenue(b_today):.0f}€</b> ({len(b_today)} заявок)\n"
                   f"Неделя: <b>{get_revenue(b_week):.0f}€</b> ({len(b_week)} заявок)\n"
                   f"{m}: <b>{get_revenue(b_month):.0f}€</b> ({len(b_month)} заявок)\n"
                   f"Всего: <b>{get_revenue(b_all):.0f}€</b> ({len(b_all)} заявок)")
            send_msg(chat_id, txt, MAIN_KB, msg_id)
        elif data == "top_cars":
            b = get_bookings()
            top = get_top(b, "car_model")
            txt = "🚗 <b>Топ авто</b>\n\n"
            for i, (car, cnt) in enumerate(top, 1):
                txt += f"{i}. {car} — {cnt} заявок\n"
            send_msg(chat_id, txt, MAIN_KB, msg_id)
        elif data == "top_cities":
            b = get_bookings()
            top = get_top(b, "city")
            txt = "🏙️ <b>Топ городов</b>\n\n"
            for i, (city, cnt) in enumerate(top, 1):
                txt += f"{i}. {city} — {cnt} заявок\n"
            send_msg(chat_id, txt, MAIN_KB, msg_id)

        elif data == "rollback_confirm":
            import json as _j, urllib.request as _u
            tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Требуется подтверждение!"})
            lines = [
                "⚠️ <b>Подтверждение отката</b>",
                "",
                "Откат вернёт код к последнему бэкапу.",
                "",
                "<b>Важно:</b>",
                "• Данные о заявках НЕ удалятся",
                "• Сервис будет недоступен 1-2 минуты",
                "• После отката придёт сообщение о результате",
                "",
                "Вы уверены?",
                "",
                "<i>Если сомневаетесь — нажмите Отмена</i>",
            ]
            payload = _j.dumps({
                "chat_id": chat_id,
                "text": "\n".join(lines),
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": [[
                    {"text": "✅ Да, откатить", "callback_data": "rollback_execute"},
                    {"text": "❌ Отмена", "callback_data": "rollback_cancel"}
                ]]}
            }).encode()
            _req = _u.Request(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data=payload, headers={"Content-Type": "application/json"}
            )
            try: _u.urlopen(_req, timeout=10)
            except: pass

        elif data == "rollback_execute":
            import subprocess as _sub
            tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Откат запущен..."})
            _sub.Popen(["bash", str(_base_dir.parent / "rollback.sh")])

        elif data == "rollback_cancel":
            import json as _j, urllib.request as _u
            tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Отменено"})
            payload = _j.dumps({
                "chat_id": chat_id,
                "text": "Откат отменён. Если проблема не решается — обратитесь к администратору"
            }).encode()
            _req = _u.Request(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data=payload, headers={"Content-Type": "application/json"}
            )
            try: _u.urlopen(_req, timeout=10)
            except: pass
        elif data == "analytics":
            from services.db import get_analytics_summary
            a = get_analytics_summary()
            def fmt(d): return f"сег: {d.get('today',0)} / нед: {d.get('week',0)} / мес: {d.get('month',0)}"
            text = (
                f"📈 <b>Аналитика виджета</b>\n\n"
                f"👁 Открытий: {fmt(a.get('opens',{}))}\n"
                f"💬 Сообщений: {fmt(a.get('messages',{}))}\n"
                f"✅ Заявок: {fmt(a.get('bookings',{}))}\n"
            )
            send_msg(chat_id, text, MAIN_KB, msg_id)

        elif data == "reload_prices":
            try:
                import sys
                sys.path.insert(0, str(_base_dir))
                from services.pricing import _CACHE
                _CACHE["at"] = 0.0
                _CACHE["rows"] = []
                send_msg(chat_id, "✅ Кэш прайса сброшен! Следующий запрос загрузит свежие данные.", MAIN_KB, msg_id)
            except Exception as e:
                send_msg(chat_id, f"⚠️ Ошибка сброса: {e}", MAIN_KB, msg_id)

        elif data == "reset_confirm":
            send_msg(chat_id, "⚠️ <b>Вы уверены?</b>\n\nВсе заявки будут удалены без возможности восстановления!", [
                [{"text": "✅ Да, удалить всё", "callback_data": "reset_do"},
                 {"text": "❌ Отмена", "callback_data": "refresh"}]
            ], msg_id)
        elif data == "reset_do":
            with db.get_conn() as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
                conn.execute("DELETE FROM bookings")
            send_msg(chat_id, f"🗑 Удалено {cnt} заявок. База обнулена.", MAIN_KB, msg_id)
        elif data.startswith("accept_"):
            bid = data.split("_", 1)[1]
            with db.get_conn() as conn:
                conn.execute("UPDATE bookings SET status='done' WHERE booking_id=?", (bid,))
            b = db.get_booking(bid)
            send_msg(chat_id, f"✅ Принята!\n\n" + format_booking_detail(b), booking_kb(bid), msg_id)
        elif data.startswith("cancel_"):
            bid = data.split("_", 1)[1]
            with db.get_conn() as conn:
                conn.execute("UPDATE bookings SET status='cancelled' WHERE booking_id=?", (bid,))
            b = db.get_booking(bid)
            send_msg(chat_id, f"❌ Отменена\n\n" + format_booking_detail(b), booking_kb(bid), msg_id)
        elif data.startswith("reply_"):
            bid = data.split("_", 1)[1]
            STATES[chat_id] = {"action": "reply", "booking_id": bid}
            send_msg(chat_id, f"💬 Введите сообщение для клиента по заявке #{bid}:")

def main():
    print(f"[StatsBot] Запущен v2. Токен: ...{TOKEN[-10:]}")
    offset = None
    while True:
        try:
            params = {"timeout": 10, "allowed_updates": ["message","callback_query"]}
            if offset:
                params["offset"] = offset
            result = tg("getUpdates", params)
            for upd in result.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    handle_update(upd)
                except Exception as e:
                    print(f"[StatsBot] Handle error: {e}")
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"[StatsBot] Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
