"""Пересоздание стикерпака с прозрачными стикерами.

1. deleteStickerSet (старый пак с фоном)
2. Загрузка прозрачных PNG
3. createNewStickerSet + addStickerToSet
4. Вывод file_id
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

ASSETS = Path(__file__).resolve().parents[1] / "assets"
NAME = "proxylux_by_fluxsave1_bot"

STICKERS = [
    ("sticker_hello_512.png", ["👋"]),
    ("sticker_success_512.png", ["✅"]),
    ("sticker_error_512.png", ["😢"]),
    ("sticker_rocket_512.png", ["🚀"]),
]


def main() -> None:
    token = os.environ["BOT_TOKEN"]
    admin_id = int(os.environ["ADMIN_TG_ID"])
    base = f"https://api.telegram.org/bot{token}"
    client = httpx.Client(timeout=60)

    # 1. Удаляем старый пак (если есть)
    r = client.post(f"{base}/deleteStickerSet", data={"name": NAME}).json()
    print("deleteStickerSet:", r.get("ok"), r.get("description", ""))

    # 2. Загрузка файлов
    file_ids = []
    for filename, emoji in STICKERS:
        with open(ASSETS / filename, "rb") as fh:
            up = client.post(
                f"{base}/uploadStickerFile",
                data={"user_id": admin_id, "sticker_format": "static"},
                files={"sticker": (filename, fh, "image/png")},
            ).json()
        if not up.get("ok"):
            print("upload failed:", filename, up)
            sys.exit(1)
        file_ids.append(up["result"]["file_id"])
        print(f"uploaded {filename}")

    # 3. Создание пака (первый стикер)
    create = client.post(
        f"{base}/createNewStickerSet",
        data={
            "user_id": admin_id,
            "name": NAME,
            "title": "ProxyLux 🦝",
            "sticker_type": "regular",
            "stickers": json.dumps([
                {"sticker": file_ids[0], "format": "static", "emoji_list": STICKERS[0][1]},
            ]),
        },
    ).json()
    if not create.get("ok"):
        print("createNewStickerSet failed:", create)
        sys.exit(1)
    print("sticker set created:", NAME)

    # 4. Остальные стикеры
    for fid, (_, emoji) in zip(file_ids[1:], STICKERS[1:]):
        add = client.post(
            f"{base}/addStickerToSet",
            data={
                "user_id": admin_id,
                "name": NAME,
                "sticker": json.dumps({"sticker": fid, "format": "static", "emoji_list": emoji}),
            },
        ).json()
        if not add.get("ok"):
            print("addStickerToSet failed:", add)

    # 5. Итог
    st = client.get(f"{base}/getStickerSet", params={"name": NAME}).json()
    print("\nSTICKER SET:", st["result"]["name"], "—", st["result"]["title"],
          "| stickers:", len(st["result"]["stickers"]))
    print("\nNEW FILE_IDS:")
    for s in st["result"]["stickers"]:
        print(f"{s['emoji']}: {s['file_id']}")


if __name__ == "__main__":
    main()
