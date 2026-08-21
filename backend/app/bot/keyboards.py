"""Инлайн-клавиатуры бота."""
from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu(lang: str) -> InlineKeyboardMarkup:
    from aiogram.types import WebAppInfo

    from app.bot.texts import t
    from app.core.config import get_settings

    b = InlineKeyboardBuilder()
    # Кнопка Mini App (если настроен URL)
    webapp_url = get_settings().webapp_url
    if webapp_url and webapp_url.startswith("https"):
        b.button(text=t(lang, "webapp_open"), web_app=WebAppInfo(url=webapp_url))
    b.button(text=t(lang, "buy"), callback_data="buy")
    b.button(text=t(lang, "my_proxies"), callback_data="my_proxies")
    b.button(text=t(lang, "balance"), callback_data="balance")
    b.button(text=t(lang, "orders"), callback_data="orders")
    b.button(text=t(lang, "referrals"), callback_data="referrals")
    b.button(text=t(lang, "support"), callback_data="support")
    b.button(text=t(lang, "settings"), callback_data="settings")
    b.adjust(1, 2, 2, 2)
    return b.as_markup()


def back_button(lang: str, to: str = "menu") -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "back"), callback_data=to)
    return b.as_markup()


def types_menu(lang: str, products) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for p in products:
        b.button(text=f"{p.icon or ''} {p.name}".strip(), callback_data=f"type:{p.provider_key}")
    b.adjust(1)
    return b.as_markup()


def countries_menu(lang: str, countries) -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    for c in countries:
        label = f"{c.name}"
        if c.available < 0:
            label += f" · {t(lang, 'in_stock_any')}"
        elif c.available > 0:
            label += f" · {t(lang, 'in_stock', n=c.available)}"
        else:
            label += f" · {t(lang, 'out_of_stock')}"
        b.button(text=label, callback_data=f"country:{c.provider}:{c.provider_code}")
    b.button(text=t(lang, "back"), callback_data="buy")
    b.adjust(1)
    return b.as_markup()


def periods_menu(lang: str, periods: list[int], back: str) -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    for p in periods:
        b.button(text=t(lang, "period_days", n=p), callback_data=f"period:{p}")
    b.button(text=t(lang, "back"), callback_data=back)
    b.adjust(2)
    return b.as_markup()


def count_menu(lang: str, back: str) -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    for n in (1, 5, 10, 25, 50, 100):
        b.button(text=str(n), callback_data=f"count:{n}")
    b.button(text=t(lang, "back"), callback_data=back)
    b.adjust(3)
    return b.as_markup()


def protocol_menu(lang: str, back: str) -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    b.button(text="HTTPS", callback_data="proto:https")
    b.button(text="SOCKS5", callback_data="proto:socks5")
    b.button(text=t(lang, "back"), callback_data=back)
    b.adjust(2)
    return b.as_markup()


def item_preview_menu(lang: str, back: str) -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "add_to_cart"), callback_data="cart:add")
    b.button(text=t(lang, "buy_now"), callback_data="cart:buynow")
    b.button(text=t(lang, "back"), callback_data=back)
    b.adjust(2)
    return b.as_markup()


def checkout_menu(lang: str) -> InlineKeyboardMarkup:
    from app.bot.texts import t

    b = InlineKeyboardBuilder()
    b.button(text=t(lang, "pay_card"), callback_data="pay:card")
    b.button(text=t(lang, "pay_crypto"), callback_data="pay:crypto")
    b.button(text=t(lang, "pay_balance"), callback_data="pay:balance")
    b.button(text=t(lang, "promo"), callback_data="promo:enter")
    b.button(text=t(lang, "back"), callback_data="cart:view")
    b.adjust(2, 2, 1)
    return b.as_markup()
