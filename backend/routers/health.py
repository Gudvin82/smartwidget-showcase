from fastapi import APIRouter
from datetime import datetime
import services.db as db
import services.pricing as pricing

router = APIRouter()

@router.get("/health")
def health_check():
    prices_ok = len(pricing.load_prices()) > 0
    conn = None
    try:
        conn = db.get_conn()
        conn.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    finally:
        if conn:
            conn.close()
    return {
        "status": "ok" if prices_ok and db_ok else "degraded",
        "version": "2.2.0",
        "timestamp": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "checks": {
            "database": "ok" if db_ok else "error",
            "pricing": f"ok ({len(pricing.load_prices())} cars)" if prices_ok else "error",
        }
    }
