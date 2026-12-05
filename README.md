<p align="center">
  <img src="assets/icon.png" width="96" alt="M5BurnerBuddy icon">
</p>

<h1 align="center">M5BurnerBuddy</h1>

<p align="center">
  A clean, modern firmware burner for M5Stack devices on Windows.<br>
  Browse the official M5Stack firmware catalog, burn it over USB in one click, or write your own <code>.bin</code> files.
</p>

<p align="center">
  <img src="docs/screenshots/library.png" alt="Firmware library" width="900">
</p>

## Features

- **Firmware library**: the full public M5Stack firmware catalog (2,600+ firmwares), filterable by device, searchable, sortable by popularity, update date or name, with an "official only" toggle. Pick any version and burn it; downloads are cached for offline re-burning.
- **Custom .bin**: drag and drop one or more `.bin` files, set the flash offset of each, optionally erase the whole flash first. Overlaps and duplicate offsets are caught before writing.
- **Devices**: 48 M5Stack devices (Core, Core2, CoreS3, Stick, Atom, AtomS3, Stamp, Cardputer, Dial, Paper, Tab5, Timer Camera, NanoC6 and more) with chip, flash, PSRAM, a reliable baud rate and how to enter download mode.
- **Serial monitor**: watch your device's output live with ESP-IDF log colors and timestamps, send commands, reset the device, and save the log. It pauses automatically while flashing and can open right after a burn so you see the device boot.
- **Tools**: read device info (chip, revision, MAC, flash size), erase flash, back up the complete flash to a file, manage the firmware cache.
- **Update check**: get notified in the app when a new release is published here (only the public GitHub API is contacted; can be turned off on the Tools page).
- **Safe by default**: the selected device's chip type is verified before writing; esptool checks every write with an MD5 hash.
- **Polished UI**: dark theme, subtle animations, live progress, toast notifications, and a collapsible console with the full esptool output.

| Details drawer | Serial monitor | Devices |
|---|---|---|
| ![Details](docs/screenshots/details.png) | ![Serial monitor](docs/screenshots/monitor.png) | ![Devices](docs/screenshots/devices.png) |

## Download

Get `M5BurnerBuddy.exe` from the [Releases](../../releases/latest) page. It is a single standalone file for Windows 10/11 (64-bit); nothing needs to be installed. See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

> **Antivirus note:** the exe is built with PyInstaller and is not code-signed, so some antivirus products may flag it as a false positive. You can always build it yourself from source (below).

## Usage

1. Connect your M5Stack with a USB **data** cable. The port is detected automatically.
2. Pick a firmware in the **Firmware library**, choose a version and click **Burn to device**.
3. Or open **Custom .bin**, drop your files and click **Burn to device**.
4. Open **Serial monitor** and press **Connect** to see what the device prints (115,200 baud for most firmware).

If connecting fails, lower the baud rate in the bottom bar, close other programs that use the port (Arduino IDE, serial monitors), and check the device's download-mode instructions on the **Devices** page. Toggle the console (bottom right) for the full log.

## Build from source

Requires Python 3.10+ on Windows.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6 esptool pyserial pyinstaller
.\.venv\Scripts\python.exe run.py          # run from source
.\.venv\Scripts\python.exe build.py        # build dist\M5BurnerBuddy.exe
```

## How it works

- UI: [PySide6](https://doc.qt.io/qtforpython/) (Qt 6).
- Flashing: [esptool](https://github.com/espressif/esptool) by Espressif, run in a separate process (`M5BurnerBuddy.exe --esptool ...`) so output streams live and operations can be cancelled.
- Firmware catalog: the public M5Stack firmware API; files are downloaded from M5Stack's CDN.

## Disclaimer

M5BurnerBuddy is an independent, community-made tool. It is **not affiliated with, endorsed by, or supported by M5Stack**. "M5Stack" and related product names are trademarks of their respective owners. Each firmware in the catalog belongs to its author; burning firmware is at your own risk.
