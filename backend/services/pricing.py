"""Загрузчик базы знаний из Google Sheets CSV"""
import os, time, urllib.request, csv, io

_CACHE = {"at": 0.0, "rows": []}
_TTL = 3600


def load_prices() -> list[dict]:
    """Загружает CSV с кэшированием"""
    now = time.time()
    if _CACHE["rows"] and now - _CACHE["at"] < _TTL:
        return _CACHE["rows"]

    url = os.getenv("PRICING_CSV_URL", "")
    if not url:
        return []

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        opener = urllib.request.build_opener(urllib.request.HTTPRedirectHandler())
        with opener.open(req, timeout=10) as r:
            raw = r.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"[Pricing] CSV error: {e}")
        return _CACHE["rows"]

    lines = [l for l in raw.splitlines() if l.strip()]
    if len(lines) < 2:
        return _CACHE["rows"]

    reader = csv.DictReader(io.StringIO(raw))
    rows = []
    for row_raw in reader:
        row = {k.strip().strip('"\''):v.strip().strip('"\'') for k,v in row_raw.items() if k}
        if any(v for v in row.values()):
            rows.append(row)

    _CACHE.update(at=now, rows=rows)
    return rows


def get_all_cars() -> list:
    """Возвращает список позиций из базы знаний (CSV)"""
    data = load_prices()
    if not data:
        return []
    CAR_COLUMN_VARIANTS = ['Cars', 'Car', 'Model', 'Авто', 'Модель', 'Name', 'Название', 'Item']
    car_col = next((c for c in CAR_COLUMN_VARIANTS if any(row.get(c) for row in data)), None)
    if not car_col:
        return []
    return [row[car_col] for row in data if row.get(car_col)]
