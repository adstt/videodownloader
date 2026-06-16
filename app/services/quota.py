from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import UsageEventType, User
from app.db.repositories import count_usage_today


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    reason: str | None = None
    used_today: int = 0
    limit: int | None = None


def decide_quota(*, is_blocked: bool, is_admin: bool, used_today: int, daily_limit: int) -> QuotaDecision:
    if is_blocked:
        return QuotaDecision(False, "blocked", used_today, daily_limit)
    if is_admin:
        return QuotaDecision(True, None, used_today, None)
    if used_today >= daily_limit:
        return QuotaDecision(False, "quota_exceeded", used_today, daily_limit)
    return QuotaDecision(True, None, used_today, daily_limit)


async def check_user_quota(session: AsyncSession, user: User, settings: Settings) -> QuotaDecision:
    used_today = await count_usage_today(
        session,
        user.id,
        [UsageEventType.DOWNLOAD_REQUESTED.value, UsageEventType.DOWNLOAD_COMPLETED.value],
    )
    return decide_quota(
        is_blocked=user.is_blocked,
        is_admin=user.is_admin,
        used_today=used_today,
        daily_limit=settings.daily_free_download_limit,
    )
