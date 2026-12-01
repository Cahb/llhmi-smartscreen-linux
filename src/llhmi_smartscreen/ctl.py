"""screenctl: control the desk smartscreen via smartscreend's HTTP API.

  screenctl                      interactive TUI (arrows/enter/esc/q)
  screenctl show                 show settings + pages
  screenctl status               live status (sources, values, screen connected)
  screenctl page NAME            hold one page (prefix match on title)
  screenctl cycle [SECONDS]      cycle all pages (optionally set speed)
  screenctl brightness 1-100     backlight
  screenctl up | down            step brightness presets 10/25/50/75/100
  screenctl enable|disable PAGE   include/exclude a page from the cycle
  screenctl auto|noauto PAGE     skip the page while its source is offline (default auto)
  screenctl demo NAME|off        staged values from pages.py DEMO (for photos/testing)
  screenctl off | on              backlight off (stops updates) / back on
  screenctl reset                back to defaults
Env SMARTSCREEN_URL (default http://localhost:9124) to control it from another machine.
"""
import json, os, sys, urllib.parse, urllib.request, urllib.error
PRESETS = (10, 25, 50, 75, 100)
URL = os.environ.get("SMARTSCREEN_URL", "http://localhost:9124")


def call(path, body=None):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(json.load(e).get("error", str(e)))
    except OSError as e:
        sys.exit(f"smartscreend not reachable at {URL} ({e})")


def main():
    a = sys.argv[1:]
    cmd = a[0] if a else ""
    if not a and sys.stdin.isatty() and sys.stdout.isatty():  # no args in a terminal: interactive TUI
        try:
            from . import tui
        except ImportError:
            sys.exit("the TUI needs textual: pipx install 'llhmi-smartscreen[tui]' (or pip install textual)")
        tui.main()
        return
    if not a or cmd == "show":
        out = call("/control")
    elif cmd == "status":
        out = call("/status")
    elif cmd == "page" and len(a) > 1:
        out = call("/control", {"page": " ".join(a[1:])})
    elif cmd == "cycle":
        out = call("/control", {"page": None, **({"cycle": float(a[1])} if len(a) > 1 else {})})
    elif cmd == "brightness" and len(a) > 1:
        out = call("/control", {"brightness": int(a[1])})
    elif cmd in ("up", "down"):
        cur = call("/control")["brightness"]
        nxt = [p for p in PRESETS if p > cur] if cmd == "up" else [p for p in PRESETS if p < cur][::-1]
        out = call("/control", {"brightness": nxt[0] if nxt else cur})
    elif cmd in ("enable", "disable", "auto", "noauto") and len(a) > 1:
        out = call("/control", {cmd: " ".join(a[1:])})
    elif cmd == "demo":
        out = call("/control", {"demo": a[1] if len(a) > 1 else "off"})
    elif cmd in ("off", "on"):
        out = call("/control", {"power": cmd})
    elif cmd == "reset":
        out = call("/control", {"reset": True})
    else:
        sys.exit(__doc__)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
