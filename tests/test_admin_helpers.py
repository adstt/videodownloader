from types import SimpleNamespace

from app.bot import messages
from app.bot.keyboards import ADMIN_REPORT_BUTTON, HELP_BUTTON, menu_keyboard
from app.bot.handlers import (
    _feedback_header,
    _format_dt,
    _message_chunks,
    _parse_positive_int_arg,
    _parse_positive_int_args,
    _pct,
    _report_windows,
    _short,
    _user_label,
)


def test_parse_positive_int_arg_defaults_without_arg() -> None:
    assert _parse_positive_int_arg("/users", default=10, maximum=25) == 10


def test_parse_positive_int_arg_clamps_maximum() -> None:
    assert _parse_positive_int_arg("/users 999", default=10, maximum=25) == 25


def test_parse_positive_int_args_uses_defaults_and_clamps() -> None:
    assert _parse_positive_int_args("/usage", defaults=(30, 15), maximums=(365, 30)) == (30, 15)
    assert _parse_positive_int_args("/usage 999 999", defaults=(30, 15), maximums=(365, 30)) == (365, 30)


def test_short_truncates_long_text() -> None:
    assert _short("abcdef", 4) == "abc…"


def test_pct_handles_empty_and_normal_values() -> None:
    assert _pct(1, 4) == "25%"
    assert _pct(1, 0) == "0%"


def test_format_dt_shortens_timestamp() -> None:
    assert _format_dt("2026-07-15 07:50:30.123+00") == "2026-07-15 07:50"
    assert _format_dt(None) == "-"


def test_report_windows_defaults_to_7_and_30_days() -> None:
    assert _report_windows("/report") == (7, 30)
    assert _report_windows("📊 Report") == (7, 30)
    assert _report_windows("/report 14") == (14,)


def test_message_chunks_split_without_losing_lines() -> None:
    chunks = _message_chunks(["header", "abc", "def", "ghi"], max_chars=10)

    assert chunks == ["header\nabc", "def\nghi"]


def test_admin_menu_includes_admin_report_button() -> None:
    keyboard = menu_keyboard(is_admin=True)
    labels = [button.text for row in keyboard.keyboard for button in row]
    assert ADMIN_REPORT_BUTTON in labels
    assert HELP_BUTTON in labels


def test_user_menu_hides_admin_report_button() -> None:
    keyboard = menu_keyboard(is_admin=False)
    labels = [button.text for row in keyboard.keyboard for button in row]
    assert ADMIN_REPORT_BUTTON not in labels
    assert HELP_BUTTON in labels


def test_user_label_prefers_username() -> None:
    assert _user_label(telegram_id=123, username="alice", first_name="Alice") == "123 (@alice)"


def test_feedback_header_includes_user_context() -> None:
    message = SimpleNamespace(
        from_user=SimpleNamespace(
            id=123,
            username="alice",
            first_name="Alice",
            last_name="Smith",
            language_code="en",
        )
    )
    header = _feedback_header(message)
    assert "New bot feedback" in header
    assert "Telegram ID: 123" in header
    assert "Username: @alice" in header


def test_format_limits_reflects_configured_capabilities() -> None:
    settings = SimpleNamespace(
        max_duration_seconds=600,
        max_file_mb=49,
        max_media_items=10,
        daily_free_download_limit=10,
        max_active_jobs_per_user=2,
        failure_cooldown_threshold=3,
        failure_cooldown_window_minutes=30,
        failure_cooldown_minutes=30,
    )

    text = messages.format_limits(settings)

    assert "TikTok, YouTube, Instagram, Kick, and X/Twitter" in text
    assert "photos" in text
    assert "public stories" in text
    assert "Max video length: 10 minutes" in text
    assert "Max media items: 10" in text
    assert "Active jobs: 2" in text
