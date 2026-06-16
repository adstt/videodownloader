from types import SimpleNamespace

from app.bot.handlers import _feedback_header, _parse_positive_int_arg, _short, _user_label


def test_parse_positive_int_arg_defaults_without_arg() -> None:
    assert _parse_positive_int_arg("/users", default=10, maximum=25) == 10


def test_parse_positive_int_arg_clamps_maximum() -> None:
    assert _parse_positive_int_arg("/users 999", default=10, maximum=25) == 25


def test_short_truncates_long_text() -> None:
    assert _short("abcdef", 4) == "abc…"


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
