import json
import os
import socket
import urllib.parse
import urllib.error
import urllib.request


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name, default) or "").strip()


def _headers(api_key: str = "") -> dict:
    h = {"Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
        h["X-Api-Key"] = api_key
    return h


def _post_json(url: str, payload: dict, headers: dict, timeout: int = 20) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", errors="replace")
            return int(getattr(r, "status", 200)), json.loads(body or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body or "{}")
        except Exception:
            parsed = {"error": body[:500]}
        return int(e.code), parsed
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", "")
        return 0, {"error": f"network_error: {reason}"}
    except socket.timeout:
        return 0, {"error": "timeout"}
    except Exception as e:
        return 0, {"error": f"unexpected_error: {str(e)[:300]}"}


def _get_json(url: str, headers: dict, timeout: int = 20) -> tuple[int, dict]:
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", errors="replace")
            return int(getattr(r, "status", 200)), json.loads(body or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body or "{}")
        except Exception:
            parsed = {"error": body[:500]}
        return int(e.code), parsed
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", "")
        return 0, {"error": f"network_error: {reason}"}
    except socket.timeout:
        return 0, {"error": "timeout"}
    except Exception as e:
        return 0, {"error": f"unexpected_error: {str(e)[:300]}"}


def _extract_video_url(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    for key in ("video_url", "url"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    for key in ("data", "result", "video"):
        nested = data.get(key)
        if isinstance(nested, dict):
            v = _extract_video_url(nested)
            if v:
                return v
    return ""


def _extract_job_id(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    for key in ("job_id", "video_id", "task_id", "id"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    for key in ("data", "result", "video"):
        nested = data.get(key)
        if isinstance(nested, dict):
            v = _extract_job_id(nested)
            if v:
                return v
    return ""


def _extract_error_detail(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    for key in ("detail", "message", "error", "msg", "description"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()[:300]
    err = data.get("error")
    if isinstance(err, dict):
        for key in ("message", "detail", "code"):
            v = err.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()[:300]
    return ""


def _extract_status_text(data: dict) -> str:
    if not isinstance(data, dict):
        return ""
    for key in ("status", "state"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip().lower()
    for key in ("data", "result", "video"):
        nested = data.get(key)
        if isinstance(nested, dict):
            v = _extract_status_text(nested)
            if v:
                return v
    return ""


def _is_pending_status(status_text: str) -> bool:
    s = (status_text or "").lower()
    return s in {"pending", "queued", "processing", "rendering", "in_progress", "started"}


def get_provider_config() -> dict:
    provider = _env("AVATAR_PROVIDER", "").lower()
    return {
        "provider": provider,
        "api_url": _env("AVATAR_API_URL"),
        "api_key": _env("AVATAR_API_KEY"),
        "avatar_id": _env("AVATAR_AVATAR_ID"),
        "voice_id": _env("AVATAR_VOICE_ID"),
        "source_url": _env("AVATAR_SOURCE_URL"),
        "mock_video_url": _env("AVATAR_MOCK_VIDEO_URL"),
    }


def test_provider() -> dict:
    cfg = get_provider_config()
    if not cfg["provider"]:
        return {"ok": False, "detail": "AVATAR_PROVIDER не задан"}
    if cfg["provider"] == "mock":
        return {
            "ok": True,
            "detail": "mock provider enabled",
            "video_url": cfg["mock_video_url"] or "",
        }
    if cfg["provider"] == "custom":
        if not cfg["api_url"]:
            return {"ok": False, "detail": "AVATAR_API_URL не задан"}
        code, data = _post_json(
            cfg["api_url"],
            {"action": "ping", "type": "avatar_provider_test"},
            _headers(cfg["api_key"]),
            timeout=10,
        )
        ok = 200 <= code < 300
        detail = _extract_error_detail(data)
        return {"ok": ok, "status": code, "data": data, "detail": detail or ("custom api unavailable" if not ok else "ok")}
    if cfg["provider"] in {"heygen", "d-id"}:
        if not cfg["api_key"]:
            return {"ok": False, "detail": "AVATAR_API_KEY не задан"}
        return {"ok": True, "detail": f"{cfg['provider']} configured"}
    return {"ok": False, "detail": f"Неизвестный провайдер: {cfg['provider']}"}


def render_video(text: str) -> dict:
    cfg = get_provider_config()
    provider = cfg["provider"]
    if not text.strip():
        return {"ok": False, "detail": "text required"}
    if not provider:
        return {"ok": False, "detail": "AVATAR_PROVIDER не задан"}

    if provider == "mock":
        video_url = cfg["mock_video_url"] or ""
        if not video_url:
            return {"ok": False, "detail": "Для mock задайте AVATAR_MOCK_VIDEO_URL"}
        return {"ok": True, "status": 200, "video_url": video_url, "data": {"provider": "mock"}}

    if provider == "custom":
        if not cfg["api_url"]:
            return {"ok": False, "detail": "AVATAR_API_URL не задан"}
        code, data = _post_json(
            cfg["api_url"],
            {"text": text, "voice_id": cfg["voice_id"], "avatar_id": cfg["avatar_id"]},
            _headers(cfg["api_key"]),
            timeout=40,
        )
        video_url = _extract_video_url(data)
        job_id = _extract_job_id(data)
        pending = 200 <= code < 300 and not video_url and bool(job_id)
        detail = _extract_error_detail(data)
        return {
            "ok": (200 <= code < 300 and bool(video_url)) or pending,
            "status": code,
            "video_url": video_url,
            "job_id": job_id,
            "pending": pending,
            "detail": detail or ("Ожидается рендер видео у провайдера" if pending else ""),
            "data": data,
        }

    if provider == "heygen":
        if not cfg["api_key"]:
            return {"ok": False, "detail": "AVATAR_API_KEY не задан"}
        api_url = cfg["api_url"] or "https://api.heygen.com/v2/video/generate"
        avatar_id = cfg["avatar_id"] or "Daisy-inskirt-20220818"
        voice_id = cfg["voice_id"] or "en-US-JennyNeural"
        payload = {
            "video_inputs": [{
                "character": {"type": "avatar", "avatar_id": avatar_id},
                "voice": {"type": "text", "input_text": text, "voice_id": voice_id},
            }]
        }
        code, data = _post_json(api_url, payload, _headers(cfg["api_key"]), timeout=40)
        video_url = _extract_video_url(data)
        job_id = _extract_job_id(data)
        pending = 200 <= code < 300 and not video_url and bool(job_id)
        detail = _extract_error_detail(data)
        return {
            "ok": (200 <= code < 300 and bool(video_url)) or pending,
            "status": code,
            "video_url": video_url,
            "job_id": job_id,
            "pending": pending,
            "detail": detail or ("Ожидается рендер видео у HeyGen" if pending else ""),
            "data": data,
        }

    if provider == "d-id":
        if not cfg["api_key"]:
            return {"ok": False, "detail": "AVATAR_API_KEY не задан"}
        source_url = cfg["source_url"]
        if not source_url:
            return {"ok": False, "detail": "AVATAR_SOURCE_URL обязателен для d-id"}
        api_url = cfg["api_url"] or "https://api.d-id.com/talks"
        payload = {
            "source_url": source_url,
            "script": {
                "type": "text",
                "subtitles": False,
                "provider": {"type": "microsoft", "voice_id": cfg["voice_id"] or "ru-RU-DmitryNeural"},
                "input": text,
            },
        }
        code, data = _post_json(api_url, payload, _headers(cfg["api_key"]), timeout=40)
        video_url = _extract_video_url(data)
        job_id = _extract_job_id(data)
        pending = 200 <= code < 300 and not video_url and bool(job_id)
        detail = _extract_error_detail(data)
        return {
            "ok": (200 <= code < 300 and bool(video_url)) or pending,
            "status": code,
            "video_url": video_url,
            "job_id": job_id,
            "pending": pending,
            "detail": detail or ("Ожидается рендер видео у D-ID" if pending else ""),
            "data": data,
        }

    return {"ok": False, "detail": f"Неизвестный провайдер: {provider}"}


def check_render_status(job_id: str) -> dict:
    cfg = get_provider_config()
    provider = cfg["provider"]
    job_id = (job_id or "").strip()
    if not provider:
        return {"ok": False, "detail": "AVATAR_PROVIDER не задан"}
    if not job_id and provider != "mock":
        return {"ok": False, "detail": "job_id required"}

    if provider == "mock":
        video_url = cfg["mock_video_url"] or ""
        if not video_url:
            return {"ok": False, "detail": "Для mock задайте AVATAR_MOCK_VIDEO_URL"}
        return {"ok": True, "ready": True, "pending": False, "video_url": video_url, "status_text": "ready", "data": {"provider": "mock"}}

    if provider == "custom":
        if not cfg["api_url"]:
            return {"ok": False, "detail": "AVATAR_API_URL не задан"}
        code, data = _post_json(cfg["api_url"], {"action": "status", "job_id": job_id}, _headers(cfg["api_key"]), timeout=20)
        if not (200 <= code < 300):
            qs = urllib.parse.urlencode({"action": "status", "job_id": job_id})
            code, data = _get_json(f"{cfg['api_url']}?{qs}", _headers(cfg["api_key"]), timeout=20)
        video_url = _extract_video_url(data)
        status_text = _extract_status_text(data)
        pending = (200 <= code < 300) and (not video_url) and (_is_pending_status(status_text) or bool(_extract_job_id(data)))
        detail = _extract_error_detail(data)
        return {
            "ok": (200 <= code < 300 and bool(video_url)) or pending,
            "status": code,
            "ready": bool(video_url),
            "pending": pending,
            "video_url": video_url,
            "status_text": status_text,
            "detail": detail or ("Рендер ещё выполняется" if pending else ""),
            "data": data,
        }

    if provider == "heygen":
        if not cfg["api_key"]:
            return {"ok": False, "detail": "AVATAR_API_KEY не задан"}
        status_url = cfg["api_url"] or "https://api.heygen.com/v1/video_status.get"
        if status_url.endswith("/video/generate"):
            status_url = status_url.rsplit("/", 1)[0] + "/video_status.get"
        qs = urllib.parse.urlencode({"video_id": job_id})
        code, data = _get_json(f"{status_url}?{qs}", _headers(cfg["api_key"]), timeout=20)
        video_url = _extract_video_url(data)
        status_text = _extract_status_text(data)
        pending = (200 <= code < 300) and (not video_url) and (_is_pending_status(status_text) or status_text in {"waiting"})
        detail = _extract_error_detail(data)
        return {
            "ok": (200 <= code < 300 and bool(video_url)) or pending,
            "status": code,
            "ready": bool(video_url),
            "pending": pending,
            "video_url": video_url,
            "status_text": status_text,
            "detail": detail or ("Рендер ещё выполняется" if pending else ""),
            "data": data,
        }

    if provider == "d-id":
        if not cfg["api_key"]:
            return {"ok": False, "detail": "AVATAR_API_KEY не задан"}
        status_url = cfg["api_url"] or "https://api.d-id.com/talks"
        status_url = status_url.rstrip("/") + "/" + urllib.parse.quote(job_id)
        code, data = _get_json(status_url, _headers(cfg["api_key"]), timeout=20)
        video_url = _extract_video_url(data)
        status_text = _extract_status_text(data)
        pending = (200 <= code < 300) and (not video_url) and (_is_pending_status(status_text))
        detail = _extract_error_detail(data)
        return {
            "ok": (200 <= code < 300 and bool(video_url)) or pending,
            "status": code,
            "ready": bool(video_url),
            "pending": pending,
            "video_url": video_url,
            "status_text": status_text,
            "detail": detail or ("Рендер ещё выполняется" if pending else ""),
            "data": data,
        }

    return {"ok": False, "detail": f"Неизвестный провайдер: {provider}"}
