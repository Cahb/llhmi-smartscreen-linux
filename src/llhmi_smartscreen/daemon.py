#!/usr/bin/env python3
"""smartscreend: drive an llhmi 3.5" screen with a paged live dashboard.

  sources/*.py + <config>/sources/*.py   plugins, polled every TICK s in a background thread
  <config>/pages.py                       pages, rows, words, alerts, demo scenes
  <config>/build/                         theme built by smartscreen-build (must match pages.py)
  HTTP API on API_BIND:API_PORT           /status, /control  (clients: screenctl, curl, phone)
The draw loop only reads the cached poll results, so control changes apply immediately.
Env: SMARTSCREEN_CONFIG (~/.config/smartscreen), TICK (2), API_BIND (0.0.0.0), API_PORT (9124),
     SMARTSCREEN_DRY=1 (never touch the device: test configs while another instance runs)
"""
import datetime
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.parse

from . import device as screen

from . import pagekit as K

P = K.load_pages()
BUILD = K.build_dir()
try:
    SLOTS = json.load(open(os.path.join(BUILD, "slots.json")))
    VOCAB = json.load(open(os.path.join(BUILD, "vocab.json")))  # widget -> baked words
except OSError:
    sys.exit(f"no theme build in {BUILD}: run smartscreen-build and flash it first")
if VOCAB != K.vocab(P):
    print("warning: pages.py changed since the last build; rebuild + flash to match", file=sys.stderr)
TITLES = [p["title"] for p in P.PAGES]
ALERTS = P.ALERTS
DEMO = P.DEMO
DRY = bool(os.environ.get("SMARTSCREEN_DRY"))  # run everything but never touch the device
TICK = float(os.environ.get("TICK", "2"))
PAGE_SECONDS = float(os.environ.get("PAGE_SECONDS", P.PAGE_SECONDS))
CONTROL = os.path.join(K.CONFIG_DIR, "control.json")  # runtime settings, written via the API
DEFAULTS = dict(page=None, cycle=PAGE_SECONDS, brightness=100, power="on", pages={}, demo=None)


def demo_state(name, t):
    """staged values from pages.DEMO; numbers >= 20 wobble a few % so photos look live."""
    import math
    out = {}
    for src, vals in DEMO[name].items():
        j = {}
        for i, (k, v) in enumerate(vals.items()):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 20:
                w = v * (1 + 0.03 * math.sin(t / 3 + i))
                v = round(w) if isinstance(v, int) else round(w, 1)
            j[k] = v
        out[src] = (True, j)
    return out


# pages: {title: {"enabled": bool, "auto": bool}}; auto = skip in the cycle while its source is offline
PAGE_DEFAULT = {"enabled": True, "auto": True}


def page_opts(ctl, title):
    return {**PAGE_DEFAULT, **ctl.get("pages", {}).get(title, {})}


def match_page(v):
    m = [t for t in TITLES if t.lower().startswith(str(v).lower())]
    return m[0] if m else None


API_BIND = os.environ.get("API_BIND", "0.0.0.0")
API_PORT = int(os.environ.get("API_PORT", "9124"))
STATUS = {}  # filled by the main loop, served by GET /status
_ctl_lock = threading.Lock()
WAKE = threading.Event()  # set by the API so control changes apply immediately, not on the next tick


def set_control(changes):
    """Validate + persist control changes; returns (new control, error)."""
    with _ctl_lock:
        c = {k: v for k, v in control().items() if k in DEFAULTS and v != DEFAULTS[k]}
        for k, v in changes.items():
            if k == "page":
                if v in (None, "", "cycle", "none"):
                    c.pop("page", None)
                    continue
                t = match_page(v)
                if not t:
                    return None, f"no page matching {v!r}; pages: {TITLES}"
                c["page"] = t
            elif k in ("enable", "disable", "auto", "noauto"):
                t = match_page(v)
                if not t:
                    return None, f"no page matching {v!r}; pages: {TITLES}"
                opt = c.setdefault("pages", {}).setdefault(t, {})
                if k in ("enable", "disable"):
                    opt["enabled"] = k == "enable"
                else:
                    opt["auto"] = k == "auto"
            elif k == "pages" and isinstance(v, dict):  # POST {"pages": {"AI RIG": {"enabled": false}}}
                for t, o in v.items():
                    if t not in TITLES:
                        return None, f"unknown page {t!r}; pages: {TITLES}"
                    c.setdefault("pages", {}).setdefault(t, {}).update(
                        {kk: bool(vv) for kk, vv in o.items() if kk in PAGE_DEFAULT})
            elif k == "cycle":
                c["cycle"] = max(1.0, float(v))
            elif k == "brightness":
                c["brightness"] = max(1, min(100, int(v)))
            elif k == "power":
                if v not in ("on", "off"):
                    return None, "power must be on/off"
                c["power"] = v
            elif k == "demo":
                if v in (None, "", "off", "none"):
                    c.pop("demo", None)
                elif v in DEMO:
                    c["demo"] = v
                else:
                    return None, f"demo must be off or one of {list(DEMO)}"
            elif k == "reset":
                c = {}
            else:
                return None, f"unknown key {k!r}; keys: page, cycle, brightness, power, enable, disable, auto, noauto, pages, demo, reset"
        os.makedirs(os.path.dirname(CONTROL), exist_ok=True)
        tmp = CONTROL + ".tmp"
        json.dump(c, open(tmp, "w"))
        os.replace(tmp, CONTROL)
        WAKE.set()
        return {**DEFAULTS, **c}, None


