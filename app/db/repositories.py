import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DownloadJob, JobStatus, UsageEvent, User


def utc_day_start() -> datetime:
    return datetime.combine(datetime.now(UTC).date(), time.min, tzinfo=UTC)


async def get_or_create_user(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    language_code: str | None,
    admin_ids: set[int],
) -> User:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            language_code=language_code,
            is_admin=telegram_id in admin_ids,
            last_seen_at=datetime.now(UTC),
        )
        session.add(user)
    else:
        user.username = username
        user.first_name = first_name
        user.last_name = last_name
        user.language_code = language_code
        user.last_seen_at = datetime.now(UTC)
        if telegram_id in admin_ids:
            user.is_admin = True
    await session.flush()
    return user


async def get_user_by_telegram_id(session: AsyncSession, telegram_id: int) -> User | None:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def set_user_blocked(session: AsyncSession, telegram_id: int, is_blocked: bool) -> bool:
    result = await session.execute(update(User).where(User.telegram_id == telegram_id).values(is_blocked=is_blocked))
    return result.rowcount > 0


async def create_download_job(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    telegram_chat_id: int,
    telegram_message_id: int | None,
    source_url: str,
    source_domain: str,
) -> DownloadJob:
    job = DownloadJob(
        user_id=user_id,
        telegram_chat_id=telegram_chat_id,
        telegram_message_id=telegram_message_id,
        source_url=source_url,
        source_domain=source_domain,
        status=JobStatus.QUEUED.value,
    )
    session.add(job)
    await session.flush()
    return job


async def get_download_job(session: AsyncSession, job_id: str | uuid.UUID) -> DownloadJob | None:
    result = await session.execute(select(DownloadJob).where(DownloadJob.id == uuid.UUID(str(job_id))))
    return result.scalar_one_or_none()


async def add_usage_event(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    event_type: str,
    metadata: dict | None = None,
) -> UsageEvent:
    event = UsageEvent(user_id=user_id, event_type=event_type, event_metadata=metadata)
    session.add(event)
    await session.flush()
    return event


async def count_usage_today(session: AsyncSession, user_id: uuid.UUID, event_types: list[str]) -> int:
    result = await session.execute(
        select(func.count(UsageEvent.id)).where(
            UsageEvent.user_id == user_id,
            UsageEvent.event_type.in_(event_types),
            UsageEvent.created_at >= utc_day_start(),
        )
    )
    return int(result.scalar_one())


async def count_active_jobs_for_user(session: AsyncSession, user_id: uuid.UUID) -> int:
    result = await session.execute(
        select(func.count(DownloadJob.id)).where(
            DownloadJob.user_id == user_id,
            DownloadJob.status.in_([JobStatus.QUEUED.value, JobStatus.PROCESSING.value]),
        )
    )
    return int(result.scalar_one())


async def count_failures_since(session: AsyncSession, user_id: uuid.UUID, since: datetime) -> int:
    result = await session.execute(
        select(func.count(UsageEvent.id)).where(
            UsageEvent.user_id == user_id,
            UsageEvent.event_type == "download_failed",
            UsageEvent.created_at >= since,
        )
    )
    return int(result.scalar_one())


async def count_recent_failures(session: AsyncSession, user_id: uuid.UUID, window_minutes: int) -> int:
    return await count_failures_since(session, user_id, datetime.now(UTC) - timedelta(minutes=window_minutes))


async def count_rows(session: AsyncSession, statement: Select) -> int:
    result = await session.execute(statement)
    return int(result.scalar_one())


async def admin_stats(session: AsyncSession) -> dict[str, int]:
    today = utc_day_start()
    values = {}
    values["users"] = await count_rows(session, select(func.count(User.id)))
    values["downloads_today"] = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == "download_requested", UsageEvent.created_at >= today
        ),
    )
    values["completed_today"] = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == "download_completed", UsageEvent.created_at >= today
        ),
    )
    values["failed_today"] = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(UsageEvent.event_type == "download_failed", UsageEvent.created_at >= today),
    )
    values["queued_now"] = await count_rows(
        session, select(func.count(DownloadJob.id)).where(DownloadJob.status == JobStatus.QUEUED.value)
    )
    values["processing_now"] = await count_rows(
        session, select(func.count(DownloadJob.id)).where(DownloadJob.status == JobStatus.PROCESSING.value)
    )
    return values


async def recent_jobs_for_user(session: AsyncSession, user_id: uuid.UUID, limit: int = 5) -> list[DownloadJob]:
    result = await session.execute(
        select(DownloadJob).where(DownloadJob.user_id == user_id).order_by(DownloadJob.created_at.desc()).limit(limit)
    )
    return list(result.scalars())


async def list_recent_users(session: AsyncSession, limit: int = 10) -> list[User]:
    result = await session.execute(
        select(User)
        .order_by(User.last_seen_at.desc().nullslast(), User.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars())


async def list_recent_jobs(session: AsyncSession, limit: int = 10) -> list[dict]:
    result = await session.execute(
        select(
            DownloadJob.created_at.label("created_at"),
            DownloadJob.status.label("status"),
            DownloadJob.source_domain.label("source_domain"),
            DownloadJob.title.label("title"),
            DownloadJob.error_message.label("error_message"),
            User.telegram_id.label("telegram_id"),
            User.username.label("username"),
        )
        .join(User, User.id == DownloadJob.user_id)
        .order_by(DownloadJob.created_at.desc())
        .limit(limit)
    )
    return [dict(row) for row in result.mappings()]


async def top_users_by_download_requests(session: AsyncSession, *, days: int = 7, limit: int = 10) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    result = await session.execute(
        select(
            User.telegram_id.label("telegram_id"),
            User.username.label("username"),
            User.first_name.label("first_name"),
            func.count(UsageEvent.id).label("requests"),
        )
        .join(UsageEvent, UsageEvent.user_id == User.id)
        .where(UsageEvent.event_type == "download_requested", UsageEvent.created_at >= since)
        .group_by(User.id)
        .order_by(func.count(UsageEvent.id).desc())
        .limit(limit)
    )
    return [dict(row) for row in result.mappings()]


async def usage_event_counts_since(session: AsyncSession, *, hours: int = 24) -> list[dict]:
    since = datetime.now(UTC) - timedelta(hours=hours)
    result = await session.execute(
        select(UsageEvent.event_type.label("event_type"), func.count(UsageEvent.id).label("count"))
        .where(UsageEvent.created_at >= since)
        .group_by(UsageEvent.event_type)
        .order_by(func.count(UsageEvent.id).desc())
    )
    return [dict(row) for row in result.mappings()]
