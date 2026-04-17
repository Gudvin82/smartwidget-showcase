# Architecture (Showcase)

## Core modules
- `backend/main.py`: FastAPI app bootstrap and routers wiring.
- `backend/routers/`: API endpoints (`chat`, `lead`, `admin`, `health`, etc).
- `backend/services/`: DB, LLM adapter, Telegram and avatar-provider integrations.
- `backend/static/`: widget/admin frontend assets.

## Data flow
1. Visitor opens site with embedded `widget.js`.
2. Widget sends user events to backend (`/chat`, `/lead`, `/callback`).
3. Backend stores state in SQLite and dispatches optional integrations (CRM/Telegram).
4. Admin UI (`admin.html`) reads and manages sessions, leads, and settings via admin endpoints.

## Deployment model
- On-prem single VM: `systemd + reverse proxy`.
- Cloud single service: backend + static on one origin.

## Security baseline
- Env-driven credentials.
- JWT + admin token auth for admin routes.
- CORS origin allowlist (no wildcard in production).
- No secrets committed to this repository.

