#!/usr/bin/env python3
"""smartscreen-turing: convert a turing-smart-screen-python theme (3.5", theme.yaml) to img.dat.

  smartscreen-turing SimpleCyberpunkGauge out_dir/          fetch the theme + fonts from GitHub
  smartscreen-turing /path/to/theme_dir out_dir/            a local theme folder (fonts: --fonts DIR)
  ... --rotate 90                                           header direction for your mount

Turing themes are drawn on the PC (framebuffer); this screen only plays flashed widgets, so:
  static images / static text   -> baked into the background (theme fonts kept)
  TEXT stats                    -> number widgets in the theme's font, colour and size
                                   (monospace padding reproduced by right-aligning; units baked)
  GRAPH (horizontal bars)       -> colour progress bars
  RADIAL gauges                 -> 10-step gauge widget: pre-drawn arcs as glyphs (one colour),
                                   track baked into the background, value text in the middle
  LINE_GRAPH, custom stats      -> dropped (warned)
Values come from smartscreen-vendor (vendor tags 1..20, clock 40..50, GHz 51/52, gauge steps 100+tag).
"""
import argparse
import json
import math
import os
import sys
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

from . import themefmt

REPO_RAW = "https://raw.githubusercontent.com/mathoudebine/turing-smart-screen-python/main/res"
MAX_WIDGETS = 27
GAUGE_BASE = 100   # gauge widget slot = 100 + vendor tag (value = 0..9 steps)

# turing STATS path -> (slot, decimal mode, format width (chars) or None, unit)
STAT_MAP = {
    "CPU.PERCENTAGE": (3, False, 3, "%"),
    "CPU.TEMPERATURE": (1, False, 3, "°C"),
    "CPU.FREQUENCY": (51, True, 4, " GHz"),
    "GPU.PERCENTAGE": (7, False, 3, "%"),
    "GPU.TEMPERATURE": (5, False, 3, "°C"),
    "GPU.FREQUENCY": (52, True, 4, " GHz"),
    "GPU.MEMORY_USED": (9, False, 5, " M"),
    "MEMORY.VIRTUAL.PERCENT_TEXT": (12, False, 3, "%"),
    "MEMORY.VIRTUAL.GRAPH": (12, False, None, ""),
    "MEMORY.VIRTUAL.RADIAL": (12, False, None, "%"),
    "MEMORY.VIRTUAL.USED": (10, False, 5, " M"),
    "MEMORY.VIRTUAL.FREE": (11, False, 5, " M"),
    "DISK.USED.PERCENT_TEXT": (17, False, 3, "%"),
    "DISK.USED.GRAPH": (17, False, None, ""),
    "DISK.USED.RADIAL": (17, False, None, "%"),
    "DISK.USED.TEXT": (15, False, 4, " G"),
    "DISK.FREE.TEXT": (16, False, 4, " G"),
    "NET.UPLOAD": (18, False, 5, " K/s"),
    "NET.DOWNLOAD": (19, False, 5, " K/s"),
}


