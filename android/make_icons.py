# -*- coding: utf-8 -*-
"""生成发送端（被控端）图标：assets_src/sender_src.png -> res/mipmap-*/ic_launcher*.png 与自适应图标"""
import os

from PIL import Image, ImageDraw

RR = 0.22
FG_RATIO = 0.74
LEGACY = {"mipmap-mdpi": 48, "mipmap-hdpi": 72, "mipmap-xhdpi": 96,
          "mipmap-xxhdpi": 144, "mipmap-xxxhdpi": 192}
ADAPTIVE = {"mipmap-mdpi": 108, "mipmap-hdpi": 162, "mipmap-xhdpi": 216,
            "mipmap-xxhdpi": 324, "mipmap-xxxhdpi": 432}

ADAPTIVE_XML = """<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_launcher_background" />
    <foreground android:drawable="@mipmap/ic_launcher_fg" />
</adaptive-icon>
"""

COLORS_XML = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="ic_launcher_background">#FFFFFF</color>
</resources>
"""


def rounded(im, size, rr=RR):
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


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    src = square(Image.open(os.path.join(base, "assets_src", "sender_src.png")))

    for folder, size in LEGACY.items():
        out = os.path.join(base, "res", folder)
        os.makedirs(out, exist_ok=True)
        rounded(src, size).save(os.path.join(out, "ic_launcher.png"))

    for folder, canvas in ADAPTIVE.items():
        out = os.path.join(base, "res", folder)
        os.makedirs(out, exist_ok=True)
        side = int(round(canvas * FG_RATIO))
        art = src.convert("RGBA").resize((side, side), Image.LANCZOS)
        plate = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
        off = (canvas - side) // 2
        plate.paste(art, (off, off), art)
        plate.save(os.path.join(out, "ic_launcher_fg.png"))

    write(os.path.join(base, "res", "values", "colors.xml"), COLORS_XML)
    write(os.path.join(base, "res", "mipmap-anydpi-v26", "ic_launcher.xml"), ADAPTIVE_XML)
    print("launcher icons ok")


if __name__ == "__main__":
    main()
