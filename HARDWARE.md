# Hardware teardown — board, MCU, and why the firmware can't be dumped

This documents the board internals of the llhmi 3.5" Smart Screen (`0483:0065`), for anyone curious
about the silicon or hoping to run custom firmware. **Short version: you can't** — the MCU is permanently
read-locked. Everything below explains how that was established, so nobody has to repeat it.

None of this is needed to *use* the screen — see [PROTOCOL.md](PROTOCOL.md) and [USAGE.md](USAGE.md) for that.

## The board

| | |
|---|---|
| Silkscreen | `SM035H480320_15 -V03` |
| MCU (U2) | **Artery AT32F425C8T7** — Cortex-M4F, 64 KB flash, LQFP48. Markings are ground off; identified from its ROM bootloader. |
| SPI flash (U3) | Zbit **ZB25VQ32** (25VQ32), 4 MB SPI NOR. Theme / asset storage. The MCU has no external-code execution (no SPIM on this part), so firmware does **not** live here. |
| LDO (U1) | AMS1117-3.3 |

The MCU is a genuine Artery part (not an STM32), but it's STM32-pin-compatible and speaks the standard
ARM SWD and the ST-style [AN3155](https://www.st.com/resource/en/application_note/an3155.pdf) UART
bootloader protocol, so stock STM32 tools mostly work.

### Debug / boot pads

Two small headers on the back, plus one resistor worth knowing:

| Pad | Signal |
|---|---|
| `C` | SWCLK |
| `D` | SWDIO |
| `G` | GND |
| `V` | 3.3 V |
| `RX` / `TX` | USART1 (PA10 / PA9) — the ROM bootloader's UART |
| `R` (on the UART header) | **NRST** (reset) |
| `R2` (10 kΩ, "103") | **BOOT0 pull-down.** End toward the MCU = GND; end toward the `C D G V` header = BOOT0 (MCU pin 44). |

Pin 1 of the LQFP48 is the corner by the dot; NRST = 7, SWDIO = 34, SWCLK = 37, BOOT0 = 44.

## SWD: locked

With an ST-Link on `C`/`D`/`G` (ground shared with the host), the debug port answers **only while NRST is
held low**:

```
SWD DPIDR 0x2ba01477   Cortex-M4 r0p1   6 breakpoints, 4 watchpoints   Examination succeed
```

The instant reset is released, the MCU stops responding — in every mode: normal firmware, the vendor
"boot"/update screen (`01 "model\0"`), the theme-download mode (`01 "reset"`), and even the ROM
bootloader entered via BOOT0. A logic-analyzer capture of the SWD lines at the pads shows the host
sending a perfect connect sequence (`LINERESET → JTAG->SWD → IDCODE`) with the target never
acknowledging (all `NOREPLY`). Halt-on-reset (DEMCR `VC_CORERESET`) can be armed while reset is held
(the write reads back), but it's cleared on reset release — so you can't catch the core before firmware runs.

This is exactly the documented behaviour of Artery **high-level access protection**: *"The SWD is disabled
as soon as the high-level access protection is enabled"* (AT32F425 Reference Manual §5.5.1).

## ROM bootloader: talks, but won't read

Pull **BOOT0 high during reset** to start the built-in bootloader instead of the firmware:

- Jumper **`V` → a 1 kΩ–10 kΩ series resistor → the BOOT0 end of `R2`**, hold it, then pulse `R` (NRST) to GND.
- The series resistor is important: it lets you overrule the 10 kΩ pull-down without risking a dead short
  if you slip onto the GND end. (Hand-held jumpers straight onto SMD pads short easily.)
- On a hit the **display stays dark** and the screen **drops off USB** (no DFU device appears — this part's
  bootloader does crystal-less USB only on some packages; here only the UART responds).

Then talk to it on the `RX`/`TX` pads with any 3.3 V UART at **115200 8E1**, AN3155 framing:

```
-> 7F                 <- 79                       sync ACK (1F = NACK if already synced)
-> 00 FF  (Get)       <- 79 13 32 00 01 02 11 21 31 44 63 73 82 92 AC D0 D1 D2 FA D4 D5 D6 79
                         bootloader v3.2; the AC / D0-D6 / FA codes are Artery extensions
-> 01 FE  (Get Ver)   <- 79 32 4B 01 79           v3.2
-> 02 FD  (Get ID)    <- 79 04 21 06 50 09 0F 79  5 ID bytes; 21 06 50 09 = PID 0x5009_2106
                                                   (halfword-swapped) = AT32F425C8T7
-> 11 EE  (Read Mem)  <- 1F                        NACK — read refused
```

`Read Memory` is **NACKed at the command byte** (tried for main flash `0x08000000`, option bytes
`0x1FFFF800`, and the device signature) — the bootloader refuses to read a protected chip. The only way to
clear high-level protection is a mass-erase-on-unprotect, which the Artery RM says is **not permitted** at
high level (and would wipe the firmware anyway, with no image to restore).

> ⚠️ **Do not blind-probe the other bootloader commands.** `31/63/73` (write), `43/44` (erase),
> `92` (readout-unprotect), and the undocumented Artery codes can erase or brick the board. There is no
> recovery image for this screen.

## UART console? None

With the normal firmware running, the USART1 pads are silent: 30 s of passive capture across a reset and
~200 `CR/LF` pokes at 115200 and 9600 all return **0 bytes**. The firmware doesn't log or accept input there.

## Conclusion

The AT32F425 is shipped with **high-level flash access protection** set. That permanently disables SWD and
blocks all bootloader reads, and it can't be lifted without erasing the firmware (which isn't even allowed at
this level). So: **the stock firmware can't be dumped, patched, or replaced.** Custom firmware would mean
desoldering and replacing the MCU with a blank one — out of scope here.

The SPI flash (U3) *can* be read non-destructively (hold the MCU in reset, clip a SOIC-8 programmer onto
U3), but it only holds themes/assets in the format already described in [PROTOCOL.md](PROTOCOL.md) — not
firmware.

*Tested with an ST-Link V2 clone, a cheap fx2lafw logic analyzer, and a 3.3 V UART. All reads here are
non-destructive; no write/erase/unprotect command was ever sent to the device.*
