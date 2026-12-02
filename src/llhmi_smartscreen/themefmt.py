#!/usr/bin/env python3
"""Read/write the llhmi screen's compiled theme format (img.dat).

Layout: 64-byte records from offset 0 (zero padded to DATA_START), then pixel blobs
packed back-to-back in record order. Multi-byte fields are big-endian.

  rec  meaning            fields (byte offsets)
  96   header             [1] dir (0/1/2/3 = 0/90/180/270)
  94   idle animation     [3:5]x [5:7]y [7:9]w [9:11]h [11:15]off [15]frames [16:18]t1 [18:20]t2   RGB565 frames
  81   background         [3:11]geom [12:14]color565 [14:18]off [18]frames                          RGB565
  84   animated sprite    [3:11]geom [11:15]off [15]frames [16]alpha [17:19]phase                    per frame: alpha plane + RGB565
  92   number widget      [2]slot [3:11]geom [11]flag [12:14]color [14:16]? [16:20]font_off [20:22]glyph_h [22:46]12x glyph_w
  93   static text        [2]kind [3:11]geom [11:15]off [15:17]color [17]?                              alpha bitmap w*h
Pixel encoding: RGB565 little-endian per pixel; alpha planes 1 byte per pixel; row-major.
"""
import json
import os
import sys

from PIL import Image

REC = 64
DATA_START = 0x1000
DIRS = {0: 0, 90: 1, 180: 2, 270: 3}


def be(b, a, n):
    return int.from_bytes(b[a:a + n], "big")


def rgb565(img):
    img = img.convert("RGB")
    out = bytearray()
    for r, g, b in img.getdata():
        v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
        out += bytes((v & 0xFF, v >> 8))
    return bytes(out)


def from565(data, w, h, alpha=None):
    px = []
    for i in range(w * h):
        v = data[2 * i] | (data[2 * i + 1] << 8)
        r, g, b = (v >> 11) << 3, ((v >> 5) & 0x3F) << 2, (v & 0x1F) << 3
        px.append((r | r >> 5, g | g >> 6, b | b >> 5, alpha[i] if alpha else 255))
    im = Image.new("RGBA", (w, h)); im.putdata(px)
    return im


def color565(rgb):
    r, g, b = rgb
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def col(e):
    return e["color_raw"] if "color_raw" in e else color565(e.get("color", [0, 0, 0]))


def to_rgb(c):
    return [(c >> 11) << 3, ((c >> 5) & 0x3F) << 2, (c & 0x1F) << 3]


# ---------------------------------------------------------------- decompile
def decompile(path, outdir):
    d = open(path, "rb").read()
    os.makedirs(outdir, exist_ok=True)
    recs, off = [], 0
    while off < DATA_START and d[off] != 0:  # every record up to the zero padding
        recs.append(d[off:off + REC]); off += REC
    theme = {"dir": d[1], "elements": []}

    def save(img, name):
        img.save(os.path.join(outdir, name)); return name

    for i, r in enumerate(recs[1:], 1):
        t = r[0]
        if t not in (0x94, 0x81, 0x84, 0x92, 0x93):  # bars (0x8b), date/time (0x8e): not decoded here
            continue
        geom = dict(x=be(r, 3, 2), y=be(r, 5, 2), w=be(r, 7, 2), h=be(r, 9, 2))
        w, h = geom["w"], geom["h"]
        e = {"type": {0x94: "idle", 0x81: "background", 0x84: "sprite",
                      0x92: "number", 0x93: "text"}[t], "id": r[1], **geom}
        if t == 0x94:
            o, n = be(r, 11, 4), r[15]
            e.update(t1=be(r, 16, 2), t2=be(r, 18, 2), frames=[
                save(from565(d[o + k * w * h * 2:], w, h), f"idle{k}.png") for k in range(n)])
        elif t == 0x81:
            o, n = be(r, 14, 4), r[18]
            e.update(color=to_rgb(be(r, 12, 2)), color_raw=be(r, 12, 2), frames=[
                save(from565(d[o + k * w * h * 2:], w, h), f"bg{k}.png") for k in range(n)])
        elif t == 0x84:
            o, n, a = be(r, 11, 4), r[15], r[16]
            fs, step = [], w * h * (3 if a else 2)
            for k in range(n):
                p = o + k * step
                alpha = d[p:p + w * h] if a else None
                rgb = d[p + (w * h if a else 0):]
                fs.append(save(from565(rgb, w, h, alpha), f"sprite{r[1]}_{k}.png"))
            e.update(alpha=a, phase=be(r, 17, 2), frames=fs)
        elif t == 0x92:
            o, gh = be(r, 16, 4), be(r, 20, 2)
            widths = [be(r, 22 + 2 * k, 2) for k in range(12)]
            glyphs, p = [], o
            for k, gw in enumerate(widths):
                if gw == 0:
                    glyphs.append(None); continue
                im = Image.frombytes("L", (gw, gh), d[p:p + gw * gh]); p += gw * gh
                glyphs.append(save(im, f"font_{o:x}_{k}.png"))
            e.update(slot=r[2], flag=r[11], color=to_rgb(be(r, 12, 2)), color_raw=be(r, 12, 2),
                     unk14=be(r, 14, 2), glyph_h=gh, glyphs=glyphs, font_off=o)
        elif t == 0x93:
            o = be(r, 11, 4)
            im = Image.frombytes("L", (w, h), d[o:o + w * h])
            e.update(kind=r[2], color=to_rgb(be(r, 15, 2)), color_raw=be(r, 15, 2), unk17=r[17],
                     bitmap=save(im, f"text{r[1]}.png"))
        theme["elements"].append(e)
    json.dump(theme, open(os.path.join(outdir, "theme.json"), "w"), indent=1, ensure_ascii=False)
    return theme


