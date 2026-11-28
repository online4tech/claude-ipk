#!/usr/bin/env python3
"""Generates the UI images of the Toolkit (img/*.png). Dev-time only: the PNGs are shipped, this script is not.
Sizes are in *logical* units of the 960x600 layout; every image is rendered at 2x so it stays sharp on Full HD
(the skin scales them down on 1280x720 skins with scale="1")."""
import math
import os
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions", "Online4TechToolkit")
OUT = os.path.join(PKG, "img")
BOLD = os.path.join(PKG, "fonts", "Tajawal-Bold.ttf")
K = 2          # render scale
SS = 4         # supersampling


def hexc(h, a=255):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def vgrad(w, h, top, bottom):
    img = Image.new("RGBA", (w, h))
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(4))
        for x in range(w):
            px[x, y] = c
    return img


def hgrad(w, h, left, right):
    img = Image.new("RGBA", (w, h))
    px = img.load()
    for x in range(w):
        t = x / max(1, w - 1)
        c = tuple(int(left[i] + (right[i] - left[i]) * t) for i in range(4))
        for y in range(h):
            px[x, y] = c
    return img


def rmask(w, h, r):
    m = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), r * SS, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def rounded(w, h, r, fill_img, border=None, bw=2):
    """fill_img: RGBA image (w,h); border: RGBA colour or image."""
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    base.paste(fill_img, (0, 0), rmask(w, h, r))
    if border is not None:
        outer = rmask(w, h, r)
        inner = Image.new("L", (w, h), 0)
        inner.paste(rmask(w - 2 * bw, h - 2 * bw, max(1, r - bw)), (bw, bw))
        ring = Image.new("L", (w, h), 0)
        ring.paste(outer, (0, 0))
        ring = Image.composite(Image.new("L", (w, h), 0), ring, inner)
        b = border if isinstance(border, Image.Image) else Image.new("RGBA", (w, h), border)
        base.paste(b, (0, 0), ring)
    return base


def glow(img, color, radius, strength=1.0):
    pad = radius * 3
    big = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))
    alpha = Image.new("L", big.size, 0)
    alpha.paste(img.split()[3], (pad, pad))
    alpha = alpha.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * strength)))
    big.paste(Image.new("RGBA", big.size, color), (0, 0), alpha)
    big.alpha_composite(img, (pad, pad))
    return big


def save(img, name):
    os.makedirs(OUT, exist_ok=True)
    img.save(os.path.join(OUT, name), optimize=True)
    print(name, img.size)


# ------------------------------------------------------------------ background
def background():
    w, h = 960 * K, 600 * K
    bg = vgrad(w, h, hexc("#061030"), hexc("#0A1E4C"))
    d = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dd = ImageDraw.Draw(d)
    dd.ellipse((-300 * K, -380 * K, 520 * K, 260 * K), fill=hexc("#2B6BFF", 120))      # blue light, top left
    dd.ellipse((600 * K, 360 * K, 1250 * K, 880 * K), fill=hexc("#E5233B", 70))          # brand red, bottom right
    d = d.filter(ImageFilter.GaussianBlur(120 * K))
    bg.alpha_composite(d)
    # header glass band
    band = Image.new("RGBA", (w, 74 * K), (255, 255, 255, 14))
    bg.alpha_composite(band, (0, 0))
    line = hgrad(w, 3 * K, hexc("#E5233B", 255), hexc("#E5233B", 0))
    bg.alpha_composite(line, (0, 72 * K))
    line2 = hgrad(w, 1 * K, hexc("#FFFFFF", 0), hexc("#FFFFFF", 40))
    bg.alpha_composite(line2, (0, 74 * K))
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(bg, (0, 0), rmask(w, h, 22 * K))
    border = Image.new("RGBA", (w, h), hexc("#3B5EA8", 150))
    ring = Image.new("L", (w, h), 0)
    ring.paste(rmask(w, h, 22 * K), (0, 0))
    inner = Image.new("L", (w, h), 0)
    inner.paste(rmask(w - 4, h - 4, 22 * K - 2), (2, 2))
    ring = Image.composite(Image.new("L", (w, h), 0), ring, inner)
    out.paste(border, (0, 0), ring)
    save(out, "bg.png")


