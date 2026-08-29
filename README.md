# Telegram Media Downloader Bot

Production-oriented MVP Telegram bot that accepts supported YouTube, Instagram, TikTok, Kick, and X links, queues a background download, and sends videos, photos, posts, or stories back through Telegram when they fit the configured limits.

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
- Optional local Telegram Bot API values if you need uploads above the standard Bot API limit
- Resiliency knobs such as `TELEGRAM_REQUEST_TIMEOUT_SECONDS`, `REDIS_ENQUEUE_RETRIES`, `STALE_JOB_MINUTES`, and `YTDLP_RETRIES`
- Photo/story controls such as `MAX_MEDIA_ITEMS` and `GALLERY_DL_TIMEOUT_SECONDS`
- An optional authenticated Instagram session for story downloads (see below)

Never commit `.env`.

### Optional: Instagram stories

Instagram stories normally require a logged-in session. `gallery-dl` no longer supports logging in to Instagram with a username and password, so use cookies from a basic Instagram account instead:

1. Log in to Instagram in a browser with the account the bot should use. The account must be allowed to view the requested story.
2. In that Instagram tab, use a trusted local cookie-export extension to export **only the current `instagram.com` site** in Netscape `cookies.txt` format. Do not use an "export all websites" option.
3. Install and validate the downloaded export without printing cookie values:

```bash
bash scripts/install_instagram_cookie_export.sh ~/Downloads/cookies.txt
```

4. Add this to `.env`:

```bash
INSTAGRAM_COOKIES_FILE=/run/secrets/instagram-cookies.txt
```

5. Rebuild and restart the worker:

```bash
docker compose up -d --build worker
```

The `secrets/` contents are ignored by Git and mounted read-only into the worker. Refresh the exported cookies whenever the Instagram session expires. Use a dedicated low-privilege account and only download content you are authorised to access.

Direct extraction with `gallery-dl --cookies-from-browser` is intentionally not part of the supported refresh procedure because it reads the browser profile's session store. The supported boundary is: the account owner performs the browser's current-site export action, then the installer validates and stores that export and the deployment script securely syncs it to Lightsail.

## Optional: Local Telegram Bot API

The default Telegram Bot API is safest for small files, so the app defaults to `MAX_FILE_MB=49`.
To send larger files, run a local Telegram Bot API server and point the bot at it.

1. Get `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from `https://my.telegram.org`.
2. Add these values to `.env`:

```bash
COMPOSE_PROFILES=local-api
TELEGRAM_API_ID=your_api_id
TELEGRAM_API_HASH=your_api_hash
TELEGRAM_API_BASE_URL=http://telegram-bot-api:8081
TELEGRAM_API_IS_LOCAL=true
MAX_FILE_MB=500
```

3. Before the first switch from `https://api.telegram.org`, run:

```bash
docker compose run --rm bot python scripts/telegram_logout.py
```

4. Restart:

```bash
docker compose up -d --build
```

Start with `MAX_FILE_MB=250` or `500`, not `2000`, until server load and abuse controls are proven stable.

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
- The worker downloads videos via `yt-dlp` and photo/story media via `gallery-dl`, enforces duration, file-size, and batch limits, uploads with Telegram retry/fallback handling, records success/failure, and removes temporary files.
- Per-user active job caps and failure-based cooldowns reduce queue spam and repeated bad-link abuse.
- Stale queued/processing jobs are expired automatically so old worker or queue failures do not block users forever.

## Known Limitations

- Standard Telegram Bot API uploads are treated as limited to 50 MB, so the default app limit is 49 MB.
- Local Telegram Bot API mode can raise this limit, but uses more server disk, CPU, memory, and bandwidth.
- Large playlists, browser automation, S3 storage, and paid plans are intentionally out of scope for the MVP.
- Stories and carousel posts are capped by `MAX_MEDIA_ITEMS` to prevent surprise multi-file bursts.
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