def _fetch(url, dest):
    if not os.path.exists(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with urllib.request.urlopen(url, timeout=30) as r:
            open(dest, "wb").write(r.read())
    return dest


def rgb(v, default=(255, 255, 255)):
    if v is None:
        return default
    if isinstance(v, str):
        return tuple(int(x) for x in v.split(","))[:3]
    return tuple(v)[:3]


class Theme:
    def __init__(self, src, cache, fonts_dir=None):
        import yaml
        # a local theme only if it really is one (on Windows "Cyberpunk" and an output dir "cyberpunk" collide)
        self.local = os.path.isfile(os.path.join(src, "theme.yaml"))
        self.name = os.path.basename(os.path.normpath(src))
        self.cache, self.fonts_dir = cache, fonts_dir
        self.dir = src if self.local else os.path.join(cache, "themes", self.name)
        yml = os.path.join(self.dir, "theme.yaml")
        if not self.local:
            _fetch(f"{REPO_RAW}/themes/{urllib.parse.quote(self.name)}/theme.yaml", yml)
        self.y = yaml.safe_load(open(yml, encoding="utf-8"))

    def file(self, rel):
        p = os.path.join(self.dir, rel)
        if not self.local:
            _fetch(f"{REPO_RAW}/themes/{urllib.parse.quote(self.name)}/{urllib.parse.quote(rel)}", p)
        return p

    def font(self, rel, size):
        rel = rel or "roboto-mono/RobotoMono-Regular.ttf"
        if self.fonts_dir and os.path.exists(os.path.join(self.fonts_dir, rel)):
            p = os.path.join(self.fonts_dir, rel)
        else:
            p = _fetch(f"{REPO_RAW}/fonts/{urllib.parse.quote(rel)}", os.path.join(self.cache, "fonts", rel))
        return ImageFont.truetype(p, int(size))


def _anchor_box(cfg, font, text):
    """top-left of `text` as turing would draw it (PIL anchor, default 'la')."""
    x, y = int(cfg.get("X", 0)), int(cfg.get("Y", 0))
    anchor = cfg.get("ANCHOR", "la")
    # with WIDTH/HEIGHT, turing anchors inside that box (e.g. "mt" = centred in X..X+WIDTH)
    w, h = cfg.get("WIDTH"), cfg.get("HEIGHT")
    if w:
        x += {"l": 0, "m": int(w) // 2, "r": int(w)}.get(anchor[0], 0)
    if h:
        y += {"a": 0, "t": 0, "m": int(h) // 2, "s": int(h), "b": int(h), "d": int(h)}.get(anchor[1], 0)
    l, t, r, b = font.getbbox(text, anchor=anchor)
    return x + l, y + t


def hw_names():
    """@cpu / @gpu / @ram for --text, read from this machine (no admin rights needed)."""
    import platform
    import subprocess
    names = {"ram": None, "cpu": None, "gpu": None}
    try:
        import psutil
        names["ram"] = f"{round(psutil.virtual_memory().total / 2**30)} GB RAM"
    except Exception:
        pass
    try:
        if sys.platform == "win32":
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            names["cpu"] = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        else:
            for line in open("/proc/cpuinfo"):
                if line.startswith("model name"):
                    names["cpu"] = line.split(":", 1)[1].strip()
                    break
    except Exception:
        names["cpu"] = platform.processor() or None
    try:
        import pynvml
        pynvml.nvmlInit()
        n = pynvml.nvmlDeviceGetName(pynvml.nvmlDeviceGetHandleByIndex(0))
        names["gpu"] = n.decode() if isinstance(n, bytes) else n
    except Exception:
        if sys.platform == "win32":  # display adapters in the registry (no admin needed)
            try:
                import winreg
                base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
                cls = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
                found = []
                for i in range(winreg.QueryInfoKey(cls)[0]):
                    sub = winreg.EnumKey(cls, i)
                    if not sub.isdigit():
                        continue
                    try:
                        desc = winreg.QueryValueEx(winreg.OpenKey(cls, sub), "DriverDesc")[0]
                    except OSError:
                        continue
                    low = desc.lower()
                    if any(v in low for v in ("basic", "virtual", "remote", "indirect", "parsec", "meta")):
                        continue
                    rank = 0 if any(v in low for v in ("radeon rx", "geforce", "rtx", "arc ")) else 1
                    found.append((rank, desc))
                if found:
                    names["gpu"] = sorted(found)[0][1]
            except Exception:
                pass
        if not names["gpu"] and sys.platform != "win32":
            try:  # exact marketing name from the OpenGL renderer, if glxinfo is around
                out = subprocess.run(["glxinfo", "-B"], capture_output=True, text=True, timeout=5).stdout
                for line in out.splitlines():
                    if "renderer string" in line:
                        names["gpu"] = line.split(":", 1)[1].split("(")[0].strip()
            except Exception:
                pass
        if not names["gpu"] and sys.platform != "win32":
            try:  # lspci -mm: "slot" "class" "vendor" "device" ...; device often "Codename [Marketing name]"
                import shlex
                out = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=5).stdout
                for line in out.splitlines():
                    f = shlex.split(line)
                    if len(f) > 3 and any(c in f[1] for c in ("VGA", "Display", "3D")):
                        dev = f[3]
                        names["gpu"] = dev[dev.find("[") + 1:dev.rfind("]")] if "[" in dev else dev
            except Exception:
                pass
    for k in ("cpu", "gpu"):  # shorten the usual vendor noise
        if names[k]:
            for junk in ("(R)", "(TM)", "CPU ", " Processor", "Corporation ", "Advanced Micro Devices, Inc. ",
                         " Series", " Graphics", "NVIDIA GeForce", "GeForce"):
                names[k] = names[k].replace(junk, "NVIDIA" if junk == "NVIDIA GeForce" else "")
            words = [w for w in names[k].split() if not w.endswith("-Core") and not w.endswith("-Cores")
                     and not w.startswith("@") and not w.endswith("GHz")]
            names[k] = " ".join(words)
    return names


def _big_ram():
    try:
        import psutil
        return psutil.virtual_memory().total / 2**20 > 32767   # MB values would overflow int16
    except Exception:
        return False


def convert(src, out_dir, rotate=None, cache=None, fonts_dir=None, text_overrides=None):
    text_overrides = text_overrides or {}
    if _big_ram():  # show RAM in whole GB on this machine (vendor RAM_GB slots), not MB
        STAT_MAP.update({"MEMORY.VIRTUAL.USED": (53, False, 3, " G"), "MEMORY.VIRTUAL.FREE": (54, False, 3, " G")})
    cache = cache or os.path.join(os.path.expanduser("~"), ".cache", "smartscreen-turing")
    th = Theme(src, cache, fonts_dir)
    disp = th.y.get("display", {})
    portrait = str(disp.get("DISPLAY_ORIENTATION", "portrait")).lower() == "portrait"
    W, H = (320, 480) if portrait else (480, 320)
    if rotate is None:
        rotate = 90 if portrait else 180   # matches the default mount used elsewhere in this project
    warn = []
    gdir = os.path.join(out_dir, "glyphs")
    os.makedirs(gdir, exist_ok=True)
    bg = Image.new("RGB", (W, H), (0, 0, 0))
    for name, im in (th.y.get("static_images") or {}).items():
        try:
            pic = Image.open(th.file(im["PATH"])).convert("RGBA")
            pic = pic.resize((int(im.get("WIDTH", pic.width)), int(im.get("HEIGHT", pic.height))))
            bg.paste(pic, (int(im.get("X", 0)), int(im.get("Y", 0))), pic)
        except Exception as e:
            warn.append(f"static image {name}: {e}")
    d = ImageDraw.Draw(bg)
    hw = hw_names() if any(str(v).startswith("@") for v in text_overrides.values()) else {}
    for name, t in (th.y.get("static_text") or {}).items():
        f = th.font(t.get("FONT"), t.get("FONT_SIZE", 20))
        text = str(t.get("TEXT", ""))
        if name in text_overrides:
            v = text_overrides[name]
            text = (hw.get(v[1:]) or text) if v.startswith("@") else v
        d.text((int(t.get("X", 0)), int(t.get("Y", 0))), text, font=f,
               fill=rgb(t.get("FONT_COLOR")), anchor=t.get("ANCHOR", "la"))

    elements, ng = [], [0]

    def glyphs_from(images):
        files = []
        for k, im in enumerate(images):
            p = os.path.join("glyphs", f"t{ng[0]}_{k}.png")
            im.save(os.path.join(out_dir, p))
            files.append(p)
        ng[0] += 1
        return files

    def digit_glyphs(font):
        asc, desc = font.getmetrics()
        h = asc + desc
        ims = []
        for ch in "0123456789.-":
            if ch == "-":
                ims.append(Image.new("L", (400, h), 0))
                continue
            w = max(1, int(round(font.getlength(ch))))
            im = Image.new("L", (w, h), 0)
            ImageDraw.Draw(im).text((0, 0), ch, font=font, fill=255)
            ims.append(im)
        return glyphs_from(ims), h

    def add_text(path, cfg):
        slot, dec, width, unit = STAT_MAP[path]
        font = th.font(cfg.get("FONT"), cfg.get("FONT_SIZE", 20))
        color = rgb(cfg.get("FONT_COLOR"))
        files, h = digit_glyphs(font)
        cw = font.getlength("0")
        chars = width or 3
        sample = ("0" * chars) + (unit if cfg.get("SHOW_UNIT", True) else "")
        x0, y0 = _anchor_box(cfg, font, sample)
        nw = int(round(cw * chars)) + 1
        elements.append(dict(type="number", x=max(0, int(x0)), y=max(0, int(y0)), w=nw, h=h, slot=slot, flag=2,
                             color_raw=themefmt.color565(color), unk14=0x01FF if dec else 0x00FF,
                             glyph_h=h, glyphs=files))
        if unit and cfg.get("SHOW_UNIT", True):
            d.text((x0 + nw, y0), unit, font=font, fill=color)

    def add_bar(path, cfg):
        slot = STAT_MAP[path][0]
        rec = bytearray(18)
        rec[0], rec[2], rec[11] = 0x8B, slot, 1
        bar = rgb(cfg.get("BAR_COLOR"))
        back = rgb(cfg.get("BACKGROUND_COLOR"), default=None) if cfg.get("BACKGROUND_COLOR") else None
        if back is None:  # turing draws over the background image; sample it
            x, y = int(cfg["X"]), int(cfg["Y"])
            back = bg.getpixel((min(W - 1, x + 2), min(H - 1, y + 2)))
        frame = bar if cfg.get("BAR_OUTLINE") else back
        for off, c in ((12, back), (14, bar), (16, frame)):
            rec[off:off + 2] = themefmt.color565(c).to_bytes(2, "big")
        elements.append(dict(type="raw", x=int(cfg["X"]), y=int(cfg["Y"]), w=int(cfg["WIDTH"]),
                             h=int(cfg["HEIGHT"]), hex=rec.hex()))

    def add_radial(path, cfg):
        tag = STAT_MAP[path][0]
        cx, cy, R = int(cfg["X"]), int(cfg["Y"]), int(cfg["RADIUS"])
        wid = int(cfg.get("WIDTH", 10))
        a0, a1 = float(cfg.get("ANGLE_START", 0)), float(cfg.get("ANGLE_END", 360))
        cw = bool(cfg.get("CLOCKWISE", True))
        # same conventions as turing's DisplayRadialProgressBar (incl. its defaults: 10 steps, 5 deg gaps)
        span = ((a1 - a0) if cw else (a0 - a1)) % 360 or 360
        steps = int(cfg.get("ANGLE_STEPS", 10) or 10)
        sep = float(cfg.get("ANGLE_SEP", 5) if cfg.get("ANGLE_SEP") is not None else 5)
        if sep == 0:
            steps = 0      # turing draws one continuous arc when there is no gap
        box = (0, 0, 2 * R, 2 * R)

        def arc(draw, frac, fill):
            if frac <= 0:
                return
            if steps:
                n = round(steps * frac)
                seg = span / steps
                for i in range(n):
                    s = a0 + i * seg if cw else a0 - (i + 1) * seg
                    draw.arc(box, s, s + seg - sep, fill=fill, width=wid)
            else:
                s, e = (a0, a0 + span * frac) if cw else (a0 - span * frac, a0)
                draw.arc(box, s, e, fill=fill, width=wid)

        if cfg.get("DRAW_BAR_BACKGROUND", False):
            track = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
            arc(ImageDraw.Draw(track), 1.0, rgb(cfg.get("BAR_BACKGROUND_COLOR"), (40, 40, 40)) + (255,))
            bg.paste(track, (cx - R, cy - R), track)
        hole = None
        if cfg.get("SHOW_TEXT", True):  # keep the centre text area clear so the gauge never paints over it
            tf = th.font(cfg.get("FONT"), cfg.get("FONT_SIZE", 20))
            unit = STAT_MAP[path][3] if cfg.get("SHOW_UNIT", True) else ""
            l, t, rr, b = tf.getbbox("000" + unit, anchor="mm")
            hole = (R + l - 4, R + t - 4, R + rr + 4, R + b + 4)
        ims = []
        for k in range(10):           # glyph k = value >= k*10 %: k/10 of the arc, glyph 9 = full (>= 90 %)
            im = Image.new("L", (2 * R, 2 * R), 0)
            dr = ImageDraw.Draw(im)
            arc(dr, 1.0 if k == 9 else k / 10, 255)
            if hole:
                dr.rectangle(hole, fill=0)
            ims.append(im)
        ims += [Image.new("L", (1, 2 * R), 0), Image.new("L", (2 * R + 400, 2 * R), 0)]  # '.', '-'(blank)
        files = glyphs_from(ims)
        elements.append(dict(type="number", x=cx - R, y=cy - R, w=2 * R, h=2 * R, slot=GAUGE_BASE + tag, flag=0,
                             color_raw=themefmt.color565(rgb(cfg.get("BAR_COLOR"))), unk14=0x00FF,
                             glyph_h=2 * R, glyphs=files))
        if cfg.get("SHOW_TEXT", True):
            sub = dict(cfg, X=cx, Y=cy, ANCHOR="mm")
            unit = STAT_MAP[path][3]
            STAT_MAP.setdefault(path + "#text", (tag, False, 3, unit))
            add_text(path + "#text", sub)

    def add_clock(kind, cfg):
        from .vendor import CLOCK
        font = th.font(cfg.get("FONT"), cfg.get("FONT_SIZE", 20))
        color = rgb(cfg.get("FONT_COLOR"))
        fmt = str(cfg.get("FORMAT", "medium" if kind == "HOUR" else "short"))
        if fmt not in ("short", "medium", "long", "full"):
            # babel/CLDR pattern -> our tokens (yyyy, mm=month, dd, hh, nn=minutes, ss); 12h treated as 24h
            p = fmt.replace("yyyy", "\0Y").replace("yy", "\0Y").replace("MM", "\0M").replace("dd", "\0D")
            p = p.replace("HH", "\0H").replace("hh", "\0H").replace("mm", "\0N").replace("ss", "\0S")
            p = p.replace(" a", "").replace("a", "")
            fmt = p.replace("\0Y", "yyyy").replace("\0M", "mm").replace("\0D", "dd").replace("\0H", "hh") \
                   .replace("\0N", "nn").replace("\0S", "ss")
            pattern = fmt
            if "ss" in pattern and len(elements) + 6 > MAX_WIDGETS - reserve[0]:
                pattern = pattern.replace(":ss", "")
        elif kind == "HOUR":
            pattern = "hh:nn:ss" if fmt in ("medium", "long", "full") else "hh:nn"
            if pattern == "hh:nn:ss" and len(elements) + 6 > MAX_WIDGETS - reserve[0]:
                pattern = "hh:nn"   # no room for seconds: drop them cleanly
        if fmt in ("short", "medium", "long", "full") and kind != "HOUR":
            pattern = "dd/mm/yyyy"
        sample = pattern.replace("yyyy", "2026").replace("hh", "00").replace("nn", "00").replace("ss", "00") \
                        .replace("dd", "00").replace("mm", "00")
        x0, y0 = _anchor_box(cfg, font, sample)
        files, h = digit_glyphs(font)
        cx, i = float(x0), 0
        keys = {"hh": "h", "nn": "n", "ss": "s", "dd": "d", "mm": "m"}
        while i < len(pattern):
            if pattern.startswith("yyyy", i):
                w = font.getlength("2026")
                elements.append(dict(type="number", x=int(cx), y=int(y0), w=int(w) + 2, h=h, slot=CLOCK["yyyy"],
                                     flag=0, color_raw=themefmt.color565(color), unk14=0x00FF, glyph_h=h, glyphs=files))
                cx += w
                i += 4
            elif pattern[i:i + 2] in keys:
                for part in ("10", "1"):
                    w = font.getlength("0")
                    elements.append(dict(type="number", x=int(cx), y=int(y0), w=int(w) + 1, h=h,
                                         slot=CLOCK[keys[pattern[i:i + 2]] + part], flag=0,
                                         color_raw=themefmt.color565(color), unk14=0x00FF, glyph_h=h, glyphs=files))
                    cx += w
                i += 2
            else:
                d.text((cx, y0), pattern[i], font=font, fill=color)
                cx += font.getlength(pattern[i])
                i += 1

    reserve = [0]  # widgets still needed by stats later in the walk (set before walking)

    def walk(node, path):
        if not isinstance(node, dict):
            return
        for key, val in node.items():
            if key in ("INTERVAL",) or not isinstance(val, dict):
                continue
            p = f"{path}.{key}" if path else key
            # NET.<iface>.UPLOAD -> NET.UPLOAD
            norm = p
            parts = p.split(".")
            if parts[0] == "NET" and len(parts) >= 3:
                norm = "NET." + ".".join(parts[2:])
            if key in ("TEXT", "GRAPH", "RADIAL", "LINE_GRAPH"):
                base = norm.rsplit(".", 1)[0]
                if not val.get("SHOW", False):
                    continue
                if key == "TEXT" and base in ("DATE.DAY", "DATE.HOUR"):
                    add_clock(base.split(".")[1], val)
                    continue
                if key == "LINE_GRAPH":
                    warn.append(f"{base}: line graph not supported, dropped")
                elif key == "GRAPH" and (base in STAT_MAP or base + ".GRAPH" in STAT_MAP):
                    add_bar(base if base in STAT_MAP else base + ".GRAPH", val)
                elif key == "RADIAL" and base in STAT_MAP:
                    add_radial(base, val)
                elif key == "RADIAL" and base + ".RADIAL" in STAT_MAP:
                    add_radial(base + ".RADIAL", val)
                elif key == "TEXT" and (base in STAT_MAP or norm in STAT_MAP):
                    add_text(base if base in STAT_MAP else norm, val)
                else:
                    warn.append(f"{norm}: no data source, dropped")
            elif "SHOW" in val and ("X" in val) and norm in STAT_MAP:   # e.g. MEMORY.VIRTUAL.USED
                if val.get("SHOW", False):
                    if norm.endswith("GRAPH"):
                        add_bar(norm, val)
                    else:
                        add_text(norm, val)
            elif "SHOW" in val and "X" in val:
                if val.get("SHOW", False):
                    warn.append(f"{norm}: no data source, dropped")
            else:
                walk(val, p)

    stats = th.y.get("STATS") or {}
    clock_cfg = (stats.get("DATE") or {})
    others = {k: v for k, v in stats.items() if k != "DATE"}
    walk(others, "")                      # everything except date/time first
    walk({"DATE": clock_cfg} if clock_cfg else {}, "")   # clock last, sized to what's left
    if len(elements) > MAX_WIDGETS:
        from .vendor import CLOCK
        order = [CLOCK["s1"], CLOCK["s10"], CLOCK["yyyy"]]   # least important first
        n0 = len(elements)
        for slot in order:
            if len(elements) <= MAX_WIDGETS:
                break
            elements = [e for e in elements if e.get("slot") != slot]
        elements = elements[:MAX_WIDGETS]
        warn.append(f"{n0} widgets > {MAX_WIDGETS}: dropped {n0 - len(elements)} (seconds/year first)")
    bgf = os.path.join("glyphs", "bg.png")
    bg.save(os.path.join(out_dir, bgf))
    theme = {"dir": {0: 0, 90: 1, 180: 2, 270: 3}[rotate], "elements": [
        {"type": "idle", "id": 0, "x": 0, "y": 0, "w": W, "h": H, "t1": 1500, "t2": 500, "frames": [bgf]},
        {"type": "background", "id": 0, "x": 0, "y": 0, "w": W, "h": H, "color_raw": 0, "frames": [bgf]},
    ] + [{**e, "id": i + 1} for i, e in enumerate(elements)]}
    img = os.path.join(out_dir, "img.dat")
    open(img, "wb").write(themefmt.compile_theme(theme, out_dir))
    return img, len(elements), warn


def main():
    ap = argparse.ArgumentParser(description="convert a turing-smart-screen-python 3.5\" theme to img.dat")
    ap.add_argument("theme", help="theme name (fetched from GitHub) or a local theme folder")
    ap.add_argument("out", nargs="?", default=None)
    ap.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=None)
    ap.add_argument("--fonts", help="local res/fonts folder (default: fetched from GitHub)")
    ap.add_argument("--text", action="append", default=[], metavar="NAME=VALUE",
                    help="replace a static text: VALUE literal, or @cpu / @gpu / @ram from this machine")
    ap.add_argument("--list-text", action="store_true", help="list the theme's static texts and exit")
    a = ap.parse_args()
    if a.list_text:
        th = Theme(a.theme, os.path.join(os.path.expanduser("~"), ".cache", "smartscreen-turing"), a.fonts)
        for name, t in (th.y.get("static_text") or {}).items():
            print(f"{name:24} {t.get('TEXT', '')!r}")
        hw = hw_names()
        print("\nthis machine: " + ", ".join(f"@{k} = {v!r}" for k, v in hw.items()))
        return
    out = a.out or os.path.basename(os.path.normpath(a.theme)) + "-smartscreen"
    os.makedirs(out, exist_ok=True)
    overrides = dict(t.split("=", 1) for t in a.text)
    img, n, warn = convert(a.theme, out, a.rotate, fonts_dir=a.fonts, text_overrides=overrides)
    for w in warn:
        print("warning:", w, file=sys.stderr)
    from . import preview, vendor
    vals = dict(vendor.SAMPLE)
    vals.update({51: int(4.35 * 1024), 52: int(2.61 * 1024)})
    vals.update(dict(vendor.extra_items({})))  # current date/time for the clock widgets
    vals.update({GAUGE_BASE + t: min(9, int(vendor.SAMPLE[t] // 10)) for t in (3, 7, 12, 17)})
    try:
        preview.render(img, vals, os.path.join(out, "preview.png"))
        print(f"{n} widgets -> {img} (+ preview.png)")
    except OSError as e:  # e.g. preview.png open in an image viewer (Windows locks it); the theme is fine
        print(f"{n} widgets -> {img}  (preview.png not written: {e}; close it if it's open in a viewer)")


if __name__ == "__main__":
    main()
