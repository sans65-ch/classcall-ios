# -*- coding: utf-8 -*-
"""生成接收端（控制端）程序图标：assets/app_src.png -> assets/app.png + assets/app.ico"""
import os

from PIL import Image, ImageDraw

RR = 0.21
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def rounded(im, size, rr=RR):
    """按圆角矩形裁切并缩放，四角透明。"""
    base = im.convert("RGBA").resize((size, size), Image.LANCZOS)
    ss = 4
    mask = Image.new("L", (size * ss, size * ss), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size * ss - 1, size * ss - 1), radius=int(size * ss * rr), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)
    return out


def square(im):
    im = im.convert("RGB")
    w, h = im.size
    s = min(w, h)
    left, top = (w - s) // 2, (h - s) // 2
    return im.crop((left, top, left + s, top + s))


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    assets = os.path.join(base, "assets")
    src = square(Image.open(os.path.join(assets, "app_src.png")))
    master = rounded(src, 256)
    master.save(os.path.join(assets, "app.png"))
    master.save(os.path.join(assets, "app.ico"), sizes=ICO_SIZES)
    print("icon ok ->", os.path.join(assets, "app.ico"))


if __name__ == "__main__":
    main()
