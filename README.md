# llhmi-smartscreen-linux

Linux and Windows tooling for the llhmi 3.5" USB "Smart Screen" (`0483:0065`), without the vendor app.

It isn't a Turing / XuanFang / Qiye screen, so
[turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python) doesn't
drive it. The USB protocol and theme format are documented in [PROTOCOL.md](PROTOCOL.md).
Unofficial, not affiliated with llhmi or any seller.

| | | | |
|---|---|---|---|
| ![](imgs/demo_ai_rig.jpg) | ![](imgs/demo_eflow_charge.jpg) | ![](imgs/demo_eflow_discharge.jpg) | ![](imgs/demo_pc.jpg) |

A custom paged dashboard (an LLM box, a power station, a PC; values staged for the photos). It can
also run vendor themes and converted turing-smart-screen-python themes.

## Is this my screen?

<img src="imgs/box.jpg" width="420" alt="retail box: 3.5 INCH IPS PANEL Smart Screen">

| | |
|---|---|
| USB ID | `0483:0065` (shows as STMicroelectronics in `lsusb`) |
| USB strings | manufacturer `llhmi.com`, product `llTechCo.,Ltd`, serial `2022100600` |
| Panel | 3.5" IPS, 320×480 |
| Ports | USB-C, plus a 4-pin header for a motherboard's internal USB header |
| Board | `SM035H480320_15 -V03` (silkscreen dated 2026-1-4), MCU is a read-locked Artery AT32F425 ([teardown](HARDWARE.md)) |
| Vendor app | `3.5 Inch SmartMonitor.exe` (Qt5), themes in `img.dat` |
| Sold as | Fuldho, or unbranded "3.5 inch IPS smart screen / PC monitor / AIDA64 sub-screen" (AIDA64 can't actually drive it) |

```sh
lsusb | grep 0483:0065
```

Same USB ID but different strings? Open an issue; it's probably the same firmware.

## Limits

The screen is a widget player, not a display you can draw on. A theme (background, layout, fonts,
all text) is flashed once, about a minute per flash, and after that the only live input is
"widget N shows number X". So there's no free text at runtime, no graphs or images, and new text
means a rebuild and reflash. If you need freeform output, get a different screen.

Within that, the tools get fairly far: up to 10 pre-baked words per spot, blanking, one decimal
place, pages, brightness and backlight off. Other limits:

- about 27 live widgets per theme, one fixed colour each
- one portrait orientation only (thick bezel on top)
- after any USB bus reset (warm reboot, suspend, a loose cable) it ignores writes until it loses
  power; the sleep hook below covers suspend
- on Windows there are no CPU temperatures, and no GPU temperatures except on NVIDIA; Windows only
  exposes them through a driver

Back up your stock `img.dat` (it ships with the vendor app); `smartscreen-upload` can put it back.

## Install

### Linux

```sh
pipx install "llhmi-smartscreen[tui] @ git+https://github.com/Cahb/llhmi-smartscreen-linux"

# device access + /dev/smartscreen symlink; replug the screen afterwards
curl -fsSLO https://raw.githubusercontent.com/Cahb/llhmi-smartscreen-linux/main/udev/70-llhmi-smartscreen.rules
sudo cp 70-llhmi-smartscreen.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger
smartscreen info

smartscreen-init                  # example config -> ~/.config/smartscreen
smartscreen-build                 # -> ~/.config/smartscreen/build/ (look at preview.png)
smartscreen-upload ~/.config/smartscreen/build/img.dat --yes

mkdir -p ~/.config/systemd/user
curl -fsSL https://raw.githubusercontent.com/Cahb/llhmi-smartscreen-linux/main/systemd/smartscreend.service \
  -o ~/.config/systemd/user/smartscreend.service
systemctl --user enable --now smartscreend
```

If you suspend or hibernate, this hook parks the screen before sleep so it survives resume
(warm reboots can't be helped; the BIOS resets USB):

```sh
curl -fsSL https://raw.githubusercontent.com/Cahb/llhmi-smartscreen-linux/main/systemd/smartscreen-sleep \
  | sudo install -D -m 755 /dev/stdin /usr/lib/systemd/system-sleep/smartscreen
```

Python 3.9+. To hack on it: clone, then `pip install -e ".[tui]"`.

### Windows

No driver needed. Close the vendor app first; only one program can talk to the screen.

```bat
python -m pip install "llhmi-smartscreen[tui] @ https://github.com/Cahb/llhmi-smartscreen-linux/archive/refs/heads/main.zip"

python -m llhmi_smartscreen.device info          :: should print "using hidapi llhmi.com ..."
python -m llhmi_smartscreen.init
python -m llhmi_smartscreen.build_theme
python -m llhmi_smartscreen.upload %USERPROFILE%\.config\smartscreen\build\img.dat --yes
python -m llhmi_smartscreen.daemon               :: keep this window open
python -m llhmi_smartscreen.ctl                  :: TUI, in a second window
```

The `smartscreen-*` commands work too if Python's `Scripts` folder is on your PATH. Use Task
Scheduler to start the daemon at login. macOS should work through `hidapi` but is untested.

## Your own dashboard

Pages are a Python file (`~/.config/smartscreen/pages.py`), data comes from small Python source
files, and `screenctl` (CLI and TUI) or the daemon's HTTP API switches pages, brightness and the
backlight. Details in [USAGE.md](USAGE.md).

A ready-to-run example lives in [`showcase/`](showcase/): synthetic, animated values across several
pages (no real hardware or network needed) — point `$SMARTSCREEN_CONFIG` at it to see the dashboard move.

## Other people's themes

![converted themes, rendered with demo values](imgs/theme_gallery.jpg)

On the real screen, with live data:

| ROG03 (vendor) | Cyberpunk (Windows) | LandscapeTechnology | gauge at 79 % | gauge at 100 % |
|---|---|---|---|---|
| ![](imgs/real/rog03.jpg) | ![](imgs/real/cyberpunk.jpg) | ![](imgs/real/landscape_technology.jpg) | ![](imgs/real/gauge_79.jpg) | ![](imgs/real/gauge_100.jpg) |

```sh
# a vendor theme (.ui files from the vendor app's theme_* folders)
smartscreen-ui "theme_ROG03/ROG03.ui" rog03/ --remap 11=7 13=9    # --remap fixes widgets wired to the wrong sensor

# a 3.5" turing-smart-screen-python theme, fetched from GitHub with its fonts
pip install "llhmi-smartscreen[turing]"
smartscreen-turing Cyberpunk cyberpunk/ --text CPU_MODEL=@cpu --text GPU_MODEL=@gpu --text RAM_MODEL=@ram
smartscreen-turing Cyberpunk --list-text                          # the theme's static texts

smartscreen-preview cyberpunk/img.dat look.png --frame            # how it will look, in your mount pose
smartscreen-upload cyberpunk/img.dat --yes
smartscreen-vendor                                                 # feed live CPU, GPU, RAM, disk, net, clock
```

Images, static text, numbers, horizontal bars and date/time convert as they are. Radial gauges
become ten pre-drawn arcs, so they move in 10 % steps. Line graphs, FPS and fan speed are dropped.
`--text` replaces a theme's static text (like a hard-coded "Intel i5-10400") with your hardware,
or any literal.

### Mounting

`smartscreen-mount` stores how the screen sits on your desk, and the uploader rotates every theme to
match. Poses count from the retail-box picture (landscape, USB ports on the top and left edges):
`0` landscape, `90` portrait (ports left and bottom), `180` landscape upside down. The other
portrait pose isn't possible; the firmware has only one portrait rotation.

## Commands

| Command | What it does |
|---|---|
| `smartscreen` | low-level device access: `info`, `listen`, `time`, `values` |
| `smartscreen-upload` | flash a theme |
| `smartscreen-theme` | decompile / compile `img.dat` |
| `smartscreen-init` | copy the example config to `~/.config/smartscreen` |
| `smartscreen-build` | build a theme from your `pages.py` |
| `smartscreend` | the dashboard daemon |
| `screenctl` | CLI / TUI client |
| `smartscreen-vendor` | feed vendor / converted themes with live system data |
| `smartscreen-ui` | convert a vendor `.ui` theme |
| `smartscreen-turing` | convert a turing-smart-screen-python 3.5" theme |
| `smartscreen-preview` | render any `img.dat` to PNG |
| `smartscreen-mount` | set how the screen is mounted |

Config, sources and build output live in `~/.config/smartscreen/` (or `$SMARTSCREEN_CONFIG`).

## License

MIT
