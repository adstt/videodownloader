from types import SimpleNamespace

from app.services.failure_classifier import classify_download_failure


SETTINGS = SimpleNamespace(max_duration_seconds=600, max_file_bytes=49 * 1024 * 1024, max_file_mb=49)


def test_classifies_duration_limit() -> None:
    notice = classify_download_failure(
        status="too_large",
        error_message="duration_limit_exceeded",
        duration_seconds=900,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "duration_limit_exceeded"
    assert "too long" in notice.user_message
    assert not notice.is_technical


def test_classifies_private_video() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="This video is private. Login required.",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "private_or_login_required"
    assert "private" in notice.user_message
    assert not notice.is_technical


def test_classifies_instagram_empty_media_as_login_required() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="Instagram sent an empty media response. Check if this post is accessible without being logged-in.",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "private_or_login_required"
    assert not notice.is_technical


def test_read_only_cookie_error_is_server_configuration_failure() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="[Errno 30] Read-only file system: '/run/secrets/instagram-cookies.txt'",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )

    assert notice.reason == "server_configuration_error"
    assert notice.is_technical
    assert "private" not in notice.user_message.lower()


def test_expired_instagram_authentication_has_specific_report() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="instagram_authentication_expired | HTTP redirect to login page",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )

    assert notice.reason == "instagram_authentication_expired"
    assert notice.is_technical
    assert "expired" in notice.user_message.lower()


def test_missing_instagram_authentication_has_specific_report() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="[instagram_authentication_unavailable] cookie file is missing or unreadable",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )

    assert notice.reason == "instagram_authentication_unavailable"
    assert notice.is_technical


def test_classifies_youtube_age_check_before_login_required() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="Sign in to confirm your age. This video may be inappropriate for some users.",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "age_restricted"
    assert not notice.is_technical


def test_classifies_live_stream() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="live_stream_unsupported",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "live_stream_unsupported"
    assert "Live streams" in notice.user_message
    assert not notice.is_technical


def test_classifies_kick_not_currently_live() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="ERROR: [kick:live] channel: The channel is not currently live",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "live_stream_unsupported"
    assert not notice.is_technical


def test_classifies_kick_vod_404_as_unavailable() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="ERROR: [kick:vod] abc: Unable to download JSON metadata: HTTP Error 404: Not Found",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "video_unavailable"
    assert not notice.is_technical


def test_classifies_x_no_video() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="ERROR: [twitter] 123: No video could be found in this tweet",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "no_downloadable_format"
    assert not notice.is_technical


def test_classifies_technical_error() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="downloaded_file_missing",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "technical_failure"
    assert notice.is_technical


def test_classifies_connection_aborted_as_network_error() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="ConnectionError: Remote end closed connection without response",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "network_error"
    assert not notice.is_technical


def test_unknown_errors_notify_admin() -> None:
    notice = classify_download_failure(
        status="failed",
        error_message="strange extractor explosion",
        duration_seconds=None,
        file_size_bytes=None,
        settings=SETTINGS,
    )
    assert notice.reason == "unknown_download_failure"
    assert notice.is_technical
