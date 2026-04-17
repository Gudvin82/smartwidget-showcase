# Cloud Deployment (single service)

This project can run as one web service (FastAPI + static files) on most PaaS platforms.

## Baseline requirements
- Python 3.11+
- Persistent disk/volume for `backend/data/`
- One public HTTPS domain

## Required environment variables
- `SHOWCASE_SANDBOX=0` (for real AI)
- `ADMIN_LOGIN`
- `ADMIN_PASSWORD`
- `ADMIN_TOKEN`
- `JWT_SECRET`
- `LLM_PROVIDER`, provider API key
- `CORS_ALLOW_ORIGINS` (exact domains)

Optional:
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- `LEADS_WEBHOOK_URL`, `B24_WEBHOOK_URL`, `AMO_*`

## Start command
```bash
uvicorn main:app --host 0.0.0.0 --port ${PORT:-8002}
```

Working directory: `backend/`

## Healthcheck
- Path: `/health`
- Expected: HTTP 200

## Persistent data
Mount persistent storage to:
- `backend/data/`
- (optional) `backend/uploads/`

## Release process (cloud)
1. Deploy new revision.
2. Run smoke checks:
   - `/health`
   - `/static/demo.html`
   - `/static/admin.html`
   - `/api/widget-config`
3. Run `scripts/smoke_e2e.sh` against public URL.
4. If failed: rollback to previous deployment.

