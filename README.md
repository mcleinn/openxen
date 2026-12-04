# openxen

Custom Hall-effect microtonal hex keyboard: five identical 56-key Lumatone-shaped modules with Wooting Lekker Tikken switches, one AT32F405 per module, analog key depth streamed to [xentool](https://github.com/mcleinn/xentool).

Successor of [freexen](https://github.com/mcleinn/freexen) (DIY printed switches, one Teensy) and of the Wooting/Exquis software-only approach.

**Related projects:**

- [openxen](https://github.com/mcleinn/openxen): the keyboard itself (module hardware, firmware, layouts) and the tutor MCP server (this repository)
- [xentool](https://github.com/mcleinn/xentool): the program that plays it (and Exquis and Wooting controllers): notes, tuning, LEDs, and the API the tutor uses
- [openxen-aitutor](https://github.com/mcleinn/openxen-aitutor): a video-call tutor (MCP client) that teaches at the keyboard through openxen's tutor (MCP server)
- [freexen](https://github.com/mcleinn/freexen): the predecessor, superseded by openxen + xentool; its [case files](https://github.com/mcleinn/freexen/tree/main/xenCase) are still useful

**In this repository:**

- `PROJECT_PLAN.md` — the plan, decisions and gates (read this first)
- `docs/` — our documents (provenance, verification notes, user inputs)
- `layout/` — machine-readable module specification and the generators built on it
- `hardware/` — KiCad project for the module PCB (derived from HE60, GPL-3.0)
- `firmware/` — libhmk-derived firmware for the module (GPL-3.0)
- `host/` — protocol reference code, bring-up tools, and the tutor: an MCP server that lets a language model teach at the keyboard (`docs/tutor.md`)
- `case/` — deltas against the [freexen case](https://github.com/mcleinn/freexen/tree/main/xenCase) (frame, module top plate and bottom; the modules keep the freexen outline)
- `keycaps/` — printed keycaps: STLs of the hexagon keycap, plain and for a sloped board, with their Keycap Playground parameters
- `scripts/windows/` — starting a playing session on a Windows PC (normally everything runs on the Raspberry Pi, `docs/pi.md`)
- `reference/` — third-party clones, datasheets and photos; **not part of the repository** (see `.gitignore`)

Hardware and firmware derived from [peppapighs/HE60](https://github.com/peppapighs/HE60) and [peppapighs/libhmk](https://github.com/peppapighs/libhmk) are licensed GPL-3.0; see `docs/provenance.md` for pinned commits.

## Building a module

Three steps: order the assembled board from JLCPCB, flash the firmware, then test the sensors and LEDs.
Everything runs on Windows. Commands are given from the repository root.

### Before you start: tools and reference clones

- **KiCad 9:** the production files are made with its Python (`C:\Program Files\KiCad\9.0\bin\python.exe`).
- **PlatformIO Core:** builds the firmware, and brings `dfu-util` along.
- **Python 3.12:** for the scripts and tests.
- **Two clones under `reference/repos/`,** which is not part of this repository. Commits are pinned in
  `docs/provenance.md`.
  - [libhmk](https://github.com/peppapighs/libhmk), at `reference/repos/libhmk`: the firmware base.
  - [Fabrication-Toolkit](https://github.com/bennymeg/Fabrication-Toolkit), at
    `reference/repos/Fabrication-Toolkit`: the JLCPCB export.

```
git clone https://github.com/peppapighs/libhmk reference/repos/libhmk
git clone https://github.com/bennymeg/Fabrication-Toolkit reference/repos/Fabrication-Toolkit
```

`python hardware/generators/build_board.py` rebuilds everything (board, firmware, production files) and ends
with the test suite. Any failure stops it (`docs/testing.md`).

### 1. Order at JLCPCB (assembled)

**To order exactly the boards that were built and work,** upload the files in `hardware/fab/rev1/` (Gerbers, BOM, CPL)
and skip making them. Its README says how they relate to the first order.

**Or make the production files from the sources:**

```
python hardware/fab/make_fab.py
```

This writes three files to `build/fab/production/`:

| File | Upload on JLCPCB as |
| --- | --- |
| `openxen-m56.zip` | the Gerber file (step "Add gerber file") |
| `openxen-m56_bom.csv` | BOM (PCB Assembly). Map its `LCSC Part #` column to the JLCPCB part number when asked |
| `openxen-m56_positions.csv` | CPL / pick-and-place |

The rotations are already corrected for JLCPCB's own footprints (`hardware/fab/jlc_corrections.json`,
checked by `tests/test_fab.py`).

**Board options:**

| Option | Value |
| --- | --- |
| Layers | 4, JLC's standard stack-up, 1.6 mm thick, 1 oz outer copper |
| Surface finish | ENIG (the MCU's 0.4 mm pitch bridges with HASL) |
| Quantity | 5, one keyboard (each module is a separate board) |
| PCB Assembly | yes, **bottom side** (every part sits on the bottom), all 5 boards |
| PCBA type | **Standard**. The reverse-mount LEDs are a Standard-only part: with Economic, JLCPCB silently sets them to quantity 0 |
| Edge rails | added by Standard PCBA. Ask for "depanel and remove rails before delivery", and file off the small tab nubs before the board goes into the case |
| Remark | that the LED pads 0.1 mm from the LED windows follow the maker's land pattern: "produce as is" |

**Before paying:**

1. **BOM page:** check every line. The matched part must be our LCSC number, and the quantity must be
   at least parts × 5. **Quantity 0 means "not placed".** Two causes were seen on the first order:
   - an "unconfirmed" match on a plain value such as `100n`: confirm the line, and the quantity appears;
   - a Standard-only part with Economic PCBA selected.
2. **Placement preview:** JLCPCB marks pin 1 of each part with a pink dot. For every part type, compare it
   with pad 1 of our footprint: LED, sensor, mux, MCU, LED driver, crystal and USB-C. The bottom view is
   mirrored.
3. **Stock:** re-check parts with low stock (the MCU had 66 for 5 needed). `tests/test_fab.py` checks stock
   against a database snapshot, not live.

### 2. Flash the firmware (first time, over USB)

The AT32F405 has a USB DFU bootloader in ROM, so a new module needs only its USB-C cable. Flash before the
module goes into the case: the BOOT button faces the floor plate.

1. **Build:**

   ```
   python firmware/build_firmware.py
   ```

   This builds libhmk at the pinned commit with our board files, into `build/fw/firmware.bin`.
2. **Bootloader:** connect the module straight to the PC, not through a hub the first time. Hold **BOOT
   (SW2)** while plugging in the cable, then let go. The buttons are on the bottom side, near mux AM0.
   With the cable already in: hold BOOT, tap **RESET (SW1)**, let go of BOOT.
3. **Driver, once per PC:** in [Zadig](https://zadig.akeo.ie), choose Options > List All Devices, select
   the AT32 DFU device ("DFU in FS Mode", `2E3C:DF11`), and install **WinUSB**.
4. **Check:** the device must be listed with an "Internal Flash" entry at `0x08000000`. This alone proves the
   MCU, crystal and USB path.

   ```
   %USERPROFILE%\.platformio\packages\tool-dfuutil\bin\dfu-util.exe -l
   ```
5. **Flash:** `:leave` starts the firmware afterwards. A warning about the DFU suffix is harmless.

   ```
   %USERPROFILE%\.platformio\packages\tool-dfuutil\bin\dfu-util.exe -d 2e3c:df11 -a 0 -s 0x08000000:leave -D build\fw\firmware.bin
   ```
6. The module comes back as the openxen HID device.

**Later updates** need no button: `python host\tools\oxboot_win.py` (it prints "bootloader command sent")
puts the running firmware into the bootloader, then repeat step 5. Other ways to flash (PlatformIO,
WebUSB) and recovery over SWD are in `docs/flashing.md`.

### 3. First tests: sensors and LEDs

The tools in `host/tools` talk to one module over USB on Windows, with no extra packages. Connect one
module at a time, with no other program (xentool) using it. The outputs below show the format; the
numbers are examples.

**Analog stream.** Leave the keys untouched for 2 s:

```
python host\tools\oxmon_win.py
```
```
16000 frames in 2.00 s device time = 8000 reports/s, lost 0, flags 0x0
key: mean (min..max)  [raw ADC]
 0:  2010 (2004..2016)    1:  1987 (1981..1993)    2:  2033 (2027..2040)    3:  1999 (1993..2006)
 ...
calibration rest/bottom known for 56 keys
```

Pass: about 8000 reports/s over USB high speed (at most about 330 on full speed means the cable or port
is wrong), `lost 0`, and 56 keys. Every key rests at a similar value with a narrow min..max spread. A key
far from the others, or with a wide spread, points to its sensor or its mux channel.

**Every sensor, one by one.** Press each key, or move a magnet over each sensor:

```
python host\tools\oxmon_win.py live
```
```
measuring baseline, keep magnets away ...
ready: move a magnet over the sensors (Ctrl+C to stop)
key  0: peak  +812 counts   (1/56 keys seen)
key  1: peak  +797 counts   (2/56 keys seen)
...
key 55: peak  +805 counts   (56/56 keys seen)
```

Pass: **56/56 keys seen**, and each key reports under its own number (`layout/module.json` has the
positions). A key that never shows up, or answers under another number, is a sensor, mux or routing fault.

**LEDs:**

```
python host\tools\oxled_win.py rgb
```
```
all keys red ... status: host session
all keys green ... status: host session
all keys blue ... status: host session
all keys white ... status: host session
```

Pass: every key lights in each colour, at low brightness, and the status never says `I2C ERROR`. A dark key
in only one colour is that LED's channel; a whole row or column dark is a sink line or a driver pin.

```
python host\tools\oxled_win.py chase
```

This lights one key after another in white and prints `key  0 (HE0/D0)`, `key  1 (HE1/D1)` and so on. Pass:
the lit key is always the one printed, in order. `python host\tools\oxled_win.py key 17` shows a single key
in red, green and blue.

When a module passes, it can be played: `docs/pi.md` (Raspberry Pi) or `scripts/windows/` (Windows PC).
