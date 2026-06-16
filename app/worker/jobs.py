import logging
from datetime import UTC, datetime

from aiogram import Bot

from app.bot import messages
from app.config import get_settings
from app.db.models import JobStatus, UsageEventType
from app.db.repositories import add_usage_event, get_download_job
from app.db.session import AsyncSessionMaker
from app.services.cleanup import cleanup_path
from app.services.downloader import download_video
from app.services.failure_classifier import FailureNotice, classify_download_failure
from app.services.telegram_sender import notify_admin, send_download_result, send_failure_message

logger = logging.getLogger(__name__)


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
            f"Title: {job.title or '-'}",
            f"Duration: {job.duration_seconds or '-'}",
            f"File size: {job.file_size_bytes or '-'}",
            f"Error: {error_message or '-'}",
        ]
    )


async def process_download_job(ctx: dict, download_job_id: str) -> None:
    settings = get_settings()
    bot = Bot(token=settings.bot_token)
    file_path: str | None = None
    try:
        async with AsyncSessionMaker() as session:
            job = await get_download_job(session, download_job_id)
            if job is None:
                logger.warning("job_not_found", extra={"job_id": download_job_id})
                return
            job.status = JobStatus.PROCESSING.value
            job.started_at = datetime.now(UTC)
            await session.commit()

        result = await download_video(job.source_url, job.id, settings)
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
                await send_download_result(bot, job.telegram_chat_id, result.file_path, result.file_name)
                job.status = JobStatus.COMPLETED.value
                job.completed_at = datetime.now(UTC)
                await add_usage_event(
                    session,
                    user_id=job.user_id,
                    event_type=UsageEventType.DOWNLOAD_COMPLETED.value,
                    metadata={"job_id": str(job.id)},
                )
            else:
                job.status = JobStatus.TOO_LARGE.value if result.status == "too_large" else JobStatus.FAILED.value
                job.failed_at = datetime.now(UTC)
                notice = classify_download_failure(
                    status=job.status,
                    error_message=result.error_message,
                    duration_seconds=result.duration_seconds,
                    file_size_bytes=result.file_size_bytes,
                    settings=settings,
                )
                await send_failure_message(bot, job.telegram_chat_id, notice.user_message)
                if notice.is_technical:
                    await notify_admin(
                        bot,
                        settings.admin_chat_id,
                        _technical_failure_admin_message(job=job, notice=notice, error_message=result.error_message),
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
                await notify_admin(bot, settings.admin_chat_id, _technical_failure_admin_message(job=job, notice=notice, error_message=str(exc)))
                await add_usage_event(
                    session,
                    user_id=job.user_id,
                    event_type=UsageEventType.DOWNLOAD_FAILED.value,
                    metadata={"job_id": str(job.id), "reason": notice.reason, "technical": True, "error": str(exc)},
                )
                await session.commit()
                await send_failure_message(bot, job.telegram_chat_id, notice.user_message)
    finally:
        cleanup_path(file_path or settings.download_dir / download_job_id)
        await bot.session.close()
