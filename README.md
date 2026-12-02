# llhmi-smartscreen-linux

Linux (and Windows) support for the llhmi 3.5" USB "Smart Screen" (`0483:0065`), plus the dashboard I run on it.

The vendor software is Windows-only, and this isn't a Turing / XuanFang / Qiye screen, so
[turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python) doesn't
work with it. I reverse-engineered the USB protocol and the theme format (see [PROTOCOL.md](PROTOCOL.md))
and built a small paged dashboard on top.

Unofficial; not affiliated with llhmi or any seller. Flashing a theme is what the vendor app does
too, but back up your stock theme first.

| | | | |
|---|---|---|---|
| ![](imgs/demo_ai_rig.jpg) | ![](imgs/demo_eflow_charge.jpg) | ![](imgs/demo_eflow_discharge.jpg) | ![](imgs/demo_pc.jpg) |

That's my desk: pages for my LLM box, my power station and my PC (values staged with
`screenctl demo` for the photos). Pages and data sources are just config, so yours show whatever you want.

## Limitations

This screen is a widget player, not a display you can draw on. The theme (background, layout,
fonts, every piece of text) is flashed once, and after that the only thing you can send is
"widget N shows number X". So:

- no free text at runtime: no song titles, hostnames or log lines, unless you baked them in
- no graphs, images or anything else you'd draw per frame
- changing any text means rebuilding the theme and flashing it again (about a minute)

The dashboard gets a lot out of that anyway: it swaps between up to 10 pre-baked words per spot,
blanks values, does one decimal place, cycles pages and dims or turns off the backlight. If you
need real freeform output, this firmware can't do it; you'd want a different screen (an ESP32
board with a display, for example).

## Is this my screen?

<img src="imgs/box.jpg" width="420" alt="retail box: 3.5 INCH IPS PANEL Smart Screen">

