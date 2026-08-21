"""Дозагрузка стикеров в созданный пак и вывод всех file_id."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

ASSETS = Path(__file__).resolve().parents[1] / "assets"
NAME = "proxylux_by_fluxsave1_bot"

REMAINING = [
    ("sticker_success_512.png", ["✅"]),
    ("sticker_error_512.png", ["😢"]),
    ("sticker_rocket_512.png", ["🚀"]),
]


def main() -> None:
    token = os.environ["BOT_TOKEN"]
    admin_id = int(os.environ["ADMIN_TG_ID"])
    base = f"https://api.telegram.org/bot{token}"
    client = httpx.Client(timeout=60)

    for filename, emoji in REMAINING:
        with open(ASSETS / filename, "rb") as fh:
            r = client.post(
                f"{base}/uploadStickerFile",
                data={"user_id": admin_id, "sticker_format": "static"},
                files={"sticker": (filename, fh, "image/png")},
            ).json()
        if not r.get("ok"):
            print("upload failed:", filename, r)
            sys.exit(1)
        fid = r["result"]["file_id"]
        add = client.post(
            f"{base}/addStickerToSet",
            data={
                "user_id": admin_id,
                "name": NAME,
                "sticker": json.dumps({"sticker": fid, "format": "static", "emoji_list": emoji}),
            },
        ).json()
        print(f"added {filename}: ok={add.get('ok')}")

    # Полный список
    st = client.get(f"{base}/getStickerSet", params={"name": NAME}).json()
    print("\nSTICKER SET:", st["result"]["name"], "—", st["result"]["title"])
    print("FULL FILE_IDS (в порядке добавления):")
    for s in st["result"]["stickers"]:
        print(f"{s['emoji']}: {s['file_id']}")


if __name__ == "__main__":
    main()