# ---------------------------------------------------------------- compile
def compile_theme(theme, basedir="."):
    recs = [bytearray(REC)]
    recs[0][0], recs[0][1] = 0x96, theme["dir"]
    data = bytearray()
    font_cache = {}
    deferred_fonts = []

    def put(blob):
        off = DATA_START + len(data); data.extend(blob); return off

    def img(name):
        return Image.open(os.path.join(basedir, name))

    for e in theme["elements"]:
        r = bytearray(REC)
        r[1] = e["id"]
        for k, f in ((3, "x"), (5, "y"), (7, "w"), (9, "h")):
            r[k:k + 2] = e[f].to_bytes(2, "big")
        w, h, t = e["w"], e["h"], e["type"]
        if t == "idle":
            r[0] = 0x94
            off = put(b"".join(rgb565(img(f)) for f in e["frames"]))
            r[11:15] = off.to_bytes(4, "big"); r[15] = len(e["frames"])
            r[16:18] = e["t1"].to_bytes(2, "big"); r[18:20] = e["t2"].to_bytes(2, "big")
        elif t == "background":
            r[0] = 0x81
            r[12:14] = col(e).to_bytes(2, "big")
            off = put(b"".join(rgb565(img(f)) for f in e["frames"]))
            r[14:18] = off.to_bytes(4, "big"); r[18] = len(e["frames"])
        elif t == "sprite":
            r[0] = 0x84
            blob = bytearray()
            for f in e["frames"]:
                im = img(f).convert("RGBA")
                if e["alpha"]:
                    blob += bytes(im.getchannel("A").getdata())
                blob += rgb565(im)
            key = bytes(blob)
            off = font_cache.get(key) or put(blob)
            font_cache[key] = off
            r[11:15] = off.to_bytes(4, "big"); r[15] = len(e["frames"]); r[16] = e["alpha"]
            r[17:19] = e["phase"].to_bytes(2, "big")
        elif t == "number":
            r[0] = 0x92
            r[2] = e["slot"]; r[11] = e["flag"]
            r[12:14] = col(e).to_bytes(2, "big")
            r[14:16] = e.get("unk14", 0x00FF).to_bytes(2, "big")
            blob, widths = bytearray(), []
            for g in e["glyphs"]:
                if g is None:
                    widths.append(0); continue
                im = img(g).convert("L"); widths.append(im.width); blob += bytes(im.getdata())
            deferred_fonts.append((len(recs), bytes(blob)))  # fonts are stored after all images
            r[20:22] = e["glyph_h"].to_bytes(2, "big")
            for k, gw in enumerate(widths[:12]):
                r[22 + 2 * k:24 + 2 * k] = gw.to_bytes(2, "big")
        elif t == "raw":  # experimental: record bytes given directly (no pixel data)
            r[:] = bytes.fromhex(e["hex"]).ljust(REC, b"\0")
            r[1] = e["id"]
            for k, f in ((3, "x"), (5, "y"), (7, "w"), (9, "h")):
                r[k:k + 2] = e[f].to_bytes(2, "big")
            for ref in e.get("images", []):  # image ref = [w BE16][h BE16][offset BE32] at byte `at`
                im = img(ref["file"])
                blob = (bytes(im.convert("RGBA").getchannel("A").getdata()) if ref["file"].lower().endswith(".png") else b"") + rgb565(im)
                off = put(blob); a = ref["at"]
                r[a:a + 2] = im.width.to_bytes(2, "big"); r[a + 2:a + 4] = im.height.to_bytes(2, "big")
                r[a + 4:a + 8] = off.to_bytes(4, "big")
        elif t == "text":
            r[0] = 0x93
            r[2] = e.get("kind", 0)
            off = put(bytes(img(e["bitmap"]).convert("L").getdata()))
            r[11:15] = off.to_bytes(4, "big")
            r[15:17] = col(e).to_bytes(2, "big")
            r[17] = e.get("unk17", 0xFF)
        recs.append(r)
    for idx, blob in deferred_fonts:
        off = font_cache.get(blob) or put(blob)
        font_cache[blob] = off
        recs[idx][16:20] = off.to_bytes(4, "big")
    head = b"".join(recs)
    assert len(head) <= DATA_START, "too many records"
    return head.ljust(DATA_START, b"\0") + bytes(data)


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: smartscreen-theme decompile IMG_DAT OUTDIR | compile THEME_JSON OUT_IMG_DAT")
    cmd = sys.argv[1]
    if cmd == "decompile":
        decompile(sys.argv[2], sys.argv[3])
    elif cmd == "compile":
        theme = json.load(open(sys.argv[2]))
        open(sys.argv[3], "wb").write(compile_theme(theme, os.path.dirname(sys.argv[2])))


if __name__ == "__main__":
    main()
