import asyncio
import json
import logging
import re
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp

from app.config import Settings

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, float], None]

DEFAULT_FORMAT = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[ext=mp4]/best"
KICK_FORMAT = "best[protocol^=m3u8]/best"
KICK_DOMAINS = {"kick.com", "clips.kick.com"}
GALLERY_DOMAINS = {"instagram.com", "tiktok.com", "vm.tiktok.com", "x.com", "twitter.com", "mobile.twitter.com"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
IGNORED_DOWNLOAD_EXTENSIONS = {".json", ".part", ".tmp", ".txt", ".ytdl"}


class DownloadTooLargeError(Exception):
    def __init__(self, file_size_bytes: int) -> None:
        super().__init__("file_size_limit_exceeded")
        self.file_size_bytes = file_size_bytes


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
    media_type: str = "video"
    file_paths: tuple[str, ...] = ()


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


def _path_for_url(url: str) -> str:
    return urlparse(url).path.lower()


def is_gallery_supported_url(url: str) -> bool:
    domain = source_domain(url)
    path = _path_for_url(url)
    if domain not in GALLERY_DOMAINS:
        return False
    if domain == "instagram.com":
        return path.startswith(("/p/", "/reel/", "/reels/", "/stories/"))
    if domain in {"tiktok.com", "vm.tiktok.com"}:
        return domain == "vm.tiktok.com" or "/photo/" in path or path.endswith("/stories") or "/stories/" in path
    if domain in {"x.com", "twitter.com", "mobile.twitter.com"}:
        return "/status/" in path or "/statuses/" in path
    return False


def should_prefer_gallery_dl(url: str) -> bool:
    path = _path_for_url(url)
    domain = source_domain(url)
    return (domain == "instagram.com" and path.startswith("/stories/")) or (
        domain in {"tiktok.com", "vm.tiktok.com"} and ("/photo/" in path or path.endswith("/stories") or "/stories/" in path)
    )


def select_format_for_url(url: str) -> str:
    if is_kick_url(url):
        return KICK_FORMAT
    return DEFAULT_FORMAT


def stop_if_download_too_large(max_file_bytes: int):
    def hook(status: dict) -> None:
        file_size = status.get("total_bytes") or status.get("total_bytes_estimate")
        if file_size and int(file_size) > max_file_bytes:
            raise DownloadTooLargeError(int(file_size))

    return hook


def estimate_upload_seconds(file_size_bytes: int, settings: Settings) -> float:
    bytes_per_second = max(settings.telegram_upload_mb_per_second, 0.1) * 1024 * 1024
    return 3 + (file_size_bytes / bytes_per_second)


def estimate_preparation_and_upload_seconds(file_size_bytes: int, settings: Settings) -> float:
    prepare_bytes_per_second = max(settings.video_prepare_mb_per_second, 0.1) * 1024 * 1024
    estimated_output_size = int(file_size_bytes * 1.7)
    return 2 + (file_size_bytes / prepare_bytes_per_second) + estimate_upload_seconds(estimated_output_size, settings)


def report_ytdlp_progress(progress_callback: ProgressCallback | None, settings: Settings):
    def hook(status: dict) -> None:
        if progress_callback is None or status.get("status") != "downloading":
            return
        total = status.get("total_bytes") or status.get("total_bytes_estimate")
        downloaded = status.get("downloaded_bytes")
        speed = status.get("speed")
        if not total or downloaded is None or not speed:
            return
        download_remaining = max(0, int(total) - int(downloaded)) / max(float(speed), 1)
        progress_callback("download", download_remaining + estimate_upload_seconds(int(total), settings))

    return hook


def build_ydl_options(
    url: str,
    output_template: str,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
    cookie_file: Path | None = None,
) -> dict:
    options = {
        "format": select_format_for_url(url),
        "outtmpl": output_template,
        "noplaylist": True,
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": settings.ytdlp_socket_timeout_seconds,
        "retries": settings.ytdlp_retries,
        "fragment_retries": settings.ytdlp_fragment_retries,
        "extractor_retries": settings.ytdlp_retries,
        "file_access_retries": settings.ytdlp_retries,
        "continuedl": True,
        "progress_hooks": [
            stop_if_download_too_large(settings.max_file_bytes),
            report_ytdlp_progress(progress_callback, settings),
        ],
    }
    if is_kick_url(url):
        options.update(
            {
                "hls_prefer_native": True,
                "format_sort": ["res", "fps", "br"],
            }
        )
    if cookie_file is not None:
        options["cookiefile"] = str(cookie_file)
    return options


def is_live_stream(info: dict) -> bool:
    return bool(info.get("is_live")) or info.get("live_status") in {"is_live", "is_upcoming"}


def media_type_for_path(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "photo"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    return "document"


def media_type_for_paths(paths: list[Path]) -> str:
    types = {media_type_for_path(path) for path in paths}
    if len(types) == 1:
        return types.pop()
    return "mixed"


def downloaded_media_files(job_dir: Path) -> list[Path]:
    return sorted(
        (
            item
            for item in job_dir.rglob("*")
            if item.is_file() and item.suffix.lower() not in IGNORED_DOWNLOAD_EXTENSIONS
        ),
        key=lambda item: (item.stat().st_mtime, item.name),
    )


def video_probe_is_telegram_compatible(path: Path, probe: dict) -> bool:
    if path.suffix.lower() != ".mp4":
        return False

    streams = probe.get("streams") or []
    video_streams = [stream for stream in streams if stream.get("codec_type") == "video"]
    audio_streams = [stream for stream in streams if stream.get("codec_type") == "audio"]
    if not video_streams or video_streams[0].get("codec_name") != "h264":
        return False
    if video_streams[0].get("pix_fmt") not in {None, "yuv420p", "yuvj420p"}:
        return False
    return all(stream.get("codec_name") == "aac" for stream in audio_streams)


def probe_media_streams(path: Path) -> dict:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,pix_fmt",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def build_video_normalization_command(source: Path, target: Path) -> list[str]:
    return [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(target),
    ]


def normalize_video_for_telegram(
    path: Path,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
) -> Path:
    if media_type_for_path(path) != "video" or video_probe_is_telegram_compatible(path, probe_media_streams(path)):
        return path

    if progress_callback is not None:
        progress_callback("prepare", estimate_preparation_and_upload_seconds(path.stat().st_size, settings))
    target = path.with_name(f".{path.stem}.telegram.mp4")
    try:
        subprocess.run(build_video_normalization_command(path, target), check=True, capture_output=True, text=True)
        final_path = path.with_suffix(".mp4")
        if final_path != path:
            path.unlink()
        target.replace(final_path)
        return final_path
    finally:
        target.unlink(missing_ok=True)


def normalize_media_files(
    files: list[Path],
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
) -> list[Path]:
    return [
        normalize_video_for_telegram(path, settings, progress_callback)
        if media_type_for_path(path) == "video"
        else path
        for path in files
    ]


def _result_from_files(
    files: list[Path],
    title: str | None,
    duration: int | None,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
) -> DownloadResult:
    if not files:
        return DownloadResult(False, None, None, None, duration, title, "downloaded_file_missing", "failed")

    files = normalize_media_files(files, settings, progress_callback)
    total_size = 0
    for file_path in files:
        file_size = file_path.stat().st_size
        total_size += file_size
        if file_size > settings.max_file_bytes:
            return DownloadResult(
                False,
                str(file_path),
                file_path.name,
                file_size,
                duration,
                title,
                "file_size_limit_exceeded",
                "too_large",
                media_type_for_path(file_path),
                tuple(str(item) for item in files),
            )

    first_file = files[0]
    safe_name = f"{sanitize_filename(title)}{first_file.suffix}"
    return DownloadResult(
        True,
        str(first_file),
        safe_name,
        total_size,
        duration,
        title,
        None,
        "completed",
        media_type_for_paths(files),
        tuple(str(item) for item in files),
    )


def build_gallery_command(
    url: str,
    job_dir: Path,
    settings: Settings,
    *,
    use_instagram_cookies: bool = True,
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "gallery_dl",
        "--no-input",
        "--no-part",
        "--quiet",
        "--filesize-max",
        str(settings.max_file_bytes),
        "--range",
        f"1-{settings.max_media_items}",
        "-D",
        str(job_dir),
    ]
    instagram_cookies_file = getattr(settings, "instagram_cookies_file", None)
    if use_instagram_cookies and source_domain(url) == "instagram.com" and instagram_cookies_file:
        command.extend(("--option", "cookies-update=false", "--cookies", str(instagram_cookies_file)))
    command.append(url)
    return command


def _download_gallery_sync(
    url: str,
    job_dir: Path,
    settings: Settings,
    title: str | None = None,
    progress_callback: ProgressCallback | None = None,
    *,
    use_instagram_cookies: bool = True,
) -> DownloadResult:
    command = build_gallery_command(url, job_dir, settings, use_instagram_cookies=use_instagram_cookies)
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        timeout=settings.gallery_dl_timeout_seconds,
    )
    files = downloaded_media_files(job_dir)
    if completed.returncode != 0 and not files:
        error = (completed.stderr or completed.stdout or "gallery_dl_failed").strip()
        return DownloadResult(False, None, None, None, None, title, error, "failed", "document")
    return _result_from_files(files, title, None, settings, progress_callback)


def create_writable_instagram_cookie_copy(job_dir: Path, settings: Settings) -> Path | None:
    source = getattr(settings, "instagram_cookies_file", None)
    if source is None:
        return None
    source = Path(source)
    if not source.is_file():
        return None
    target = job_dir / ".instagram-cookies.txt"
    try:
        shutil.copyfile(source, target)
        target.chmod(0o600)
        return target
    except OSError:
        target.unlink(missing_ok=True)
        raise


def _download_ytdlp_sync(
    url: str,
    job_dir: Path,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
    *,
    cookie_file: Path | None = None,
) -> DownloadResult:
    output_template = str(job_dir / "%(title).120s-%(id)s.%(ext)s")
    options = build_ydl_options(url, output_template, settings, progress_callback, cookie_file)
    duration = None
    title = None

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

        files = downloaded_media_files(job_dir)
        if downloaded.exists() and downloaded not in files:
            files.append(downloaded)
        return _result_from_files(files, title, int(duration) if duration else None, settings, progress_callback)
    except DownloadTooLargeError as exc:
        return DownloadResult(
            False, None, None, exc.file_size_bytes, duration, title, "file_size_limit_exceeded", "too_large"
        )
    except yt_dlp.utils.DownloadError as exc:
        return DownloadResult(False, None, None, None, duration, title, str(exc), "failed")


def _attempt_error(label: str, result: DownloadResult) -> str:
    return f"[{label}] {result.error_message or result.status}"


def _download_instagram_sync(
    url: str,
    job_dir: Path,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
) -> DownloadResult:
    errors: list[str] = []
    is_story = _path_for_url(url).startswith("/stories/")
    cookie_copy: Path | None = None

    try:
        if not is_story:
            result = _download_ytdlp_sync(url, job_dir, settings, progress_callback)
            if result.success or result.status == "too_large":
                return result
            errors.append(_attempt_error("instagram_public_ytdlp", result))
            logger.info("instagram_download_attempt_failed", extra={"backend": "yt_dlp", "authenticated": False})

            result = _download_gallery_sync(
                url,
                job_dir,
                settings,
                progress_callback=progress_callback,
                use_instagram_cookies=False,
            )
            if result.success or result.status == "too_large":
                return result
            errors.append(_attempt_error("instagram_public_gallery", result))
            logger.info("instagram_download_attempt_failed", extra={"backend": "gallery_dl", "authenticated": False})

        try:
            cookie_copy = create_writable_instagram_cookie_copy(job_dir, settings)
        except OSError as exc:
            errors.append(f"[instagram_cookie_copy] {exc}")
            cookie_copy = None

        if cookie_copy is not None and not is_story:
            result = _download_ytdlp_sync(url, job_dir, settings, progress_callback, cookie_file=cookie_copy)
            if result.success or result.status == "too_large":
                return result
            errors.append(_attempt_error("instagram_authenticated_ytdlp", result))
            logger.info("instagram_download_attempt_failed", extra={"backend": "yt_dlp", "authenticated": True})

        cookie_source = getattr(settings, "instagram_cookies_file", None)
        if cookie_source and Path(cookie_source).is_file():
            result = _download_gallery_sync(
                url,
                job_dir,
                settings,
                progress_callback=progress_callback,
                use_instagram_cookies=True,
            )
            if result.success or result.status == "too_large":
                return result
            errors.append(_attempt_error("instagram_authenticated_gallery", result))
            logger.info("instagram_download_attempt_failed", extra={"backend": "gallery_dl", "authenticated": True})
        else:
            errors.append("[instagram_authentication_unavailable] cookie file is missing or unreadable")

        if is_story:
            result = _download_gallery_sync(
                url,
                job_dir,
                settings,
                progress_callback=progress_callback,
                use_instagram_cookies=False,
            )
            if result.success or result.status == "too_large":
                return result
            errors.append(_attempt_error("instagram_public_gallery", result))

        combined = " | ".join(errors)
        if "redirect to login page" in combined.lower():
            combined = f"instagram_authentication_expired | {combined}"
        return DownloadResult(False, None, None, None, None, None, combined, "failed", "document")
    finally:
        if cookie_copy is not None:
            cookie_copy.unlink(missing_ok=True)


def _download_sync(
    url: str,
    job_id: str | uuid.UUID,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
) -> DownloadResult:
    job_dir = settings.download_dir / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        if source_domain(url) == "instagram.com":
            return _download_instagram_sync(url, job_dir, settings, progress_callback)
        if should_prefer_gallery_dl(url):
            return _download_gallery_sync(url, job_dir, settings, progress_callback=progress_callback)
        result = _download_ytdlp_sync(url, job_dir, settings, progress_callback)
        if result.success or result.status == "too_large":
            return result
        if is_gallery_supported_url(url):
            try:
                gallery_result = _download_gallery_sync(url, job_dir, settings, result.title, progress_callback)
            except subprocess.TimeoutExpired:
                return DownloadResult(False, None, None, None, None, result.title, "gallery_dl_timeout", "failed", "document")
            if gallery_result.success:
                return gallery_result
        return result
    except subprocess.TimeoutExpired:
        return DownloadResult(False, None, None, None, None, None, "gallery_dl_timeout", "failed", "document")
    except Exception as exc:
        logger.exception("download_unexpected_error", extra={"job_id": str(job_id)})
        return DownloadResult(False, None, None, None, None, None, str(exc), "failed")


async def download_video(
    url: str,
    job_id: str | uuid.UUID,
    settings: Settings,
    progress_callback: ProgressCallback | None = None,
) -> DownloadResult:
    return await asyncio.to_thread(_download_sync, url, job_id, settings, progress_callback)
