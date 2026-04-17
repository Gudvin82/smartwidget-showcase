# Embed Examples

## Script embed (recommended)
```html
<script
  defer
  src="https://YOUR-DOMAIN/static/widget.js"
  data-backend="https://YOUR-DOMAIN"
  data-title="Smart Assistant"
  data-subtitle="Online now"
  data-welcome="Здравствуйте! Чем могу помочь?"
  data-logo="https://YOUR-DOMAIN/static/logo.png"
></script>
```

## Optional visual parameters
- `data-title`
- `data-subtitle`
- `data-welcome`
- `data-logo`
- `data-phone`
- `data-telegram`
- `data-whatsapp`
- `data-viber`
- `data-vk`
- `data-maps_google`
- `data-maps_yandex`

## Notes
- Keep backend and widget on HTTPS in production.
- Add customer domains to `CORS_ALLOW_ORIGINS`.
- Use per-client config in backend storage, not hardcoded script params for sensitive values.

