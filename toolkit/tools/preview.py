#!/usr/bin/env python3
"""Dev preview: paints the dashboard / list from the real layout numbers (needs Pillow with raqm for Arabic)."""
import os, sys, tempfile
root = tempfile.mkdtemp(); os.environ["O4T_ROOT"] = root; os.makedirs(root + "/etc/enigma2")
PKG = os.path.join(os.path.dirname(__file__), "..", "plugin", "usr", "lib", "enigma2", "python", "Plugins", "Extensions")
sys.path.insert(0, PKG)
from PIL import Image, ImageDraw, ImageFont, features
from Online4TechToolkit import i18n
IMG = PKG + "/Online4TechToolkit/img/"; FONTS = PKG + "/Online4TechToolkit/fonts/"
K = 2
def font(bold, size): return ImageFont.truetype(FONTS + ("Tajawal-Bold.ttf" if bold else "Tajawal-Medium.ttf"), size * K)
def X(x, w): return 960 - x - w if i18n.is_rtl() else x
def text(d, x, y, w, h, s, size, color, bold=False, align=None):
    f = font(bold, size); rtl = i18n.is_rtl()
    align = align or ("right" if rtl else "left")
    ax = X(x, w) if align else x
    px = ax * K if align == "left" else (ax + w) * K
    d.text((px, (y + h / 2) * K), s, font=f, fill=color, anchor=("l" if align == "left" else "r") + "m",
           direction="rtl" if rtl else "ltr", language="ar" if rtl else "en")
def paste(bg, name, x, y, w=None, mirror=True):
    im = Image.open(IMG + name).convert("RGBA")
    ww = w if w is not None else im.width // K
    bg.alpha_composite(im, (int((X(x, ww) if mirror else x) * K), int(y * K)))
def common(bg, d, title, sub):
    paste(bg, "logo.png", 24, 12, 48); text(d, 86, 8, 600, 36, title, 28, "#FFFFFF", True); text(d, 86, 42, 600, 24, sub, 16, "#8FB4FF")
    text(d, 700, 20, 236, 30, i18n.tr("brand"), 17, "#E5233B", True, "left" if i18n.is_rtl() else "right")
def pills(bg, d, labels):
    for i, (k, t) in enumerate(zip(("red", "green", "yellow", "blue"), labels)):
        if not t: continue
        paste(bg, "btn_%s%s.png" % (k, "_r" if i18n.is_rtl() else ""), 24 + i * 228, 552, 216)
        text(d, 24 + i * 228 + 38, 556, 164, 30, t, 18, "#E8F0FF")
def main(lang, out):
    i18n.set_lang(lang); tr = i18n.tr
    bg = Image.open(IMG + "bg.png").convert("RGBA"); d = ImageDraw.Draw(bg)
    common(bg, d, "Online4Tech Toolkit  v1.1.0", tr("hint.main"))
    for i, k in enumerate(("backup", "safe", "crash", "tg", "lang", "about")):
        cx, cy = 24 + (i % 3) * 312, 100 + (i // 3) * 200
        paste(bg, "card.png", cx, cy, 288)
        if i == 1: paste(bg, "focus.png", cx - 10, cy - 10, 308)
        paste(bg, "icon_%s.png" % k, cx + 20, cy + 18, 64)
        text(d, cx + 20, cy + 96, 248, 34, tr("m." + k), 25, "#FFFFFF", True); text(d, cx + 20, cy + 132, 248, 30, tr("m." + k + ".s"), 16, "#9FB7E8")
    paste(bg, "strip.png", 24, 492, 912)
    text(d, 44, 492, 872, 40, "   •   ".join([tr("stat.flash", "212 MB"), tr("stat.backup", "2026-11-26"), tr("stat.guard", tr("stat.guard.idle"))]), 17, "#BFD2FF")
    pills(bg, d, (tr("b.exit"), tr("b.backup_now"), tr("b.language"), tr("b.about")))
    bg.convert("RGB").resize((960, 600), Image.LANCZOS).save(out)
def listing(lang, out):
    i18n.set_lang(lang); tr = i18n.tr
    bg = Image.open(IMG + "bg.png").convert("RGBA"); d = ImageDraw.Draw(bg)
    common(bg, d, tr("bk.pick_where"), ""); paste(bg, "panel.png", 24, 92, 912)
    rows = [(tr("bk.k.usb") + tr("bk.current"), tr("bk.free", "14.2 GB"), "/media/usb"), (tr("bk.k.hdd"), tr("bk.free", "412.0 GB"), "/media/hdd"),
            (tr("bk.k.tmp"), tr("bk.tmp"), "/tmp"), (tr("bk.custom"), tr("bk.custom.s"), "")]
    for i, (t, s_, side) in enumerate(rows):
        y = 106 + i * 72
        if i == 0:
            hl = Image.new("RGBA", (880 * K, 68 * K), (0x2A, 0x55, 0xB0, 255)); bg.alpha_composite(hl, (int(X(40, 880) * K), y * K))
        tw = 880 - 36 - (390 if side else 0)
        text(d, 58, y + 7, tw, 34, t, 24, "#FFFFFF", True); text(d, 58, y + 41, 844, 26, s_, 17, "#DCE9FF" if i == 0 else "#8FB4FF")
        if side:
            sx = 58 if i18n.is_rtl() else 40 + 880 - 18 - 380
            d.text(((sx + (0 if i18n.is_rtl() else 380)) * K, (y + 24) * K), side, font=font(False, 17), fill="#BFD2FF",
                   anchor=("l" if i18n.is_rtl() else "r") + "m")
    pills(bg, d, (tr("b.back"), tr("b.select"), "", ""))
    bg.convert("RGB").resize((960, 600), Image.LANCZOS).save(out)
if __name__ == "__main__":
    print("raqm:", features.check("raqm"))
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp"
    main("ar", out + "/main_ar.png"); main("en", out + "/main_en.png"); listing("ar", out + "/list_ar.png"); listing("en", out + "/list_en.png")
