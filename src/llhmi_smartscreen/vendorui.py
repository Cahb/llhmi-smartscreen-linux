#!/usr/bin/env python3
"""smartscreen-ui: convert a vendor theme (.ui + images, from the vendor app's theme_* folders) to img.dat.

  smartscreen-ui "theme_ROG03/ROG03.ui" out_dir/            -> out_dir/img.dat + preview.png
  smartscreen-ui ... --rotate 180                           screen header direction (0/90/180/270)
  smartscreen-ui ... --xml                                  just dump the decrypted XML

Vendor .ui files are RC4-encrypted XML (fixed key from the vendor app). Mapping:
  background image      -> background
  StaticText            -> baked into the background (it never changes)
  Number                -> number widget on the same slot (fastSensor = vendor tag), same font/colour/align
  ProgressBar           -> colour progress bar on the same slot
  DateTime              -> digit widgets on CLOCK_SLOTS, fed by smartscreen-vendor
Fonts: the theme's font if installed (fc-match), else a metric-compatible stand-in (Arial -> Liberation Sans).
The firmware loads ~30 records, so at most ~27 widgets: extra widgets are dropped with a warning.
"""
import argparse
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

from . import themefmt

KEY = b"This product is designed by OuJianbo,zhe ge chan pin shi gzbkey she ji de"
MAX_WIDGETS = 27
# digit slots for date/time widgets (outside the vendor's 1..20 sensor tags)
CLOCK_SLOTS = {"h10": 40, "h1": 41, "n10": 42, "n1": 43, "s10": 44, "s1": 45,
               "yyyy": 46, "m10": 47, "m1": 48, "d10": 49, "d1": 50}


def rc4(data, key=KEY):
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 0xFF
        s[i], s[j] = s[j], s[i]
    out, i, j = bytearray(), 0, 0
    for b in data:
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) & 0xFF])
    return bytes(out)


def decrypt_ui(path):
    return rc4(open(path, "rb").read()).decode("utf-8")


# ---------------------------------------------------------------- fonts
_FALLBACK = {"arial": "Liberation Sans", "microsoft yahei": "Noto Sans CJK SC", "simhei": "Noto Sans CJK SC",
             "consolas": "DejaVu Sans Mono", "times new roman": "Liberation Serif"}


def font_file(name, bold):
    """Best TTF for a Windows font name: installed copy, else a stand-in. Works on Linux and Windows."""
    if sys.platform == "win32":
        base = os.path.expandvars(r"%WINDIR%\Fonts")
        guess = {"arial": ("arial.ttf", "arialbd.ttf")}.get(name.lower())
        if guess:
            f = os.path.join(base, guess[1 if bold else 0])
            if os.path.exists(f):
                return f
        return os.path.join(base, "arialbd.ttf" if bold else "arial.ttf")
    for query in (name, _FALLBACK.get(name.lower(), "DejaVu Sans")):
        try:
            f = subprocess.run(["fc-match", "-f", "%{file}", f"{query}:{'bold' if bold else 'regular'}"],
                               capture_output=True, text=True, timeout=5).stdout.strip()
            if f and os.path.exists(f):
                return f
        except (OSError, subprocess.SubprocessError):
            pass
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def qt_font(fe):
    """<font> element -> (PIL font, rgb). Qt point sizes at 96 dpi -> pixels."""
    name = fe.findtext("fontName", "Arial")
    bold = fe.findtext("bold", "0") == "1"
    px = max(6, round(int(fe.findtext("fontSize", "12")) * 96 / 72))
    return ImageFont.truetype(font_file(name, bold), px), argb(fe.findtext("fontColor", "ffffffff"))


def argb(hexstr):
    v = int(hexstr, 16)
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def geom(w):
    g = w.find("geometry")
    return tuple(int(g.findtext(k)) for k in ("x", "y", "width", "height"))


# ---------------------------------------------------------------- conversion
def parse_remap(items):
    """["11=7", "12=51:dec"] -> {gid: (slot, dec or None)}"""
    out = {}
    for it in items or []:
        gid, rest = it.split("=")
        slot, _, flag = rest.partition(":")
        out[int(gid)] = (int(slot), True if flag == "dec" else None)
    return out


