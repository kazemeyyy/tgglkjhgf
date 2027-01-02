import asyncio
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import ErrorEvent

from .admin import router as admin_router
from .config import load_config
from .cryptopay import CryptoPay
from .db import Database
from .handlers import router
from .panel import router as panel_router
from .payments import watch_payments

log = logging.getLogger("bot")


def setup_logging() -> None:
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler("logs/bot.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"),
        ],
    )


async def main() -> None:
    setup_logging()
    config = load_config()
    db = Database(config.db_path)
    await db.connect(config.default_price)
    bot = Bot(config.token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(admin_router)  # раньше общего, иначе команды перехватит он
    dp.include_router(panel_router)
    dp.include_router(router)

    @dp.errors()
    async def on_error(event: ErrorEvent):
        log.error("Ошибка обработчика", exc_info=event.exception)
        await db.log_error(repr(event.exception))
        if event.update.callback_query:
            await event.update.callback_query.answer("Произошла ошибка, попробуйте ещё раз", show_alert=True)
        elif event.update.message:
            await event.update.message.answer("Произошла ошибка, попробуйте ещё раз.")

    crypto = CryptoPay(config.crypto_token, config.testnet)
    watcher = None
    try:
        await crypto.check_token()  # неверный токен виден сразу при запуске
        watcher = asyncio.create_task(watch_payments(bot, db, crypto, config))
        await dp.start_polling(bot, db=db, config=config, crypto=crypto)
    finally:
        if watcher:
            watcher.cancel()
        await crypto.close()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
