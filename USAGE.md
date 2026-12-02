# Dashboard: pages, sources, control

## Pages

Pages live in `~/.config/smartscreen/pages.py`:

```python
PAGES = [
    dict(title="THIS PC", src="pc", rows=[
        ("GPU", "pc_gpu", "%"),          # (label, data key, unit)
        ("CPU", "pc_cpu", "%"),
        ("GPU T", "pc_gpu_temp", "C"),
        ("CPU T", "pc_cpu_temp", "C"),
        None,                            # row 5: a word from WORDS
        ("RAM", "pc_ram_gib", "/ {RAM_TOTAL} GiB"),
        ("LOAD", "pc_load", ""),         # row 7: one decimal, max 31.9
    ]),
]
```

Up to 10 pages of 7 rows. Rows 1–4 and 6 are whole numbers, row 5 is a word, row 7 has one
decimal. Keeping the same kind of value in the same row on every page makes the screen easier to
read at a glance.

Every label, unit and word is a bitmap baked into the theme, and each widget holds at most 10 of
them (row 1's labels across all pages, for example). `smartscreen-build` tells you when you go over.
A label or unit can be a list like `["ETA", "LEFT", "FULL"]`, and a source picks one at runtime.
`WORDS`, `STATUS`, `ALERTS` and `DEMO` are optional; the example config shows each.

New text or a layout change needs a rebuild and a flash. Values, page switches, brightness, on/off
and picking between already-baked words don't.

## Data sources

A source is a Python file in `~/.config/smartscreen/sources/`:

```python
NAME = "nas"                       # pages refer to it as src="nas"

def make():
    def poll():                    # called every 2 s from a background thread
        try:
            d = fetch_somehow()
        except Exception:
            return False, {}       # page shows OFFLINE and is skipped in the cycle
        return True, {"nas_used_tb": d.used, "nas_temp": d.temp, "nas_eta_h": None}  # None = blank
    return poll
```

Anything you can read from Python works: an HTTP `/metrics` endpoint, Prometheus, MQTT, a file,
`/sys`. One source is built in, [`local_pc.py`](src/llhmi_smartscreen/sources/local_pc.py) (CPU, GPU,
temperatures, RAM, load), and `smartscreen-init` drops an example source next to your pages.

## Control

![screenctl TUI](imgs/tui.png)

```sh
screenctl                    # TUI: arrows, enter, +/-, esc, q
screenctl page "THIS PC"     # stay on one page        screenctl cycle [SECS]
screenctl brightness 40      # 1-100                   screenctl up | down
screenctl off | on           # backlight off / on
screenctl disable EXAMPLE    # drop a page from the cycle
screenctl demo busy          # staged values           screenctl demo off
screenctl status             # live data and a text copy of what's on screen
```

`screenctl` talks to the daemon's HTTP API on port 9124 (`GET /status`, `GET /control?page=…`,
`POST /control`). There's no authentication, so set `API_BIND=127.0.0.1` if you don't trust your
LAN. `SMARTSCREEN_DRY=1` runs the daemon without touching the device, for trying out a config.
