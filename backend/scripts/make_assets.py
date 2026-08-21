"""Сборка баннеров v2.

- Шрифт: Montserrat (variable, поддержка кириллицы) — Poppins кириллицу НЕ содержит.
- Layout: сплошная тёмная подложка слева (текст всегда читаем), арт справа.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FONTS = ASSETS / "fonts"
MONTSERRAT = FONTS / "Montserrat-Variable.ttf"

ACCENT = (99, 102, 241)
ACCENT2 = (168, 85, 247)
WHITE = (255, 255, 255)
SOFT = (206, 213, 228)
DARK = (9, 11, 20)


def font(weight: int, size: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(MONTSERRAT), size)
    f.set_variation_by_axes([weight])
    return f


def cover(src: Image.Image, w: int, h: int) -> Image.Image:
    sw, sh = src.size
    scale = max(w / sw, h / sh)
    nw, nh = int(sw * scale + 0.5), int(sh * scale + 0.5)
    img = src.resize((nw, nh), Image.LANCZOS)
    left = (nw - w) // 2
    top = (nh - h) // 2
    return img.crop((left, top, left + w, top + h))


def gradient(size, c1, c2):
    w, h = size
    img = Image.new("RGB", size)
    px = img.load()
    for x in range(w):
        t = x / max(1, w - 1)
        col = tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3))
        for y in range(h):
            px[x, y] = col
    return img


def make_banner(art_path: Path, out_path: Path, title: str, subtitle: str) -> None:
    W, H = 1600, 640
    art = cover(Image.open(art_path).convert("RGB"), W, H).filter(ImageFilter.GaussianBlur(0.3))

    # Сплошная тёмная подложка слева → плавный фейд в арт
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    solid_until = int(W * 0.62)
    fade_until = int(W * 0.80)
    for x in range(W):
        if x < solid_until:
            alpha = 246
        elif x < fade_until:
            alpha = int(246 * (1 - (x - solid_until) / (fade_until - solid_until)))
        else:
            alpha = 0
        d.line([(x, 0), (x, H)], fill=(*DARK, alpha))

    img = Image.alpha_composite(art.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(img)

    # Бренд-бейдж
    draw.rounded_rectangle([70, 60, 300, 130], radius=35, fill=(255, 255, 255, 26))
    draw.text((118, 85), "PROXYLUX", font=font(700, 30), fill=WHITE)

    # Заголовок
    draw.text((70, 168), title, font=font(800, 82), fill=WHITE,
              stroke_width=3, stroke_fill=DARK)

    # Подзаголовок
    draw.text((74, 282), subtitle, font=font(500, 30), fill=SOFT,
              stroke_width=1, stroke_fill=DARK)

    # Акцентная полоса
    img.paste(gradient((440, 12), ACCENT, ACCENT2), (76, 380))

    # Мини-фичи
    feats = ["Мгновенная выдача", "HTTP / SOCKS5", "Приватные IP"]
    x = 76
    for feat in feats:
        w_txt = int(draw.textlength(feat, font=font(600, 24)))
        draw.rounded_rectangle([x, 428, x + w_txt + 44, 478], radius=25,
                               fill=(255, 255, 255, 22))
        draw.text((x + 22, 444), feat, font=font(600, 24), fill=WHITE)
        x += w_txt + 60

    img.convert("RGB").save(out_path, "JPEG", quality=93)
    print("banner:", out_path.name)


if __name__ == "__main__":
    make_banner(ASSETS / "art_welcome.png", ASSETS / "banner_welcome.jpg",
                "Прокси для любых задач", "Приватные, shared и IPv6 — мгновенная выдача")
    make_banner(ASSETS / "art_catalog.png", ASSETS / "banner_catalog.jpg",
                "Каталог прокси", "Реальные цены и наличие — онлайн")
    make_banner(ASSETS / "art_proxies.png", ASSETS / "banner_proxies.jpg",
                "Мои прокси", "Все ваши прокси в одном месте")
