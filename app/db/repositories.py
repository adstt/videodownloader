import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import Select, and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DownloadJob, JobStatus, UsageEvent, UsageEventType, User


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


async def get_recent_failed_job_for_url(session: AsyncSession, source_url: str, *, since: datetime) -> DownloadJob | None:
    result = await session.execute(
        select(DownloadJob)
        .where(
            DownloadJob.source_url == source_url,
            DownloadJob.created_at >= since,
            DownloadJob.status.in_([JobStatus.FAILED.value, JobStatus.TOO_LARGE.value]),
        )
        .order_by(DownloadJob.created_at.desc())
        .limit(1)
    )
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


async def expire_stale_active_jobs(session: AsyncSession, *, older_than: datetime) -> int:
    result = await session.execute(
        update(DownloadJob)
        .where(
            DownloadJob.status.in_([JobStatus.QUEUED.value, JobStatus.PROCESSING.value]),
            DownloadJob.created_at < older_than,
        )
        .values(
            status=JobStatus.EXPIRED.value,
            failed_at=datetime.now(UTC),
            error_message="expired_stale_active_job",
        )
    )
    return result.rowcount or 0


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


async def admin_report_summary(session: AsyncSession, *, days: int = 7) -> dict:
    since = datetime.now(UTC) - timedelta(days=days)
    user_window_days = 30
    user_since = datetime.now(UTC) - timedelta(days=user_window_days)
    total_users = await count_rows(session, select(func.count(User.id)))
    active_users = await count_rows(
        session,
        select(func.count(User.id)).where(User.last_seen_at >= user_since),
    )
    access_counts = (
        select(
            UsageEvent.user_id.label("user_id"),
            func.count(UsageEvent.id).label("event_count"),
            func.count(UsageEvent.id)
            .filter(UsageEvent.event_type == UsageEventType.BOT_ACCESSED.value)
            .label("access_count"),
        )
        .where(UsageEvent.created_at >= user_since)
        .group_by(UsageEvent.user_id)
        .subquery()
    )
    frequent_users = await count_rows(
        session,
        select(func.count())
        .select_from(access_counts)
        .where(
            or_(
                access_counts.c.access_count > 1,
                and_(access_counts.c.access_count == 0, access_counts.c.event_count > 1),
            )
        ),
    )
    requests = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.DOWNLOAD_REQUESTED.value,
            UsageEvent.created_at >= since,
        ),
    )
    completed = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.DOWNLOAD_COMPLETED.value,
            UsageEvent.created_at >= since,
        ),
    )
    failed = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.DOWNLOAD_FAILED.value,
            UsageEvent.created_at >= since,
        ),
    )
    feedback = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.FEEDBACK_SUBMITTED.value,
            UsageEvent.created_at >= since,
        ),
    )
    queue_limits = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.QUEUE_LIMIT_REACHED.value,
            UsageEvent.created_at >= since,
        ),
    )
    failure_cooldowns = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.FAILURE_COOLDOWN.value,
            UsageEvent.created_at >= since,
        ),
    )
    quota_exceeded = await count_rows(
        session,
        select(func.count(UsageEvent.id)).where(
            UsageEvent.event_type == UsageEventType.QUOTA_EXCEEDED.value,
            UsageEvent.created_at >= since,
        ),
    )
    return {
        "days": days,
        "user_window_days": user_window_days,
        "total_users": total_users,
        "active_users": active_users,
        "frequent_users": frequent_users,
        "requests": requests,
        "completed": completed,
        "failed": failed,
        "feedback": feedback,
        "queue_limits": queue_limits,
        "failure_cooldowns": failure_cooldowns,
        "quota_exceeded": quota_exceeded,
    }


async def recent_jobs_for_user(session: AsyncSession, user_id: uuid.UUID, limit: int = 5) -> list[DownloadJob]:
    result = await session.execute(
        select(DownloadJob).where(DownloadJob.user_id == user_id).order_by(DownloadJob.created_at.desc()).limit(limit)
    )
    return list(result.scalars())


async def user_usage_summary(session: AsyncSession, user_id: uuid.UUID, *, days: int = 30) -> dict[str, int]:
    since = datetime.now(UTC) - timedelta(days=days)
    result = await session.execute(
        select(
            func.count(DownloadJob.id).label("requests"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.COMPLETED.value).label("completed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.FAILED.value).label("failed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.TOO_LARGE.value).label("too_large"),
            func.count(DownloadJob.id).filter(DownloadJob.status.in_([JobStatus.QUEUED.value, JobStatus.PROCESSING.value])).label("active"),
        ).where(DownloadJob.user_id == user_id, DownloadJob.created_at >= since)
    )
    row = result.mappings().one()
    return {key: int(row[key] or 0) for key in ["requests", "completed", "failed", "too_large", "active"]}


