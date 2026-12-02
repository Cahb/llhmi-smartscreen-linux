#!/usr/bin/env python3
"""smartscreen-preview: render a compiled theme (img.dat) to a PNG, with sample values.

  smartscreen-preview img.dat out.png                 vendor sample values (CPU 42 %, GPU 61 C, ...)
  smartscreen-preview img.dat out.png --set 3=88 7=12  override slots
  smartscreen-preview img.dat out.png --zero           every slot 0

Draws background (frame 0), sprites (frame 0), static text, number widgets (with their own glyphs,
alignment and the /1024 decimal mode) and colour/skin progress bars, the way the screen would.
Useful to check a theme before flashing it.
"""
import argparse
import json
import os
import sys
import tempfile

from PIL import Image

from . import themefmt
from . import vendor

DIRS = {0: 0, 1: 90, 2: 180, 3: 270}


def _number_text(value, dec):
    if value is None:
        return None
    if dec:
        return f"{int(value / 1024 * 10) / 10:g}"
    return str(int(value))


def render(img_path, values, out_path):
    """values: {slot: int}. Returns the PIL image (panel orientation as the theme sets it)."""
    with tempfile.TemporaryDirectory() as tmp:
        theme = themefmt.decompile(img_path, tmp)
        bgs = [e for e in theme["elements"] if e["type"] == "background"]
        base = bgs[0] if bgs else theme["elements"][0]
        canvas = Image.open(os.path.join(tmp, base["frames"][0])).convert("RGBA")
        raw = open(img_path, "rb").read()
        for e in theme["elements"]:
            t = e["type"]
            if t == "sprite":
                fr = Image.open(os.path.join(tmp, e["frames"][0])).convert("RGBA")
                canvas.alpha_composite(fr, (e["x"], e["y"]))
            elif t == "text":
                mask = Image.open(os.path.join(tmp, e["bitmap"])).convert("L")
                layer = Image.new("RGBA", mask.size, tuple(e["color"]) + (255,))
                layer.putalpha(mask)
                canvas.alpha_composite(layer, (e["x"], e["y"]))
            elif t == "number":
                rec = _record(raw, e["id"], 0x92)
                dec = bool(rec and rec[14])
                s = _number_text(values.get(e["slot"]), dec)
                if s is None:
                    continue
                glyph_idx = ["0123456789.-".index(ch) for ch in s if ch in "0123456789.-"]
                glyphs = [e["glyphs"][k] for k in glyph_idx if e["glyphs"][k]]
                ims = [Image.open(os.path.join(tmp, g)).convert("L") for g in glyphs]
                total = sum(i.width for i in ims)
                x = e["x"] + {0: 0, 1: (e["w"] - total) // 2, 2: e["w"] - total}.get(e.get("flag", 0), 0)
                for i in ims:
                    layer = Image.new("RGBA", i.size, tuple(e["color"]) + (255,))
                    layer.putalpha(i)
                    if x + i.width <= e["x"] + e["w"] + 1 and x >= e["x"] - 1:
                        canvas.alpha_composite(layer, (x, e["y"]))
                    x += i.width
        _draw_bars(canvas, raw, values)
        img = canvas  # shown in the theme's own orientation (the header's rotation is only for the mount)
        img.convert("RGB").save(out_path)
        return img


def framed(content, rotation, pose):
    """The device as it will look on the desk: bezel, thick edge, USB ports, content rotated by the
    firmware (clockwise by `rotation`) on a panel in the box pose, the whole device turned to `pose`."""
    from PIL import ImageDraw
    # firmware: counter-clockwise by `rotation` from its native pose (= box pose upside down) -> +180 here
    panel = content.convert("RGB").rotate(rotation + 180, expand=True)
    if panel.size != (480, 320):                                      # mismatched shape still fills the panel
        panel = panel.resize((480, 320))
    thin, thick = 16, 46
    W, H = 480 + thin + thick, 320 + 2 * thin
    dev = Image.new("RGBA", (W + 60, H + 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(dev)
    ox, oy = 30, 30
    d.rounded_rectangle((ox, oy, ox + W, oy + H), radius=10, fill=(22, 22, 24), outline=(70, 70, 75), width=2)
    d.rectangle((ox + W - thick + 6, oy + 8, ox + W - 8, oy + H - 8), fill=(30, 30, 33))   # thick edge (right, in box pose)
    dev.paste(panel, (ox + thin, oy + thin))
    port = (150, 150, 155)
    d.rounded_rectangle((ox + 150, oy - 9, ox + 186, oy + 3), radius=4, fill=port)                 # USB-C on the top edge
    d.rounded_rectangle((ox - 9, oy + H // 2 - 18, ox + 3, oy + H // 2 + 18), radius=4, fill=port)  # USB-C on the left edge
    out = dev.rotate(pose, expand=True)                                  # pose = turned counter-clockwise
    bg = Image.new("RGB", out.size, (235, 235, 235))
    bg.paste(out, (0, 0), out)
    return bg


def _record(raw, rid, rtype):
    for off in range(64, themefmt.DATA_START, 64):
        if raw[off] == rtype and raw[off + 1] == rid:
            return raw[off:off + 64]
        if raw[off] == 0:
            break
    return None


def _draw_bars(canvas, raw, values):
    """0x8b progress bars: colour styles 1-3 drawn as plain fills; skins (style 0) from their images."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(canvas)
    for off in range(64, themefmt.DATA_START, 64):
        r = raw[off:off + 64]
        if r[0] == 0:
            break
        if r[0] != 0x8B:
            continue
        x, y, w, h = (int.from_bytes(r[k:k + 2], "big") for k in (3, 5, 7, 9))
        v = max(0, min(100, values.get(r[2], 0)))
        fill = int(w * v / 100)
        if r[11] == 0:
            for at, frac in ((18, 1.0), (26, v / 100)):
                sw, sh = int.from_bytes(r[at:at + 2], "big"), int.from_bytes(r[at + 2:at + 4], "big")
                so = int.from_bytes(r[at + 4:at + 8], "big")
                if not (sw and sh and so):
                    continue
                skin = themefmt.from565(raw[so:], sw, sh)
                cw = int(sw * frac)
                if cw:
                    canvas.alpha_composite(skin.crop((0, 0, cw, sh)), (x, y))
        else:
            bg, fg, fr = (themefmt.to_rgb(int.from_bytes(r[k:k + 2], "big")) for k in (12, 14, 16))
            d.rectangle((x, y, x + w - 1, y + h - 1), fill=tuple(bg))
            if fill:
                d.rectangle((x, y, x + fill - 1, y + h - 1), fill=tuple(fg))
            d.rectangle((x, y, x + w - 1, y + h - 1), outline=tuple(fr))


def main():
    ap = argparse.ArgumentParser(description="render a theme (img.dat) to PNG with sample values")
    ap.add_argument("img")
    ap.add_argument("out")
    ap.add_argument("--set", nargs="*", default=[], help="slot=value overrides, e.g. 3=88")
    ap.add_argument("--zero", action="store_true", help="every slot 0 instead of vendor samples")
    ap.add_argument("--frame", action="store_true", help="draw the device in your mount pose, content as flashed")
    ap.add_argument("--pose", type=int, choices=[0, 90, 180, 270], help="pose for --frame (default: smartscreen-mount)")
    ap.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], help="theme rotation for --frame (default: what upload would use)")
    a = ap.parse_args()
    values = {} if a.zero else dict(vendor.SAMPLE)
    if not a.zero:  # clock digits, GHz and gauge steps, as smartscreen-vendor would send them
        names = {n: vendor.SAMPLE[t] for t, (n, _) in vendor.TAGS.items() if t in vendor.SAMPLE}
        values.update(dict(vendor.extra_items(names)))
    for kv in a.set:
        k, v = kv.split("=")
        values[int(k)] = int(v)
    img = render(a.img, values, a.out)
    if a.frame:
        from . import mount
        p = mount.pose() if a.pose is None else a.pose
        rot = a.rotate if a.rotate is not None else mount.rotation_for(img.width, img.height, p)
        framed(img, rot, p).save(a.out)
        print(f"wrote {a.out} (device in pose {p}, theme rotation {rot})")
    else:
        print("wrote", a.out)


if __name__ == "__main__":
    main()
