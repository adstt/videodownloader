import asyncio
import logging

from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from app.bot import messages
from app.bot.router import router
from app.config import get_settings
from app.logging_config import setup_logging
from app.services.telegram_client import create_bot

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    bot = create_bot(settings)
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(router)
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Start the bot"),
            BotCommand(command="help", description="How to use the bot"),
            BotCommand(command="feedback", description="Send feedback to the owner"),
            BotCommand(command="limits", description="Show download limits"),
        ]
    )
    await bot.set_my_description(messages.BOT_DESCRIPTION)
    await bot.set_my_short_description(messages.BOT_SHORT_DESCRIPTION)
    logger.info("bot_starting")
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