def convert(ui_path, out_dir, rotate=0, remap=None):
    remap = remap or {}
    root = ET.fromstring(decrypt_ui(ui_path))
    base = os.path.dirname(os.path.abspath(ui_path))
    gdir = os.path.join(out_dir, "glyphs")
    os.makedirs(gdir, exist_ok=True)
    parent = root.find("widgetParent")
    pw, ph = int(parent.find("geometry").findtext("width")), int(parent.find("geometry").findtext("height"))
    bg_path = parent.findtext("backgroundImagePath", "")
    bg_col = argb(parent.findtext("backgroundColor", "ff000000"))
    if bg_path:
        bg = Image.open(os.path.join(base, bg_path.replace("\\", "/"))).convert("RGB").resize((pw, ph))
    else:  # a theme must have a background or the panel shows garbage
        bg = Image.new("RGB", (pw, ph), bg_col)
    d = ImageDraw.Draw(bg)
    elements, nglyph, warn = [], [0], []

    def glyph_set(font, digits_only=False):
        files = []
        for k, ch in enumerate("0123456789.-"):
            if ch == "-":   # huge blank '-' so a value of -1 blanks the widget (see PROTOCOL.md)
                im = Image.new("L", (400, 1), 0)
            else:
                w = max(1, int(font.getlength(ch)))
                asc, desc = font.getmetrics()
                im = Image.new("L", (w, asc + desc), 0)
                ImageDraw.Draw(im).text((0, 0), ch, font=font, fill=255)
            f = os.path.join("glyphs", f"g{nglyph[0]}_{k}.png")
            im.save(os.path.join(out_dir, f))
            files.append(f)
        nglyph[0] += 1
        asc, desc = font.getmetrics()
        h = asc + desc
        for k, f in enumerate(files):  # all glyphs need the same height
            p = os.path.join(out_dir, f)
            im = Image.open(p)
            if im.height != h:
                im2 = Image.new("L", (im.width, h), 0)
                im2.paste(im, (0, 0))
                im2.save(p)
        return files, h

    def number(x, y, w, slot, font, color, align, dec=False, vcenter_h=None):
        files, h = glyph_set(font)
        if vcenter_h:
            y += max(0, (vcenter_h - h) // 2)
        elements.append(dict(type="number", x=x, y=y, w=w, h=h, slot=slot, flag=align,
                             color_raw=themefmt.color565(color), unk14=0x01FF if dec else 0x00FF,
                             glyph_h=h, glyphs=files))

    for w in root.iter("widget"):
        t = w.get("type")
        x, y, ww, hh = geom(w)
        if w.findtext("isHide", "0") == "1":
            continue
        fe = w.find("font")
        if t == "2" and fe is not None:  # static text -> bake
            font, col = qt_font(fe)
            text = fe.findtext("text", "")
            tw = font.getlength(text)
            al = int(w.findtext("hAlign", "0"))
            tx = x + {0: 0, 1: (ww - tw) / 2, 2: ww - tw}.get(al, 0)
            d.text((tx, y), text, font=font, fill=col)
        elif t == "5" and fe is not None:  # number
            s = w.find("sensor")
            slot = int(s.findtext("fastSensor", "0")) if s is not None else 0
            dec = s is not None and s.findtext("isDiv1204", "0") == "1"
            gid = int(w.get("globalID", -1))
            if gid in remap:
                slot, d2 = remap[gid]
                dec = dec if d2 is None else d2
            font, col = qt_font(fe)
            al = int(w.findtext("hAlign", "0"))
            number(x, y, ww, slot, font, col, {0: 0, 1: 1, 2: 2}.get(al, 0), dec)
        elif t == "3":  # progress bar
            st, s = w.find("style"), w.find("sensor")
            slot = int(s.findtext("fastSensor", "0")) if s is not None else 0
            gid = int(w.get("globalID", -1))
            if gid in remap:
                slot = remap[gid][0]
            rec = bytearray(18)
            rec[0], rec[2], rec[11] = 0x8B, slot, 1
            for off, key in ((12, "bgColor"), (14, "fgColor"), (16, "frameColor")):
                rec[off:off + 2] = themefmt.color565(argb(st.findtext(key, "ff000000"))).to_bytes(2, "big")
            elements.append(dict(type="raw", x=x, y=y, w=ww, h=hh, hex=rec.hex()))
        elif t == "6" and fe is not None:  # date/time -> digit widgets, separators baked
            font, col = qt_font(fe)
            fmt = w.findtext("dateTimeFormat", "hh:nn")
            # lay the formatted text out like the vendor would, then place a widget per field
            sample = re.sub(r"yyyy", "2026", re.sub(r"(hh|nn|ss|mm|dd)", "00", fmt))
            tw = font.getlength(sample)
            al = int(w.findtext("hAlign", "0"))
            cx = x + {0: 0, 1: (ww - tw) / 2, 2: ww - tw}.get(al, 0)
            i = 0
            asc, desc = font.getmetrics()
            ty = y + max(0, (hh - (asc + desc)) // 2) if w.findtext("vAlign", "0") == "1" else y
            while i < len(fmt):
                tok = next((t2 for t2 in ("yyyy", "hh", "nn", "ss", "mm", "dd") if fmt.startswith(t2, i)), None)
                if tok == "yyyy":
                    cw = font.getlength("2026")
                    number(int(cx), ty, int(cw) + 2, CLOCK_SLOTS["yyyy"], font, col, 0)
                    cx += cw
                    i += 4
                elif tok:
                    key = {"hh": "h", "nn": "n", "ss": "s", "mm": "m", "dd": "d"}[tok]
                    for part in ("10", "1"):
                        cw = font.getlength("0")
                        number(int(cx), ty, int(cw) + 1, CLOCK_SLOTS[key + part], font, col, 0)
                        cx += cw
                    i += 2
                else:
                    ch = fmt[i]
                    if ch.strip():
                        d.text((cx, ty), ch, font=font, fill=col)
                    cx += font.getlength(ch)
                    i += 1

    if len(elements) > MAX_WIDGETS:
        warn.append(f"{len(elements)} widgets > {MAX_WIDGETS}: dropping {len(elements) - MAX_WIDGETS} (firmware loads ~30 records)")
        elements = elements[:MAX_WIDGETS]
    bg_file = os.path.join("glyphs", "bg.png")
    bg.save(os.path.join(out_dir, bg_file))
    theme = {"dir": {0: 0, 90: 1, 180: 2, 270: 3}[rotate], "elements": [
        {"type": "idle", "id": 0, "x": 0, "y": 0, "w": pw, "h": ph, "t1": 1500, "t2": 500, "frames": [bg_file]},
        {"type": "background", "id": 0, "x": 0, "y": 0, "w": pw, "h": ph, "color_raw": 0, "frames": [bg_file]},
    ] + [{**e, "id": i + 1} for i, e in enumerate(elements)]}
    img = os.path.join(out_dir, "img.dat")
    open(img, "wb").write(themefmt.compile_theme(theme, out_dir))
    return img, len(elements), warn


def main():
    ap = argparse.ArgumentParser(description="convert a vendor .ui theme to a flashable img.dat")
    ap.add_argument("ui")
    ap.add_argument("out", nargs="?", default="vendor-theme")
    ap.add_argument("--rotate", type=int, default=0, choices=[0, 90, 180, 270])
    ap.add_argument("--xml", action="store_true", help="print the decrypted XML and exit")
    ap.add_argument("--remap", nargs="*", default=[], metavar="GID=SLOT[:dec]",
                    help="rebind widgets by globalID, e.g. 11=7 12=51:dec (fix themes wired to the wrong sensor)")
    a = ap.parse_args()
    if a.xml:
        print(decrypt_ui(a.ui))
        return
    os.makedirs(a.out, exist_ok=True)
    img, n, warn = convert(a.ui, a.out, a.rotate, parse_remap(a.remap))
    for w in warn:
        print("warning:", w, file=sys.stderr)
    from . import preview, vendor
    vals = dict(vendor.SAMPLE)
    vals.update({40: 1, 41: 5, 42: 2, 43: 2, 44: 0, 45: 8, 46: 2026, 47: 1, 48: 2, 49: 0, 50: 2,
                 51: int(4.35 * 1024), 52: int(2.61 * 1024)})
    try:
        preview.render(img, vals, os.path.join(a.out, "preview.png"))
        print(f"{n} widgets -> {img} (+ preview.png)")
    except OSError as e:  # e.g. preview.png open in an image viewer (Windows locks it); the theme is fine
        print(f"{n} widgets -> {img}  (preview.png not written: {e}; close it if it's open in a viewer)")


if __name__ == "__main__":
    main()
