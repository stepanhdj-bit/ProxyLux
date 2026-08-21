"""Загрузка стикеров в Telegram и создание стикерпака для бота.

Запуск:
    BOT_TOKEN=xxx ADMIN_TG_ID=123 .venv/bin/python scripts/upload_stickers.py
Выводит file_id каждого стикера и имя пака.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

ASSETS = Path(__file__).resolve().parents[1] / "assets"
API = "https://api.telegram.org/bot{token}"

STICKERS = [
    ("sticker_hello_512.png", ["👋", "🦝"]),
    ("sticker_success_512.png", ["✅"]),
    ("sticker_error_512.png", ["😢"]),
    ("sticker_rocket_512.png", ["🚀"]),
]


def main() -> None:
    token = os.environ.get("BOT_TOKEN", "").strip()
    admin_id = int(os.environ.get("ADMIN_TG_ID", "0"))
    if not token or not admin_id:
        print("ERROR: set BOT_TOKEN and ADMIN_TG_ID")
        sys.exit(2)

    base = API.format(token=token)
    client = httpx.Client(timeout=60)

    # 1. Загрузка файлов
    file_ids = []
    for filename, _emoji in STICKERS:
        path = ASSETS / filename
        with open(path, "rb") as fh:
            r = client.post(
                f"{base}/uploadStickerFile",
                data={"user_id": admin_id, "sticker_format": "static"},
                files={"sticker": (filename, fh, "image/png")},
            )
        data = r.json()
        if not data.get("ok"):
            print("upload failed:", filename, data)
            sys.exit(1)
        fid = data["result"]["file_id"]
        file_ids.append(fid)
        print(f"uploaded {filename}: {fid[:30]}...")

    # 2. Создание пака (первый стикер)
    name = "proxylux_by_fluxsave1_bot"
    stickers_json = json.dumps([
        {"sticker": file_ids[0], "format": "static", "emoji_list": STICKERS[0][1]},
    ])
    r = client.post(
        f"{base}/createNewStickerSet",
        data={
            "user_id": admin_id,
            "name": name,
            "title": "ProxyLux 🦝",
            "sticker_type": "regular",
            "stickers": stickers_json,
        },
    )
    data = r.json()
    if not data.get("ok"):
        print("createNewStickerSet failed:", data)
        sys.exit(1)
    print("sticker set created:", data["result"].get("name"))

    # 3. Остальные стикеры
    for fid, (_, emoji) in zip(file_ids[1:], STICKERS[1:]):
        r = client.post(
            f"{base}/addStickerToSet",
            data={
                "user_id": admin_id,
                "name": name,
                "sticker": json.dumps({"sticker": fid, "format": "static", "emoji_list": emoji}),
            },
        )
        if not r.json().get("ok"):
            print("addStickerToSet failed:", r.json())

    print("\nFILE_IDS:")
    for (filename, emoji), fid in zip(STICKERS, file_ids):
        print(f"  {filename} ({emoji}): {fid}")


if __name__ == "__main__":
    main()
