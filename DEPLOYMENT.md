# Lightsail Deployment

This project should run globally from an always-on Ubuntu server. Amazon Lightsail works well because the bot uses Telegram polling and does not require a public web endpoint.

## 1. Create the Lightsail Instance

In AWS Lightsail:

1. Create instance.
2. Choose **Linux/Unix**.
3. Choose **OS Only → Ubuntu 24.04 LTS** or **Ubuntu 22.04 LTS**.
4. Choose at least **2 GB RAM**. Use **4 GB RAM** if you expect multiple users.
5. Name it `telegram-video-bot`.
6. Create the instance.

Firewall:

- Keep SSH `22/tcp` open.
- Do not expose PostgreSQL `5432`.
- Do not expose Redis `6379`.
- No HTTP/HTTPS ports are required for polling mode.

## 2. Connect Over SSH

Use the Lightsail browser SSH terminal, or connect from your Mac:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP
```

## 3. Install Docker on the Server

From your local machine, copy the setup script to the server:

```bash
scp scripts/server_setup_ubuntu.sh ubuntu@YOUR_LIGHTSAIL_IP:/tmp/server_setup_ubuntu.sh
```

On the server:

```bash
bash /tmp/server_setup_ubuntu.sh
newgrp docker
docker --version
docker compose version
```

If `newgrp docker` is awkward in the browser SSH terminal, disconnect and reconnect.

## 4. Deploy From Your Mac

Make sure local `.env` contains your real `BOT_TOKEN`.

Then run:

```bash
bash scripts/deploy_to_lightsail.sh ubuntu YOUR_LIGHTSAIL_IP
```

This syncs the project, including `.env`, builds containers, starts services, and runs Alembic migrations.

## 5. Check Logs

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose logs -f bot worker'
```

The bot should log that polling has started.

## 6. Test Telegram

Open Telegram and send:

```text
/start
```

Then send a supported YouTube, Instagram, TikTok, Kick, or X URL.

To enable Instagram story downloads, follow **Optional: Instagram stories** in `README.md` before deploying. The deployment script syncs the ignored local `secrets/instagram-cookies.txt` file to the server, and Compose mounts it read-only into the worker. Refresh and redeploy that file when the Instagram session expires.

## 7. Update Later

After changing code locally:

```bash
bash scripts/deploy_to_lightsail.sh ubuntu YOUR_LIGHTSAIL_IP
```

## 8. Enable Larger Uploads With Local Telegram Bot API

Only do this after getting `api_id` and `api_hash` from `https://my.telegram.org`.

1. Edit local `.env` and add:

```bash
COMPOSE_PROFILES=local-api
TELEGRAM_API_ID=your_api_id
TELEGRAM_API_HASH=your_api_hash
TELEGRAM_API_BASE_URL=http://telegram-bot-api:8081
TELEGRAM_API_IS_LOCAL=true
MAX_FILE_MB=500
TELEGRAM_REQUEST_TIMEOUT_SECONDS=120
REDIS_ENQUEUE_RETRIES=3
STALE_JOB_MINUTES=60
```

2. Deploy once so the local API server is present:

```bash
bash scripts/deploy_to_lightsail.sh ubuntu YOUR_LIGHTSAIL_IP
```

3. Run the one-time logout from the public Telegram Bot API:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose run --rm bot python scripts/telegram_logout.py'
```

4. Restart the bot and worker:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose up -d'
```

Start with `MAX_FILE_MB=250` or `500`. Increase later only if disk, CPU, memory, and bandwidth look healthy.

## 9. Back Up PostgreSQL

Create a compressed backup on the server:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose exec -T postgres pg_dump -U video_bot video_bot | gzip > video_bot_backup_$(date +%Y%m%d_%H%M%S).sql.gz'
```

Copy backups off the server regularly:

```bash
scp ubuntu@YOUR_LIGHTSAIL_IP:~/videodownloader/video_bot_backup_*.sql.gz .
```

## 10. Useful Commands

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose ps'
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose logs -f bot'
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose logs -f worker'
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose down'
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose up -d --build'
```

## Notes

- Keep `.env` private.
- The server does not need a domain while using polling.
- `docker-compose.yml` intentionally does not publish PostgreSQL or Redis ports to the internet.
- Local Telegram Bot API runs only on the internal Docker network unless you explicitly publish ports.
- Periodically rebuild to pick up `yt-dlp` updates:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose build --pull && docker compose up -d'
```