| | |
|---|---|
| USB ID | `0483:0065` (shows as STMicroelectronics in `lsusb`) |
| USB strings | manufacturer `llhmi.com`, product `llTechCo.,Ltd`, serial `2022100600` |
| Linux | HID device, `/dev/hidrawN` |
| Panel | 3.5" IPS, 320×480 |
| Ports | USB-C, plus a 4-pin header for a motherboard's internal USB header |
| Board | `SM035H480320_15 -V03` (silkscreen dated 2026-1-4), unmarked 48-pin MCU |
| Vendor app | `3.5 Inch SmartMonitor.exe` (Qt5), themes in `img.dat` |
| In the box | a leaflet "3.5INCH SMART SCREEN USER MANUAL" linking to a `smartdisplay.lanzouo.com` download |
| Sold as | Fuldho, or unbranded "3.5 inch IPS smart screen / PC monitor / AIDA64 sub-screen" (despite the name, AIDA64 can't drive it) |

```sh
lsusb | grep 0483:0065
cat /sys/bus/usb/devices/*/manufacturer 2>/dev/null | grep -i llhmi
```

Same USB ID but different strings? Open an issue; it's probably the same firmware.

## Install

```sh
pipx install "llhmi-smartscreen[tui] @ git+https://github.com/Cahb/llhmi-smartscreen-linux"

# device access + /dev/smartscreen symlink; replug the screen afterwards
curl -fsSLO https://raw.githubusercontent.com/Cahb/llhmi-smartscreen-linux/main/udev/70-llhmi-smartscreen.rules
sudo cp 70-llhmi-smartscreen.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger
smartscreen info

smartscreen-init                  # example config -> ~/.config/smartscreen
smartscreen-build                 # -> ~/.config/smartscreen/build/ (look at preview.png)
smartscreen-upload ~/.config/smartscreen/build/img.dat --yes    # ~1 min

mkdir -p ~/.config/systemd/user
curl -fsSL https://raw.githubusercontent.com/Cahb/llhmi-smartscreen-linux/main/systemd/smartscreend.service \
  -o ~/.config/systemd/user/smartscreend.service
systemctl --user enable --now smartscreend
```

Optional, if you suspend or hibernate: after any USB bus reset the panel stops accepting data until
it's unplugged, and resume resets the bus. This hook parks the panel before sleep so it survives:

```sh
curl -fsSL https://raw.githubusercontent.com/Cahb/llhmi-smartscreen-linux/main/systemd/smartscreen-sleep \
  | sudo install -D -m 755 /dev/stdin /usr/lib/systemd/system-sleep/smartscreen
```

It can't help with warm reboots: many BIOSes configure and reset USB during POST.

Python 3.9+ and Pillow; `textual` for the TUI (drop `[tui]` if you don't want it).
To hack on it: clone, then `pip install -e ".[tui]"`.

Keep a copy of your stock `img.dat` (it ships with the vendor app); `smartscreen-upload` puts it back.

## Windows

Works too, with no vendor app and no driver (it's a plain HID device). Close the vendor
"SmartMonitor" app first, since only one program can drive the screen at a time.

```bat
python -m pip install "llhmi-smartscreen[tui] @ https://github.com/Cahb/llhmi-smartscreen-linux/archive/refs/heads/main.zip"

python -m llhmi_smartscreen.device info          :: should print "using hidapi llhmi.com ..."
python -m llhmi_smartscreen.init
python -m llhmi_smartscreen.build_theme
python -m llhmi_smartscreen.upload %USERPROFILE%\.config\smartscreen\build\img.dat --yes
python -m llhmi_smartscreen.daemon               :: keep this window open
python -m llhmi_smartscreen.ctl                  :: TUI, in a second window
```

The `smartscreen-*` / `screenctl` commands work too if Python's `Scripts` folder is on your PATH.
On Windows the built-in sources report CPU usage and clock, RAM, disk, network, and GPU usage and VRAM
for any GPU (from Windows' own performance counters; NVIDIA also gives temperature and clock via NVML).
CPU temperature and AMD/Intel GPU temperature stay blank: Windows only exposes them through a driver. There's no systemd, udev or
sleep hook there; run the daemon at login with Task Scheduler if you want it permanent.
macOS should work the same way through `hidapi`, but it's untested.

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

Up to 10 pages of 7 rows. A row's type depends on its position: rows 1–4 and 6 are whole numbers,
row 5 is a word, row 7 has one decimal. Keeping the same kind of value in the same row on every
page makes the screen easier to read at a glance.

The firmware can't draw text at runtime, so every label, unit and word is a bitmap baked into the
theme. Each widget holds at most 10 of them (for example, row 1's labels across all pages);
`smartscreen-build` tells you when you go over. A label or unit can be a list like
`["ETA", "LEFT", "FULL"]`, and a source picks one at runtime. `WORDS`, `STATUS`, `ALERTS` and `DEMO`
are optional; the example config shows each.

Anything that adds new text or changes the layout needs a rebuild and a flash. Values, switching
pages, brightness, on/off, and choosing between already-baked words don't.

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
`/sys`. One source is built in, [`local_pc.py`](src/llhmi_smartscreen/sources/local_pc.py)
(CPU, GPU, temperatures, RAM, load); `smartscreen-init` also drops an example source next to your pages.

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

## Other people's themes

The paged dashboard is one option. The screen can also run **vendor themes** and **converted
[turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python) themes**, fed with
live system data:

![converted themes, rendered with demo values](imgs/theme_gallery.jpg)

On the real screen (live data; the CPU gauge at 79 % and 100 % load):

| ROG03 (vendor) | Cyberpunk (Windows) | LandscapeTechnology | gauge 79 % | gauge 100 % |
|---|---|---|---|---|
| ![](imgs/real/rog03.jpg) | ![](imgs/real/cyberpunk.jpg) | ![](imgs/real/landscape_technology.jpg) | ![](imgs/real/gauge_79.jpg) | ![](imgs/real/gauge_100.jpg) |

Limits worth knowing: radial gauges move in 10 % steps, line graphs can't be drawn, rich themes may be
trimmed to ~27 widgets, and on Windows CPU/GPU temperatures are blank for now (they need a driver; an
opt-in bridge to HWiNFO / LibreHardwareMonitor is planned).

```sh
# a vendor theme from the vendor app's theme_* folders (.ui files are RC4-encrypted XML; decrypted here)
smartscreen-ui "theme_ROG03/ROG03.ui" rog03/ --remap 11=7 13=9    # --remap fixes widgets wired to the wrong sensor

# a 3.5" turing-smart-screen-python theme (fetched from GitHub with its fonts)
pip install "llhmi-smartscreen[turing]"
smartscreen-turing Cyberpunk cyberpunk/ --text CPU_MODEL=@cpu --text GPU_MODEL=@gpu --text RAM_MODEL=@ram
smartscreen-turing Cyberpunk --list-text                          # which static texts a theme has

smartscreen-preview cyberpunk/img.dat look.png --frame            # see it on the device, in your mount pose
smartscreen-upload cyberpunk/img.dat --yes                        # rotation comes from smartscreen-mount
smartscreen-vendor                                                 # feed it: CPU, GPU, RAM, disk, net, clock
```

`smartscreen-vendor` sends the vendor app's sensor tags (CPU/GPU temperature, clock, usage, RAM,
disk, network), plus date/time digits and gauge steps. That covers stock themes, converted vendor themes and
converted Turing themes, on Linux and Windows. GPU data comes from NVML on NVIDIA and from the kernel on AMD (Linux).

How the converters map things:

| Theme element | On this screen |
|---|---|
| background, static images, static text | baked into the background, in the theme's own fonts |
| numbers (temperatures, %, clocks, MB…) | number widgets in the same font, colour and position |
| horizontal bars | live progress bars |
| radial gauges | **10-step gauges**: ten pre-drawn arcs, one colour, value text in the middle |
| date / time | digit widgets, fed live |
| line graphs, charts, FPS, fan speed | dropped (no way to draw them, or no driver-free source) |

`--text NAME=@cpu|@gpu|@ram|literal` swaps a static text, such as the author's "Intel i5-10400", for your hardware.

### Mounting

`smartscreen-mount` stores how the screen sits on your desk, and the uploader rotates every theme to match.
Poses are counted from the retail-box picture (landscape, USB ports on the top and left edges):

| `smartscreen-mount` | Shape | Ports | |
|---|---|---|---|
| `0` | landscape | top + left | |
| `90` | portrait | left + bottom | the only portrait pose |
| `180` | landscape | bottom + right | |
| ~~`270`~~ | portrait | right + top | **not possible**: the firmware has no second portrait rotation |

## Commands

| Command | What it does |
|---|---|
| `smartscreen` | low-level device access: `info`, `listen`, `time`, `values` |
| `smartscreen-upload` | flash a theme (YMODEM) |
| `smartscreen-theme` | decompile / compile `img.dat` |
| `smartscreen-init` | copy the example config to `~/.config/smartscreen` |
| `smartscreen-build` | build a theme from your `pages.py` |
| `smartscreend` | the daemon: polls sources, drives the screen, serves the API |
| `screenctl` | CLI / TUI client |
| `smartscreen-vendor` | feed vendor / converted themes with live system data |
| `smartscreen-ui` | convert a vendor `.ui` theme |
| `smartscreen-turing` | convert a turing-smart-screen-python 3.5" theme |
| `smartscreen-preview` | render any `img.dat` to PNG (`--frame`: on the device, in your pose) |
| `smartscreen-mount` | set how the screen is mounted |

The code is in [`src/llhmi_smartscreen/`](src/llhmi_smartscreen/). Your config, sources and build
output live in `~/.config/smartscreen/` (or `$SMARTSCREEN_CONFIG`).

## Other limits

Smaller ones:

- at most ~27 live widgets: the firmware only loads ~30 theme records (the dashboard uses 26)
- one fixed color per widget
- only one portrait orientation (thick bezel on top)
- a flash takes about a minute, then the screen reboots
- after any USB bus reset (warm reboot, suspend, flaky cable) it ignores writes until it loses power: replug it

How the dashboard works around them (word glyphs, blanking with `-1`, the `isDiv1024` decimal mode)
is in [PROTOCOL.md](PROTOCOL.md).

## License

MIT
