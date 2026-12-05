"""Build M5BurnerBuddy.exe.

Usage:  .venv\\Scripts\\python.exe build.py
Output: dist\\M5BurnerBuddy.exe
"""
import io
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
sys.path.insert(0, str(ROOT))


def make_icon() -> Path:
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication

    from burnerbuddy import theme

    _app = QApplication.instance() or QApplication([])
    ASSETS.mkdir(exist_ok=True)
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    pngs = []
    for s in sizes:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        theme.app_icon_pixmap(s).save(buf, "PNG")
        pngs.append(bytes(buf.data()))
    theme.app_icon_pixmap(512).save(str(ASSETS / "icon.png"))

    out = io.BytesIO()
    out.write(struct.pack("<HHH", 0, 1, len(sizes)))
    offset = 6 + 16 * len(sizes)
    for s, data in zip(sizes, pngs):
        dim = 0 if s >= 256 else s
        out.write(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    for data in pngs:
        out.write(data)
    ico = ASSETS / "icon.ico"
    ico.write_bytes(out.getvalue())
    return ico


def make_version_file() -> Path:
    from burnerbuddy import APP_NAME, APP_VERSION

    nums = (APP_VERSION.split(".") + ["0", "0", "0"])[:4]
    tup = ", ".join(str(int(n)) for n in nums)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup}), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{APP_NAME}'),
      StringStruct('FileDescription', '{APP_NAME} - M5Stack firmware burner'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('InternalName', '{APP_NAME}'),
      StringStruct('OriginalFilename', '{APP_NAME}.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    p = ASSETS / "version_info.txt"
    p.write_text(text, encoding="utf-8")
    return p


EXCLUDES = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtOpenGL",
    "PySide6.QtNetwork", "PySide6.QtSvg", "PySide6.QtDesigner", "PySide6.QtBluetooth",
    "tkinter", "unittest", "pydoc", "test",
]


def main():
    ico = make_icon()
    ver = make_version_file()
    args = [
        sys.executable, "-m", "PyInstaller", str(ROOT / "run.py"),
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "M5BurnerBuddy",
        "--icon", str(ico),
        "--version-file", str(ver),
        "--collect-data", "esptool",
        "--collect-submodules", "esptool",
        "--collect-all", "esp_pylib",
        "--collect-submodules", "rich",
        "--collect-submodules", "serial",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    for m in EXCLUDES:
        args += ["--exclude-module", m]
    print(" ".join(args))
    subprocess.check_call(args, cwd=ROOT)
    exe = ROOT / "dist" / "M5BurnerBuddy.exe"
    print(f"\nBuilt {exe} ({exe.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
