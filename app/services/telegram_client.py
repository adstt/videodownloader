from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

from app.config import Settings


def create_bot(settings: Settings) -> Bot:
    session_kwargs = {"timeout": settings.telegram_request_timeout_seconds}
    if not settings.telegram_api_base_url:
        return Bot(token=settings.bot_token, session=AiohttpSession(**session_kwargs))

    api_server = TelegramAPIServer.from_base(
        settings.telegram_api_base_url,
        is_local=settings.telegram_api_is_local,
    )
    return Bot(token=settings.bot_token, session=AiohttpSession(api=api_server, **session_kwargs))
