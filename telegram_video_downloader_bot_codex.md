# Telegram Video Downloader Bot — Codex Build Brief

## Goal

Build a production-ready Telegram bot that accepts YouTube, Instagram, and TikTok links, downloads the video, and sends it back to the user through Telegram.

The project must use:

- Python 3.11+
- aiogram 3.x
- yt-dlp
- FFmpeg
- PostgreSQL from the beginning
- Docker and Docker Compose from the beginning
- SQLAlchemy 2.x async ORM
- Alembic migrations
- Redis-backed task queue preferred for download jobs

The bot must be designed as a clean MVP that can later support paid limits, subscriptions, user quotas, admin controls, and external file storage.

---

## Important Compliance Positioning

The bot must include clear messaging that it is only for:

- content owned by the user;
- public-domain content;
- Creative Commons content;
- content the user is otherwise authorised to download.

Do not position the product as a piracy tool or a general copyright bypass service.

The bot should reject unsupported domains and should not include instructions or features specifically designed to bypass DRM, paid content, private content, or platform access controls.

---

## Core MVP Scope

### User Flow

1. User starts the bot with `/start`.
2. Bot explains acceptable use and supported platforms.
3. User sends a YouTube, Instagram, TikTok, or short-link URL.
4. Bot validates the URL.
5. Bot creates a download job in PostgreSQL.
6. Bot places the job in a queue.
7. Worker downloads the video using yt-dlp.
8. Bot sends progress/status messages.
9. Bot sends the downloaded file back to the user if it is within Telegram upload limits.
10. Bot deletes temporary local files after sending.
11. Download history and errors are stored in PostgreSQL.

### Supported Platforms

Allow only these domains in the MVP:

- youtube.com
- youtu.be
- instagram.com
- tiktok.com
- vm.tiktok.com

The domain allowlist must be configurable.

---

## Non-Goals for MVP

Do not implement these in the first version unless the rest of the MVP is complete:

- playlists;
- private Instagram downloads;
- user-uploaded cookies;
- paid subscriptions;
- admin dashboard;
- external S3 storage;
- large-file delivery through external links;
- watermark removal claims;
- browser automation scraping;
- multi-language interface.

---

## Technical Architecture

Use the following services in Docker Compose:

```text
telegram-bot
worker
postgres
redis
```

### telegram-bot

Responsibilities:

- handles Telegram updates;
- validates user input;
- creates users in DB;
- creates download jobs;
- sends messages to users;
- sends completed files when worker finishes;
- handles admin commands.

### worker

Responsibilities:

- consumes queued download jobs;
- downloads videos with yt-dlp;
- enforces duration and file-size limits;
- updates job status in PostgreSQL;
- stores temp file path or failure reason;
- triggers/send result through bot token or marks job ready for bot.

For MVP simplicity, the worker may send the file directly through Telegram using the bot token after the file is ready.

### postgres

Stores:

- users;
- download jobs;
- per-user usage counters;
- admin logs/errors.

### redis

Used for background job queue.

Preferred options:

- arq, because it works well with asyncio;
- or RQ/Celery if simpler for the generated implementation.

Use arq if possible.

---

## Suggested Project Structure

```text
telegram-video-downloader-bot/
  app/
    __init__.py
    main.py
    config.py
    logging_config.py

    bot/
      __init__.py
      router.py
      handlers.py
      keyboards.py
      messages.py

    db/
      __init__.py
      base.py
      session.py
      models.py
      repositories.py

    services/
      __init__.py
      url_validator.py
      downloader.py
      telegram_sender.py
      quota.py
      cleanup.py

    worker/
      __init__.py
      main.py
      jobs.py

  alembic/
    versions/
  alembic.ini

  tests/
    test_url_validator.py
    test_quota.py

  .env.example
  .gitignore
  Dockerfile
  docker-compose.yml
  requirements.txt
  README.md
```

---

## Environment Variables

Create `.env.example` with:

```env
BOT_TOKEN=replace_me
ADMIN_CHAT_ID=

POSTGRES_DB=video_bot
POSTGRES_USER=video_bot
POSTGRES_PASSWORD=video_bot_password
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
DATABASE_URL=postgresql+asyncpg://video_bot:video_bot_password@postgres:5432/video_bot

REDIS_URL=redis://redis:6379/0

MAX_FILE_MB=49
MAX_DURATION_SECONDS=600
DAILY_FREE_DOWNLOAD_LIMIT=10
SUPPORTED_DOMAINS=youtube.com,youtu.be,instagram.com,tiktok.com,vm.tiktok.com

DOWNLOAD_DIR=/tmp/video_bot_downloads
LOG_LEVEL=INFO
```

---

## PostgreSQL Schema

Use SQLAlchemy async models and Alembic migrations.

