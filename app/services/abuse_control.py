from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import User
from app.db.repositories import count_active_jobs_for_user, count_recent_failures


@dataclass(frozen=True)
class AbuseDecision:
    allowed: bool
    reason: str | None = None
    active_jobs: int = 0
    max_active_jobs: int | None = None
    recent_failures: int = 0
    failure_threshold: int | None = None
    cooldown_minutes: int | None = None


def decide_abuse_controls(
    *,
    is_admin: bool,
    active_jobs: int,
    max_active_jobs: int,
    recent_failures: int,
    failure_threshold: int,
    cooldown_minutes: int,
) -> AbuseDecision:
    if is_admin:
        return AbuseDecision(True, active_jobs=active_jobs, recent_failures=recent_failures)
    if active_jobs >= max_active_jobs:
        return AbuseDecision(
            False,
            "queue_limit_reached",
            active_jobs=active_jobs,
            max_active_jobs=max_active_jobs,
            recent_failures=recent_failures,
            failure_threshold=failure_threshold,
            cooldown_minutes=cooldown_minutes,
        )
    if recent_failures >= failure_threshold:
        return AbuseDecision(
            False,
            "failure_cooldown",
            active_jobs=active_jobs,
            max_active_jobs=max_active_jobs,
            recent_failures=recent_failures,
            failure_threshold=failure_threshold,
            cooldown_minutes=cooldown_minutes,
        )
    return AbuseDecision(
        True,
        active_jobs=active_jobs,
        max_active_jobs=max_active_jobs,
        recent_failures=recent_failures,
        failure_threshold=failure_threshold,
        cooldown_minutes=cooldown_minutes,
    )


async def check_abuse_controls(session: AsyncSession, user: User, settings: Settings) -> AbuseDecision:
    active_jobs = await count_active_jobs_for_user(session, user.id)
    recent_failures = await count_recent_failures(session, user.id, settings.failure_cooldown_window_minutes)
    return decide_abuse_controls(
        is_admin=user.is_admin,
        active_jobs=active_jobs,
        max_active_jobs=settings.max_active_jobs_per_user,
        recent_failures=recent_failures,
        failure_threshold=settings.failure_cooldown_threshold,
        cooldown_minutes=settings.failure_cooldown_minutes,
    )