def panel(name, lw, lh, r=16, fill_a=205):
    w, h = lw * K, lh * K
    fill = vgrad(w, h, hexc("#10224F", fill_a), hexc("#0B1A3F", fill_a))
    save(rounded(w, h, r * K, fill, hexc("#2C4A8C", 200), 2), name)


def card():
    w, h = 288 * K, 176 * K
    fill = vgrad(w, h, hexc("#16295A", 240), hexc("#0D1B42", 240))
    save(rounded(w, h, 18 * K, fill, hexc("#2C4A8C", 220), 2), "card.png")
    # focus: lighter card + glowing cyan->blue border, 10 logical px margin for the glow
    pad = 10 * K
    fw, fh = w + pad * 2, h + pad * 2
    fill2 = vgrad(w, h, hexc("#24468F", 255), hexc("#142E6B", 255))
    border = hgrad(w, h, hexc("#46C2FF"), hexc("#3D6BFF"))
    card_sel = rounded(w, h, 18 * K, fill2, border, 4)
    g = glow(card_sel, hexc("#3D8BFF", 255), 9 * K, 1.6)
    canvas = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    gx, gy = (g.width - fw) // 2, (g.height - fh) // 2
    canvas.alpha_composite(g.crop((gx, gy, gx + fw, gy + fh)))
    save(canvas, "focus.png")


# ------------------------------------------------------------------ icons
def badge(c1, c2):
    s = 64 * K * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse((2 * SS, 2 * SS, s - 2 * SS, s - 2 * SS), fill=255)
    grad = vgrad(s, s, hexc(c1), hexc(c2))
    img.paste(grad, (0, 0), mask)
    hl = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(hl).ellipse((s * 0.12, s * 0.06, s * 0.88, s * 0.52), fill=(255, 255, 255, 38))
    img.alpha_composite(Image.composite(hl, Image.new("RGBA", (s, s), (0, 0, 0, 0)), mask))
    return img, ImageDraw.Draw(img), s


def finish_icon(img, name):
    save(img.resize((64 * K, 64 * K), Image.LANCZOS), name)


W = (255, 255, 255, 255)


def icon_backup():
    img, d, s = badge("#3DA5FF", "#1E57D8")
    u = s / 64.0
    d.rounded_rectangle((16 * u, 38 * u, 48 * u, 50 * u), 4 * u, fill=W)                 # drive
    d.ellipse((41 * u, 42.5 * u, 45 * u, 46.5 * u), fill=hexc("#1E57D8"))
    d.rectangle((29 * u, 13 * u, 35 * u, 29 * u), fill=W)                                # arrow down
    d.polygon([(20 * u, 27 * u), (44 * u, 27 * u), (32 * u, 38 * u)], fill=W)
    finish_icon(img, "icon_backup.png")


def icon_safe():
    img, d, s = badge("#37D67A", "#13924A")
    u = s / 64.0
    d.polygon([(32 * u, 12 * u), (49 * u, 18 * u), (49 * u, 33 * u), (32 * u, 52 * u), (15 * u, 33 * u), (15 * u, 18 * u)], fill=W)
    d.line([(23 * u, 32 * u), (30 * u, 39 * u), (42 * u, 25 * u)], fill=hexc("#13924A"), width=int(5 * u), joint="curve")
    finish_icon(img, "icon_safe.png")


def icon_crash():
    img, d, s = badge("#FFB02E", "#E8590C")
    u = s / 64.0
    d.polygon([(32 * u, 13 * u), (52 * u, 48 * u), (12 * u, 48 * u)], fill=W)
    d.rounded_rectangle((29.5 * u, 24 * u, 34.5 * u, 38 * u), 2 * u, fill=hexc("#E8590C"))
    d.ellipse((29.5 * u, 40.5 * u, 34.5 * u, 45.5 * u), fill=hexc("#E8590C"))
    finish_icon(img, "icon_crash.png")