### users table

Fields:

```text
id UUID primary key
telegram_id BIGINT unique not null
username TEXT nullable
first_name TEXT nullable
last_name TEXT nullable
language_code TEXT nullable
is_admin BOOLEAN default false
is_blocked BOOLEAN default false
created_at TIMESTAMPTZ default now
updated_at TIMESTAMPTZ default now
last_seen_at TIMESTAMPTZ nullable
```

### download_jobs table

Fields:

```text
id UUID primary key
user_id UUID foreign key users.id
telegram_chat_id BIGINT not null
telegram_message_id BIGINT nullable
source_url TEXT not null
source_domain TEXT not null
status TEXT not null
requested_format TEXT default 'video'
quality TEXT nullable
file_path TEXT nullable
file_name TEXT nullable
file_size_bytes BIGINT nullable
duration_seconds INTEGER nullable
title TEXT nullable
error_message TEXT nullable
created_at TIMESTAMPTZ default now
started_at TIMESTAMPTZ nullable
completed_at TIMESTAMPTZ nullable
failed_at TIMESTAMPTZ nullable
```

Allowed job statuses:

```text
queued
processing
completed
failed
too_large
unsupported
expired
```

### usage_events table

Fields:

```text
id UUID primary key
user_id UUID foreign key users.id
event_type TEXT not null
created_at TIMESTAMPTZ default now
metadata JSONB nullable
```

Example event types:

```text
download_requested
download_completed
download_failed
quota_exceeded
unsupported_domain
```

### admin_logs table

Fields:

```text
id UUID primary key
level TEXT not null
message TEXT not null
context JSONB nullable
created_at TIMESTAMPTZ default now
```

---

## Bot Commands

Implement these commands:

### Public Commands

```text
/start
/help
/limits
```

### Admin Commands

Only available to admin Telegram IDs.

```text
/stats
/user <telegram_id>
/block <telegram_id>
/unblock <telegram_id>
```

Admin IDs can be seeded from `ADMIN_CHAT_ID` or configured manually in DB.

---

## User-Facing Messages

### /start message

```text
Send me a YouTube, Instagram, or TikTok link and I will try to download the video.

Use this bot only for content you own or are authorised to download.

Limits:
- Max video length: 10 minutes
- Max file size: 49 MB
- Free downloads per day: 10
```

### Unsupported URL

```text
This link is not supported yet. Please send a YouTube, Instagram, or TikTok link.
```

### Quota Exceeded

```text
You have reached your daily free download limit. Please try again tomorrow.
```

### Job Queued

```text
Your video is queued. I will process it now.
```

### Downloading

```text
Downloading your video...
```

### Uploading

```text
Uploading to Telegram...
```

### Too Large

```text
The video is too large for this bot version. Please try a shorter video or lower quality version.
```

### Failure

```text
I could not download this video. It may be private, restricted, too large, or temporarily unsupported.
```

---

## URL Validation Requirements

Create a dedicated `url_validator.py` service.

It must:

- extract the first URL from a message;
- require `http` or `https`;
- normalize `www.`;
- validate against allowed domains;
- reject unsupported domains;
- return clean structured result.

Example return object:

```python
@dataclass
class UrlValidationResult:
    is_valid: bool
    url: str | None
    domain: str | None
    reason: str | None
```

Add unit tests for this service.

---

## yt-dlp Download Requirements

Create `services/downloader.py`.

Use yt-dlp with FFmpeg.

Default format:

```text
bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[ext=mp4]/best
```

Required options:

```python
{
    "noplaylist": True,
    "merge_output_format": "mp4",
    "quiet": True,
    "no_warnings": True,
    "max_filesize": MAX_FILE_MB * 1024 * 1024,
}
```

Also enforce:

- max duration before downloading when metadata is available;
- max file size after download;
- temp folder per job;
- sanitized filenames;
- cleanup after sending or after failure.

The downloader should return:

```python
@dataclass
class DownloadResult:
    success: bool
    file_path: str | None
    file_name: str | None
    file_size_bytes: int | None
    duration_seconds: int | None
    title: str | None
    error_message: str | None
    status: str
```

---

## Queue Requirements

Use Redis-backed background jobs.

Preferred implementation:

- arq worker;
- Redis URL from environment;
- job function receives `download_job_id`;
- worker loads job from PostgreSQL;
- worker updates status to `processing`;
- worker downloads video;
- worker sends file to Telegram;
- worker updates status to `completed` or `failed`;
- worker records usage event.

If arq is too complex, use Celery with Redis broker, but keep the code clean.

---

## Telegram Sending Requirements

Create `services/telegram_sender.py`.

It must:

- send status updates;
- send video using `FSInputFile`;
- fall back to `answer_document` or `send_document` if video sending fails;
- send friendly error messages;
- notify admin on repeated failures or unexpected exceptions.

