# Changelog

All notable changes to M5BurnerBuddy are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-05

### Added
- **Serial monitor** page: live device output with ESP-IDF log colors, optional timestamps, autoscroll, selectable baud rate, send box with line-ending choice and command history, reset-device button, save log to file, and a pulsing connection indicator.
- The serial monitor pauses automatically while a device is being flashed and reconnects afterwards. Optional "Open after burning" to watch the device boot right after a burn.
- **Update check**: the app checks GitHub Releases at startup (can be turned off) and shows a banner when a newer version is available, with links to the release notes and the download. Versions can be skipped. Manual check on the Tools page.
- "Source code on GitHub" link on the Tools page.

## [1.0.0] - 2026-12-05

First public release.

### Added
- **Firmware library** with the full public M5Stack firmware catalog: device categories with counts, search, sorting (popular, recently updated, name), "official only" filter, cover images, and a details drawer with version picker and changelog.
- One-click **burn**: automatic download with progress, chip-type check, optional full erase, cached downloads for offline re-burning.
- **Custom .bin** page: drag and drop multiple images, editable offsets, overlap and duplicate checks.
- **Devices** page: 48 M5Stack devices with chip, flash, PSRAM, recommended baud rate and download-mode instructions.
- **Tools**: read device info, erase flash, full flash backup, firmware cache management.
- Automatic USB port detection with connect/disconnect notifications.
- Dark UI with subtle animations: page transitions, sliding navigation indicator, card hover lift, fade-in covers, slide-in drawer, smooth progress bar, toast notifications, collapsible console.
- Standalone single-file Windows exe with its own icon and version info.

[1.1.0]: https://github.com/Bas-Makes-Stuff/M5BurnerBuddy/releases/tag/v1.1.0
[1.0.0]: https://github.com/Bas-Makes-Stuff/M5BurnerBuddy/releases/tag/v1.0.0
