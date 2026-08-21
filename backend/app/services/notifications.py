"""Уведомления: Telegram-сообщения (текст + стикеры) пользователям и админам."""
from __future__ import annotations

import logging
from typing import Protocol, runtime_checkable

from app.core.config import get_settings

log = logging.getLogger("app.notifications")


@runtime_checkable
class Notifier(Protocol):
    async def send(self, telegram_id: int, text: str, reply_markup=None) -> None: ...
    async def send_sticker(self, telegram_id: int, sticker_file_id: str) -> None: ...
    async def notify_admins(self, text: str) -> None: ...


class TelegramNotifier:
    """Отправка через aiogram Bot."""

    def __init__(self, bot):
        self._bot = bot

    async def send(self, telegram_id: int, text: str, reply_markup=None) -> None:
        try:
            await self._bot.send_message(telegram_id, text, reply_markup=reply_markup)
        except Exception as exc:  # noqa: BLE001 — пользователь мог заблокировать бота
            log.warning("failed to send telegram message", extra={"error": str(exc)})

    async def send_sticker(self, telegram_id: int, sticker_file_id: str) -> None:
        try:
            await self._bot.send_sticker(telegram_id, sticker_file_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("failed to send sticker", extra={"error": str(exc)})

    async def notify_admins(self, text: str) -> None:
        for admin_id in get_settings().admin_ids:
            await self.send(admin_id, text)


class LogNotifier:
    """Фолбэк без Telegram (worker/dev/тесты): пишет в лог."""

    def __init__(self):
        self.sent: list[tuple[int, str]] = []
        self.admin_notified: list[str] = []

    async def send(self, telegram_id: int, text: str, reply_markup=None) -> None:
        self.sent.append((telegram_id, text))
        log.info("notify user", extra={"telegram_id": telegram_id})

    async def send_sticker(self, telegram_id: int, sticker_file_id: str) -> None:
        log.info("notify sticker", extra={"telegram_id": telegram_id})

    async def notify_admins(self, text: str) -> None:
        self.admin_notified.append(text)
        log.info("notify admins", extra={"text": text[:200]})


_bot_cache = None


def build_notifier(bot=None) -> Notifier:
    """TelegramNotifier (если есть bot или BOT_TOKEN), иначе LogNotifier."""
    global _bot_cache
    if bot is not None:
        return TelegramNotifier(bot)
    if get_settings().bot_token:
        if _bot_cache is None:
            from aiogram import Bot

            _bot_cache = Bot(token=get_settings().bot_token)
        return TelegramNotifier(_bot_cache)
    return LogNotifier()
