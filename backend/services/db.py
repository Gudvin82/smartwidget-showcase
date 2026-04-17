import sqlite3, json, os, logging
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "../data/smartwidget.db")

def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # параллельные чтения
    conn.execute("PRAGMA synchronous=NORMAL")  # быстрее без потери надёжности
    return conn

def cleanup_old_dialogs():
    """Удаляет диалоги старше 90 дней и недоставленные ответы старше 7 дней"""
    try:
        with get_conn() as conn:
            # dialogs.timestamp хранится как "dd.mm.yyyy HH:MM:SS"
            # Приводим к ISO-формату перед сравнением дат.
            cur = conn.execute(
                """
                DELETE FROM dialogs
                WHERE julianday(
                    substr(timestamp, 7, 4) || '-' ||
                    substr(timestamp, 4, 2) || '-' ||
                    substr(timestamp, 1, 2)
                ) < julianday('now', '-90 days')
                """
            )
            if cur.rowcount > 0:
                print(f"[DB] Очищено {cur.rowcount} старых диалогов")
            # manager_replies.created_at: "dd.mm.yyyy HH:MM:SS"
            cur2 = conn.execute(
                """
                DELETE FROM manager_replies
                WHERE delivered=0
                  AND julianday(
                      substr(created_at, 7, 4) || '-' ||
                      substr(created_at, 4, 2) || '-' ||
                      substr(created_at, 1, 2)
                  ) < julianday('now', '-7 days')
                """
            )
            if cur2.rowcount > 0:
                print(f"[DB] Очищено {cur2.rowcount} недоставленных ответов менеджера")
    except Exception as e:
        print(f"[DB] cleanup error: {e}")

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS bookings (
            booking_id TEXT PRIMARY KEY,
            session_id TEXT,
            car_model TEXT,
            days INTEGER,
            dates TEXT,
            city TEXT,
            name TEXT,
            phone TEXT,
            price_total TEXT,
            status TEXT DEFAULT 'active',
            created_at TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            data TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS dialogs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            role TEXT NOT NULL,
            message TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS telegram_map (
            telegram_message_id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS manager_replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            message TEXT NOT NULL,
            delivered INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS widget_analytics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event TEXT NOT NULL,
            session_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_bookings_session ON bookings(session_id);
        CREATE INDEX IF NOT EXISTS idx_dialogs_session ON dialogs(session_id);
        CREATE INDEX IF NOT EXISTS idx_manager_replies_session ON manager_replies(session_id);
        CREATE TABLE IF NOT EXISTS manager_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            file_path TEXT NOT NULL,
            delivered INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_manager_files_session ON manager_files(session_id);
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT CHECK(role IN ('admin','manager')) DEFAULT 'manager',
            is_active INTEGER DEFAULT 1,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS llm_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            session_id TEXT,
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            estimated_cost_rub REAL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS business_hours (
            id INTEGER PRIMARY KEY,
            day_of_week INTEGER NOT NULL,  -- 0=Mon, 6=Sun
            open_time TEXT,               -- "09:00"
            close_time TEXT,              -- "18:00"
            enabled INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS canned_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shortcut TEXT NOT NULL UNIQUE,
            text TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS typing_status (
            session_id TEXT PRIMARY KEY,
            is_typing INTEGER DEFAULT 0,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS csat_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            rating INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            admin_login TEXT DEFAULT 'admin',
            action TEXT NOT NULL,
            details TEXT
        );
        CREATE TABLE IF NOT EXISTS crm_outbox_status (
            provider TEXT NOT NULL,
            booking_id TEXT NOT NULL,
            dispatched INTEGER DEFAULT 0,
            attempts INTEGER DEFAULT 0,
            last_error TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (provider, booking_id)
        );
        """)
        # Добавляем колонки если ещё нет (миграции)
        for sql in [
            "ALTER TABLE bookings ADD COLUMN deal_amount TEXT",
            "ALTER TABLE widget_analytics ADD COLUMN ip TEXT",
            "ALTER TABLE widget_analytics ADD COLUMN device TEXT",
            "ALTER TABLE widget_analytics ADD COLUMN source TEXT",
            "ALTER TABLE bookings ADD COLUMN source TEXT",
            "ALTER TABLE bookings ADD COLUMN deleted INTEGER DEFAULT 0",
            "ALTER TABLE bookings ADD COLUMN sequential_id INTEGER",
            "ALTER TABLE bookings ADD COLUMN deleted_at TEXT",
            "ALTER TABLE bookings ADD COLUMN deleted_by TEXT",
            "ALTER TABLE bookings ADD COLUMN owner_login TEXT",
            "ALTER TABLE bookings ADD COLUMN tags TEXT",
            "ALTER TABLE bookings ADD COLUMN priority TEXT DEFAULT 'normal'",
            "ALTER TABLE bookings ADD COLUMN followup_at TEXT",
            "ALTER TABLE bookings ADD COLUMN crm_note TEXT",
            "ALTER TABLE sessions ADD COLUMN dialog_number INTEGER",
            "ALTER TABLE sessions ADD COLUMN deleted INTEGER DEFAULT 0",
            "ALTER TABLE sessions ADD COLUMN utm_source TEXT",
            "ALTER TABLE sessions ADD COLUMN utm_medium TEXT",
            "ALTER TABLE sessions ADD COLUMN utm_campaign TEXT",
        ]:
            try:
                conn.execute(sql)
            except Exception:
                pass  # колонка уже существует

def save_booking(booking_id, session_id, ctx, price_total, status="active"):
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    seq_id = get_next_sequential_id()
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO bookings
            (booking_id, session_id, car_model, days, dates, city, name, phone, price_total, status, created_at, updated_at, sequential_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(booking_id) DO UPDATE SET
                car_model=excluded.car_model, days=excluded.days, dates=excluded.dates,
                city=excluded.city, name=excluded.name, phone=excluded.phone,
                price_total=excluded.price_total, status=excluded.status,
                updated_at=excluded.updated_at
        """, (
            booking_id, session_id,
            ctx.get("car_model"), ctx.get("days"), ctx.get("dates"),
            ctx.get("city"), ctx.get("name"), ctx.get("phone"),
            str(price_total), status,
            now, now, seq_id
        ))

def get_booking(booking_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM bookings WHERE booking_id=?", (booking_id,)).fetchone()
        return dict(row) if row else None

def update_booking_status(booking_id, status):
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    with get_conn() as conn:
        conn.execute("UPDATE bookings SET status=?, updated_at=? WHERE booking_id=?",
                     (status, now, booking_id))

def save_session(session_id, data):
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    with get_conn() as conn:
        # Assign dialog_number if new session
        existing = conn.execute("SELECT dialog_number FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not existing:
            dn = get_next_dialog_number()
            try:
                conn.execute("INSERT OR IGNORE INTO sessions (session_id, data, updated_at, dialog_number) VALUES (?,?,?,?)", (session_id, "{}", now, dn))
            except Exception:
                pass
        conn.execute("""
            INSERT OR REPLACE INTO sessions (session_id, data, updated_at, dialog_number)
            VALUES (?,?,?, COALESCE((SELECT dialog_number FROM sessions WHERE session_id=?), ?))
        """, (session_id, json.dumps(data, ensure_ascii=False), now, session_id, get_next_dialog_number()))

def delete_session(session_id):
    try:
        with get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
    except Exception as e:
        logging.warning(f"delete_session error: {e}")

def load_session(session_id):
    with get_conn() as conn:
        row = conn.execute("SELECT data FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if row:
            return json.loads(row["data"])
    return None

def delete_all_bookings():
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        conn.execute("DELETE FROM bookings")
    return cnt


def get_bookings_by_session(session_id):
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM bookings WHERE session_id=? ORDER BY created_at", (session_id,)).fetchall()
        return [dict(r) for r in rows]

# === DIALOGS ===

def log_dialog(session_id: str, role: str, message: str):
    """Логирует сообщение в таблицу dialogs. role = 'user' | 'bot' | 'manager'"""
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO dialogs (session_id, timestamp, role, message) VALUES (?,?,?,?)",
            (session_id, now, role, message)
        )

def get_dialog(session_id: str, limit: int = 50):
    """Возвращает последние N сообщений диалога"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT timestamp, role, message FROM dialogs WHERE session_id=? ORDER BY id DESC LIMIT ?",
            (session_id, limit)
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

# === TELEGRAM MAP ===

def save_telegram_map(telegram_message_id: int, session_id: str):
    """Связывает Telegram message_id с session_id виджета"""
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO telegram_map (telegram_message_id, session_id, created_at) VALUES (?,?,?)",
            (telegram_message_id, session_id, now)
        )

def get_session_by_telegram_msg(telegram_message_id: int):
    """По Telegram message_id находит session_id виджета"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT session_id FROM telegram_map WHERE telegram_message_id=?",
            (telegram_message_id,)
        ).fetchone()
        return row["session_id"] if row else None

# === MANAGER REPLIES ===

def save_manager_reply(session_id: str, message: str):
    """Сохраняет ответ менеджера для доставки в виджет"""
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO manager_replies (session_id, message, delivered, created_at) VALUES (?,?,0,?)",
            (session_id, message, now)
        )

def get_pending_replies(session_id: str):
    """Возвращает недоставленные ответы менеджера и помечает их как доставленные.
    BEGIN IMMEDIATE гарантирует атомарность — два параллельных poll не доставят одно сообщение дважды."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT id, message FROM manager_replies WHERE session_id=? AND delivered=0 ORDER BY id",
            (session_id,)
        ).fetchall()
        if rows:
            ids = [r["id"] for r in rows]
            conn.execute(
                f"UPDATE manager_replies SET delivered=1 WHERE id IN ({','.join('?'*len(ids))})",
                ids
            )
        conn.commit()
        return [r["message"] for r in rows]
    except Exception as e:
        conn.rollback()
        logging.warning(f"[DB] get_pending_replies error: {e}")
        return []
    finally:
        conn.close()

# Инициализируем при импорте
init_db()

def track_event(event: str, session_id: str = "", ip: str = "", device: str = "", source: str = ""):
    """Записывает событие аналитики: widget_open, message_sent, booking_created"""
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    try:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO widget_analytics (event, session_id, ip, device, source, created_at) VALUES (?,?,?,?,?,?)",
                (event, session_id, ip, device, source, now))
    except Exception as e:
        print(f"[Analytics] error: {e}")

def save_manager_file(session_id: str, filename: str, file_path: str):
    """Сохраняет файл от менеджера для доставки в виджет."""
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO manager_files (session_id, filename, file_path, delivered, created_at) VALUES (?,?,?,0,?)",
            (session_id, filename, file_path, now)
        )

def get_pending_files(session_id: str):
    """Возвращает недоставленные файлы менеджера и помечает их как доставленные."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT id, filename FROM manager_files WHERE session_id=? AND delivered=0 ORDER BY id",
            (session_id,)
        ).fetchall()
        if rows:
            ids = [r["id"] for r in rows]
            conn.execute(
                f"UPDATE manager_files SET delivered=1 WHERE id IN ({','.join('?'*len(ids))})",
                ids
            )
        conn.commit()
        return [{"filename": r["filename"]} for r in rows]
    except Exception as e:
        conn.rollback()
        logging.warning(f"[DB] get_pending_files error: {e}")
        return []
    finally:
        conn.close()

def update_deal_amount(booking_id: str, amount: str) -> None:
    """Сохраняет сумму сделки для заявки"""
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    with get_conn() as conn:
        conn.execute(
            "UPDATE bookings SET deal_amount=?, updated_at=? WHERE booking_id=?",
            (amount, now, booking_id)
        )

def get_analytics_summary() -> dict:
    """Возвращает сводку аналитики за разные периоды"""
    try:
        from datetime import datetime, timedelta
        with get_conn() as conn:
            def count(event, days):
                # created_at хранится как "dd.mm.yyyy HH:MM:SS" — строковое сравнение не работает,
                # парсим каждую дату явно через strptime
                cutoff = datetime.now() - timedelta(days=days)
                rows = conn.execute(
                    "SELECT created_at FROM widget_analytics WHERE event=?",
                    (event,)).fetchall()
                def _parse(s):
                    try:
                        return datetime.strptime(s, "%d.%m.%Y %H:%M:%S")
                    except Exception:
                        return datetime.min
                return sum(1 for r in rows if _parse(r[0]) >= cutoff)
            return {
                "opens":    {"today": count("widget_open",1), "week": count("widget_open",7), "month": count("widget_open",30)},
                "messages": {"today": count("message_sent",1), "week": count("message_sent",7), "month": count("message_sent",30)},
                "bookings": {"today": count("booking_created",1), "week": count("booking_created",7), "month": count("booking_created",30)},
            }
    except Exception as e:
        print(f"[Analytics] error: {e}")
        return {}


def init_users():
    """Создаёт дефолтного admin если таблица пустая."""
    import os as _os
    admin_password = _os.getenv("ADMIN_PASSWORD", "admin123")
    try:
        import bcrypt
        pw_hash = bcrypt.hashpw(admin_password.encode(), bcrypt.gensalt()).decode()
    except ImportError:
        import hashlib
        pw_hash = "plain:" + hashlib.sha256(admin_password.encode()).hexdigest()
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if cnt == 0:
            conn.execute(
                "INSERT OR IGNORE INTO users (login, password_hash, role, is_active, created_at) VALUES (?,?,?,1,?)",
                ((_os.getenv("ADMIN_LOGIN","admin")), pw_hash, "admin", now)
            )

def verify_password(plain: str, hashed: str) -> bool:
    if hashed.startswith("plain:"):
        import hashlib
        return hashed == "plain:" + hashlib.sha256(plain.encode()).hexdigest()
    try:
        import bcrypt
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except ImportError:
        import hashlib
        return False

def hash_password(plain: str) -> str:
    try:
        import bcrypt
        return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()
    except ImportError:
        import hashlib
        return "plain:" + hashlib.sha256(plain.encode()).hexdigest()

def assign_sequential_ids():
    """Присваивает sequential_id заявкам без него."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT booking_id FROM bookings WHERE sequential_id IS NULL ORDER BY created_at"
        ).fetchall()
        for i, row in enumerate(rows, 1):
            try:
                conn.execute("UPDATE bookings SET sequential_id=? WHERE booking_id=?", (i, row["booking_id"]))
            except Exception:
                pass

def assign_dialog_numbers():
    """Присваивает dialog_number сессиям без него."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT session_id FROM sessions WHERE dialog_number IS NULL ORDER BY updated_at"
        ).fetchall()
        for i, row in enumerate(rows, 1):
            try:
                conn.execute("UPDATE sessions SET dialog_number=? WHERE session_id=?", (i, row["session_id"]))
            except Exception:
                pass

