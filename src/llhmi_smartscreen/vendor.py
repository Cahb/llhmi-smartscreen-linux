"""The vendor app's fixed sensor tags ("fast sensors"), used by stock and vendor-made themes.

A vendor theme's number widgets are bound to these slot numbers, so sending the right value on
each tag makes any vendor theme work without configuration. Tag meanings from captures of the
vendor app (momoyuki/smart-screen-python) and checked against the stock theme's widget slots.
"""
import sys

TAGS = {
    1: ("cpu_temp", "C"),
    2: ("cpu_clock", "MHz"),
    3: ("cpu_usage", "%"),
    4: ("cpu_fan", "RPM"),
    5: ("gpu_temp", "C"),
    6: ("gpu_clock", "MHz"),
    7: ("gpu_usage", "%"),
    8: ("gpu_mem_clock", "MHz"),
    9: ("gpu_mem_used", "MB"),
    10: ("ram_used", "MB"),
    11: ("ram_free", "MB"),
    12: ("ram_usage", "%"),
    13: ("ram_total", "MB"),
    14: ("disk_total", "GB"),
    15: ("disk_used", "GB"),
    16: ("disk_free", "GB"),
    17: ("disk_usage", "%"),
    18: ("net_up", "KB/s"),
    19: ("net_down", "KB/s"),
    20: ("volume", "%"),
}
BY_NAME = {name: tag for tag, (name, _) in TAGS.items()}

# extra slots beyond the vendor's 1..20, filled by smartscreen-vendor (used by converted themes)
CLOCK = {"h10": 40, "h1": 41, "n10": 42, "n1": 43, "s10": 44, "s1": 45,
         "yyyy": 46, "m10": 47, "m1": 48, "d10": 49, "d1": 50}
EXTRA = {"cpu_ghz": 51, "gpu_ghz": 52}   # value * 1024, for widgets in /1024 decimal mode
RAM_GB = {"ram_used": 53, "ram_free": 54, "ram_total": 55}   # whole GB: MB overflows int16 above 32 GB


def extra_items(metrics, now=None):
    import datetime
    n = now or datetime.datetime.now()
    out = [(CLOCK["h10"], n.hour // 10), (CLOCK["h1"], n.hour % 10), (CLOCK["n10"], n.minute // 10),
           (CLOCK["n1"], n.minute % 10), (CLOCK["s10"], n.second // 10), (CLOCK["s1"], n.second % 10),
           (CLOCK["yyyy"], n.year), (CLOCK["m10"], n.month // 10), (CLOCK["m1"], n.month % 10),
           (CLOCK["d10"], n.day // 10), (CLOCK["d1"], n.day % 10)]
    for name, slot in RAM_GB.items():
        mb = metrics.get(name)
        if mb is not None:
            out.append((slot, int(round(mb / 1024))))
    for tag, name in ((3, "cpu_usage"), (7, "gpu_usage"), (12, "ram_usage"), (17, "disk_usage")):
        v = metrics.get(name)          # 10-step gauge widgets (converted radials) on slot 100 + tag
        if v is not None:
            out.append((100 + tag, max(0, min(9, int(v // 10)))))   # step k = value >= k*10 %
    for key, mhz in (("cpu_ghz", metrics.get("cpu_clock")), ("gpu_ghz", metrics.get("gpu_clock"))):
        if mhz:
            out.append((EXTRA[key], min(32767, int(mhz / 1000 * 1024 + 52))))
    return out


# plausible values for previews / demos
SAMPLE = {1: 54, 2: 4350, 3: 37, 4: 1180, 5: 61, 6: 2610, 7: 72, 8: 10501, 9: 6144,
          10: 18350, 11: 14418, 12: 56, 13: 32768, 14: 931, 15: 512, 16: 419, 17: 55,
          18: 320, 19: 4800, 20: 40}


def packet_items(metrics):
    """{metric name: value or None} -> [(tag, int)] for the tags we have values for."""
    out = []
    for name, v in metrics.items():
        tag = BY_NAME.get(name)
        if tag is not None and v is not None:
            out.append((tag, max(0, min(32767, int(round(v))))))
    return sorted(out)


def main():
    """smartscreen-vendor: feed a vendor/stock theme with live system metrics (no config)."""
    import argparse
    import time
    from . import device
    from .sysinfo import System

    ap = argparse.ArgumentParser(description="drive a vendor theme with live system metrics")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--brightness", type=int, default=100)
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--disk", help="drive/mount point for the disk values (default: the system drive)")
    a = ap.parse_args()
    sysm, dev, synced = System(disk=a.disk), None, 0
    while True:
        t0 = time.time()
        m = sysm.read()
        items = packet_items(m) + extra_items(m)
        try:
            if dev is None:
                _, dev = device.open_dev()
                synced = 0
            if time.time() - synced > 600:
                device.send(dev, device.time_packet(a.brightness))
                synced = time.time()
            for i in range(0, len(items), 20):
                chunk = items[i:i + 20]
                p = bytearray([0x02, len(chunk)])
                for tag, v in chunk:
                    p += bytes([tag, v >> 8, v & 0xFF])
                device.send(dev, bytes(p))
            if a.verbose:
                print(" ".join(f"{TAGS[t][0] if t in TAGS else t}={v}" for t, v in items), flush=True)
        except (SystemExit, OSError) as e:
            print(f"screen unavailable ({e}); retrying", file=sys.stderr, flush=True)
            if dev is not None:
                try:
                    device.close(dev)
                except OSError:
                    pass
            dev = None
        time.sleep(max(0.2, a.interval - (time.time() - t0)))


if __name__ == "__main__":
    main()
