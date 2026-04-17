# SmartWidget Template: Client Onboarding

## 1) Quick Clone for New Client
1. Create project folder copy from template:
   - backend template: `/var/www/widget/smartwidget/backend`
   - active runtime example: `/var/www/widget/backend`
2. Set unique client path (example):
   - `/var/www/widget/clients/<client_slug>/backend`
3. Copy static/public entrypoints:
   - `static/demo.html`
   - `static/admin.html`
4. Copy `data/` baseline:
   - `widget_config.json`
   - `chips.json`
   - `faq.json`
   - `conditions.txt`

## 2) Required Config Checklist
Set these keys in `.env`:
- `ADMIN_LOGIN`
- `ADMIN_PASSWORD`
- `ADMIN_TOKEN`
- `LLM_PROVIDER`
- `LLM_API_URL`
- `LLM_MODEL`
- `DEEPSEEK_API_KEY` or `OPENAI_API_KEY` (according to provider)
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Optional but recommended:
- `JWT_SECRET` (strong, unique)
- `CORS_ALLOW_ORIGINS` (explicit client domains)
- `ENABLE_API_DOCS=0` (production)

Video-avatar related:
- `AVATAR_PROVIDER` (`mock` / `custom` / `heygen` / `d-id`)
- `AVATAR_MOCK_VIDEO_URL` (if `mock`)
- `AVATAR_API_URL`, `AVATAR_API_KEY`, `AVATAR_AVATAR_ID`, `AVATAR_VOICE_ID`, `AVATAR_SOURCE_URL` (as needed)

## 3) First Admin Setup
1. Open admin:
   - `http://<host>/smartwidget/static/admin.html`
2. Login with `ADMIN_LOGIN` / `ADMIN_PASSWORD`.
3. In `Виджет` page:
   - set title/subtitle/phone/colors
   - configure greeting
   - verify preview desktop/mobile
4. In `Настройки` page:
   - set LLM provider + model
   - test LLM connection
   - configure avatar provider
5. Save and run smoke checks.

## 3.1) Universal Embed (widget_id)
Use embed with tenant id:
```html
<script
  src="https://<host>/smartwidget/static/widget.js?v=8.1"
  data-widget-id="client_a"
  data-title="Онлайн-консультант"
  data-subtitle="Мы на связи"
  data-primary-color="#2563eb"
  async>
</script>
```

Variant config API (admin token required):
- `GET /admin/widget-variants`
- `GET /admin/widget-variants/{widget_id}`
- `POST /admin/widget-variants/{widget_id}` with body:
  - `{"settings": {...}, "chips": [...]}`
- `DELETE /admin/widget-variants/{widget_id}`

## 4) Stable Restart Procedure
Use script:
```bash
bash /var/www/widget/backend/scripts/restart_uvicorn.sh
```

Expected result:
- one running process on `:8002`
- `/health` returns `{"status":"ok", ...}`

## 5) Smoke Test Procedure
Run:
```bash
bash /var/www/widget/backend/scripts/smoke_e2e.sh
```

Checks include:
- health
- static admin/demo pages
- admin login
- analytics summary
- audit log
- avatar provider test/render/status

## 6) Go-Live Checklist
- Admin page opens without console errors.
- Demo widget opens and sends/receives messages.
- Leads are stored and visible in admin.
- Telegram notifications work.
- Video avatar flow tested:
  - render
  - pending/status (if async provider)
  - final video attached to widget
- Backup exists before release:
  - code archive
  - DB copy

## 7) CORS Mode Switch
Use script:
```bash
bash /var/www/widget/backend/scripts/set_cors_mode.sh /var/www/widget/backend universal
bash /var/www/widget/backend/scripts/set_cors_mode.sh /var/www/widget/backend strict "https://client-a.ru,https://www.client-a.ru"
```