def get_next_sequential_id() -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT MAX(sequential_id) FROM bookings").fetchone()
        return (row[0] or 0) + 1

def get_next_dialog_number() -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT MAX(dialog_number) FROM sessions").fetchone()
        return (row[0] or 0) + 1

def track_llm_usage(session_id: str, prompt_tokens: int, completion_tokens: int, cost_rub: float = 0.0):
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    try:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO llm_usage (timestamp, session_id, prompt_tokens, completion_tokens, total_tokens, estimated_cost_rub) VALUES (?,?,?,?,?,?)",
                (now, session_id, prompt_tokens, completion_tokens, prompt_tokens + completion_tokens, cost_rub)
            )
    except Exception as e:
        print(f"[LLM usage] track error: {e}")


def crm_dispatch_is_done(provider: str, booking_id: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT dispatched FROM crm_outbox_status WHERE provider=? AND booking_id=?",
            (provider, booking_id),
        ).fetchone()
        return bool(row and int(row["dispatched"] or 0) == 1)


def crm_dispatch_mark(provider: str, booking_id: str, ok: bool, error_text: str = ""):
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO crm_outbox_status (provider, booking_id, dispatched, attempts, last_error, updated_at)
            VALUES (?, ?, ?, 1, ?, ?)
            ON CONFLICT(provider, booking_id) DO UPDATE SET
              dispatched=excluded.dispatched,
              attempts=crm_outbox_status.attempts+1,
              last_error=excluded.last_error,
              updated_at=excluded.updated_at
            """,
            (provider, booking_id, 1 if ok else 0, (error_text or "")[:500], now),
        )
