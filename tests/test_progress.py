from types import SimpleNamespace

import pytest

import app.services.progress as progress_module
from app.services.progress import TelegramProgressReporter, format_elapsed


class FakeBot:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def send_message(self, chat_id: int, text: str):
        self.calls.append(("send", chat_id, text))
        return SimpleNamespace(message_id=456)

    async def edit_message_text(self, text: str, *, chat_id: int, message_id: int):
        self.calls.append(("edit", chat_id, message_id, text))


def test_format_elapsed() -> None:
    assert format_elapsed(0) == "00:00"
    assert format_elapsed(65.9) == "01:05"
    assert format_elapsed(3661) == "01:01:01"


def test_progress_reporter_counts_down_then_finishes(monkeypatch) -> None:
    now = 100.0
    monkeypatch.setattr(progress_module.time, "monotonic", lambda: now)
    reporter = TelegramProgressReporter(FakeBot(), 123, 456)
    reporter.phase = "⬆️ Uploading…"
    reporter.deadline = 105.0

    assert reporter._text().endswith("≈00:05")
    now = 104.1
    assert reporter._text().endswith("≈00:01")
    now = 105.1
    assert reporter._text().endswith("Finishing up…")


@pytest.mark.asyncio
async def test_progress_reporter_edits_existing_message_through_phases() -> None:
    bot = FakeBot()
    reporter = TelegramProgressReporter(bot, 123, 456, update_interval_seconds=60)

    await reporter.start("⬇️ Downloading…")
    await reporter.set_phase("⬆️ Uploading…", estimated_seconds=15)
    await reporter.finish("✅ Upload complete")

    assert [call[0] for call in bot.calls] == ["edit", "edit", "edit"]
    assert "Downloading" in bot.calls[0][3]
    assert "Uploading" in bot.calls[1][3]
    assert "Estimated time remaining" in bot.calls[1][3]
    assert "Total time" in bot.calls[2][3]


@pytest.mark.asyncio
async def test_progress_reporter_can_create_missing_message() -> None:
    bot = FakeBot()
    reporter = TelegramProgressReporter(bot, 123, None, update_interval_seconds=60)

    await reporter.start("⬇️ Downloading…")
    await reporter.close()

    assert bot.calls[0][0] == "send"
    assert reporter.message_id == 456
