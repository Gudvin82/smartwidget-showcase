# Reviewer Checklist

Use this checklist during technical review.

## Product
- Widget can be embedded via script.
- Admin panel opens and is usable.
- Lead can be created from widget and seen in admin.

## Reliability
- `GET /health` returns 200.
- `backend/scripts/smoke_e2e.sh` passes locally.
- Basic backup/monitor scripts are present.

## Security hygiene (showcase scope)
- No `.env` in repository.
- No database dumps or runtime logs committed.
- Config is env-driven via `.env.example`.
- Sandbox mode enabled by default for safe demo.

## Architecture
- API routers are separated by domain.
- Service layer exists for DB/LLM/integrations.
- Static widget/admin are bundled for fast deployment.

## Deployment readiness
- Local quickstart documented.
- Embed examples documented.
- On-prem/cloud approach documented at high level.

