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
