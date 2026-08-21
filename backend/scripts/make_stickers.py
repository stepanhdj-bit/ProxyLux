"""Прозрачные стикеры: удаление фона (rembg, модель u2net) → PNG 512x512 с альфой."""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from rembg import new_session, remove

ASSETS = Path(__file__).resolve().parents[1] / "assets"
NAMES = ["sticker_hello", "sticker_success", "sticker_error", "sticker_rocket"]


def main() -> None:
    session = new_session("u2net")  # лёгкая модель (~170 МБ)
    for name in NAMES:
        src = ASSETS / f"{name}.png"
        dst = ASSETS / f"{name}_512.png"
        img = Image.open(src).convert("RGB")
        out = remove(img, session=session)  # RGBA, прозрачный фон
        out = out.resize((512, 512), Image.LANCZOS)
        out.save(dst, "PNG")
        alpha = out.getchannel("A")
        opaque = sum(1 for p in alpha.getdata() if p > 10)
        print(f"{name}: 512x512, opaque={opaque} ({opaque/512/512*100:.1f}%)")


if __name__ == "__main__":
    main()
