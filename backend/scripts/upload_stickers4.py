"""Добавление оставшихся стикеров с ретраями и паузами."""
from __future__ import annotations

import json
import os
import time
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
            up = client.post(
                f"{base}/uploadStickerFile",
                data={"user_id": admin_id, "sticker_format": "static"},
                files={"sticker": (filename, fh, "image/png")},
            ).json()
        fid = up["result"]["file_id"]

        ok = False
        for attempt in range(5):
            add = client.post(
                f"{base}/addStickerToSet",
                data={
                    "user_id": admin_id,
                    "name": NAME,
                    "sticker": json.dumps({"sticker": fid, "format": "static", "emoji_list": emoji}),
                },
            ).json()
            if add.get("ok"):
                ok = True
                break
            print(f"retry {attempt+1} for {filename}: {add.get('description')}")
            time.sleep(3)
        print(f"{filename}: added={ok}")

    st = client.get(f"{base}/getStickerSet", params={"name": NAME}).json()
    print("\nSTICKER SET:", st["result"]["name"], "—", st["result"]["title"],
          "| stickers:", len(st["result"]["stickers"]))
    print("FINAL FILE_IDS:")
    for s in st["result"]["stickers"]:
        print(f"{s['emoji']}: {s['file_id']}")


if __name__ == "__main__":
    main()
