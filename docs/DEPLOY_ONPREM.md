# On-Prem Deployment (Ubuntu, single VM)

## Target
- Ubuntu 22.04/24.04
- 2 vCPU, 2-4 GB RAM
- Public domain with HTTPS proxy

## 1. System packages
```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl rsync
```

## 2. Project layout
```bash
sudo mkdir -p /var/www/widget
sudo chown -R $USER:$USER /var/www/widget
cd /var/www/widget
git clone <YOUR_PRIVATE_OR_SHOWCASE_REPO_URL> backend
```

## 3. Python env
```bash
cd /var/www/widget/backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set production values in `.env`:
- `SHOWCASE_SANDBOX=0`
- `ADMIN_PASSWORD`, `ADMIN_TOKEN`, `JWT_SECRET`
- provider keys (`DEEPSEEK_API_KEY`/`OPENAI_API_KEY`)
- `CORS_ALLOW_ORIGINS` with real client domains

## 4. Systemd service
Create `/etc/systemd/system/widget.service`:
```ini
[Unit]
Description=SmartWidget API
After=network-online.target
Wants=network-online.target

[Service]
User=root
WorkingDirectory=/var/www/widget/backend
EnvironmentFile=/var/www/widget/backend/.env
ExecStart=/var/www/widget/backend/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8002
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Enable:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now widget.service
sudo systemctl status widget.service
```

## 5. Reverse proxy
Use Nginx/Caddy in front of `127.0.0.1:8002`.
Expose:
- `/static/*`
- API routes (`/chat`, `/lead`, `/callback`, `/admin/*`, etc.)

## 6. Post-deploy checks
```bash
cd /var/www/widget/backend
bash scripts/post_deploy_check.sh
```

Manual:
- `GET /health` returns 200
- widget/admin pages load
- login works

