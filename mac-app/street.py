"""Draws a plain street behind the gate, by day, at dusk and at night. Nobody's real home."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ART, W, H = Path(__file__).resolve().parent / "src/art", 784, 1360
LIGHT = {"day": ((58, 134, 196), (206, 230, 238), 1.0, (246, 244, 236)),
         "dusk": ((74, 70, 122), (240, 160, 118), .78, (255, 222, 170)),
         "night": ((8, 20, 48), (44, 78, 116), .46, (255, 226, 160))}


def street(name):
    top, low, sun, lamp = LIGHT[name]
    dim = lambda *c: tuple(int(v * s) for v, s in zip(c, (sun, sun, sun ** .8)))
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(900):
        k = min(1, y / 760)
        d.line((0, y, W, y), fill=tuple(int(a + (b - a) * k) for a, b in zip(top, low)))
    cloud = Image.new("L", (W, H))
    c = ImageDraw.Draw(cloud)
    for x, y, s in ((120, 330, 1), (600, 260, 1.2), (430, 520, .7)):
        for dx, dy, r in ((-70, 16, 44), (-20, -10, 62), (46, 4, 52), (96, 22, 34)):
            c.ellipse((x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s), fill=int(200 * sun))
    im.paste(Image.new("RGB", (W, H), (255, 255, 255)), mask=cloud.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(im)
    for x, r in ((40, 190), (270, 150), (500, 210), (760, 180)):
        d.ellipse((x - r, 720 - r // 2, x + r, 720 + r * 2), fill=dim(104, 148, 104))
    d.rectangle((0, 800, W, 842), fill=dim(126, 166, 102))
    d.rectangle((0, 842, W, 852), fill=dim(196, 194, 188))
    d.rectangle((0, 852, W, 932), fill=dim(122, 126, 132))
    for x in range(60, W, 180):
        d.rectangle((x, 888, x + 84, 894), fill=dim(228, 228, 222))
    d.rectangle((0, 932, W, 992), fill=dim(190, 188, 182))
    y, k = 992, 0
    while y < H:                            # the floor: tiles that grow towards the viewer
        step = 20 + k * 7
        d.rectangle((0, y, W, y + step), fill=dim(206, 192, 170) if k % 2 else dim(150, 150, 154))
        y, k = y + step, k + 1
    for x in range(-900, W + 1000, 190):
        d.line((392 + (x - 392) * .45, 992, x, H), fill=dim(128, 126, 126), width=2)
    for a, b in ((0, 110), (746, W)):       # low walls left and right, then the two gate posts
        d.rectangle((a, 730, b, 1000), fill=dim(150, 176, 200))
    for a, b in ((100, 186), (668, 754)):
        d.rectangle((a, 700, b, 1004), fill=dim(168, 194, 216))
        d.rectangle((a - 8, 690, b + 8, 712), fill=dim(186, 208, 226))
        m = (a + b) // 2
        d.ellipse((m - 24, 642, m + 24, 690), fill=lamp)
    return im


for n in LIGHT:
    street(n).save(ART / f"{n}.webp", quality=86)
