"""M5Stack device database.

Each device belongs to a catalog *category* (the category names used by the
public M5Stack firmware catalog), so selecting a device filters the library.
Specs marked ``None`` are left to esptool's auto-detection.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Device:
    key: str
    name: str
    category: str
    chip: str                 # esptool chip name or "auto"
    flash: str | None = None  # e.g. "16 MB"
    psram: str | None = None
    baud: int = 1500000
    download_mode: str = "Plug in via USB. The board enters download mode automatically."
    esp: bool = True          # False for non-ESP devices (e.g. K210 based)
    tags: tuple[str, ...] = field(default_factory=tuple)


S3_AUTO = "Plug in via USB. If the port does not appear, enter download mode manually (see below)."
S3_RESET_HOLD = ("If the board is not detected: press and hold the Reset button for about 2-3 seconds "
                 "until the internal LED lights green, then release. The board stays in download mode.")
G0_HOLD = "Hold the G0 button while plugging in the USB cable (or while pressing Reset) to enter download mode."
PICO_BAUD = 750000

DEVICES: list[Device] = [
    # ---- Core family ---------------------------------------------------
    Device("core_basic", "Core Basic", "core", "esp32", "16 MB", None, tags=("Core",)),
    Device("core_gray", "Core Gray", "core", "esp32", "16 MB", None, tags=("Core",)),
    Device("core_fire", "Core Fire", "core", "esp32", "16 MB", "8 MB", tags=("Core",)),
    Device("core2", "Core2", "core2 & tough", "esp32", "16 MB", "8 MB", tags=("Core2",)),
    Device("core2_aws", "Core2 for AWS", "core2 & tough", "esp32", "16 MB", "8 MB", tags=("Core2",)),
    Device("tough", "Tough", "core2 & tough", "esp32", "16 MB", "8 MB", tags=("Core2",)),
    Device("cores3", "CoreS3", "cores3", "esp32s3", "16 MB", "8 MB", download_mode=S3_RESET_HOLD, tags=("CoreS3",)),
    Device("cores3_se", "CoreS3 SE", "cores3", "esp32s3", "16 MB", "8 MB", download_mode=S3_RESET_HOLD, tags=("CoreS3",)),
    Device("station", "Station", "station", "esp32", "16 MB", None),

    # ---- Stick family --------------------------------------------------
    Device("stickc", "StickC", "stickc", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("stickc_plus", "StickC Plus", "stickc", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("stickc_plus2", "StickC Plus2", "stickc", "esp32", "8 MB", "2 MB", baud=PICO_BAUD),
    Device("sticks3", "StickS3", "sticks3", "esp32s3", None, None, download_mode=S3_RESET_HOLD),

    # ---- Atom family ---------------------------------------------------
    Device("atom_lite", "Atom Lite", "atom", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("atom_matrix", "Atom Matrix", "atom", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("atom_echo", "Atom Echo", "atom", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("atom_u", "Atom U", "atom", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("atoms3", "AtomS3", "atoms3", "esp32s3", "8 MB", None, download_mode=S3_RESET_HOLD),
    Device("atoms3_lite", "AtomS3 Lite", "atoms3", "esp32s3", "8 MB", None, download_mode=S3_RESET_HOLD),
    Device("atoms3r", "AtomS3R", "atoms3", "esp32s3", "8 MB", "8 MB", download_mode=S3_RESET_HOLD),

    # ---- Stamp family / StampS3 based ----------------------------------
    Device("stamp_pico", "Stamp Pico", "stamp", "esp32", "4 MB", None, baud=PICO_BAUD),
    Device("stamp_c3", "Stamp C3", "stamp", "esp32c3", "4 MB", None),
    Device("stamps3", "StampS3", "stamps3", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("cardputer", "Cardputer", "cardputer", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("cardputer_adv", "Cardputer ADV", "cardputer", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("dial", "Dial", "dial", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("dinmeter", "Din Meter", "dinmeter", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("capsule", "Capsule", "capsule", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("airq", "AirQ", "airq", "esp32s3", "8 MB", None, download_mode=G0_HOLD),
    Device("stopwatch", "StopWatch", "stopwatch", "auto"),

    # ---- E-paper -------------------------------------------------------
    Device("paper", "Paper", "paper", "esp32", "16 MB", "8 MB"),
    Device("papers3", "PaperS3", "paper", "esp32s3", "16 MB", "8 MB", download_mode=S3_RESET_HOLD),
    Device("coreink", "CoreInk", "coreink", "esp32", "4 MB", None, baud=PICO_BAUD),

    # ---- Tablet / P4 ---------------------------------------------------
    Device("tab5", "Tab5", "tab5", "esp32p4", "16 MB", "32 MB",
           download_mode="Plug in via USB-C. If not detected, hold the BOOT button while pressing Reset."),
    Device("unit_poe_p4", "Unit PoE P4", "unit-poe-p4", "esp32p4"),

    # ---- Camera --------------------------------------------------------
    Device("timercam", "Timer Camera", "timercam", "esp32", None, "8 MB"),
    Device("timercam_x", "Timer Camera X", "timercam", "esp32", None, "8 MB"),
    Device("timercam_f", "Timer Camera F", "timercam", "esp32", None, "8 MB"),

    # ---- C6 / H2 / misc ------------------------------------------------
    Device("nanoc6", "NanoC6", "nanoc6", "esp32c6", "4 MB", None),
    Device("unitc6l", "Unit C6L", "unitc6l", "esp32c6"),
    Device("nesso_n1", "Arduino Nesso N1", "arduino nesso n1", "esp32c6"),
    Device("esp32h2", "ESP32-H2 boards", "esp32-h2", "esp32h2"),
    Device("stackchan", "Stack-chan", "stackchan", "auto"),
    Device("chain_dualkey", "Chain DualKey", "chain dualkey", "auto"),
    Device("powerhub", "PowerHub", "powerhub", "auto"),
    Device("t_lite", "T-Lite", "t-lite", "auto"),
    Device("third_party", "Third-party boards", "third party", "auto"),

    # ---- Non-ESP (listed for completeness, cannot be flashed with esptool)
    Device("stickv", "StickV / UnitV", "stickv & unitv", "k210", esp=False,
           download_mode="K210 based. These boards need the kflash tool and cannot be written by this app."),
]

DEVICE_BY_KEY = {d.key: d for d in DEVICES}

# Friendly labels for catalog categories (sidebar)
CATEGORY_LABELS: dict[str, str] = {
    "core": "Core / Basic / Fire",
    "core2 & tough": "Core2 & Tough",
    "cores3": "CoreS3",
    "station": "Station",
    "stickc": "StickC series",
    "sticks3": "StickS3",
    "atom": "Atom series",
    "atoms3": "AtomS3 series",
    "stamp": "Stamp",
    "stamps3": "StampS3",
    "cardputer": "Cardputer",
    "dial": "Dial",
    "dinmeter": "Din Meter",
    "capsule": "Capsule",
    "airq": "AirQ",
    "stopwatch": "StopWatch",
    "paper": "Paper",
    "coreink": "CoreInk",
    "tab5": "Tab5",
    "unit-poe-p4": "Unit PoE P4",
    "timercam": "Timer Camera",
    "nanoc6": "NanoC6",
    "unitc6l": "Unit C6L",
    "arduino nesso n1": "Arduino Nesso N1",
    "esp32-h2": "ESP32-H2",
    "stackchan": "Stack-chan",
    "chain dualkey": "Chain DualKey",
    "powerhub": "PowerHub",
    "t-lite": "T-Lite",
    "third party": "Third party",
    "stickv & unitv": "StickV & UnitV",
}

NON_ESP_CATEGORIES = {d.category for d in DEVICES if not d.esp}

CHIP_LABELS = {
    "auto": "Auto-detect",
    "esp32": "ESP32",
    "esp32s3": "ESP32-S3",
    "esp32c3": "ESP32-C3",
    "esp32c6": "ESP32-C6",
    "esp32h2": "ESP32-H2",
    "esp32p4": "ESP32-P4",
    "esp32s2": "ESP32-S2",
    "k210": "Kendryte K210",
}


def category_label(cat: str) -> str:
    return CATEGORY_LABELS.get(cat, cat.title())


def devices_for_category(cat: str) -> list[Device]:
    return [d for d in DEVICES if d.category == cat]


def default_baud_for_category(cat: str) -> int:
    devs = devices_for_category(cat)
    return min((d.baud for d in devs), default=1500000)
