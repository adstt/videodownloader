import asyncio

from aiogram import Bot

from app.config import get_settings


async def main() -> None:
    settings = get_settings()
    bot = Bot(token=settings.bot_token)
    try:
        logged_out = await bot.log_out()
        print(f"logOut returned: {logged_out}")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