class Api(BaseHTTPRequestHandler):
    """GET /status | GET /control | GET /control?page=ai&brightness=40 | POST /control {json}"""

    def reply(self, code, obj):
        body = json.dumps(obj, indent=1).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/status":
            return self.reply(200, STATUS)
        if u.path == "/control":
            q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
            if not q:
                c = control()
                return self.reply(200, {**c, "pages": {t: page_opts(c, t) for t in TITLES},
                                        "sources": {p["title"]: p["src"] for p in P.PAGES},
                                        "demos": list(DEMO)})
            c, err = set_control(q)
            return self.reply(400 if err else 200, {"error": err} if err else c)
        self.reply(404, {"endpoints": ["/status", "/control"]})

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path != "/control":
            return self.reply(404, {"endpoints": ["/control"]})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            c, err = set_control(body)
        except (ValueError, TypeError) as e:
            c, err = None, str(e)
        self.reply(400 if err else 200, {"error": err} if err else c)

    def log_message(self, *a):
        pass


def control():
    try:
        return {**DEFAULTS, **json.load(open(CONTROL))}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def encode(row, v):
    if v is None:
        return -1  # blank (huge '-' glyph pushes digits out of the widget)
    if row == K.DEC_ROW:  # firmware shows value/1024 truncated to 1 decimal
        return min(32767, int(round(v, 1) * 1024 + 52))
    return max(0, min(32767, int(round(v))))


def word(widget, text):
    """glyph index of a baked word, -1 (blank) if absent."""
    try:
        return VOCAB[widget].index(text)
    except ValueError:
        return -1


def fmt_value(r, v):
    if v is None:
        return ""
    if r == K.WORD_ROW:
        return P.WORDS[int(v)] if 0 <= int(v) < len(P.WORDS) else ""
    return f"{int(round(v, 1) * 10) / 10:g}" if r == K.DEC_ROW else str(int(round(v)))


def alert(src, data):
    for key, thr, above, w in ALERTS.get(src, []):
        v = data.get(key)
        if v is not None and (v >= thr if above else v < thr):
            return w
    return ""


