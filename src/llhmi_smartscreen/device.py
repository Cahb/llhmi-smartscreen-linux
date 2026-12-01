#!/usr/bin/env python3
"""Minimal driver/probe for the llhmi 3.5" smart screen (USB HID 0483:0065).

Protocol reversed from the vendor's "3.5 Inch SmartMonitor.exe" (see re/):
  - Byte stream split into 64-byte HID reports (report ID 0, zero padded).
  - Values packet: 00 N [type, hi, lo]*N        (live sensor values)
  - Time packet:   03 01 15 YY MM DD hh mm ss X B
                   YY=year-2000, X=(backlight_off<<3)|weekday(1-7), B=brightness 1..100
None of these commands write flash. Theme upload (YMODEM) is deliberately NOT implemented.
"""
import argparse
import datetime
import glob
import os
import select
import sys
import time

VID, PID = 0x0483, 0x0065
REPORT = 64


STABLE = "/dev/smartscreen"  # symlink from 70-llhmi-smartscreen.rules


def find_hidraw():
    if os.path.exists(STABLE):
        return STABLE
    for dev in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent = open(os.path.join(dev, "device", "uevent")).read()
        if f"HID_ID=0003:{VID:08X}:{PID:08X}" in uevent:
            return "/dev/" + os.path.basename(dev)
    sys.exit("screen not found (is it plugged in?)")


def open_dev():
    path = find_hidraw()
    try:
        return path, os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except PermissionError:
        sys.exit(f"no permission for {path}: install 70-llhmi-smartscreen.rules (see README in chat)")


def send(fd, data: bytes):
    for i in range(0, max(len(data), 1), REPORT):
        chunk = data[i:i + REPORT].ljust(REPORT, b"\0")
        try:
            os.write(fd, b"\0" + chunk)  # leading 0 = report ID (device uses none)
        except TimeoutError:
            sys.exit("screen stopped accepting data (usually after a USB glitch/reconnect).\n"
                     "Unplug it fully, plug back in, and retry.")


def read_reports(fd, seconds):
    end = time.time() + seconds
    while (left := end - time.time()) > 0:
        r, _, _ = select.select([fd], [], [], left)
        if r:
            print("IN :", os.read(fd, REPORT).hex(" "))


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
