"""LLM сервис с structured output для извлечения данных"""
import os, json, urllib.request

PROMPT_PATH    = os.path.join(os.path.dirname(__file__), "../data/system_prompt.txt")
KNOWLEDGE_DIR  = os.path.join(os.path.dirname(__file__), "../knowledge_base")

_kb_cache: dict = {}

def invalidate_kb_cache():
    _kb_cache.clear()

def _load_knowledge_base() -> str:
    """Читает все текстовые файлы из knowledge_base/ и возвращает их содержимое."""
    if "kb" in _kb_cache:
        return _kb_cache["kb"]
    text_ext = {".txt", ".md", ".csv", ".json"}
    pdf_ext  = {".pdf"}
    parts = []
    try:
        if not os.path.isdir(KNOWLEDGE_DIR):
            return ""
        for fname in sorted(os.listdir(KNOWLEDGE_DIR)):
            if fname == "descriptions.json":
                continue
            ext = os.path.splitext(fname)[1].lower()
            if ext in pdf_ext:
                fpath = os.path.join(KNOWLEDGE_DIR, fname)
                try:
                    import PyPDF2 as _pdf
                    with open(fpath, "rb") as _f:
                        reader = _pdf.PdfReader(_f)
                        pdf_text = "\n".join(
                            page.extract_text() or "" for page in reader.pages
                        ).strip()
                    if pdf_text:
                        parts.append(f"=== {fname} ===\n{pdf_text}")
                except ImportError:
                    print(f"[KB] PDF parsing requires PyPDF2: pip install PyPDF2 — skipping {fname}")
                except Exception as _e:
                    print(f"[KB] PDF parse error {fname}: {_e}")
                continue
            if ext not in text_ext:
                continue
            fpath = os.path.join(KNOWLEDGE_DIR, fname)
            try:
                with open(fpath, encoding="utf-8") as f:
                    content = f.read().strip()
                if content:
                    parts.append(f"=== {fname} ===\n{content}")
            except Exception:
                pass
    except Exception:
        pass
    result = "\n\n".join(parts)
    _kb_cache["kb"] = result
    return result


def _load_system_prompt() -> str:
    """Читает промпт из файла data/system_prompt.txt, fallback — встроенный SYSTEM_PROMPT."""
    try:
        with open(PROMPT_PATH, encoding="utf-8") as f:
            text = f.read().strip()
            if text:
                return text
    except Exception:
        pass
    return SYSTEM_PROMPT


def _get_llm_config() -> tuple:
    """Возвращает (url, model, api_key) по переменным окружения.

    LLM_PROVIDER  = "deepseek" | "openai"  (default: deepseek)
    LLM_API_URL   = кастомный URL эндпоинта (переопределяет дефолт)
    LLM_MODEL     = название модели        (переопределяет дефолт)
    DEEPSEEK_API_KEY / OPENAI_API_KEY — ключ выбирается по провайдеру.
    """
    provider = os.getenv("LLM_PROVIDER", "deepseek").lower()
    if provider == "openai":
        default_url   = "https://api.openai.com/v1/chat/completions"
        default_model = "gpt-4o-mini"
        api_key       = os.getenv("OPENAI_API_KEY", "")
    else:  # deepseek (default)
        default_url   = "https://api.deepseek.com/v1/chat/completions"
        default_model = "deepseek-chat"
        api_key       = os.getenv("DEEPSEEK_API_KEY", "")
    url   = os.getenv("LLM_API_URL", "") or default_url
    model = os.getenv("LLM_MODEL",   "") or default_model
    return url, model, api_key

SYSTEM_PROMPT = """Извлеки из сообщения пользователя данные для заявки.

ЯЗЫК: определи язык сообщения и добавь поле "client_language" (например: "русский", "english", "deutsch", "français" и т.д.)

Верни ТОЛЬКО JSON:
{
  "name": "имя клиента" или null,
  "phone": "+79001234567" или null,
  "comment": "суть вопроса одной фразой" или null,
  "client_language": "русский" или "english" или название языка
}
"""

RESPONSE_PROMPT = """Ты — универсальный ИИ-ассистент. Помогай клиентам с их вопросами вежливо и по делу.
Если клиент хочет оставить заявку — помоги собрать имя и телефон.
Отвечай на том языке, на котором написано сообщение.
Без markdown форматирования."""


