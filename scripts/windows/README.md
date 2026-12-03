# Windows: starting a playing session

Normally everything runs on the Raspberry Pi as services: xentool, the piano, the studio, the tutor, tanpura,
mridangam and tabla. They start at boot, and nothing needs to be started by hand ([docs/pi.md](../../docs/pi.md)).
These scripts are for playing with the modules connected to a Windows PC instead. Do not run both at once: the
modules can only be connected to one of them.

They start openxen's whole session: xentool and its piano, studio and note-name service, together with openxen's
own parts (tutor, tanpura, mridangam, tabla, and `host/synth/sc_start.scd`, which gives the piano its output meter
for the tutor). That is why they live here and not in xentool, which has its own start scripts for its
Exquis and Wooting setups.

## Usage

Double-click, or run from any folder:

| Command | What it does |
| --- | --- |
| `play.bat` | stop everything that runs, then start the whole session (31 notes per octave) in one new Windows Terminal window, a named tab per program, one after another over about 25 seconds |
| `play.bat 53` | the same with another tuning (the first layout `build\layouts\53ET-*.otn`) |
| `play.bat stop` | stop everything and clear hanging notes |
| `play.bat status` | what runs, and a chime from each SuperCollider program in turn |
| `play-<part>.bat` | restart just one part: `piano`, `xentool`, `studio`, `xenharm`, `tutor`, `tanpura`, `mridangam`, `tabla` |
| `play-<part>.bat -Stop` | stop just that part |
| `play-xentool.bat 53` | restart xentool with another tuning |

A part needs what it builds on to be running: for example the piano before xentool. After restarting xentool,
restart the piano too, because the piano loses xentool's MIDI connection. Without Windows Terminal, each program
gets a window of its own.

## Where things come from

- **xentool:** `C:\Dev-Free\xentool` (the program, the piano patch, the studio, the note-name service).
- **Touch:** the keyboard's touch comes from the `openxen` section of `%LOCALAPPDATA%\xentool\config\settings.json`.
- **Sound:** the studio's start settings come from xentool's `supercollider\piano_studio\presets\_default.json`.
- **Instrument defaults:** for both, the defaults are in `host/defaults`. `python host\tools\install_defaults.py`
  installs them where they are missing ([docs/dynamics.md](../../docs/dynamics.md)).
- **The scripts doing the work** are in `host/tools`: `play_tab.bat` (one tab), `play_service.ps1` (one part),
  `sc_run.ps1`, `play_status.ps1`, `stop_tabs.ps1`.
