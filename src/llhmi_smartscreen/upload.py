#!/usr/bin/env python3
"""Upload a compiled theme (img.dat) to the llhmi 3.5" screen over its HID pipe.

Sequence (reversed from vendor app):
  1. send 01 "reset"        -> screen reboots into bootloader ("boot" on screen)
  2. wait for re-enumeration, then ~2 s
  3. send "ymodem\\0"        -> bootloader answers 'C'
  4. standard YMODEM-1K: block0 (name+size), 1024-byte blocks, CRC16, EOT, null block0
THIS WRITES THE SCREEN'S THEME FLASH.
"""
import argparse
import os
import sys
import time

from . import device as screen

SOH, STX, EOT, ACK, NAK, CAN, CRC_C = 0x01, 0x02, 0x04, 0x06, 0x15, 0x18, 0x43


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def block(num: int, payload: bytes, size: int) -> bytes:
    hdr = SOH if size == 128 else STX
    data = payload.ljust(size, b"\x1a" if num else b"\0")
    c = crc16(data)
    return bytes([hdr, num & 0xFF, 0xFF - (num & 0xFF)]) + data + bytes([c >> 8, c & 0xFF])


def build_blocks(name: str, data: bytes):
    blk0 = block(0, name.encode() + b"\0" + str(len(data)).encode(), 128)
    blocks, n, off = [], 1, 0
    while off < len(data):
        chunk = data[off:off + 1024]
        blocks.append(block(n, chunk, 128 if len(chunk) <= 128 else 1024))
        off += len(chunk); n += 1
    return blk0, blocks, block(0, b"", 128)


class Link:
    def __init__(self):
        self.path, self.fd = screen.open_dev(blocking=True)
        self.pending = bytearray()

    def send(self, data):
        screen.send(self.fd, data)

    def wait_for(self, wanted, timeout):
        """Return first non-zero control byte in `wanted` (or CAN) within timeout, else None."""
        end = time.time() + timeout
        while True:
            while self.pending:
                b = self.pending.pop(0)
                if b in wanted or b == CAN:
                    return b
            left = end - time.time()
            if left <= 0:
                return None
            r = screen.read(self.fd, left)
            if r:
                self.pending += bytes(x for x in r if x)

    def close(self):
        screen.close(self.fd)


def devnum():
    try:
        return open("/sys/bus/usb/devices/1-5/devnum").read().strip()
    except OSError:
        return None


def enter_download_mode():
    # Vendor app: send reset, 0.5 s, close, 2 s, reopen. The screen freezes its
    # animation and waits for "ymodem" (no USB re-enumeration).
    link = Link()
    print("-> 01 'reset' (animation should freeze)")
    link.send(b"\x01reset")
    time.sleep(0.5)
    link.close()
    time.sleep(2)


def upload(name, data, blk0, blocks, fin):
    link = Link()
    print("-> 'ymodem'")
    link.send(b"ymodem\0")
    r = link.wait_for({CRC_C, ACK}, 30)
    if r == ACK:  # screen sends ACK, then 'C'
        r = link.wait_for({CRC_C}, 30)
    if r != CRC_C:
        sys.exit("no 'C' from screen (nothing written yet)")
    for attempt in range(10):
        link.send(blk0)
        r = link.wait_for({ACK, NAK}, 10)
        if r == ACK:
            break
        if r == CAN:
            sys.exit("bootloader cancelled at block0")
    else:
        sys.exit("block0 not acknowledged")
    link.wait_for({CRC_C}, 60)  # receiver erases flash, then asks for data
    t0 = time.time()
    for i, b in enumerate(blocks, 1):
        for attempt in range(10):
            link.send(b)
            r = link.wait_for({ACK, NAK}, 10)
            if r == ACK:
                break
            if r == CAN:
                sys.exit(f"bootloader cancelled at block {i}")
        else:
            sys.exit(f"block {i} failed 10 times; theme flash is incomplete, re-run the upload")
        if i % 50 == 0 or i == len(blocks):
            el = time.time() - t0
            print(f"   {i}/{len(blocks)} blocks  {100*i//len(blocks)}%  {el:.0f}s", flush=True)
    for attempt in range(5):
        link.send(bytes([EOT]))
        if link.wait_for({ACK, NAK}, 10) == ACK:
            break
    if link.wait_for({CRC_C}, 10) == CRC_C:
        link.send(fin)
        link.wait_for({ACK}, 10)
    print("upload finished")


def park():
    """Empty YMODEM session: reset -> ymodem -> EOT -> null block 0. The panel reboots (~1-3 s) and comes
    back unconfigured, with its theme intact. Done before suspend so the resume-time USB reset hits a
    fresh, unconfigured panel instead of locking a configured one (see PROTOCOL.md, Transport)."""
    enter_download_mode()
    link = Link()
    link.send(b"ymodem\0")
    r = link.wait_for({CRC_C, ACK}, 10)
    if r == ACK:
        r = link.wait_for({CRC_C}, 10)
    if r != CRC_C:
        sys.exit("park: no 'C' from screen")
    for _ in range(5):
        link.send(bytes([EOT]))
        if link.wait_for({ACK, NAK}, 5) == ACK:
            break
    if link.wait_for({CRC_C}, 5) == CRC_C:
        link.send(block(0, b"", 128))
        link.wait_for({ACK}, 5)
    link.close()
    print("parked: panel reboots and comes back unconfigured")


def main():
    if "--park" in sys.argv:
        return park()
    ap = argparse.ArgumentParser(epilog="--park: reboot the panel into an unconfigured state (before suspend)")
    ap.add_argument("file", help="compiled theme (img.dat)")
    ap.add_argument("--rotate", type=int, choices=[0, 90, 180, 270],
                    help="header rotation (default: from your mount, see smartscreen-mount)")
    ap.add_argument("--keep-rotation", action="store_true", help="flash the file's rotation unchanged")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true", help="really write flash")
    ap.add_argument("--skip-reset", action="store_true", help="screen already in download mode")
    a = ap.parse_args()

    data = bytearray(open(a.file, "rb").read())
    if data[0] != 0x96:
        sys.exit("not a compiled theme (expected 0x96 header)")
    if a.rotate is None and not a.keep_rotation:
        from . import mount
        w, h = mount.theme_size(data)
        a.rotate = mount.rotation_for(w, h)
        print(f"rotation {a.rotate} (theme {w}x{h}, mount pose {mount.pose()}; override with --rotate)")
    if a.rotate is not None:
        data[1] = {0: 0, 90: 1, 180: 2, 270: 3}[a.rotate]
    data = bytes(data)
    name = "img.dat"
    blk0, blocks, fin = build_blocks(name, data)
    print(f"file {a.file}: {len(data)} bytes, dir byte={data[1]}, {len(blocks)} data blocks, "
          f"header {data[:4].hex(' ')}")
    print("block0:", blk0[:3].hex(" "), blk0[3:40], "... crc", blk0[-2:].hex(" "))
    if a.dry_run or not a.yes:
        print("dry run: nothing sent (use --yes to flash)")
        return
    if not a.skip_reset:
        enter_download_mode()
    upload(name, data, blk0, blocks, fin)


if __name__ == "__main__":
    main()
