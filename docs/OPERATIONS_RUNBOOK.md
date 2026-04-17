# Operations Runbook

## Daily checks
```bash
systemctl is-active widget.service
curl -fsS http://127.0.0.1:8002/health
```

## Logs
```bash
journalctl -u widget.service -n 100 --no-pager
```

## Restart
```bash
cd /var/www/widget/backend
bash scripts/restart_uvicorn.sh
```

## Post-deploy verification
```bash
cd /var/www/widget/backend
bash scripts/post_deploy_check.sh
```

## Backups
- Daily backup script: `scripts/backup_daily.sh`
- Recommended retention: 14+ days
- Test restore at least monthly

## Incident flow
1. Confirm `/health`.
2. Inspect `journalctl` for traceback/DB/port errors.
3. Restart service.
4. Re-run post-deploy checks.
5. If still failing, rollback to previous known-good release.

## Rollback strategy
- Keep release snapshots before each deploy.
- Restore code snapshot.
- Keep latest DB unless schema rollback is required.
- Restart service and run smoke checks.

## Security basics
- Do not use default admin credentials in production.
- Rotate `ADMIN_TOKEN` and `JWT_SECRET`.
- Keep `CORS_ALLOW_ORIGINS` strict.
- Never store `.env` in Git.

