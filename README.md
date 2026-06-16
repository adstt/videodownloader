# Telegram Video Downloader Bot

Production-oriented MVP Telegram bot that accepts supported YouTube, Instagram, TikTok, Kick, and X links, queues a background download with `yt-dlp`, and sends the video back through Telegram when it fits the configured limit.

## Acceptable Use

Use this bot only for content you own, public-domain content, Creative Commons content, or content you are otherwise authorised to download. It is not designed to bypass DRM, paid content, private content, or platform access controls.

## Requirements

- Docker and Docker Compose
- Telegram bot token from BotFather
- FFmpeg, PostgreSQL, Redis, and Python dependencies are installed inside Docker
- Python 3.11+ if running tests locally outside Docker

## Create a Telegram Bot

1. Open Telegram and message `@BotFather`.
2. Run `/newbot`.
3. Follow the prompts and copy the bot token.
4. Put the token in `.env` as `BOT_TOKEN`.
5. Optionally set `ADMIN_CHAT_ID` to your Telegram numeric user ID for admin commands.

## Configure

```bash
cp .env.example .env
```

Edit `.env` and set:

- `BOT_TOKEN`
- `ADMIN_CHAT_ID` if you want `/stats`, `/user`, `/block`, and `/unblock`
- Limits such as `MAX_FILE_MB`, `MAX_DURATION_SECONDS`, and `DAILY_FREE_DOWNLOAD_LIMIT`
- Abuse controls such as `MAX_ACTIVE_JOBS_PER_USER`, `FAILURE_COOLDOWN_THRESHOLD`, and `FAILURE_COOLDOWN_WINDOW_MINUTES`
- `SUPPORTED_DOMAINS` if the allowlist needs to change

Never commit `.env`.

## Start Locally

```bash
docker compose up -d --build
```

Run the initial schema migration:

```bash
docker compose run --rm bot alembic upgrade head
```

View logs:

```bash
docker compose logs -f bot
docker compose logs -f worker
```

Stop services:

```bash
docker compose down
```

PostgreSQL and Redis are available to the bot and worker on the internal Compose network. Publish their ports only if you explicitly need local host access, and firewall them in production.

## Run Tests

Inside your local Python environment:

```bash
pip install -r requirements.txt
pytest
```

Or through Docker:

```bash
docker compose run --rm bot pytest
```

## Commands

Public:

- `/start`
- `/help`
- `/feedback`
- `/limits`

Users also see a persistent menu with `Help` and `Feedback`. Feedback messages are copied to the configured admin chat.

Admin:

- `/stats`
- `/adminhelp`
- `/users [limit]`
- `/jobs [limit]`
- `/top [days]`
- `/events [hours]`
- `/user <telegram_id>`
- `/block <telegram_id>`
- `/unblock <telegram_id>`

## How It Works

- The bot validates incoming messages with a configurable domain allowlist.
- Valid requests create `download_jobs` and `usage_events` rows in PostgreSQL.
- Jobs are enqueued in Redis using `arq`.
- The worker downloads via `yt-dlp`, enforces duration and size limits, uploads with the Telegram Bot API, records success/failure, and removes temporary files.
- Per-user active job caps and failure-based cooldowns reduce queue spam and repeated bad-link abuse.

## Known Limitations

- Telegram Bot API uploads are treated as limited to 50 MB, so the default app limit is 49 MB.
- Playlists, private Instagram downloads, cookies, browser automation, S3 storage, and paid plans are intentionally out of scope for the MVP.
- Some supported-platform URLs may fail when the platform blocks automated access, requires login/cookies, or the content is restricted.

## Future Improvements

- Quality selection buttons for 480p, 720p, and audio-only MP3
- Paid plans and higher quotas
- S3-compatible storage and signed temporary links
- Web admin dashboard
- Webhook mode
- Local Telegram Bot API server for larger files
- Prometheus/Grafana monitoring

## Deployment

For Amazon Lightsail VPS deployment, see `DEPLOYMENT.md`.
