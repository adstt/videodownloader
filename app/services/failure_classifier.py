from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True)
class FailureNotice:
    user_message: str
    reason: str
    is_technical: bool = False


def _contains(error_message: str, *needles: str) -> bool:
    haystack = error_message.lower()
    return any(needle in haystack for needle in needles)


def classify_download_failure(
    *,
    status: str,
    error_message: str | None,
    duration_seconds: int | None,
    file_size_bytes: int | None,
    settings: Settings,
) -> FailureNotice:
    error = error_message or ""

    if status == "too_large":
        if error == "duration_limit_exceeded" or (
            duration_seconds is not None and duration_seconds > settings.max_duration_seconds
        ):
            return FailureNotice(
                f"This video is too long. The current limit is {settings.max_duration_seconds // 60} minutes.",
                "duration_limit_exceeded",
            )
        if error == "file_size_limit_exceeded" or (
            file_size_bytes is not None and file_size_bytes > settings.max_file_bytes
        ):
            return FailureNotice(
                f"This video is too large. The current limit is {settings.max_file_mb} MB.",
                "file_size_limit_exceeded",
            )
        return FailureNotice(
            f"This video is too large for this bot version. The current limit is {settings.max_file_mb} MB.",
            "too_large",
        )

    if _contains(
        error,
        "read-only file system",
        "permission denied",
        "no space left",
        "disk full",
        "database",
        "traceback",
    ):
        return FailureNotice(
            "The download failed because of a server configuration problem. Please try again later.",
            "server_configuration_error",
            True,
        )
    if _contains(error, "instagram_authentication_expired"):
        return FailureNotice(
            "Instagram authentication has expired on the bot server. The administrator has been notified. Please try again later.",
            "instagram_authentication_expired",
            True,
        )
    if _contains(error, "instagram_authentication_unavailable"):
        return FailureNotice(
            "Instagram authentication is unavailable on the bot server. The administrator has been notified. Please try again later.",
            "instagram_authentication_unavailable",
            True,
        )
    if _contains(error, "age-restricted", "age restricted", "confirm your age"):
        return FailureNotice("This video is age-restricted and cannot be downloaded by this bot.", "age_restricted")
    if _contains(
        error,
        "private",
        "login required",
        "sign in",
        "cookies",
        "authentication",
        "registered users",
        "empty media response",
        "not a bot",
    ):
        return FailureNotice("This video appears to be private, restricted, or requires login.", "private_or_login_required")
    if error == "live_stream_unsupported" or _contains(
        error,
        "livestream",
        "live stream",
        "currently live",
        "not currently live",
        "[kick:live]",
    ):
        return FailureNotice("Live streams are not supported yet. Please send a finished VOD or clip.", "live_stream_unsupported")
    if _contains(
        error,
        "copyright",
        "removed",
        "unavailable",
        "not available",
        "has been deleted",
        "http error 404",
        "not found",
    ):
        return FailureNotice("This video is unavailable or has been removed.", "video_unavailable")
    if _contains(error, "unsupported url", "no suitable extractor", "not a valid url", "/photo/"):
        return FailureNotice("This link is not supported by the downloader.", "unsupported_by_downloader")
    if _contains(
        error,
        "no video formats",
        "requested format is not available",
        "format is not available",
        "no video could be found",
        "video #1 is unavailable",
    ):
        return FailureNotice("No downloadable video was available for this link.", "no_downloadable_format")
    if _contains(error, "geo", "not available in your country", "blocked in your country"):
        return FailureNotice("This video is region-restricted and cannot be downloaded from the bot server.", "region_restricted")
    if _contains(error, "too many requests", "http error 429", "rate-limit", "rate limit"):
        return FailureNotice("The video platform is rate-limiting downloads right now. Please try again later.", "rate_limited")
    if _contains(error, "http error 403", "forbidden"):
        return FailureNotice("The video platform blocked access to this file. Please try another link.", "platform_blocked_access")
    if _contains(
        error,
        "timed out",
        "timeout",
        "temporary failure",
        "connection reset",
        "connectionerror",
        "connection aborted",
        "network is unreachable",
        "name or service not known",
        "temporary failure in name resolution",
        "remote end closed connection",
    ):
        return FailureNotice("The download failed because of a temporary network problem. Please try again later.", "network_error")

    if _contains(
        error,
        "downloaded_file_missing",
        "gallery_dl_timeout",
        "ffmpeg",
        "postprocess",
        "post-process",
        "disk",
    ):
        return FailureNotice(
            "The download failed because of a technical problem on our side. We have been notified.",
            "technical_failure",
            True,
        )

    return FailureNotice(
        "The downloader returned an unknown error for this link. We have been notified.",
        "unknown_download_failure",
        True,
    )
