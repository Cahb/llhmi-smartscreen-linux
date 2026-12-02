#!/usr/bin/env python3
"""smartscreen-mount: tell the tools how your screen is physically mounted.

The reference pose "V" is the one on the retail box: landscape, USB ports on the TOP and LEFT edges.
Your pose is V turned counter-clockwise by 0, 90, 180 or 270 degrees:

    0    landscape   ports top + left       (as on the box)
    90   portrait    ports left + bottom
    180  landscape   ports bottom + right
    270  portrait    ports right + top

The firmware rotates a theme counter-clockwise by its header value, from a native pose that is the
box pose upside down; so a theme is upright when the header value is (180 - pose) mod 360
(pose 0 -> 180, 90 -> 90, 180 -> 0). Measured on the device. Pose 270 is impossible: the firmware
ignores header value 3 (it renders like 1). smartscreen-upload sets it from this setting automatically (unless --rotate /
--keep-rotation). A theme whose shape doesn't match your pose (landscape theme, portrait pose) is
shown sideways, the nearest sensible way.

  smartscreen-mount            show the current pose and the choices
  smartscreen-mount 90         set it
"""
import json
import os
import sys

from . import pagekit as K

POSES = {
    0: ("landscape", "ports top + left (as on the box)"),
    90: ("portrait", "ports left + bottom"),
    180: ("landscape", "ports bottom + right"),
    270: ("portrait", "ports right + top  -- NOT SUPPORTED by the firmware"),
}
UNSUPPORTED = {270: "the firmware has no 270 deg rotation (header value 3 renders like 1), so portrait only works "
                    "in pose 90 (ports left + bottom, thick edge on top). Turning the theme over at build time "
                    "can't work either: digits are always drawn left-to-right, so 37 would read as 73."}
DEFAULT = 90


def path():
    return os.path.join(K.CONFIG_DIR, "mount.json")


def pose():
    try:
        p = int(json.load(open(path()))["pose"])
        return p if p in POSES else DEFAULT
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT


def rotation_for(width, height, p=None):
    """Header rotation (0/90/180/270) for a theme of this size on the mounted screen."""
    p = pose() if p is None else p
    theme_portrait = height > width
    pose_portrait = POSES[p][0] == "portrait"
    upright = (180 - p) % 360
    if theme_portrait == pose_portrait:
        return upright
    return (upright + 90) % 360    # shape mismatch: shown sideways (readable by tilting your head left)


def theme_size(img_bytes):
    """(w, h) of a compiled theme, from its background (0x81) or idle (0x94) record."""
    for off in range(64, 0x1000, 64):
        t = img_bytes[off]
        if t == 0:
            break
        if t in (0x81, 0x94):
            return (int.from_bytes(img_bytes[off + 7:off + 9], "big"), int.from_bytes(img_bytes[off + 9:off + 11], "big"))
    return 480, 320


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return
    if len(sys.argv) > 1:
        try:
            p = int(sys.argv[1])
            assert p in POSES
        except (ValueError, AssertionError):
            sys.exit("pose must be 0, 90 or 180 (see `smartscreen-mount`)")
        if p in UNSUPPORTED:
            sys.exit(f"pose {p}: {UNSUPPORTED[p]}")
        os.makedirs(K.CONFIG_DIR, exist_ok=True)
        json.dump({"pose": p}, open(path(), "w"))
        print(f"pose {p}: {POSES[p][0]}, {POSES[p][1]}  (saved to {path()})")
        return
    cur = pose()
    print(__doc__.split("  smartscreen-mount ")[0].strip())
    print(f"\ncurrent pose: {cur} ({POSES[cur][0]}, {POSES[cur][1]})")


if __name__ == "__main__":
    main()
