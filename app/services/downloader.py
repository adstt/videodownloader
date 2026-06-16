import asyncio
import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp

from app.config import Settings

logger = logging.getLogger(__name__)

DEFAULT_FORMAT = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[ext=mp4]/best"
KICK_FORMAT = "best[protocol^=m3u8]/best"
KICK_DOMAINS = {"kick.com", "clips.kick.com"}


@dataclass(frozen=True)
class DownloadResult:
    success: bool
    file_path: str | None
    file_name: str | None
    file_size_bytes: int | None
    duration_seconds: int | None
    title: str | None
    error_message: str | None
    status: str


def sanitize_filename(value: str | None, fallback: str = "video") -> str:
    name = value or fallback
    name = re.sub(r"[^\w\s.-]", "", name, flags=re.UNICODE).strip()
    name = re.sub(r"\s+", " ", name)
    return (name[:120] or fallback).strip()


def source_domain(url: str) -> str:
    domain = (urlparse(url).hostname or "").lower().strip(".")
    if domain.startswith("www."):
        domain = domain[4:]
    return domain


def is_kick_url(url: str) -> bool:
    return source_domain(url) in KICK_DOMAINS


def select_format_for_url(url: str) -> str:
    if is_kick_url(url):
        return KICK_FORMAT
    return DEFAULT_FORMAT


def build_ydl_options(url: str, output_template: str, settings: Settings) -> dict:
    options = {
        "format": select_format_for_url(url),
        "outtmpl": output_template,
        "noplaylist": True,
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "max_filesize": settings.max_file_bytes,
    }
    if is_kick_url(url):
        options.update(
            {
                "hls_prefer_native": True,
                "format_sort": ["res", "fps", "br"],
                "retries": 3,
                "fragment_retries": 3,
            }
        )
    return options


def is_live_stream(info: dict) -> bool:
    return bool(info.get("is_live")) or info.get("live_status") in {"is_live", "is_upcoming"}


def _download_sync(url: str, job_id: str | uuid.UUID, settings: Settings) -> DownloadResult:
    job_dir = settings.download_dir / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    output_template = str(job_dir / "%(title).120s-%(id)s.%(ext)s")
    options = build_ydl_options(url, output_template, settings)

    try:
        with yt_dlp.YoutubeDL({**options, "skip_download": True}) as ydl:
            info = ydl.extract_info(url, download=False)
        duration = info.get("duration")
        title = info.get("title")
        if is_live_stream(info):
            return DownloadResult(False, None, None, None, duration, title, "live_stream_unsupported", "failed")
        if duration and int(duration) > settings.max_duration_seconds:
            return DownloadResult(False, None, None, None, int(duration), title, "duration_limit_exceeded", "too_large")

        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            downloaded = Path(ydl.prepare_filename(info))
            if downloaded.suffix != ".mp4":
                merged = downloaded.with_suffix(".mp4")
                if merged.exists():
                    downloaded = merged

        candidates = sorted(job_dir.glob("*"), key=lambda item: item.stat().st_mtime, reverse=True)
        file_path = next((item for item in candidates if item.is_file()), downloaded if downloaded.exists() else None)
        if file_path is None or not file_path.exists():
            return DownloadResult(False, None, None, None, duration, title, "downloaded_file_missing", "failed")

        file_size = file_path.stat().st_size
        if file_size > settings.max_file_bytes:
            return DownloadResult(False, str(file_path), file_path.name, file_size, duration, title, "file_size_limit_exceeded", "too_large")

        safe_name = f"{sanitize_filename(title)}{file_path.suffix}"
        return DownloadResult(True, str(file_path), safe_name, file_size, duration, title, None, "completed")
    except yt_dlp.utils.DownloadError as exc:
        logger.info("download_failed", extra={"job_id": str(job_id), "error": str(exc)})
        return DownloadResult(False, None, None, None, None, None, str(exc), "failed")
    except Exception as exc:
        logger.exception("download_unexpected_error", extra={"job_id": str(job_id)})
        return DownloadResult(False, None, None, None, None, None, str(exc), "failed")


async def download_video(url: str, job_id: str | uuid.UUID, settings: Settings) -> DownloadResult:
    return await asyncio.to_thread(_download_sync, url, job_id, settings)
