# llhmi 3.5" "SmartMonitor": protocol and theme format

These are reverse-engineering notes for a cheap 3.5" 320×480 IPS USB "PC monitor" screen. It is
**not** a Turing / XuanFang / Qiye screen, so `turing-smart-screen-python` does not support it.
Everything below was verified on real hardware unless marked *untested*.

## Identify your device

| | |
|---|---|
| USB ID | `0483:0065` (STMicroelectronics VID, so an STM32 or clone inside) |
| Manufacturer string | `llhmi.com` |
| Product string | `llTechCo.,Ltd` |
| Serial | `2022100600` (looks like a firmware date, probably the same on every unit) |
| Class | USB HID, shows up as `/dev/hidrawN` |
| Vendor app | `3.5 Inch SmartMonitor.exe` (Qt5, Windows), distributed via a lanzou share link |
| Panel | 320×480 portrait-native IPS; the stock theme is landscape (480×320) |
| Board | USB-C port, plus a 4-pin header that the manual says connects to the motherboard's internal **9-pin USB 2.0 header**, so it's most likely plain USB (5V, D-, D+, GND), not a debug port |
| PCB | `SM035H480320_15 -V03` (dated 2026-1-4). MCU is an unmarked LQFP-48; an 8-pin SPI flash holds the theme. Unpopulated 2.54 mm headers: `C D G V` (SWD) and `Rx Tx R I G V` (UART/reset/boot). SWD didn't answer with press-fit contacts, so read protection is unknown |

The vendor app's `config.ini` has `[connectType] isUart=false`, and the app ships `Qt5SerialPort`.
So some variant of this firmware also speaks the protocol over UART (*untested*). The vendor manual
only documents USB: an external USB-C cable, or the internal 9-pin motherboard header.

## Reference build

Everything here was reversed from this vendor build. If yours hashes differently, the protocol
may have changed; please open an issue.

| File | Size | MD5 | SHA-256 |
|---|---|---|---|
| installer (`3.5 Inch SmartMonitor.exe`, Inno Setup) | 36 909 560 | `6cb197ebf860925fb4faffbcb014fb97` | `6cad568f7462fa199c3e08ca10815f756b93e4f500b751d186abc158b8aab799` |
| app `3.5 Inch SmartMonitor.exe` (unpacked, built 2024-04-12) | 3 483 136 | `4a7b2ba030dd92f52fca81a5f84b9c50` | `cead3fbaee5bb4d920adcdf75a3b531399fc1f4a49333c8e7117db6336d84e5c` |
| stock theme `img.dat` from that app | 2 127 133 | | `0d608122e0bc86f08e4d2c56c31f9e07e62955313b663fa2cd74a8349552dc47` |

The app has no version resource. The 2024-04-12 date comes from its file timestamp and a
"20240412" build path in its `config.ini`.

## The model in one paragraph

The firmware is a **widget player, not a framebuffer.** A *theme* (`img.dat`) is flashed once. It
holds a background, an idle animation and a list of widgets, and each widget's pixels are baked in.
At runtime the only live input is **"slot N = 16-bit integer"**. There is no command to draw text,
pixels or images. Every word on screen is a pre-rendered bitmap inside the theme. You choose what is
shown by sending numbers.

## Transport