def icon_tg():
    img, d, s = badge("#37B7F5", "#1B7FD1")
    u = s / 64.0
    d.polygon([(13 * u, 31 * u), (51 * u, 15 * u), (43 * u, 50 * u), (32 * u, 41 * u), (25 * u, 47 * u), (25 * u, 38 * u)], fill=W)
    d.polygon([(25 * u, 38 * u), (46 * u, 21 * u), (29 * u, 40 * u)], fill=hexc("#A9D8F5"))
    finish_icon(img, "icon_tg.png")


def icon_lang():
    img, d, s = badge("#B77BFF", "#6A32D4")
    u = s / 64.0
    d.ellipse((14 * u, 14 * u, 50 * u, 50 * u), outline=W, width=int(3.2 * u))
    d.ellipse((24 * u, 14 * u, 40 * u, 50 * u), outline=W, width=int(3 * u))
    d.line([(14 * u, 32 * u), (50 * u, 32 * u)], fill=W, width=int(3 * u))
    d.line([(17 * u, 23 * u), (47 * u, 23 * u)], fill=W, width=int(2.4 * u))
    d.line([(17 * u, 41 * u), (47 * u, 41 * u)], fill=W, width=int(2.4 * u))
    finish_icon(img, "icon_lang.png")


def icon_about():
    img, d, s = badge("#FF6B7F", "#D81F3C")
    u = s / 64.0
    d.ellipse((28 * u, 14 * u, 36 * u, 22 * u), fill=W)
    d.rounded_rectangle((28 * u, 26 * u, 36 * u, 50 * u), 3 * u, fill=W)
    finish_icon(img, "icon_about.png")


def logo():
    w = 48 * K
    s = w * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = vgrad(s, s, hexc("#E5233B"), hexc("#9E0F26"))
    img.paste(grad, (0, 0), rmask(s, s, 12 * K * SS))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(BOLD, int(s * 0.38))
    d.text((s / 2, s / 2 + s * 0.02), "O4T", font=f, fill=W, anchor="mm")
    save(img.resize((w, w), Image.LANCZOS), "logo.png")


def pills():
    for name, col in (("red", "#E5233B"), ("green", "#25B25A"), ("yellow", "#E0B21C"), ("blue", "#2F7BFF")):
        w, h = 216 * K, 38 * K
        fill = vgrad(w, h, hexc("#14295C", 235), hexc("#0C1A42", 235))
        img = rounded(w, h, 19 * K, fill, hexc(col, 200), 2)
        dd = ImageDraw.Draw(img)
        dd.ellipse((14 * K, h / 2 - 5 * K, 24 * K, h / 2 + 5 * K), fill=hexc(col))
        save(img, "btn_%s.png" % name)
        from PIL import ImageOps
        save(ImageOps.mirror(img), "btn_%s_r.png" % name)       # dot on the right for Arabic


def plugin_icon():
    """120x60 icon for the plugin menu."""
    w, h = 120, 60
    img = vgrad(w * 2, h * 2, hexc("#0B2A6B"), hexc("#061030"))
    d = ImageDraw.Draw(img)
    d.rectangle((0, h * 2 - 6, w * 2, h * 2), fill=hexc("#E5233B"))
    f = ImageFont.truetype(BOLD, 52)
    d.text((w, h - 8), "O4T", font=f, fill=W, anchor="mm")
    f2 = ImageFont.truetype(BOLD, 24)
    d.text((w, h + 36), "TOOLKIT", font=f2, fill=hexc("#8FB4FF"), anchor="mm")
    save(img.resize((w, h), Image.LANCZOS), "../plugin.png")


if __name__ == "__main__":
    background()
    panel("panel.png", 912, 452)
    panel("strip.png", 912, 40, 12, 190)
    card()
    for fn in (icon_backup, icon_safe, icon_crash, icon_tg, icon_lang, icon_about):
        fn()
    logo()
    pills()
    plugin_icon()
