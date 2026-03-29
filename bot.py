import asyncio
import logging
import time

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Update

from app.config import BOT_TOKEN
from app.db import init_db
from app.handlers.user import router as user_router
from app.handlers.admin import router as admin_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)
_last_seen_cache: dict[int, float] = {}
_last_seen_window = 30.0


async def on_startup(bot: Bot):
    await init_db()
    logger.info("✅ Database initialized")
    me = await bot.get_me()
    logger.info(f"🤖 Bot started: @{me.username}")


async def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN is not set in .env file!")

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)

    # Middleware: update last_seen + typing action
    @dp.update.outer_middleware()
    async def activity_middleware(handler, event: Update, data: dict):
        from app.db import upsert_user
        user = None
        if event.message:
            user = event.message.from_user
        elif event.callback_query:
            user = event.callback_query.from_user
        if user:
            now = time.monotonic()
            last = _last_seen_cache.get(user.id, 0.0)
            if now - last >= _last_seen_window:
                _last_seen_cache[user.id] = now
                await upsert_user(user.id, user.username, user.first_name)
        try:
            return await handler(event, data)
        except TelegramBadRequest as e:
            # Inline callback eskirgan yoki bekor bo'lgan holatlarda xatoni yutamiz
            msg = str(e)
            if "query is too old" in msg or "query ID is invalid" in msg:
                logger.warning("⚠️ Callback eskirgan: %s", msg)
                return
            raise
        except Exception:
            logger.exception("Unhandled error")
            if event.callback_query:
                try:
                    await event.callback_query.answer("❌ Xatolik yuz berdi", show_alert=True)
                except Exception:
                    pass
            return

    # Register routers (admin first to avoid conflicts)
    dp.include_router(admin_router)
    dp.include_router(user_router)

    await on_startup(bot)

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        logger.info("Bot stopped.")


if __name__ == "__main__":
    asyncio.run(main())
