import logging
import asyncio
from datetime import UTC, datetime, timedelta

from aiogram import F
from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message
from arq import create_pool

from app.bot.keyboards import (
    ADMIN_DOMAINS_BUTTON,
    ADMIN_FAILURES_BUTTON,
    ADMIN_JOBS_BUTTON,
    ADMIN_PROBLEMS_BUTTON,
    ADMIN_REPORT_BUTTON,
    ADMIN_USAGE_BUTTON,
    CANCEL_BUTTON,
    FEEDBACK_BUTTON,
    HELP_BUTTON,
    feedback_keyboard,
    menu_keyboard,
)
from app.bot import messages
from app.config import get_settings
from app.db.models import JobStatus, UsageEventType
from app.db.repositories import (
    add_usage_event,
    admin_stats,
    all_users_usage_report,
    create_download_job,
    domain_report,
    expire_stale_active_jobs,
    failure_reason_report,
    get_download_job,
    get_or_create_user,
    get_recent_failed_job_for_url,
    get_user_by_telegram_id,
    list_recent_jobs,
    list_recent_users,
    problem_users_report,
    recent_jobs_for_user,
    set_user_blocked,
    admin_report_summary,
    top_users_by_download_requests,
    user_usage_summary,
    usage_event_counts_since,
)
from app.db.session import AsyncSessionMaker
from app.redis import redis_settings_from_url
from app.services.abuse_control import check_abuse_controls
from app.services.failure_classifier import classify_download_failure
from app.services.quota import check_user_quota
from app.services.url_validator import validate_url

logger = logging.getLogger(__name__)
router = Router()


async def _enqueue_download_job(settings, job_id: str, progress_message_id: int | None = None) -> None:
    last_error: Exception | None = None
    for attempt in range(1, settings.redis_enqueue_retries + 1):
        redis = None
        try:
            redis = await create_pool(redis_settings_from_url(settings.redis_url))
            await redis.enqueue_job("process_download_job", job_id, progress_message_id)
            return
        except Exception as exc:
            last_error = exc
            logger.warning(
                "redis_enqueue_failed",
                extra={"job_id": job_id, "attempt": attempt, "error": str(exc)},
            )
            if attempt < settings.redis_enqueue_retries:
                await asyncio.sleep(settings.redis_enqueue_retry_delay_seconds * attempt)
        finally:
            if redis is not None:
                await redis.close()
    raise RuntimeError(f"redis_enqueue_failed: {last_error}")


class FeedbackStates(StatesGroup):
    waiting_for_feedback = State()


