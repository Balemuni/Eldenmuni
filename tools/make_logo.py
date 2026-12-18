"""Eldenmuni logo (own design: golden compass rose inside a double ring with a coop twin-star).

Writes web/logo.png (512), web/favicon.png (64) and assets/eldenmuni.ico (16..256).
"""
import math, os
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
S = 1024
GOLD, GOLD_HI, GOLD_LO = (232, 196, 110), (255, 236, 170), (150, 112, 45)


def star(d, cx, cy, r_out, r_in, n, rot, fill):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = rot + i * math.pi / n
        pts.append((cx + r * math.sin(a), cy - r * math.cos(a)))
    d.polygon(pts, fill=fill)


def logo():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    c = S / 2
    # glow
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((90, 90, S - 90, S - 90), fill=(255, 200, 90, 120))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(60)))
    d = ImageDraw.Draw(im)
    # dark disc + double ring
    d.ellipse((110, 110, S - 110, S - 110), fill=(22, 18, 12, 255))
    d.ellipse((110, 110, S - 110, S - 110), outline=GOLD, width=22)
    d.ellipse((170, 170, S - 170, S - 170), outline=GOLD_LO, width=8)
    # tick marks like a map compass
    for i in range(72):
        a = i * math.pi / 36
        r1, r2 = 330, 330 - (34 if i % 9 == 0 else 16)
        w = 8 if i % 9 == 0 else 4
        d.line((c + r1 * math.sin(a), c - r1 * math.cos(a), c + r2 * math.sin(a), c - r2 * math.cos(a)),
               fill=GOLD_LO if i % 9 else GOLD, width=w)
    # compass rose: long 4-point star, short diagonal star
    star(d, c, c, 300, 70, 4, math.pi / 4, GOLD_LO)
    star(d, c, c, 380, 80, 4, 0, GOLD)
    # light half of each long ray for a bevelled look
    for k in range(4):
        a = k * math.pi / 2
        tip = (c + 380 * math.sin(a), c - 380 * math.cos(a))
        side = (c + 80 * math.sin(a + math.pi / 4), c - 80 * math.cos(a + math.pi / 4))
        d.polygon([tip, side, (c, c)], fill=GOLD_HI)
    # centre: ring (the "grace") with two small stars = you + your partner
    d.ellipse((c - 92, c - 92, c + 92, c + 92), fill=(22, 18, 12, 255), outline=GOLD_HI, width=14)
    star(d, c - 30, c + 6, 46, 16, 4, 0, GOLD_HI)
    star(d, c + 36, c - 22, 30, 10, 4, 0, (150, 200, 255, 255))
    return im


def main():
    im = logo()
    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
    im.resize((512, 512), Image.LANCZOS).save(os.path.join(ROOT, "web", "logo.png"))
    im.resize((64, 64), Image.LANCZOS).save(os.path.join(ROOT, "web", "favicon.png"))
    im.save(os.path.join(ROOT, "assets", "eldenmuni.ico"),
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    main()
