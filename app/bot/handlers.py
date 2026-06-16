import logging

from aiogram import F
from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message
from arq import create_pool

from app.bot.keyboards import CANCEL_BUTTON, FEEDBACK_BUTTON, HELP_BUTTON, feedback_keyboard, main_menu_keyboard
from app.bot import messages
from app.config import get_settings
from app.db.models import UsageEventType
from app.db.repositories import (
    add_usage_event,
    admin_stats,
    create_download_job,
    get_or_create_user,
    get_user_by_telegram_id,
    list_recent_jobs,
    list_recent_users,
    recent_jobs_for_user,
    set_user_blocked,
    top_users_by_download_requests,
    usage_event_counts_since,
)
from app.db.session import AsyncSessionMaker
from app.redis import redis_settings_from_url
from app.services.abuse_control import check_abuse_controls
from app.services.quota import check_user_quota
from app.services.url_validator import validate_url

logger = logging.getLogger(__name__)
router = Router()


class FeedbackStates(StatesGroup):
    waiting_for_feedback = State()


def _parse_positive_int_arg(text: str | None, *, default: int, minimum: int = 1, maximum: int = 50) -> int:
    parts = (text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        return default
    return max(minimum, min(maximum, int(parts[1])))


def _short(value: object, max_length: int = 80) -> str:
    text = str(value or "-").replace("\n", " ")
    if len(text) <= max_length:
        return text
    return text[: max_length - 1] + "…"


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
        await session.commit()
        return user


@router.message(Command("start"))
async def start(message: Message) -> None:
    await ensure_user(message)
    await message.answer(messages.START, reply_markup=main_menu_keyboard())


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    await ensure_user(message)
    await message.answer(messages.HELP, reply_markup=main_menu_keyboard())


@router.message(Command("limits"))
async def limits(message: Message) -> None:
    await ensure_user(message)
    await message.answer(messages.LIMITS, reply_markup=main_menu_keyboard())


@router.message(F.text == HELP_BUTTON)
async def help_button(message: Message, state: FSMContext) -> None:
    await state.clear()
    await ensure_user(message)
    await message.answer(messages.HELP, reply_markup=main_menu_keyboard())


@router.message(Command("feedback"))
@router.message(F.text == FEEDBACK_BUTTON)
async def feedback_start(message: Message, state: FSMContext) -> None:
    await ensure_user(message)
    settings = get_settings()
    if not settings.admin_chat_id:
        await message.answer(messages.FEEDBACK_UNAVAILABLE, reply_markup=main_menu_keyboard())
        return
    await state.set_state(FeedbackStates.waiting_for_feedback)
    await message.answer(messages.FEEDBACK_PROMPT, reply_markup=feedback_keyboard())


@router.message(Command("cancel"))
@router.message(F.text == CANCEL_BUTTON)
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await ensure_user(message)
    await message.answer(messages.FEEDBACK_CANCELLED, reply_markup=main_menu_keyboard())


@router.message(FeedbackStates.waiting_for_feedback)
async def feedback_submit(message: Message, state: FSMContext) -> None:
    settings = get_settings()
    user = await ensure_user(message)
    if not settings.admin_chat_id:
        await state.clear()
        await message.answer(messages.FEEDBACK_UNAVAILABLE, reply_markup=main_menu_keyboard())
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
    await message.answer(messages.FEEDBACK_SENT, reply_markup=main_menu_keyboard())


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


@router.message(Command("jobs"))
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
                f"Total recent jobs shown: {len(jobs)}",
                "Last 5 job statuses: " + (", ".join(job.status for job in jobs) or "-"),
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

    redis = await create_pool(redis_settings_from_url(settings.redis_url))
    try:
        await redis.enqueue_job("process_download_job", str(job.id))
    finally:
        await redis.close()

    logger.info("job_queued", extra={"user_id": sender.id, "job_id": str(job.id), "source_domain": validation.domain})
    await message.answer(messages.DOWNLOADING)
