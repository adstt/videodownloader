import logging
import json
import asyncio
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile

logger = logging.getLogger(__name__)

TRANSIENT_TELEGRAM_ERRORS = {"TelegramNetworkError", "TelegramRetryAfter", "TelegramServerError"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}


def _is_transient_telegram_error(exc: Exception) -> bool:
    return exc.__class__.__name__ in TRANSIENT_TELEGRAM_ERRORS


async def _with_telegram_retries(action: Callable[[], Awaitable], *, label: str, attempts: int = 3):
    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except Exception as exc:
            if attempt >= attempts or not _is_transient_telegram_error(exc):
                raise
            retry_after = getattr(exc, "retry_after", None)
            delay = float(retry_after) if retry_after else min(2**attempt, 10)
            logger.warning(
                "telegram_action_retrying",
                extra={"label": label, "attempt": attempt, "delay_seconds": delay, "error": str(exc)},
            )
            await asyncio.sleep(delay)
    return None


@dataclass(frozen=True)
class VideoMetadata:
    width: int | None = None
    height: int | None = None
    duration: int | None = None


def _rotation_from_stream(stream: dict) -> int:
    rotate = stream.get("tags", {}).get("rotate")
    if rotate is not None:
        try:
            return int(float(rotate))
        except (TypeError, ValueError):
            return 0

    for side_data in stream.get("side_data_list", []):
        rotation = side_data.get("rotation")
        if rotation is not None:
            try:
                return int(float(rotation))
            except (TypeError, ValueError):
                return 0
    return 0


def _duration_from_probe(stream: dict, probe: dict) -> int | None:
    value = stream.get("duration") or probe.get("format", {}).get("duration")
    if value is None:
        return None
    try:
        duration = round(float(value))
    except (TypeError, ValueError):
        return None
    return duration if duration > 0 else None


def video_metadata_from_probe(probe: dict) -> VideoMetadata:
    streams = probe.get("streams") or []
    stream = streams[0] if streams else {}
    width = stream.get("width")
    height = stream.get("height")
    duration = _duration_from_probe(stream, probe)

    if width and height and abs(_rotation_from_stream(stream)) % 180 == 90:
        width, height = height, width

    return VideoMetadata(width=width, height=height, duration=duration)


def get_video_metadata(file_path: str) -> VideoMetadata:
    try:
        completed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,duration:stream_tags=rotate:stream_side_data=rotation:format=duration",
                "-of",
                "json",
                file_path,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return video_metadata_from_probe(json.loads(completed.stdout))
    except Exception:
        logger.exception("video_metadata_probe_failed", extra={"file_path": file_path})
        return VideoMetadata()


async def send_download_result(bot: Bot, chat_id: int, file_path: str, file_name: str | None = None) -> None:
    suffix = Path(file_path).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        upload = FSInputFile(file_path, filename=file_name)
        try:
            await _with_telegram_retries(lambda: bot.send_photo(chat_id, upload), label="send_photo")
        except Exception:
            logger.exception("send_photo_failed", extra={"chat_id": chat_id})
            await _with_telegram_retries(
                lambda: bot.send_document(chat_id, FSInputFile(file_path, filename=file_name)),
                label="send_photo_document_fallback",
            )
        return

    upload = FSInputFile(file_path, filename=file_name)
    if suffix not in VIDEO_EXTENSIONS:
        await _with_telegram_retries(
            lambda: bot.send_document(chat_id, upload),
            label="send_document",
        )
        return

    metadata = get_video_metadata(file_path)
    video_kwargs = {"supports_streaming": True}
    if metadata.width and metadata.height:
        video_kwargs.update({"width": metadata.width, "height": metadata.height})
    if metadata.duration:
        video_kwargs["duration"] = metadata.duration

    try:
        await _with_telegram_retries(lambda: bot.send_message(chat_id, "Uploading to Telegram..."), label="send_upload_notice")
        await _with_telegram_retries(lambda: bot.send_video(chat_id, upload, **video_kwargs), label="send_video")
    except Exception:
        logger.exception("send_video_failed", extra={"chat_id": chat_id})
        await _with_telegram_retries(
            lambda: bot.send_document(chat_id, FSInputFile(file_path, filename=file_name)),
            label="send_document_fallback",
        )


async def send_download_results(
    bot: Bot,
    chat_id: int,
    file_paths: tuple[str, ...] | list[str],
    file_name: str | None = None,
) -> None:
    paths = list(file_paths)
    if not paths:
        return
    if len(paths) > 1:
        await _with_telegram_retries(
            lambda: bot.send_message(chat_id, f"Uploading {len(paths)} media items to Telegram..."),
            label="send_upload_batch_notice",
        )
    for path in paths:
        item_name = file_name if len(paths) == 1 else None
        await send_download_result(bot, chat_id, path, item_name)


async def send_failure_message(bot: Bot, chat_id: int, text: str) -> None:
    await _with_telegram_retries(lambda: bot.send_message(chat_id, text), label="send_failure_message")


async def notify_admin(bot: Bot, admin_chat_id: int | None, text: str) -> None:
    if not admin_chat_id:
        return
    try:
        await bot.send_message(admin_chat_id, text)
    except Exception:
        logger.exception("admin_notification_failed")
