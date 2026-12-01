#!/usr/bin/env python3
"""Build the paged dashboard theme (portrait 320x480) from your pages.py.

Usage: smartscreen-build                  (config: $SMARTSCREEN_CONFIG, default ~/.config/smartscreen)
Then:  smartscreen-upload ~/.config/smartscreen/build/img.dat --yes

Every text on screen except frames is a number widget with a custom font:
  word widgets: glyph k = page k's text (title, labels, units, page counter)
  value widgets: digits, left-aligned; the '-' glyph is a huge blank so -1 = blank
  DEC_ROW value: firmware fixed-point mode (value/1024, one decimal)
Outputs img.dat, slots.json, preview.png (all pages with sample values).
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

from . import themefmt
from . import pagekit as K


FONT_CANDIDATES = [  # (regular, bold) monospace fonts, first one present wins
    ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
    ("/usr/share/fonts/TTF/DejaVuSansMono.ttf", "/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf"),          # Arch
    ("/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf",
     "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono-Bold.ttf"),                               # Fedora
    (os.path.expandvars(r"%WINDIR%\Fonts\consola.ttf"), os.path.expandvars(r"%WINDIR%\Fonts\consolab.ttf")),  # Windows
    ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Menlo.ttc"),                            # macOS
]


def find_fonts():
    env = os.environ.get("SMARTSCREEN_FONT"), os.environ.get("SMARTSCREEN_FONT_BOLD")
    if env[0]:
        return env[0], env[1] or env[0]
    for reg, bold in FONT_CANDIDATES:
        if os.path.exists(reg):
            return reg, bold if os.path.exists(bold) else reg
    sys.exit("no monospace font found; set SMARTSCREEN_FONT (and SMARTSCREEN_FONT_BOLD) to .ttf paths")


def main():

    P = K.load_pages()
    HERE = K.build_dir()  # everything is written here

    MONO, MONO_B = find_fonts()
    W, H = 320, 480
    BG, FRAME, GRID = (6, 9, 6), (60, 85, 60), (25, 35, 25)
    LAB, VAL, HEAD, RED = (140, 165, 140), (120, 255, 140), (200, 215, 200), (255, 80, 70)
    OUT = os.path.join(HERE, "glyphs")
    os.makedirs(OUT, exist_ok=True)

    bg = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(bg)
    elements, slots, fonts = [], {}, {}


    def glyph_font(texts, path, size, tag):
        """12 glyphs (0-9 . -) from texts; '-' is a 400px blank. Returns (files, h)."""
        f = ImageFont.truetype(path, size)
        asc, desc = f.getmetrics()
        h = asc + desc
        files = []
        for k in range(12):
            t = texts[k] if k < len(texts) else ""
            w = 400 if k == 11 else max(1, int(f.getlength(t)) + 1 if t else 1)
            im = Image.new("L", (w, h), 0)
            if t and k != 11:
                ImageDraw.Draw(im).text((0, 0), t, font=f, fill=255)
            p = f"{tag}_{k}.png"
            im.save(os.path.join(OUT, p))
            files.append(os.path.join("glyphs", p))
        return files, h, f


    def widget(name, x, y, w, texts, path, size, color, align=0, dec=False, tag=None):
        files, h, f = glyph_font(texts, path, size, tag or name)
        slots[name] = len(slots) + 1
        elements.append(dict(type="number", x=x, y=y, w=w, h=h, slot=slots[name], flag=align,
                             color_raw=themefmt.color565(color), unk14=(0x01FF if dec else 0x00FF),
                             glyph_h=h, glyphs=files, _texts=texts, _font=(path, size), _color=color, _dec=dec))
        return h


    DIGITS = list("0123456789.-")
    fmt = K.fmt
    V = K.vocab(P)

    # ---------------------------------------------------------------- header
    widget("title", 8, 6, 150, V["title"], MONO_B, 24, HEAD)
    widget("status", 150, 12, 74, V["status"], MONO_B, 15, RED)
    cf = ImageFont.truetype(MONO_B, 24)
    cw = int(cf.getlength("0"))
    cx = W - 8 - int(cw * 4.6)
    widget("clock_h", cx, 6, cw * 2 + 1, DIGITS, MONO_B, 24, VAL, align=2, tag="clk")
    d.text((cx + cw * 2 - 1, 6), ":", font=cf, fill=VAL)
    widget("clock_m10", cx + int(cw * 2.6), 6, cw + 1, DIGITS, MONO_B, 24, VAL, tag="clk")
    widget("clock_m1", cx + int(cw * 3.6), 6, cw + 1, DIGITS, MONO_B, 24, VAL, tag="clk")
    d.line((4, 40, W - 5, 40), fill=FRAME)
    d.rectangle((3, 44, W - 4, H - 22), outline=FRAME)
    widget("page", W - 60, H - 19, 52, V["page"], MONO, 14, LAB)

    # ---------------------------------------------------------------- rows
    Y0, PITCH = 48, 58
    LX, VX, UX = 10, 100, 214
    for r in range(K.ROWS):
        y = Y0 + r * PITCH
        lab, unit = V[f"r{r}_label"], V[f"r{r}_unit"]
        widget(f"r{r}_label", LX, y + 18, VX - LX - 4, lab, MONO, 19, LAB)
        if r == K.WORD_ROW:
            widget(f"r{r}_value", VX, y + 15, W - VX - 10, P.WORDS, MONO_B, 23, VAL)
        else:
            widget(f"r{r}_value", VX, y + 4, UX - VX - 4, DIGITS, MONO_B, 40, VAL, dec=(r == K.DEC_ROW),
                   tag="val")
            widget(f"r{r}_unit", UX, y + 20, W - UX - 8, unit, MONO, 16, LAB)
        if r < K.ROWS - 1:
            d.line((10, y + PITCH - 2, W - 11, y + PITCH - 2), fill=GRID)
    # keep the slot budget honest
    assert len(elements) <= 27, f"{len(elements)} widgets: the firmware only loads ~30 records (27 widgets + header/idle/background)"

    # ---------------------------------------------------------------- idle animation (dim scanline logo)
    idle_frames = []
    for k in range(2):
        im = Image.new("RGB", (W, H), BG)
        dd = ImageDraw.Draw(im)
        dd.text((W // 2, H // 2), "waiting for data" + ("_" if k else " "), font=ImageFont.truetype(MONO, 16),
                fill=LAB, anchor="mm")
        p = f"idle{k}.png"
        im.save(os.path.join(OUT, p))
        idle_frames.append(os.path.join("glyphs", p))

    bg.save(os.path.join(OUT, "bg.png"))
    theme = {"dir": 1, "elements": [
        {"type": "idle", "id": 0, "x": 0, "y": 0, "w": W, "h": H, "t1": 1500, "t2": 500, "frames": idle_frames},
        {"type": "background", "id": 0, "x": 0, "y": 0, "w": W, "h": H, "color_raw": 0,
         "frames": [os.path.join("glyphs", "bg.png")]},
    ] + [{**{k: v for k, v in e.items() if not k.startswith("_")}, "id": i + 1} for i, e in enumerate(elements)]}
    open(os.path.join(HERE, "img.dat"), "wb").write(themefmt.compile_theme(theme, HERE))
    json.dump(slots, open(os.path.join(HERE, "slots.json"), "w"), indent=1)
    json.dump(V, open(os.path.join(HERE, "vocab.json"), "w"), indent=1)  # daemon maps text -> glyph index


    # ---------------------------------------------------------------- preview
    def render(values):
        im = bg.copy()
        pd = ImageDraw.Draw(im)
        for e in elements:
            name = next(n for n, s in slots.items() if s == e["slot"])
            v = values.get(name, -1)
            if v < 0:
                continue
            f = ImageFont.truetype(*e["_font"])
            if e["_texts"] is DIGITS:
                s = f"{int(v / 1024 * 10) / 10:g}" if e["_dec"] else str(v)
            else:
                s = e["_texts"][v] if v < len(e["_texts"]) else ""
            x = e["x"] + (e["w"] - f.getlength(s) if e["flag"] == 2 else 0)
            pd.text((x, e["y"]), s, font=f, fill=e["_color"])
        return im


    def sample(pi, offline=False):
        import datetime
        n = datetime.datetime.now()
        v = {"title": pi, "page": V["page"].index(f"{pi + 1}/{len(P.PAGES)}"), "status": 1 if offline else -1,
             "clock_h": n.hour, "clock_m10": n.minute // 10, "clock_m1": n.minute % 10}
        # sample values: the first DEMO scene if pages.py has one, else 42 / 4.2 everywhere
        S = {}
        for vals in (next(iter(P.DEMO.values())) if P.DEMO else {}).values():
            S.update(vals)
        for r, row in enumerate(P.PAGES[pi]["rows"]):
            v[f"r{r}_label"] = V[f"r{r}_label"].index(fmt(K.alts(row[0])[0])) if row else -1
            v[f"r{r}_unit"] = V[f"r{r}_unit"].index(fmt(K.alts(row[2])[0])) if row and not offline else -1
            val = (S.get(row[1], 0 if r == K.WORD_ROW else (4.2 if r == K.DEC_ROW else 42))
                   if row and not offline else None)
            v[f"r{r}_value"] = -1 if val is None else (int(round(val, 1) * 1024 + 52) if r == K.DEC_ROW else int(val))
        return v


    shots = [render(sample(i)) for i in range(len(P.PAGES))] + [render(sample(0, offline=True))]
    sheet = Image.new("RGB", (len(shots) * (W + 12), H), (30, 30, 30))
    for i, s in enumerate(shots):
        sheet.paste(s, (i * (W + 12), 0))
    sheet.save(os.path.join(HERE, "preview.png"))
    print(f"{len(elements)} widgets, {len(slots)} slots, img.dat {os.path.getsize(os.path.join(HERE, 'img.dat'))} bytes")


if __name__ == "__main__":
    main()