def _parse_positive_int_arg(text: str | None, *, default: int, minimum: int = 1, maximum: int = 50) -> int:
    parts = (text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        return default
    return max(minimum, min(maximum, int(parts[1])))


def _parse_positive_int_args(
    text: str | None,
    *,
    defaults: tuple[int, ...],
    minimum: int = 1,
    maximums: tuple[int, ...],
) -> tuple[int, ...]:
    values = []
    parts = (text or "").split()[1:]
    for index, default in enumerate(defaults):
        if index < len(parts) and parts[index].isdigit():
            maximum = maximums[index] if index < len(maximums) else maximums[-1]
            values.append(max(minimum, min(maximum, int(parts[index]))))
        else:
            values.append(default)
    return tuple(values)


def _short(value: object, max_length: int = 80) -> str:
    text = str(value or "-").replace("\n", " ")
    if len(text) <= max_length:
        return text
    return text[: max_length - 1] + "…"


def _pct(part: int | None, total: int | None) -> str:
    if not total:
        return "0%"
    return f"{((part or 0) / total) * 100:.0f}%"


def _format_dt(value) -> str:
    if not value:
        return "-"
    text = str(value)
    return text[:16].replace("T", " ")


def _report_windows(text: str | None) -> tuple[int, ...]:
    parts = (text or "").split()
    if parts and parts[0].startswith("/report") and len(parts) > 1 and parts[1].isdigit():
        return (_parse_positive_int_arg(text, default=7, maximum=365),)
    return (7, 30)


def _message_chunks(lines: list[str], *, max_chars: int = 3800) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0
    for line in lines:
        line_length = len(line) + (1 if current else 0)
        if current and current_length + line_length > max_chars:
            chunks.append("\n".join(current))
            current = [line]
            current_length = len(line)
        else:
            current.append(line)
            current_length += line_length
    if current:
        chunks.append("\n".join(current))
    return chunks


def _user_label(*, telegram_id: int, username: str | None = None, first_name: str | None = None) -> str:
    name = f"@{username}" if username else first_name
    return f"{telegram_id}" + (f" ({name})" if name else "")


def _feedback_header(message: Message) -> str:
    sender = message.from_user
    if sender is None:
        return "New feedback from unknown user"
    return "\n".join(
        [
            "New bot feedback",
            f"Telegram ID: {sender.id}",
            f"Username: @{sender.username}" if sender.username else "Username: -",
            f"Name: {' '.join(part for part in [sender.first_name, sender.last_name] if part) or '-'}",
            f"Language: {sender.language_code or '-'}",
        ]
    )


async def ensure_user(message: Message):
    settings = get_settings()
    sender = message.from_user
    if sender is None:
        return None
    async with AsyncSessionMaker() as session:
        user = await get_or_create_user(
            session,
            telegram_id=sender.id,
            username=sender.username,
            first_name=sender.first_name,
            last_name=sender.last_name,
            language_code=sender.language_code,
            admin_ids=settings.admin_ids,
        )
        await add_usage_event(
            session,
            user_id=user.id,
            event_type=UsageEventType.BOT_ACCESSED.value,
            metadata={
                "message_id": getattr(message, "message_id", None),
                "text": _short(getattr(message, "text", None), 80),
            },
        )
        await session.commit()
        return user


@router.message(Command("start"))
async def start(message: Message) -> None:
    user = await ensure_user(message)
    await message.answer(messages.START, reply_markup=menu_keyboard(bool(user and user.is_admin)))


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    user = await ensure_user(message)
    await message.answer(messages.HELP, reply_markup=menu_keyboard(bool(user and user.is_admin)))


@router.message(Command("limits"))
async def limits(message: Message) -> None:
    user = await ensure_user(message)
    await message.answer(messages.format_limits(get_settings()), reply_markup=menu_keyboard(bool(user and user.is_admin)))


@router.message(F.text == HELP_BUTTON)
async def help_button(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = await ensure_user(message)
    await message.answer(messages.HELP, reply_markup=menu_keyboard(bool(user and user.is_admin)))


@router.message(Command("feedback"))
@router.message(F.text == FEEDBACK_BUTTON)
async def feedback_start(message: Message, state: FSMContext) -> None:
    user = await ensure_user(message)
    settings = get_settings()
    if not settings.admin_chat_id:
        await message.answer(messages.FEEDBACK_UNAVAILABLE, reply_markup=menu_keyboard(bool(user and user.is_admin)))
        return
    await state.set_state(FeedbackStates.waiting_for_feedback)
    await message.answer(messages.FEEDBACK_PROMPT, reply_markup=feedback_keyboard())


@router.message(Command("cancel"))
@router.message(F.text == CANCEL_BUTTON)
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = await ensure_user(message)
    await message.answer(messages.FEEDBACK_CANCELLED, reply_markup=menu_keyboard(bool(user and user.is_admin)))


@router.message(FeedbackStates.waiting_for_feedback)
async def feedback_submit(message: Message, state: FSMContext) -> None:
    settings = get_settings()
    user = await ensure_user(message)
    if not settings.admin_chat_id:
        await state.clear()
        await message.answer(messages.FEEDBACK_UNAVAILABLE, reply_markup=menu_keyboard(bool(user and user.is_admin)))
        return

    await message.bot.send_message(settings.admin_chat_id, _feedback_header(message))
    await message.bot.copy_message(
        chat_id=settings.admin_chat_id,
        from_chat_id=message.chat.id,
        message_id=message.message_id,
    )

    if user is not None:
        async with AsyncSessionMaker() as session:
            await add_usage_event(
                session,
                user_id=user.id,
                event_type=UsageEventType.FEEDBACK_SUBMITTED.value,
                metadata={"telegram_message_id": message.message_id},
            )
            await session.commit()

    await state.clear()
    await message.answer(messages.FEEDBACK_SENT, reply_markup=menu_keyboard(bool(user and user.is_admin)))


async def _require_admin(message: Message):
    user = await ensure_user(message)
    if user is None or not user.is_admin:
        await message.answer("Admin command only.")
        return None
    return user


@router.message(Command("stats"))
async def stats(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    async with AsyncSessionMaker() as session:
        values = await admin_stats(session)
    await message.answer(
        "\n".join(
            [
                f"Users: {values['users']}",
                f"Downloads today: {values['downloads_today']}",
                f"Completed today: {values['completed_today']}",
                f"Failed today: {values['failed_today']}",
                f"Queued now: {values['queued_now']}",
                f"Processing now: {values['processing_now']}",
            ]
        )
    )


@router.message(Command("adminhelp"))
async def admin_help(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    await message.answer(
        "\n".join(
            [
                "Admin commands:",
                "/stats - summary counts",
                "/report [days] - executive usage report",
                "/usage [days] [limit] - per-user usage table",
                "/problems [days] [limit] - users with failures",
                "/failures [days] [limit] - failure reason report",
                "/domains [days] - platform success rates",
                "/users [limit] - recent active users",
                "/jobs [limit] - recent download jobs",
                "/top [days] - top users by requests",
                "/events [hours] - usage/abuse event counts",
                "/user <telegram_id> - user details",
                "/block <telegram_id> - block a user",
                "/unblock <telegram_id> - unblock a user",
            ]
        )
    )


@router.message(Command("users"))
async def users(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    limit = _parse_positive_int_arg(message.text, default=10, maximum=25)
    async with AsyncSessionMaker() as session:
        rows = await list_recent_users(session, limit)
    if not rows:
        await message.answer("No users yet.")
        return
    lines = [f"Recent users ({len(rows)}):"]
    for user in rows:
        flags = []
        if user.is_admin:
            flags.append("admin")
        if user.is_blocked:
            flags.append("blocked")
        suffix = f" [{', '.join(flags)}]" if flags else ""
        lines.append(
            f"- {_user_label(telegram_id=user.telegram_id, username=user.username, first_name=user.first_name)}"
            f"{suffix} | seen: {user.last_seen_at or '-'}"
        )
    await message.answer("\n".join(lines))


@router.message(Command("report"))
@router.message(F.text == ADMIN_REPORT_BUTTON)
async def report(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    windows = _report_windows(message.text)
    async with AsyncSessionMaker() as session:
        reports = []
        for days in windows:
            reports.append(
                {
                    "summary": await admin_report_summary(session, days=days),
                    "domains": await domain_report(session, days=days, limit=5),
                    "failures": await failure_reason_report(session, days=days, limit=5),
                    "top_users": await top_users_by_download_requests(session, days=days, limit=5),
                }
            )

    user_summary = reports[-1]["summary"]
    lines = [
        "📊 Bot activity reports",
        (
            f"User base: {user_summary['total_users']} total ever | "
            f"{user_summary['active_users']} active {user_summary['user_window_days']}d | "
            f"{user_summary['frequent_users']} frequent {user_summary['user_window_days']}d"
        ),
    ]
    for index, report_data in enumerate(reports):
        summary = report_data["summary"]
        domains = report_data["domains"]
        failures = report_data["failures"]
        top_users = report_data["top_users"]
        days = summary["days"]
        if index:
            lines.append("")
        lines.extend(
            [
                f"Activity report ({days}d)",
                f"Requests: {summary['requests']} | Completed: {summary['completed']} | Failed: {summary['failed']}",
                f"Success rate: {_pct(summary['completed'], summary['requests'])}",
                (
                    f"Feedback: {summary['feedback']} | Quota: {summary['quota_exceeded']} | "
                    f"Queue limits: {summary['queue_limits']} | Cooldowns: {summary['failure_cooldowns']}"
                ),
                "",
                "Top users:",
            ]
        )
        if top_users:
            for row in top_users:
                lines.append(
                    f"- {_user_label(telegram_id=row['telegram_id'], username=row['username'], first_name=row['first_name'])}: {row['requests']}"
                )
        else:
            lines.append("- none")
        lines.append("")
        lines.append("Platforms:")
        if domains:
            for row in domains:
                lines.append(
                    f"- {row['source_domain']}: {row['requests']} req, {_pct(row['completed'], row['requests'])} ok, {row['failed']} fail"
                )
        else:
            lines.append("- none")
        lines.append("")
        lines.append("Failure reasons:")
        if failures:
            for row in failures:
                lines.append(f"- {row['reason']}: {row['count']}")
        else:
            lines.append("- none")
    await message.answer("\n".join(lines))


@router.message(Command("usage"))
@router.message(F.text == ADMIN_USAGE_BUTTON)
async def usage(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    async with AsyncSessionMaker() as session:
        rows = await all_users_usage_report(session)
    if not rows:
        await message.answer("No users yet.")
        return
    lines = [f"👥 All users ever ({len(rows)}), most frequent first:"]
    for index, row in enumerate(rows, start=1):
        flags = []
        if row["is_admin"]:
            flags.append("admin")
        if row["is_blocked"]:
            flags.append("blocked")
        flag_text = f" [{', '.join(flags)}]" if flags else ""
        lines.append(
            f"{index}. {_user_label(telegram_id=row['telegram_id'], username=row['username'], first_name=row['first_name'])}{flag_text}: "
            f"{row['uses']} uses | {row['requests']} downloads, {row['completed']} ok, {row['failed']} fail, {row['too_large']} large | "
            f"last: {_format_dt(row['last_access_at'] or row['last_request_at'] or row['last_seen_at'])}"
        )
    for chunk in _message_chunks(lines):
        await message.answer(chunk)


@router.message(Command("problems"))
@router.message(F.text == ADMIN_PROBLEMS_BUTTON)
async def problems(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    days, limit = _parse_positive_int_args(message.text, defaults=(30, 15), maximums=(365, 30))
    async with AsyncSessionMaker() as session:
        rows = await problem_users_report(session, days=days, limit=limit)
    if not rows:
        await message.answer(f"No user download problems in the last {days} day(s). Nice little green meadow.")
        return
    lines = [f"⚠️ Users with problems ({days}d):"]
    for row in rows:
        problem_count = (row["failed"] or 0) + (row["too_large"] or 0)
        lines.append(
            f"- {_user_label(telegram_id=row['telegram_id'], username=row['username'], first_name=row['first_name'])}"
            f"{' [blocked]' if row['is_blocked'] else ''}: {problem_count} problems, {row['completed']} ok | "
            f"last: {_format_dt(row['last_failed_at'])} | {_short(row['last_error'], 55)}"
        )
    await message.answer("\n".join(lines))


@router.message(Command("failures"))
@router.message(F.text == ADMIN_FAILURES_BUTTON)
async def failures(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    days, limit = _parse_positive_int_args(message.text, defaults=(30, 15), maximums=(365, 30))
    async with AsyncSessionMaker() as session:
        rows = await failure_reason_report(session, days=days, limit=limit)
    if not rows:
        await message.answer(f"No failures in the last {days} day(s).")
        return
    lines = [f"🧯 Failure reasons ({days}d):"]
    lines.extend(f"- {row['reason']} ({row['status']}): {row['count']}" for row in rows)
    await message.answer("\n".join(lines))


@router.message(Command("domains"))
@router.message(F.text == ADMIN_DOMAINS_BUTTON)
async def domains(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    days = _parse_positive_int_arg(message.text, default=30, maximum=365)
    async with AsyncSessionMaker() as session:
        rows = await domain_report(session, days=days, limit=20)
    if not rows:
        await message.answer(f"No platform usage in the last {days} day(s).")
        return
    lines = [f"🌐 Platform report ({days}d):"]
    for row in rows:
        lines.append(
            f"- {row['source_domain']}: {row['requests']} req | {row['completed']} ok ({_pct(row['completed'], row['requests'])}) | "
            f"{row['failed']} fail | {row['too_large']} large"
        )
    await message.answer("\n".join(lines))


@router.message(Command("jobs"))
@router.message(F.text == ADMIN_JOBS_BUTTON)
async def jobs(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    limit = _parse_positive_int_arg(message.text, default=10, maximum=25)
    async with AsyncSessionMaker() as session:
        rows = await list_recent_jobs(session, limit)
    if not rows:
        await message.answer("No jobs yet.")
        return
    lines = [f"Recent jobs ({len(rows)}):"]
    for row in rows:
        lines.append(
            f"- {row['created_at']} | {_user_label(telegram_id=row['telegram_id'], username=row['username'])} "
            f"| {row['source_domain']} | {row['status']} | {_short(row['title'] or row['error_message'], 70)}"
        )
    await message.answer("\n".join(lines))


@router.message(Command("top"))
async def top_users(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    days = _parse_positive_int_arg(message.text, default=7, maximum=90)
    async with AsyncSessionMaker() as session:
        rows = await top_users_by_download_requests(session, days=days, limit=10)
    if not rows:
        await message.answer(f"No download requests in the last {days} day(s).")
        return
    lines = [f"Top users by requests ({days}d):"]
    for index, row in enumerate(rows, start=1):
        lines.append(
            f"{index}. {_user_label(telegram_id=row['telegram_id'], username=row['username'], first_name=row['first_name'])}: "
            f"{row['requests']}"
        )
    await message.answer("\n".join(lines))


@router.message(Command("events"))
async def events(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    hours = _parse_positive_int_arg(message.text, default=24, maximum=24 * 30)
    async with AsyncSessionMaker() as session:
        rows = await usage_event_counts_since(session, hours=hours)
    if not rows:
        await message.answer(f"No usage events in the last {hours} hour(s).")
        return
    lines = [f"Usage events ({hours}h):"]
    lines.extend(f"- {row['event_type']}: {row['count']}" for row in rows)
    await message.answer("\n".join(lines))


@router.message(Command("user"))
async def user_details(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Usage: /user <telegram_id>")
        return
    telegram_id = int(parts[1])
    async with AsyncSessionMaker() as session:
        user = await get_user_by_telegram_id(session, telegram_id)
        if user is None:
            await message.answer("User not found.")
            return
        used_today = await check_user_quota(session, user, get_settings())
        usage_30d = await user_usage_summary(session, user.id, days=30)
        jobs = await recent_jobs_for_user(session, user.id)
    await message.answer(
        "\n".join(
            [
                f"Telegram ID: {user.telegram_id}",
                f"Username: {user.username or '-'}",
                f"Blocked: {user.is_blocked}",
                f"Admin: {user.is_admin}",
                f"Created at: {user.created_at}",
                f"Last seen: {user.last_seen_at}",
                f"Downloads today: {used_today.used_today}",
                f"30d usage: {usage_30d['requests']} requests, {usage_30d['completed']} completed, {usage_30d['failed']} failed, {usage_30d['too_large']} too large",
                f"Active jobs now: {usage_30d['active']}",
                f"Total recent jobs shown: {len(jobs)}",
                "Last 5 jobs: "
                + (
                    "; ".join(
                        f"{job.status}/{job.source_domain}/{_short(job.title or job.error_message, 35)}" for job in jobs
                    )
                    or "-"
                ),
            ]
        )
    )


@router.message(Command("block"))
async def block_user(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    await _set_block_state(message, True)


@router.message(Command("unblock"))
async def unblock_user(message: Message) -> None:
    if await _require_admin(message) is None:
        return
    await _set_block_state(message, False)


async def _set_block_state(message: Message, is_blocked: bool) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Usage: /block <telegram_id>" if is_blocked else "Usage: /unblock <telegram_id>")
        return
    async with AsyncSessionMaker() as session:
        updated = await set_user_blocked(session, int(parts[1]), is_blocked)
        await session.commit()
    await message.answer("Updated." if updated else "User not found.")


@router.message()
async def handle_url(message: Message) -> None:
    settings = get_settings()
    sender = message.from_user
    if sender is None:
        return

    validation = validate_url(message.text, settings.supported_domains)

    async with AsyncSessionMaker() as session:
        user = await get_or_create_user(
            session,
            telegram_id=sender.id,
            username=sender.username,
            first_name=sender.first_name,
            last_name=sender.last_name,
            language_code=sender.language_code,
            admin_ids=settings.admin_ids,
        )

        if user.is_blocked:
            await add_usage_event(session, user_id=user.id, event_type=UsageEventType.QUOTA_EXCEEDED.value)
            await session.commit()
            await message.answer(messages.BLOCKED)
            return

        if not validation.is_valid:
            if validation.reason == "unsupported_domain":
                await add_usage_event(
                    session,
                    user_id=user.id,
                    event_type=UsageEventType.UNSUPPORTED_DOMAIN.value,
                    metadata={"domain": validation.domain},
                )
            await session.commit()
            await message.answer(messages.UNSUPPORTED_URL)
            return

        expired_jobs = await expire_stale_active_jobs(
            session,
            older_than=datetime.now(UTC) - timedelta(minutes=settings.stale_job_minutes),
        )
        if expired_jobs:
            logger.warning("stale_active_jobs_expired", extra={"count": expired_jobs})

        recent_failed_job = await get_recent_failed_job_for_url(
            session,
            validation.url or "",
            since=datetime.now(UTC) - timedelta(hours=settings.failed_url_cooldown_hours),
        )
        if recent_failed_job is not None:
            notice = classify_download_failure(
                status=recent_failed_job.status,
                error_message=recent_failed_job.error_message,
                duration_seconds=recent_failed_job.duration_seconds,
                file_size_bytes=recent_failed_job.file_size_bytes,
                settings=settings,
            )
            if not notice.is_technical:
                await add_usage_event(
                    session,
                    user_id=user.id,
                    event_type=UsageEventType.DOWNLOAD_FAILED.value,
                    metadata={
                        "reason": notice.reason,
                        "cached_failure": True,
                        "cached_job_id": str(recent_failed_job.id),
                        "domain": validation.domain,
                    },
                )
                await session.commit()
                await message.answer(notice.user_message)
                return

        quota = await check_user_quota(session, user, settings)
        if not quota.allowed:
            await add_usage_event(session, user_id=user.id, event_type=UsageEventType.QUOTA_EXCEEDED.value)
            await session.commit()
            await message.answer(messages.QUOTA_EXCEEDED if quota.reason == "quota_exceeded" else messages.BLOCKED)
            return

        abuse = await check_abuse_controls(session, user, settings)
        if not abuse.allowed:
            event_type = (
                UsageEventType.FAILURE_COOLDOWN.value
                if abuse.reason == "failure_cooldown"
                else UsageEventType.QUEUE_LIMIT_REACHED.value
            )
            await add_usage_event(
                session,
                user_id=user.id,
                event_type=event_type,
                metadata={
                    "active_jobs": abuse.active_jobs,
                    "max_active_jobs": abuse.max_active_jobs,
                    "recent_failures": abuse.recent_failures,
                    "failure_threshold": abuse.failure_threshold,
                },
            )
            await session.commit()
            await message.answer(
                messages.FAILURE_COOLDOWN if abuse.reason == "failure_cooldown" else messages.QUEUE_LIMIT_REACHED
            )
            return

        job = await create_download_job(
            session,
            user_id=user.id,
            telegram_chat_id=message.chat.id,
            telegram_message_id=message.message_id,
            source_url=validation.url or "",
            source_domain=validation.domain or "",
        )
        await add_usage_event(
            session,
            user_id=user.id,
            event_type=UsageEventType.DOWNLOAD_REQUESTED.value,
            metadata={"job_id": str(job.id), "domain": validation.domain},
        )
        await session.commit()

    progress_message = await message.answer(messages.DOWNLOADING)
    try:
        await _enqueue_download_job(settings, str(job.id), progress_message.message_id)
    except Exception as exc:
        logger.exception("job_enqueue_failed", extra={"job_id": str(job.id)})
        async with AsyncSessionMaker() as session:
            failed_job = await get_download_job(session, job.id)
            if failed_job is not None:
                failed_job.status = JobStatus.FAILED.value
                failed_job.error_message = str(exc)
                failed_job.failed_at = datetime.now(UTC)
                await add_usage_event(
                    session,
                    user_id=failed_job.user_id,
                    event_type=UsageEventType.DOWNLOAD_FAILED.value,
                    metadata={"job_id": str(failed_job.id), "reason": "queue_enqueue_failed", "technical": True},
                )
                await session.commit()
        await message.answer("The download queue is temporarily unavailable. Please try again in a minute.")
        return

    logger.info("job_queued", extra={"user_id": sender.id, "job_id": str(job.id), "source_domain": validation.domain})
