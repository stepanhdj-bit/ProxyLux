"""Регрессия: обычный /start (без рефералки) у нового пользователя.

Воспроизводит UnboundLocalError, который возникал в cmd_start:
импорт `select` был только в ветке реферальной ссылки, а использовался
в ветке «оповещение админа о новом пользователе».
"""
from __future__ import annotations


class FakeMessage:
    def __init__(self):
        self.stickers: list[str] = []
        self.photos: list[str] = []
        self.texts: list[str] = []

    async def answer_sticker(self, sticker, **kw):
        self.stickers.append(sticker)

    async def answer_photo(self, photo, **kw):
        self.photos.append(str(photo))

    async def answer(self, text, **kw):
        self.texts.append(text)


class FakeCommand:
    args = None


class FakeState:
    async def clear(self):
        pass

    async def update_data(self, **kw):
        pass


class FakeBot:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


class FakeFromUser:
    id = 999_001
    username = "regression_user"
    first_name = "Regression"
    last_name = None
    language_code = "ru"


async def test_start_new_user_no_ref_does_not_crash(session):
    """Точный путь, падавший с UnboundLocalError: /start без ref_, created=True."""
    from app.bot.handlers.common import cmd_start

    message = FakeMessage()
    bot = FakeBot()
    state = FakeState()
    data = {
        "session": session,
        "event_from_user": FakeFromUser(),
        "bot": bot,
    }

    # Не должен кидать UnboundLocalError (и никакое другое исключение)
    await cmd_start(message, FakeCommand(), state, **data)
    await session.commit()

    # Пользователь создан, welcome отправлен (стикер/баннер или текст-фолбэк)
    assert message.stickers or message.photos or message.texts
    # Админ-оповещение о новом пользователе отправлено (в fake-бота)
    assert len(bot.sent) == 1
    assert "999001" in bot.sent[0][1]


async def test_start_with_ref_links_referral(session):
    """Реферальная глубокая ссылка: /start ref_XXX привязывает реферера."""
    from app.bot.handlers.common import cmd_start
    from app.models import Referral, User
    from app.services.users import get_or_create_user
    from sqlalchemy import select

    # Реферер
    referrer, _ = await get_or_create_user(session, telegram_id=111_111,
                                           username="referrer", language_code="ru")
    await session.commit()

    class RefCommand:
        args = f"ref_{referrer.referral_code}"

    message = FakeMessage()
    bot = FakeBot()
    data = {"session": session, "event_from_user": FakeFromUser(), "bot": bot}

    await cmd_start(message, RefCommand(), FakeState(), **data)
    await session.commit()

    user = await session.scalar(select(User).where(User.telegram_id == 999_001))
    assert user.referrer_id == referrer.id
    ref = await session.scalar(select(Referral).where(Referral.referred_id == user.id))
    assert ref is not None
    assert ref.referrer_id == referrer.id
