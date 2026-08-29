from types import SimpleNamespace

from app.services.failure_classifier import FailureNotice
from app.worker.jobs import _technical_failure_admin_message, format_failure_user_message


def test_technical_user_report_includes_short_reference() -> None:
    notice = FailureNotice("A server problem occurred.", "server_configuration_error", True)

    text = format_failure_user_message(notice, "12345678-abcd-efgh")

    assert text == "A server problem occurred.\nReference: 12345678"


def test_expected_user_error_does_not_include_reference() -> None:
    notice = FailureNotice("This video is unavailable.", "video_unavailable", False)

    assert format_failure_user_message(notice, "12345678-abcd") == notice.user_message


def test_admin_report_lists_attempts_on_separate_lines() -> None:
    job = SimpleNamespace(
        id="123",
        user_id="user-1",
        telegram_chat_id=456,
        source_domain="instagram.com",
        source_url="https://instagram.com/reel/test",
        status="failed",
        created_at="created",
        started_at="started",
        failed_at="failed",
        title=None,
        duration_seconds=None,
        file_size_bytes=None,
    )
    notice = FailureNotice("Authentication expired.", "instagram_authentication_expired", True)

    text = _technical_failure_admin_message(
        job=job,
        notice=notice,
        error_message="[instagram_public_ytdlp] failed | [instagram_authenticated_gallery] login redirect",
    )

    assert "Reason: instagram_authentication_expired" in text
    assert "Attempts/error:\n[instagram_public_ytdlp] failed\n- [instagram_authenticated_gallery] login redirect" in text