Telegram upload file-size limit for normal Bot API should be treated as 50 MB. Set default app limit to 49 MB to leave margin.

---

## Quota Requirements

Create `services/quota.py`.

Rules:

- blocked users cannot use the bot;
- free users have `DAILY_FREE_DOWNLOAD_LIMIT` downloads per UTC day;
- quota counts completed and requested downloads, not only successful downloads;
- admin users have no limit.

Implement using `usage_events`.

---

## Admin Stats

`/stats` should show:

```text
Users: X
Downloads today: X
Completed today: X
Failed today: X
Queued now: X
Processing now: X
```

`/user <telegram_id>` should show:

```text
Telegram ID
Username
Blocked status
Admin status
Created at
Last seen
Downloads today
Total downloads
Last 5 job statuses
```

---

## Docker Requirements

Create a single `Dockerfile` suitable for both bot and worker.

Example requirements:

- base image: `python:3.11-slim`;
- install FFmpeg;
- install Python requirements;
- copy app;
- command overridden by Docker Compose.

### docker-compose.yml

Must include:

```yaml
services:
  bot:
    build: .
    command: python -m app.main
    env_file: .env
    depends_on:
      - postgres
      - redis
    volumes:
      - downloads:/tmp/video_bot_downloads
    restart: unless-stopped

  worker:
    build: .
    command: python -m app.worker.main
    env_file: .env
    depends_on:
      - postgres
      - redis
    volumes:
      - downloads:/tmp/video_bot_downloads
    restart: unless-stopped

  postgres:
    image: postgres:16
    env_file: .env
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    restart: unless-stopped

volumes:
  postgres_data:
  downloads:
```

Add a note in README that exposing Postgres and Redis ports is for local development only and should be removed or firewalled in production.

---

## Alembic Requirements

Include Alembic setup.

Commands in README:

```bash
docker compose run --rm bot alembic revision --autogenerate -m "initial schema"
docker compose run --rm bot alembic upgrade head
```

For the generated project, create the initial migration so that the user can simply run:

```bash
docker compose run --rm bot alembic upgrade head
```

---

## README Requirements

The README must include:

1. What the bot does.
2. Acceptable use warning.
3. Requirements.
4. How to create Telegram bot with BotFather.
5. How to configure `.env`.
6. How to start locally with Docker Compose.
7. How to run migrations.
8. How to view logs.
9. How to stop services.
10. How to run tests.
11. Known limitations.
12. Future improvements.

Commands:

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f bot
docker compose logs -f worker
docker compose run --rm bot alembic upgrade head
docker compose down
pytest
```

---

## Testing Requirements

Add pytest tests for:

- valid YouTube URL;
- valid youtu.be URL;
- valid Instagram URL;
- valid TikTok URL;
- invalid unsupported domain;
- text with no URL;
- quota allowed;
- quota exceeded.

Tests should be runnable with:

```bash
pytest
```

---

## Logging Requirements

Use structured logging where practical.

Log:

- user ID;
- job ID;
- source domain;
- status transitions;
- download errors;
- Telegram upload errors.

Do not log bot token or sensitive environment variables.

---

## Security Requirements

- Never commit `.env`.
- Add `.env` to `.gitignore`.
- Do not log `BOT_TOKEN`.
- Reject unsupported domains.
- Enforce download limits.
- Use temp directories for downloads.
- Clean files after sending.
- Add basic per-user quota.
- Add admin block/unblock.

---

## Acceptance Criteria

The build is complete when:

1. `docker compose up -d --build` starts bot, worker, Postgres, and Redis.
2. Alembic migration creates all tables.
3. `/start` works in Telegram.
4. Sending a supported video URL creates a DB job.
5. Worker processes the job.
6. Bot sends the video back if it is under 49 MB.
7. Unsupported domains are rejected.
8. Daily quota is enforced.
9. Failed downloads are recorded in DB.
10. Temporary files are deleted after completion/failure.
11. `/stats` works for admin.
12. Tests pass.

---

## Future Improvements

Add these only after MVP works:

- quality selection buttons: 480p, 720p, audio MP3;
- paid plans and higher quotas;
- S3-compatible storage for large files;
- signed temporary download links;
- web admin dashboard;
- multilingual UI;
- webhook mode;
- local Telegram Bot API server for larger file support;
- advanced abuse detection;
- Prometheus/Grafana monitoring.

---

## Build Instructions for Codex

Implement the full project according to this brief.

Prioritize correctness and clean architecture over unnecessary complexity.

Use async Python where appropriate.

Do not skip PostgreSQL, Docker, Redis, or migrations.

Do not hardcode secrets.

Do not implement features outside MVP until all acceptance criteria are complete.