def extract_booking_data(message: str) -> dict:
    import re, time
    url, model, api_key = _get_llm_config()
    if not api_key:
        print("[LLM] API-ключ не задан в .env (DEEPSEEK_API_KEY / OPENAI_API_KEY)")
        return {}
    for attempt in range(3):
        try:
            req_data = {
                "model": model,
                "messages": [
                    {"role": "system", "content": _load_system_prompt()},
                    {"role": "user", "content": message}
                ],
                "temperature": 0.0,
                "max_tokens": 600
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(req_data).encode(),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode())
                content = data["choices"][0]["message"]["content"].strip()
                content = content.replace("```json", "").replace("```", "").strip()
                match = re.search(r'\{.*\}', content, re.DOTALL)
                if match:
                    content = match.group(0)
                result = json.loads(content)
                if not isinstance(result, dict):
                    return {}
                return result
        except json.JSONDecodeError as e:
            print(f"[LLM] JSON parse error (попытка {attempt+1}): {e}")
            if attempt < 2:
                time.sleep(1)
                continue
            return {}
        except Exception as e:
            err = str(e).replace(api_key, "sk-***masked***") if api_key else str(e)
            print(f"[LLM] Error (попытка {attempt+1}): {err}")
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            return {}
    return {}

def generate_response(message: str, context: dict) -> str:
    url, model, api_key = _get_llm_config()
    if not api_key:
        print("[LLM] API-ключ не задан в .env (DEEPSEEK_API_KEY / OPENAI_API_KEY)")
        return "Сервис временно недоступен. Обратитесь к менеджеру."

    client_hints = context.get("hints", [])
    hints_text = ""
    if client_hints:
        hints_text = "\nЧТО МЫ ЗНАЕМ О КЛИЕНТЕ: " + "; ".join(client_hints)

    from datetime import datetime as _dt
    today = _dt.now().strftime("%d.%m.%Y")

    kb_text = _load_knowledge_base()
    kb_section = f"\n\nБАЗА ЗНАНИЙ:\n{kb_text}" if kb_text else ""

    base_prompt = RESPONSE_PROMPT
    system = (
        f"{base_prompt}\n\n"
        f"Сегодняшняя дата: {today}.\n"
        f"Контекст диалога: {json.dumps(context, ensure_ascii=False)}{hints_text}"
        f"{kb_section}\n\n"
        "ПРАВИЛА:\n"
        "- Если клиент спрашивает 'ты бот?' — отвечай честно: 'Я ИИ-ассистент, помогаю с вопросами. Живой менеджер доступен по контактам.'\n"
        "- ЯЗЫК ОТВЕТА: всегда отвечай на том языке, на котором написано сообщение.\n"
        "- БЕЗ markdown (**, ##) — только обычный текст.\n"
        "- Если клиенту нужна помощь — предложи оставить заявку."
    )

    import time
    req_data = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": message}
        ],
        "temperature": 0.7,
        "max_tokens": 600
    }
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(req_data).encode(),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
                # Track LLM usage (I3)
                try:
                    usage = data.get("usage", {})
                    import services.db as _db
                    _db.track_llm_usage(
                        context.get("session_id",""),
                        usage.get("prompt_tokens",0),
                        usage.get("completion_tokens",0),
                        round((usage.get("total_tokens",0)/1000)*0.03, 6)
                    )
                except Exception:
                    pass
                return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            err = str(e).replace(api_key, "sk-***masked***") if api_key else str(e)
            print(f"[LLM Response] Error (попытка {attempt+1}): {err}")
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            return "Произошла ошибка. Попробуйте ещё раз или свяжитесь с менеджером."
    return "Произошла ошибка. Попробуйте ещё раз или свяжитесь с менеджером."

def detect_language(text: str) -> str:
    """Простая эвристика: >50% символов latin → иностранный язык."""
    if not text:
        return "ru"
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "ru"
    latin = sum(1 for c in letters if c.isascii())
    return "foreign" if latin / len(letters) > 0.5 else "ru"

def translate_to_russian(text: str) -> str:
    """Переводит текст на русский через LLM."""
    url, model, api_key = _get_llm_config()
    if not api_key:
        return ""
    try:
        req_data = {
            "model": model,
            "messages": [{"role": "user", "content": f"Переведи на русский (только перевод, без пояснений): {text}"}],
            "temperature": 0.3,
            "max_tokens": 300
        }
        req = __import__("urllib.request", fromlist=["Request"]).Request(
            url, data=__import__("json").dumps(req_data).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
        )
        import urllib.request as _ur
        with _ur.urlopen(req, timeout=10) as resp:
            data = __import__("json").loads(resp.read().decode())
            return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return ""
