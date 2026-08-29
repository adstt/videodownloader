import asyncio
import logging
from datetime import UTC, datetime

from app.bot import messages
from app.config import get_settings
from app.db.models import JobStatus, UsageEventType
from app.db.repositories import add_usage_event, get_download_job
from app.db.session import AsyncSessionMaker
from app.services.cleanup import cleanup_path
from app.services.downloader import download_video, estimate_upload_seconds
from app.services.failure_classifier import FailureNotice, classify_download_failure
from app.services.progress import TelegramProgressReporter
from app.services.telegram_client import create_bot
from app.services.telegram_sender import notify_admin, send_download_results, send_failure_message

logger = logging.getLogger(__name__)


async def _safe_send_failure_message(bot, chat_id: int, text: str, *, job_id: str) -> None:
    try:
        await send_failure_message(bot, chat_id, text)
    except Exception:
        logger.exception("failure_message_send_failed", extra={"job_id": job_id, "chat_id": chat_id})


async def _safe_notify_admin(bot, admin_chat_id: int | None, text: str, *, job_id: str) -> None:
    try:
        await notify_admin(bot, admin_chat_id, text)
    except Exception:
        logger.exception("admin_notification_send_failed", extra={"job_id": job_id})


def format_failure_user_message(notice: FailureNotice, job_id: str) -> str:
    if not notice.is_technical:
        return notice.user_message
    return f"{notice.user_message}\nReference: {job_id[:8]}"


def _format_admin_error(error_message: str | None, *, max_length: int = 1800) -> str:
    text = (error_message or "-").replace(" | [", "\n- [")
    if len(text) > max_length:
        return text[: max_length - 1] + "…"
    return text


def _technical_failure_admin_message(*, job, notice: FailureNotice, error_message: str | None) -> str:
    return "\n".join(
        [
            "Technical download failure",
            f"Job ID: {job.id}",
            f"User ID: {job.user_id}",
            f"Chat ID: {job.telegram_chat_id}",
            f"Domain: {job.source_domain}",
            f"URL: {job.source_url}",
            f"Status: {job.status}",
            f"Reason: {notice.reason}",
            f"Created: {job.created_at or '-'}",
            f"Started: {job.started_at or '-'}",
            f"Failed: {job.failed_at or '-'}",
            f"Title: {job.title or '-'}",
            f"Duration: {job.duration_seconds or '-'}",
            f"File size: {job.file_size_bytes or '-'}",
            f"Attempts/error:\n{_format_admin_error(error_message)}",
        ]
    )


async def process_download_job(ctx: dict, download_job_id: str, progress_message_id: int | None = None) -> None:
    settings = get_settings()
    bot = create_bot(settings)
    file_path: str | None = None
    progress: TelegramProgressReporter | None = None
    try:
        async with AsyncSessionMaker() as session:
            job = await get_download_job(session, download_job_id)
            if job is None:
                logger.warning("job_not_found", extra={"job_id": download_job_id})
                return
            job.status = JobStatus.PROCESSING.value
            job.started_at = datetime.now(UTC)
            await session.commit()

        progress = TelegramProgressReporter(bot, job.telegram_chat_id, progress_message_id)
        await progress.start("⬇️ Downloading your media…")
        event_loop = asyncio.get_running_loop()

        def update_progress(stage: str, estimated_seconds: float) -> None:
            phase = "⚙️ Preparing your video for Telegram…" if stage == "prepare" else "⬇️ Downloading your media…"
            asyncio.run_coroutine_threadsafe(progress.set_phase(phase, estimated_seconds), event_loop)

        result = await download_video(job.source_url, job.id, settings, update_progress)
        file_path = result.file_path

        async with AsyncSessionMaker() as session:
            job = await get_download_job(session, download_job_id)
            if job is None:
                return
            job.file_path = result.file_path
            job.file_name = result.file_name
            job.file_size_bytes = result.file_size_bytes
            job.duration_seconds = result.duration_seconds
            job.title = result.title
            job.error_message = result.error_message

            if result.success and result.file_path:
                await progress.set_phase(
                    "⬆️ Uploading your media to Telegram…",
                    estimate_upload_seconds(result.file_size_bytes or 0, settings),
                )
                await send_download_results(
                    bot,
                    job.telegram_chat_id,
                    result.file_paths or (result.file_path,),
                    result.file_name,
                )
                await progress.finish("✅ Upload complete")
                job.status = JobStatus.COMPLETED.value
                job.completed_at = datetime.now(UTC)
                await add_usage_event(
                    session,
                    user_id=job.user_id,
                    event_type=UsageEventType.DOWNLOAD_COMPLETED.value,
                    metadata={"job_id": str(job.id)},
                )
            else:
                await progress.finish("❌ Download stopped")
                job.status = JobStatus.TOO_LARGE.value if result.status == "too_large" else JobStatus.FAILED.value
                job.failed_at = datetime.now(UTC)
                notice = classify_download_failure(
                    status=job.status,
                    error_message=result.error_message,
                    duration_seconds=result.duration_seconds,
                    file_size_bytes=result.file_size_bytes,
                    settings=settings,
                )
                user_message = format_failure_user_message(notice, str(job.id))
                await _safe_send_failure_message(bot, job.telegram_chat_id, user_message, job_id=str(job.id))
                if notice.is_technical:
                    await _safe_notify_admin(
                        bot,
                        settings.admin_chat_id,
                        _technical_failure_admin_message(job=job, notice=notice, error_message=result.error_message),
                        job_id=str(job.id),
                    )
                await add_usage_event(
                    session,
                    user_id=job.user_id,
                    event_type=UsageEventType.DOWNLOAD_FAILED.value,
                    metadata={
                        "job_id": str(job.id),
                        "status": job.status,
                        "reason": notice.reason,
                        "technical": notice.is_technical,
                        "error": result.error_message,
                    },
                )
            await session.commit()
            logger.info("job_finished", extra={"job_id": str(job.id), "status": job.status, "source_domain": job.source_domain})
    except Exception as exc:
        logger.exception("worker_job_error", extra={"job_id": download_job_id})
        if progress is not None:
            await progress.finish("❌ Download stopped")
        async with AsyncSessionMaker() as session:
            job = await get_download_job(session, download_job_id)
            if job is not None:
                job.status = JobStatus.FAILED.value
                job.error_message = str(exc)
                job.failed_at = datetime.now(UTC)
                notice = FailureNotice(
                    "The download failed because of a technical problem on our side. We have been notified.",
                    "worker_exception",
                    True,
                )
                await _safe_notify_admin(
                    bot,
                    settings.admin_chat_id,
                    _technical_failure_admin_message(job=job, notice=notice, error_message=str(exc)),
                    job_id=str(job.id),
                )
                await add_usage_event(
                    session,
                    user_id=job.user_id,
                    event_type=UsageEventType.DOWNLOAD_FAILED.value,
                    metadata={"job_id": str(job.id), "reason": notice.reason, "technical": True, "error": str(exc)},
                )
                await session.commit()
                await _safe_send_failure_message(
                    bot,
                    job.telegram_chat_id,
                    format_failure_user_message(notice, str(job.id)),
                    job_id=str(job.id),
                )
    finally:
        if progress is not None:
            await progress.close()
        cleanup_path(file_path or settings.download_dir / download_job_id)
        await bot.session.close()