async def list_recent_users(session: AsyncSession, limit: int = 10) -> list[User]:
    result = await session.execute(
        select(User)
        .order_by(User.last_seen_at.desc().nullslast(), User.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars())


async def user_activity_report(session: AsyncSession, *, days: int = 30, limit: int = 20) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    result = await session.execute(
        select(
            User.telegram_id.label("telegram_id"),
            User.username.label("username"),
            User.first_name.label("first_name"),
            User.is_blocked.label("is_blocked"),
            User.is_admin.label("is_admin"),
            User.last_seen_at.label("last_seen_at"),
            func.count(DownloadJob.id).label("requests"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.COMPLETED.value).label("completed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.FAILED.value).label("failed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.TOO_LARGE.value).label("too_large"),
            func.max(DownloadJob.created_at).label("last_request_at"),
        )
        .outerjoin(DownloadJob, (DownloadJob.user_id == User.id) & (DownloadJob.created_at >= since))
        .group_by(User.id)
        .order_by(func.count(DownloadJob.id).desc(), User.last_seen_at.desc().nullslast())
        .limit(limit)
    )
    return [dict(row) for row in result.mappings()]


async def all_users_usage_report(session: AsyncSession) -> list[dict]:
    job_stats = (
        select(
            DownloadJob.user_id.label("user_id"),
            func.count(DownloadJob.id).label("requests"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.COMPLETED.value).label("completed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.FAILED.value).label("failed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.TOO_LARGE.value).label("too_large"),
            func.max(DownloadJob.created_at).label("last_request_at"),
        )
        .group_by(DownloadJob.user_id)
        .subquery()
    )
    event_stats = (
        select(
            UsageEvent.user_id.label("user_id"),
            func.count(UsageEvent.id).label("event_count"),
            func.count(UsageEvent.id).filter(UsageEvent.event_type == UsageEventType.BOT_ACCESSED.value).label("access_count"),
            func.max(UsageEvent.created_at).label("last_access_at"),
        )
        .group_by(UsageEvent.user_id)
        .subquery()
    )
    usage_count = case(
        (func.coalesce(event_stats.c.access_count, 0) > 0, event_stats.c.access_count),
        else_=func.coalesce(event_stats.c.event_count, 0),
    )
    result = await session.execute(
        select(
            User.telegram_id.label("telegram_id"),
            User.username.label("username"),
            User.first_name.label("first_name"),
            User.is_blocked.label("is_blocked"),
            User.is_admin.label("is_admin"),
            User.created_at.label("created_at"),
            User.last_seen_at.label("last_seen_at"),
            usage_count.label("uses"),
            func.coalesce(event_stats.c.event_count, 0).label("events"),
            func.coalesce(job_stats.c.requests, 0).label("requests"),
            func.coalesce(job_stats.c.completed, 0).label("completed"),
            func.coalesce(job_stats.c.failed, 0).label("failed"),
            func.coalesce(job_stats.c.too_large, 0).label("too_large"),
            job_stats.c.last_request_at.label("last_request_at"),
            event_stats.c.last_access_at.label("last_access_at"),
        )
        .outerjoin(job_stats, job_stats.c.user_id == User.id)
        .outerjoin(event_stats, event_stats.c.user_id == User.id)
        .order_by(usage_count.desc(), func.coalesce(job_stats.c.requests, 0).desc(), User.last_seen_at.desc().nullslast())
    )
    return [dict(row) for row in result.mappings()]


async def problem_users_report(session: AsyncSession, *, days: int = 30, limit: int = 20) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    result = await session.execute(
        select(
            User.telegram_id.label("telegram_id"),
            User.username.label("username"),
            User.first_name.label("first_name"),
            User.is_blocked.label("is_blocked"),
            func.count(DownloadJob.id).label("requests"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.COMPLETED.value).label("completed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.FAILED.value).label("failed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.TOO_LARGE.value).label("too_large"),
            func.max(DownloadJob.failed_at).label("last_failed_at"),
            func.max(DownloadJob.error_message).label("last_error"),
        )
        .join(DownloadJob, DownloadJob.user_id == User.id)
        .where(
            DownloadJob.created_at >= since,
            DownloadJob.status.in_([JobStatus.FAILED.value, JobStatus.TOO_LARGE.value, JobStatus.EXPIRED.value]),
        )
        .group_by(User.id)
        .order_by(
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.FAILED.value).desc(),
            func.max(DownloadJob.failed_at).desc().nullslast(),
        )
        .limit(limit)
    )
    return [dict(row) for row in result.mappings()]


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


async def domain_report(session: AsyncSession, *, days: int = 30, limit: int = 10) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    result = await session.execute(
        select(
            DownloadJob.source_domain.label("source_domain"),
            func.count(DownloadJob.id).label("requests"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.COMPLETED.value).label("completed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.FAILED.value).label("failed"),
            func.count(DownloadJob.id).filter(DownloadJob.status == JobStatus.TOO_LARGE.value).label("too_large"),
        )
        .where(DownloadJob.created_at >= since)
        .group_by(DownloadJob.source_domain)
        .order_by(func.count(DownloadJob.id).desc())
        .limit(limit)
    )
    return [dict(row) for row in result.mappings()]


async def failure_reason_report(session: AsyncSession, *, days: int = 30, limit: int = 15) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    reason = UsageEvent.event_metadata["reason"].as_string()
    status = UsageEvent.event_metadata["status"].as_string()
    result = await session.execute(
        select(
            func.coalesce(reason, "unknown").label("reason"),
            func.coalesce(status, "failed").label("status"),
            func.count(UsageEvent.id).label("count"),
        )
        .where(
            UsageEvent.created_at >= since,
            UsageEvent.event_type == UsageEventType.DOWNLOAD_FAILED.value,
        )
        .group_by(reason, status)
        .order_by(func.count(UsageEvent.id).desc())
        .limit(limit)
    )
    return [dict(row) for row in result.mappings()]
