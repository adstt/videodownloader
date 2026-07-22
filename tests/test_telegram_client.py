import pytest

from app.services.telegram_client import create_bot

pytestmark = pytest.mark.asyncio


class Settings:
    bot_token = "123456:test"
    telegram_api_base_url = None
    telegram_api_is_local = False
    telegram_request_timeout_seconds = 123


async def test_create_bot_uses_default_api_without_base_url() -> None:
    bot = create_bot(Settings())

    try:
        assert bot.session.api.base == "https://api.telegram.org/bot{token}/{method}"
        assert bot.session.api.is_local is False
        assert bot.session.timeout == 123
    finally:
        await bot.session.close()


async def test_create_bot_uses_local_api_when_configured() -> None:
    settings = Settings()
    settings.telegram_api_base_url = "http://telegram-bot-api:8081"
    settings.telegram_api_is_local = True

    bot = create_bot(settings)

    try:
        assert bot.session.api.base == "http://telegram-bot-api:8081/bot{token}/{method}"
        assert bot.session.api.is_local is True
        assert bot.session.timeout == 123
    finally:
        await bot.session.close()