def page_values(pi, online, data, pos, count):
    """slot values for page pi + a text mirror of what the screen shows."""
    page = P.PAGES[pi]
    n = datetime.datetime.now()
    st = "OFFLINE" if not online else alert(page["src"], data)
    # <=4 pages: the theme bakes every "i/j", so show the position in the live cycle.
    # more pages: only "i/N" is baked, so show the page's fixed position (skipped pages leave gaps).
    npages = len(P.PAGES)
    counter = f"{pos + 1}/{count}" if npages <= 4 else f"{pi + 1}/{npages}"
    out = dict(title=word("title", page["title"]), page=word("page", counter), status=word("status", st) if st else -1,
               clock_h=n.hour, clock_m10=n.minute // 10, clock_m1=n.minute % 10)
    rows = []
    fmt = K.fmt
    for r, row in enumerate(page["rows"]):
        if not row:
            out[f"r{r}_label"] = out[f"r{r}_value"] = -1
            if r != K.WORD_ROW:
                out[f"r{r}_unit"] = -1
            rows.append(["", "", ""])
            continue
        key = row[1]
        lab = data.get(key + ".label") or K.alts(row[0])[0]
        unit = fmt(data.get(key + ".unit") or K.alts(row[2])[0])
        v = data.get(key) if online else None
        out[f"r{r}_label"] = word(f"r{r}_label", lab)
        if r != K.WORD_ROW:
            out[f"r{r}_unit"] = word(f"r{r}_unit", unit) if online and unit else -1
        out[f"r{r}_value"] = encode(r, v)
        rows.append([lab, fmt_value(r, v), unit if online else ""])
    display = dict(title=page["title"], status=st, page=counter, clock=f"{n:%H:%M}", rows=rows)
    return out, display


def packets(values):
    items = [(SLOTS[k], v) for k, v in values.items() if k in SLOTS]
    for i in range(0, len(items), 20):
        chunk = items[i:i + 20]
        p = bytearray([0x02, len(chunk)])
        for s, x in chunk:
            x &= 0xFFFF
            p += bytes([s, x >> 8, x & 0xFF])
        yield bytes(p)


def main():
    threading.Thread(target=ThreadingHTTPServer((API_BIND, API_PORT), Api).serve_forever, daemon=True).start()
    src = K.load_sources()
    missing = {p["src"] for p in P.PAGES} - set(src)
    if missing:
        sys.exit(f"pages.py uses unknown sources {missing}; have {list(src)}")
    latest, polled = {}, threading.Event()

    def poller():  # sources are polled in the background; the screen loop never waits on the network
        while True:
            t = time.monotonic()
            for k, f in src.items():
                try:
                    latest[k] = f()
                except Exception as e:  # a broken source goes offline, the rest keep working
                    print(f"source {k}: {e!r}", file=sys.stderr, flush=True)
                    latest[k] = (False, {})
            polled.set()
            time.sleep(max(0.2, TICK - (time.monotonic() - t)))

    threading.Thread(target=poller, daemon=True).start()
    polled.wait()
    fd, synced, start, bright, power = None, -1e9, time.monotonic(), None, None
    while True:
        t0 = time.monotonic()
        ctl = control()
        state = dict(latest) if not ctl.get("demo") else demo_state(ctl["demo"], t0)
        hold = TITLES.index(ctl["page"]) if ctl["page"] in TITLES else None
        enabled = [i for i, t in enumerate(TITLES) if page_opts(ctl, t)["enabled"]]
        # nothing enabled (and no page held) -> screen goes dark, same as power off
        blank = not enabled and hold is None
        enabled = enabled or [0]
        cyc = [i for i in enabled if state[P.PAGES[i]["src"]][0] or not page_opts(ctl, TITLES[i])["auto"]] or enabled[:1]
        if hold is not None:
            pi, pos, count = hold, (cyc.index(hold) if hold in cyc else 0), max(1, len(cyc))
        else:
            pos = int((t0 - start) // max(1, ctl["cycle"])) % len(cyc)
            pi, count = cyc[pos], len(cyc)
        online, data = state[P.PAGES[pi]["src"]]
        values, display = page_values(pi, online, data, pos, count)
        try:
            if DRY:
                raise StopIteration
            if fd is None:
                _, fd = screen.open_dev()
                synced = -1e9
            want = "off" if ctl["power"] == "off" or blank else "on"
            off = want == "off"
            # off = backlight timer armed + no data (any data packet wakes the screen)
            # periodic clock resync only while on: any packet briefly wakes a dark backlight
            # (brightness changes while off wait until it's switched on again)
            if (time.monotonic() - synced > 600 and not off) or (bright != ctl["brightness"] and not off) \
                    or power != want:
                bright, power = ctl["brightness"], want
                screen.send(fd, screen.time_packet(bright, bl_off=1 if off else 0))
                synced = time.monotonic()
            if not off:
                for p in packets(values):
                    screen.send(fd, p)
        except StopIteration:
            pass
        except (SystemExit, OSError) as e:
            print(f"{datetime.datetime.now():%H:%M:%S} screen unavailable ({e}); retrying",
                  file=sys.stderr, flush=True)
            if fd is not None:
                try:
                    screen.close(fd)
                except OSError:
                    pass
            fd = None
        STATUS.update(time=datetime.datetime.now().isoformat(timespec="seconds"), screen=fd is not None,
                      page=P.PAGES[pi]["title"], control=ctl, display=display,
                      dark=("power off" if ctl["power"] == "off" else "all pages disabled" if blank else None),
                      cycle=[TITLES[i] for i in cyc],
                      sources={k: {"online": on, "data": {a: (round(b, 1) if isinstance(b, float) else b)
                                                                  for a, b in dd.items()}}
                               for k, (on, dd) in state.items()})
        if "-v" in sys.argv:
            print(P.PAGES[pi]["title"], online, json.dumps({k: round(v, 1) if v else v for k, v in data.items()}),
                  flush=True)
        WAKE.wait(max(0.2, TICK - (time.monotonic() - t0)))
        WAKE.clear()


if __name__ == "__main__":
    main()
