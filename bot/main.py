"""Botni ishga tushirish nuqtasi.

    python -m bot.main
"""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

from . import scheduler
from .config import config
from .handlers import router

log = logging.getLogger("manga-asistent")

COMMANDS = [
    BotCommand(command="reja", description="Bugungi 3 ta vazifa"),
    BotCommand(command="yakun", description="Kun yakuni"),
    BotCommand(command="holat", description="Bugungi holat"),
    BotCommand(command="eslatmalar", description="Kutilayotgan eslatmalar"),
    BotCommand(command="sozlama", description="Sozlamalar"),
    BotCommand(command="jim", description="Eslatmalarni o'chirish"),
    BotCommand(command="gapir", description="Eslatmalarni yoqish"),
    BotCommand(command="tozala", description="Suhbat tarixini tozalash"),
    BotCommand(command="yordam", description="Yordam"),
]


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    config.validate()

    # parse_mode ataylab o'chirilgan: model matni Markdown belgilari bilan
    # kelishi mumkin va Telegram uni rad etadi.
    bot = Bot(
        token=config.telegram_token,
        default=DefaultBotProperties(parse_mode=None),
    )
    dp = Dispatcher()
    dp.include_router(router)

    me = await bot.get_me()
    log.info("Bot ishga tushdi: @%s (id=%s)", me.username, me.id)
    log.info("Model: %s, effort: %s", config.model, config.effort)
    log.info("Ma'lumotlar fayli: %s", config.data_file)
    if config.allowed_user_ids:
        log.info("Ruxsat etilgan ID'lar: %s", sorted(config.allowed_user_ids))
    else:
        log.warning("ALLOWED_USER_IDS bo'sh — bot hamma uchun ochiq!")

    await bot.set_my_commands(COMMANDS)

    ticker = asyncio.create_task(scheduler.run(bot), name="scheduler")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        ticker.cancel()
        try:
            await ticker
        except asyncio.CancelledError:
            pass
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("To'xtatildi")
