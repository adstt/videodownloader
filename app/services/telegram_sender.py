import logging
import json
import subprocess
from dataclasses import dataclass

from aiogram import Bot
from aiogram.types import FSInputFile

logger = logging.getLogger(__name__)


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
    upload = FSInputFile(file_path, filename=file_name)
    metadata = get_video_metadata(file_path)
    video_kwargs = {"supports_streaming": True}
    if metadata.width and metadata.height:
        video_kwargs.update({"width": metadata.width, "height": metadata.height})
    if metadata.duration:
        video_kwargs["duration"] = metadata.duration

    try:
        await bot.send_message(chat_id, "Uploading to Telegram...")
        await bot.send_video(chat_id, upload, **video_kwargs)
    except Exception:
        logger.exception("send_video_failed", extra={"chat_id": chat_id})
        await bot.send_document(chat_id, FSInputFile(file_path, filename=file_name))


async def send_failure_message(bot: Bot, chat_id: int, text: str) -> None:
    await bot.send_message(chat_id, text)


async def notify_admin(bot: Bot, admin_chat_id: int | None, text: str) -> None:
    if not admin_chat_id:
        return
    try:
        await bot.send_message(admin_chat_id, text)
    except Exception:
        logger.exception("admin_notification_failed")
