#!/usr/bin/env python3
"""Device access for the llhmi 3.5" smart screen (USB HID 0483:0065).

Transport: 64-byte HID reports (report ID 0, zero padded).
  Linux:          /dev/hidrawN (or the /dev/smartscreen udev symlink), no extra packages.
  Windows/macOS:  hidapi (`pip install hidapi`); no driver needed, close the vendor app first.
Packets (see PROTOCOL.md): 02 = values by slot, 00 = values by widget ID, 03 = clock/brightness,
01 "reset" + YMODEM = theme upload (upload.py).
"""
import argparse
import datetime
import glob
import os
import sys
import time

VID, PID = 0x0483, 0x0065
REPORT = 64
STABLE = "/dev/smartscreen"  # symlink from 70-llhmi-smartscreen.rules
LINUX = sys.platform.startswith("linux")


class _Hidraw:
    """Linux: talk to /dev/hidrawN directly."""

    def __init__(self, path, blocking=False):
        self.path = path
        self.fd = os.open(path, os.O_RDWR | (0 if blocking else os.O_NONBLOCK))

    def write(self, report):
        os.write(self.fd, report)

    def read(self, timeout):
        import select
        r, _, _ = select.select([self.fd], [], [], max(0.0, timeout))
        return os.read(self.fd, REPORT) if r else b""

    def close(self):
        os.close(self.fd)


class _Hidapi:
    """Windows/macOS (or Linux without hidraw access): hidapi."""

    def __init__(self):
        try:
            import hid
        except ImportError:
            sys.exit("needs hidapi: pip install hidapi")
        self.dev = hid.device()
        try:
            self.dev.open(VID, PID)
        except (IOError, OSError):
            sys.exit("screen not found or busy (plugged in? vendor app closed?)")
        self.path = f"hidapi {self.dev.get_manufacturer_string()} {self.dev.get_product_string()}".strip()

    def write(self, report):
        if self.dev.write(report) < 0:
            raise TimeoutError("write failed")

    def read(self, timeout):
        return bytes(self.dev.read(REPORT, max(1, int(timeout * 1000))))

    def close(self):
        self.dev.close()


def find_hidraw():
    if os.path.exists(STABLE):
        return STABLE
    for dev in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent = open(os.path.join(dev, "device", "uevent")).read()
        if f"HID_ID=0003:{VID:08X}:{PID:08X}" in uevent:
            return "/dev/" + os.path.basename(dev)
    return None


def open_dev(blocking=False):
    """Return (description, device). Linux uses hidraw; elsewhere hidapi."""
    if LINUX:
        path = find_hidraw()
        if not path:
            sys.exit("screen not found (is it plugged in?)")
        try:
            d = _Hidraw(path, blocking)
        except PermissionError:
            sys.exit(f"no permission for {path}: install udev/70-llhmi-smartscreen.rules")
        return path, d
    d = _Hidapi()
    return d.path, d


def send(dev, data: bytes):
    for i in range(0, max(len(data), 1), REPORT):
        chunk = data[i:i + REPORT].ljust(REPORT, b"\0")
        try:
            dev.write(b"\0" + chunk)  # leading 0 = report ID (device uses none)
        except (TimeoutError, OSError):
            sys.exit("screen stopped accepting data (usually after a USB reset).\n"
                     "Unplug it fully, plug back in, and retry.")


def read(dev, timeout):
    """One IN report (bytes), or b"" on timeout."""
    return dev.read(timeout)


def close(dev):
    dev.close()


def read_reports(dev, seconds):
    end = time.time() + seconds
    while (left := end - time.time()) > 0:
        r = dev.read(left)
        if r:
            print("IN :", r.hex(" "))


def time_packet(brightness, bl_off=0, now=None):
    n = now or datetime.datetime.now()
    return bytes([0x03, 0x01, 0x15, (n.year - 2000) & 0xFF, n.month, n.day,
                  n.hour, n.minute, n.second,
                  ((bl_off << 3) | n.isoweekday()) & 0xFF, max(1, min(100, brightness))])


def values_packet(items):
    out = bytearray([0x00, len(items)])
    for typ, val in items[:20]:
        v = int(val) & 0xFFFF
        out += bytes([typ & 0xFF, v >> 8, v & 0xFF])
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    p = sub.add_parser("listen"); p.add_argument("-s", type=float, default=5)
    p = sub.add_parser("time"); p.add_argument("-b", "--brightness", type=int, default=100)
    p = sub.add_parser("values", help="e.g. values 1:42 2:77")
    p.add_argument("pairs", nargs="+")
    p = sub.add_parser("sweep", help="send value V under each type code in a range, one at a time")
    p.add_argument("--start", type=int, default=0); p.add_argument("--end", type=int, default=40)
    p.add_argument("--value", type=int, default=88); p.add_argument("--delay", type=float, default=1.5)
    a = ap.parse_args()

    path, fd = open_dev()
    print("using", path)
    if a.cmd == "info":
        return
    if a.cmd == "listen":
        read_reports(fd, a.s)
    elif a.cmd == "time":
        pkt = time_packet(a.brightness)
        print("OUT:", pkt.hex(" "))
        for _ in range(5):  # vendor app resends every 200 ms
            send(fd, pkt); read_reports(fd, 0.2)
    elif a.cmd == "values":
        items = [tuple(int(x, 0) for x in p.split(":")) for p in a.pairs]
        pkt = values_packet(items)
        print("OUT:", pkt.hex(" "))
        for _ in range(5):
            send(fd, pkt); read_reports(fd, 0.2)
    elif a.cmd == "sweep":
        for t in range(a.start, a.end + 1):
            pkt = values_packet([(t, a.value)])
            print(f"type {t:3d}  OUT:", pkt.hex(" "), flush=True)
            stop = time.time() + a.delay
            while time.time() < stop:
                send(fd, pkt); read_reports(fd, 0.2)


if __name__ == "__main__":
    main()
