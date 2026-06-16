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

## 7. Update Later

After changing code locally:

```bash
bash scripts/deploy_to_lightsail.sh ubuntu YOUR_LIGHTSAIL_IP
```

## 8. Back Up PostgreSQL

Create a compressed backup on the server:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose exec -T postgres pg_dump -U video_bot video_bot | gzip > video_bot_backup_$(date +%Y%m%d_%H%M%S).sql.gz'
```

Copy backups off the server regularly:

```bash
scp ubuntu@YOUR_LIGHTSAIL_IP:~/videodownloader/video_bot_backup_*.sql.gz .
```

## 9. Useful Commands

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
- Periodically rebuild to pick up `yt-dlp` updates:

```bash
ssh ubuntu@YOUR_LIGHTSAIL_IP 'cd ~/videodownloader && docker compose build --pull && docker compose up -d'
```
