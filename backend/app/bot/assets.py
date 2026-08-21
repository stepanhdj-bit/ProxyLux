"""Ассеты бота: стикеры (file_id Telegram) и баннеры (локальные файлы).

Стикерпак: https://t.me/addstickers/proxylux_by_fluxsave1_bot («ProxyLux 🦝»).
file_id валидны только для этого бота.
"""
from __future__ import annotations

from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"

STICKERS = {
    "hello": "CAACAgEAAxUAAWqHOwrQge2gLo0_v14KjpLEiwJNAALzCAACF9I4ROzNOoWeQ9V7PQQ",
    "success": "CAACAgEAAxUAAWqHO1GGjRP5kii3_sTYKb0H0UxNAAJgCAACTYc5RFbe_0r7_bg0PQQ",
    "error": "CAACAgEAAxUAAWqHO0Bw7ts5EJbCHxy3n-ue-kdQAALEBgACG204ROLCey2ZMNLMPQQ",
    "rocket": "CAACAgEAAxUAAWqHO0I76ld-rE1w1JRnDj45FhGvAAIZCAACe585RIbcetok7nTAPQQ",
}

BANNERS = {
    "welcome": ASSETS_DIR / "banner_welcome.jpg",
    "catalog": ASSETS_DIR / "banner_catalog.jpg",
    "proxies": ASSETS_DIR / "banner_proxies.jpg",
}

STICKER_SET_NAME = "proxylux_by_fluxsave1_bot"
STICKER_SET_LINK = "https://t.me/addstickers/proxylux_by_fluxsave1_bot"