- HID reports of **64 bytes**. Write `0x00` (report ID) + 64 bytes to `/dev/hidrawN`. Pad with zeros.
- Longer messages are just split across 64-byte reports.
- Quirk: once the host has configured the panel, **any USB bus reset** (warm reboot, BIOS,
  `USBDEVFS_RESET`, a flaky cable) leaves it ignoring OUT reports: writes fail with `ETIMEDOUT`
  (about 5 s) until the panel **loses power**. No software reset recovers it. The display keeps showing
  the last frame. Workaround before suspend: "park" the panel (`reset` → `ymodem` → `EOT` → empty
  block 0) so it reboots unconfigured. Root cause measured by
  [BigLinux](https://github.com/biglinux/big-screen-monitor-display/blob/main/docs/smartmonitor-usb-reset.md).
- udev rule (non-root access plus a stable symlink `/dev/smartscreen`):
  ```
  SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0483", ATTRS{idProduct}=="0065", MODE="0660", GROUP="plugdev", TAG+="uaccess", SYMLINK+="smartscreen"
  ```
  Name the file with a number **below 73** (e.g. `70-…`), or `uaccess` will not apply.

## Live messages (host → device)

### `02`: set slot values
```
02 N  [slot hi lo] × N
```
- `slot` is 1 byte, and the value is a **signed int16, big-endian**.
- Values **persist per slot** until overwritten, so you can split updates across several packets.
  With 64-byte reports that is at most 20 entries per packet.
- Any slot number 1–255 works. **The real limit is the theme size:** the firmware only loads
  the first **~30 records** of `img.dat` (header + idle + background + ~27 widgets). Widgets past
  that are ignored, whatever their slot or ID. (An early version of these notes blamed "slot ≥ 30";
  that was the record limit showing through.)
- Right after boot every slot is "unset" and its widget draws nothing. Once set, a slot can never
  go back to unset (but see the blank trick below).

### `00`: set values by widget ID
```
00 N  [id hi lo] × N
```
Same as `02`, but the tag is the widget's **record ID** (byte `[1]`) instead of its slot (byte `[2]`).
The vendor app uses both: `02` for widgets bound to a "fast sensor" (slot), `00` for the rest.
It is just a second address space for the same widgets; it doesn't lift the ~30-record limit.

### `03 01`: clock + brightness + backlight timer
```
03 01 15 YY MM DD hh mm ss ((blOff << 3) | isoWeekday) brightness
```
- `YY` is the year minus 2000. `brightness` ranges 1–100 and works. 1 is very dim but still lit, and 0 looks the same as 1.
- `blOff` is a backlight-off timer (5 bits). `0` means never. With `1` the backlight goes **fully dark**
  within seconds, **but any `02` data packet wakes it again**. So:
  - **true off** = send `blOff=1`, then stop sending data. It stays dark.
  - **on** = send `blOff=0`.
  - If you leave `blOff=1` while data keeps flowing, the screen flickers dark and light.
  - A `03` packet also wakes it briefly, even with `blOff=1`. While "off", send nothing at all,
    not even a periodic clock resync.

### `01`: commands (ASCII)
| Payload | Effect |
|---|---|
| `01 "reset"` | enters **download mode**: the animation freezes and the device does *not* re-enumerate |
| `01 "model\0"` | reboots into a "boot" screen. A replug recovered it. **Avoid.** |
| `01 "info"` | the same: re-enumerates (same USB IDs and strings), plain text "boot" in a corner, silent, ignores value packets. Probably any `01` word other than `reset` |

Do not blind-probe other `01` commands. Download mode may be a bootloader.
Single command bytes `04`–`FF` with an all-zero payload are silently ignored (swept, screen stayed alive).

`00 …` packets address widgets by ID (see above).

## Uploading a theme (YMODEM)

1. Send `01 "reset"`, wait about 0.5 s, close the device.
2. Wait about 2 s, reopen it, and send `"ymodem\0"`.
3. The device answers `06`, then `C`, which is a standard YMODEM-1K receiver.
4. Send the file as **`img.dat`**:
   - block 0: `SOH`, then `img.dat\0<size>\0`
   - then `STX` blocks of 1024 bytes, with CRC16-XMODEM and `0x1A` padding
   - then `EOT`, and finally an empty block 0
5. About 1 MB takes about 60 s. The device then reboots and re-enumerates, so reopen it and **resend all values**.

There is no read-back. The vendor app has no firmware-update path, only theme upload.

### What the vendor app can send (complete)
A sweep of the app (every `hid_write` call site, the Qt signal/slot table and the command strings
in `.rdata`) finds exactly three device commands: `reset`, `model` and `ymodem`. Everything else is
`02` values and the `03` clock packet. It reads replies (`emitReceiveData`, and `emitUartReceiveData`
for the UART variant), but only for the YMODEM handshake and the `model` query. The strings
`info(*.txt)`, `type:`, `id:`, `value:` and `llTechInfo` look like a device dump but are not one: they
export the app's own **PC sensor list** to a text file. So there are **no hidden firmware-dump or
firmware-flash functions in the app.** Reading or replacing the firmware needs hardware access
(STM32 DFU via BOOT0, or SWD).

## Theme format (`img.dat`)

- A table of **64-byte records** starts at offset 0. It is zero-padded up to `0x1000`, and the
  pixel blobs follow from `0x1000` on.
- Blob order: images, then text bitmaps, then number fonts (fonts last, deduplicated).
- Record fields are **big-endian at odd offsets**: `[0]` type, `[1]` id, `[2]` slot,
  `[3:5]` x, `[5:7]` y, `[7:9]` w, `[9:11]` h.
- Pixels are **RGB565 little-endian**. PNG-sourced images get a 1 byte/pixel alpha plane *before* the RGB565 data.
- The format round-trips byte-identical with `themefmt.py decompile` / `compile`.

| Type | Meaning | Fields |
|---|---|---|
| `96` | header | `[1]` rotation: 0 = landscape, 2 = landscape turned over, 1 = portrait. **3 renders exactly like 1**: there is no second portrait orientation. Rotation is counter-clockwise from the box pose turned over, so upright = 180° − (how far you turned the box pose counter-clockwise) |
| `94` | idle animation (shown until data arrives) | `[11:15]` offset, `[15]` frames, `[16:18]` t1, `[18:20]` t2 |
| `81` | background | `[12:14]` color565, `[14:18]` offset, `[18]` frames |
| `84` | sprite (loops only, no slot) | `[11:15]` offset, `[15]` frames, `[16]` alpha, `[17:19]` phase |
| `92` | **number** (slot-driven) | see below |
| `93` | static text bitmap | `[11:15]` offset, `[15:17]` color565 |
| `8b` | progress bar (slot-driven) | `[11]` style, `[12:18]` bg/fg/frame color565, `[18:26]` bg skin, `[26:34]` fg skin |
| `8e` | date/time | not decoded |

### `92` number widget, where all the tricks live
```
[11] align   0 = left, 1 = center, 2 = right
[12:14] color565 (one color for the whole widget, fixed at flash time)
[14] isDiv1024 (vendor theme option): 0 = integer; non-zero = value/1024 shown with 1 decimal
[15] must be 0xff (anything else: nothing is drawn)
[16:20] font blob offset   [20:22] glyph height
[22:46] 12 × glyph width for glyphs "0123456789.-"
```
Glyphs are **8-bit alpha masks** painted in the widget color. Some useful consequences:

- **Glyphs can be anything.** A "digit" can be a whole word or icon. Sending `3` to a widget whose
  glyph 3 is "CHARGING" shows "CHARGING". So **one slot can switch between up to 10 words.**
- **Blanking:** left-aligned widgets clip on the right. Make the `-` glyph a huge empty bitmap
  (e.g. 400 px) and send `-1`: the digit is pushed out of view, so the widget shows **nothing**.
  Right-aligned widgets clip on the *left* and always show the last digit, so they cannot be blanked.
- **Decimals:** `[14] != 0` (the vendor editor's `isDiv1024` option) shows `value/1024`, **truncated** to one decimal, with `.0` dropped.
  The maximum is 32767/1024 = **31.9**. Send `round(v, 1) * 1024 + 52` to get correct rounding.
- `[11] = 2` (right-align) works. Values too wide for the widget are clipped, not wrapped.

### `8b` progress bar
- Style 1–3 = colored bar. Style 0 = image skins (`[w BE16][h BE16][offset BE32]` per skin).
- Skins must be **BMP/JPG-sourced** (no alpha plane). PNG-sourced skins render garbled.
- Bars fill **horizontally only**, even when tall. A bar sent 0 or 100 makes a full-color two-state badge (e.g. ONLINE/OFFLINE).

## Limits cheat-sheet

| | |
|---|---|
| live widgets | ~27 (the firmware loads ~30 records incl. header, idle, background) |
| words per widget | 10 (`0`–`9`); `-` is used for blanking; `.` appears only in decimal mode |
| value range | int16; decimals only up to 31.9 |
| color | fixed per widget at flash time |
| runtime text / pixels | impossible with the stock firmware |
| theme size | about 1.2 MB works |
