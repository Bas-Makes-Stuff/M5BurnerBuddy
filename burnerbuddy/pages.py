"""Custom .bin, Devices and Tools pages."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import APP_NAME, APP_VERSION, GITHUB_REPO, catalog, devices, theme
from .theme import G
from .widgets import DropZone, FlowLayout, HoverCard, badge, h_line


def page_header(title: str, subtitle: str) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("PageSubtitle")
    s.setWordWrap(True)
    v.addWidget(t)
    v.addWidget(s)
    return v


def scroll_wrap(inner: QWidget) -> QScrollArea:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
    sc.setWidget(inner)
    return sc


def parse_offset(text: str) -> int | None:
    t = text.strip().lower().replace("_", "")
    try:
        if t.startswith("0x"):
            v = int(t, 16)
        elif re.fullmatch(r"[0-9a-f]+", t) and re.search(r"[a-f]", t):
            v = int(t, 16)
        else:
            v = int(t, 10)
    except ValueError:
        return None
    return v if 0 <= v < 0x10000000 else None


def guess_offset(path: str, existing: int) -> int:
    n = Path(path).name.lower()
    if "bootloader" in n:
        return 0x1000  # classic ESP32; S3/C3/C6 bootloaders go at 0x0
    if "partition" in n:
        return 0x8000
    if "boot_app0" in n or "ota_data" in n:
        return 0xE000
    if existing == 0 and ("merged" in n or "factory" in n or "full" in n):
        return 0x0
    if existing == 0:
        return 0x0
    return 0x10000


def device_combo(include_auto: bool = True) -> QComboBox:
    c = QComboBox()
    if include_auto:
        c.addItem("Auto-detect chip", None)
    for d in devices.DEVICES:
        if d.esp:
            c.addItem(f"{d.name}   —   {devices.CHIP_LABELS.get(d.chip, d.chip)}", d.key)
    c.setMaxVisibleItems(18)
    return c


# ============================================================================
# Custom .bin page
# ============================================================================
class CustomPage(QWidget):
    burnRequested = Signal(list, str, bool)   # [(offset, path)], chip, erase

    def __init__(self, parent=None):
        super().__init__(parent)
        self._busy = False
        self._port_ok = False
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(16)
        root.addLayout(page_header("Burn custom .bin",
                                   "Write your own firmware images to any ESP32-based M5Stack device over USB."))

        self.drop = DropZone()
        self.drop.filesDropped.connect(self.add_files)
        self.drop.clicked.connect(self.browse)
        root.addWidget(self.drop)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", "File", "Offset", "Size"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Fixed)
        hh.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 36)
        self.table.setColumnWidth(2, 130)
        self.table.setColumnWidth(3, 100)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked
                                   | QAbstractItemView.EditKeyPressed)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.itemChanged.connect(self._item_changed)
        self.table.setMinimumHeight(150)
        root.addWidget(self.table, 1)

        tb = QHBoxLayout()
        tb.setSpacing(8)
        add = QPushButton("  Add files")
        add.setIcon(theme.glyph_icon(G.ADD, theme.TEXT, 13))
        add.clicked.connect(self.browse)
        rem = QPushButton("  Remove")
        rem.setIcon(theme.glyph_icon(G.DELETE, theme.TEXT, 13))
        rem.clicked.connect(self.remove_selected)
        clr = QPushButton("Clear")
        clr.setObjectName("Ghost")
        clr.clicked.connect(lambda: self.table.setRowCount(0) or self._validate())
        hint = QLabel("Double-click an offset to edit it.  Bootloader: 0x1000 on ESP32, 0x0 on S3/C3/C6, 0x2000 on P4  "
                      "•  Partitions 0x8000  •  App 0x10000")
        hint.setObjectName("Faint")
        tb.addWidget(add)
        tb.addWidget(rem)
        tb.addWidget(clr)
        tb.addSpacing(10)
        tb.addWidget(hint)
        tb.addStretch(1)
        root.addLayout(tb)

        root.addWidget(h_line())

        opts = QHBoxLayout()
        opts.setSpacing(14)
        dl = QLabel("Target device")
        dl.setObjectName("Muted")
        self.device = device_combo()
        self.device.setMinimumWidth(300)
        self.device.currentIndexChanged.connect(self._validate)
        self.erase = QCheckBox("Erase entire flash first")
        self.erase.setToolTip("Wipes all data (including saved settings and Wi-Fi credentials) before writing.")
        opts.addWidget(dl)
        opts.addWidget(self.device)
        opts.addSpacing(8)
        opts.addWidget(self.erase)
        opts.addStretch(1)
        self.msg = QLabel()
        self.msg.setObjectName("Faint")
        opts.addWidget(self.msg)
        self.burn = QPushButton("  Burn to device")
        self.burn.setObjectName("Primary")
        self.burn.setIcon(theme.glyph_icon(G.FLASH, "#FFFFFF", 14))
        self.burn.setMinimumSize(170, 40)
        self.burn.setCursor(Qt.PointingHandCursor)
        self.burn.clicked.connect(self._burn)
        opts.addWidget(self.burn)
        root.addLayout(opts)
        self._validate()

    # ------------------------------------------------------------------------
    def browse(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Select firmware images", "",
                                                "Firmware images (*.bin);;All files (*.*)")
        if files:
            self.add_files(files)

    def add_files(self, files: list[str]):
        self.table.blockSignals(True)
        for f in files:
            p = Path(f)
            if not p.is_file():
                continue
            row = self.table.rowCount()
            self.table.insertRow(row)
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked)
            self.table.setItem(row, 0, chk)
            name = QTableWidgetItem(p.name)
            name.setToolTip(str(p))
            name.setData(Qt.UserRole, str(p))
            name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(row, 1, name)
            existing = row
            off = QTableWidgetItem(f"0x{guess_offset(str(p), existing):X}")
            off.setFont(self._mono())
            self.table.setItem(row, 2, off)
            size = QTableWidgetItem(catalog.human_size(p.stat().st_size))
            size.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            size.setForeground(Qt.gray)
            self.table.setItem(row, 3, size)
        self.table.blockSignals(False)
        self._validate()

    def _mono(self):
        from PySide6.QtGui import QFont
        f = QFont("Cascadia Mono")
        f.setStyleHint(QFont.Monospace)
        f.setPointSizeF(9.5)
        return f

    def remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self._validate()

    def _item_changed(self, item):
        if item.column() == 2:
            v = parse_offset(item.text())
            self.table.blockSignals(True)
            if v is not None:
                item.setText(f"0x{v:X}")
                item.setForeground(Qt.white)
            else:
                item.setForeground(Qt.red)
            self.table.blockSignals(False)
        self._validate()

    def images(self) -> tuple[list[tuple[int, str]], str | None]:
        out = []
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).checkState() != Qt.Checked:
                continue
            path = self.table.item(r, 1).data(Qt.UserRole)
            off = parse_offset(self.table.item(r, 2).text())
            if off is None:
                return [], f"Invalid offset in row {r + 1}"
            if not os.path.isfile(path):
                return [], f"File not found: {Path(path).name}"
            out.append((off, path))
        if not out:
            return [], "Add at least one .bin file"
        offs = [o for o, _ in out]
        if len(set(offs)) != len(offs):
            return [], "Two files use the same offset"
        out.sort()
        for (o1, p1), (o2, _p2) in zip(out, out[1:]):
            if o1 + os.path.getsize(p1) > o2:
                return [], f"{Path(p1).name} overlaps the next image"
        return out, None

    def _validate(self, *_):
        imgs, err = self.images()
        if err:
            self.msg.setText(err)
            self.msg.setStyleSheet(f"color:{theme.TEXT_FAINT}; font-size:9pt;")
        elif not self._port_ok:
            self.msg.setText("Connect a device and select its port")
            self.msg.setStyleSheet(f"color:{theme.WARNING}; font-size:9pt;")
        else:
            total = sum(os.path.getsize(p) for _, p in imgs)
            self.msg.setText(f"{len(imgs)} image(s)  •  {catalog.human_size(total)}")
            self.msg.setStyleSheet(f"color:{theme.TEXT_MUTED}; font-size:9pt;")
        self.burn.setEnabled(not err and self._port_ok and not self._busy)

    def set_port_ok(self, ok: bool):
        self._port_ok = ok
        self._validate()

    def set_busy(self, busy: bool):
        self._busy = busy
        self._validate()

    def _burn(self):
        imgs, err = self.images()
        if err:
            return
        key = self.device.currentData()
        chip = devices.DEVICE_BY_KEY[key].chip if key else "auto"
        self.burnRequested.emit(imgs, chip, self.erase.isChecked())


# ============================================================================
# Devices page
# ============================================================================
class DeviceCard(HoverCard):
    browse = Signal(str)
    select = Signal(str)

    def __init__(self, d: devices.Device, parent=None):
        super().__init__(parent)
        self.d = d
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        ic = QLabel()
        ic.setFixedSize(36, 36)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet("background:#1E2A42; border-radius:9px;")
        ic.setPixmap(theme.glyph_pixmap(G.CHIP if d.esp else G.WARNING,
                                        "#9DBBFF" if d.esp else theme.WARNING, 18))
        top.addWidget(ic)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        name = QLabel(d.name)
        name.setStyleSheet("font-size:11.5pt; font-weight:600; background:transparent;")
        fam = QLabel(devices.category_label(d.category))
        fam.setObjectName("Faint")
        tv.addWidget(name)
        tv.addWidget(fam)
        top.addLayout(tv, 1)
        top.addWidget(badge(devices.CHIP_LABELS.get(d.chip, d.chip), "Badge" if d.esp else "BadgeWarn"),
                      0, Qt.AlignTop)
        lay.addLayout(top)

        specs = QGridLayout()
        specs.setHorizontalSpacing(14)
        specs.setVerticalSpacing(3)
        rows = [("Flash", d.flash or "auto-detect"), ("PSRAM", d.psram or "—"),
                ("Baud", f"{d.baud:,}" if d.esp else "—")]
        for i, (k, v) in enumerate(rows):
            kl = QLabel(k)
            kl.setObjectName("Faint")
            vl = QLabel(v)
            vl.setStyleSheet(f"color:{theme.TEXT_MUTED}; background:transparent;")
            specs.addWidget(kl, i, 0)
            specs.addWidget(vl, i, 1)
        specs.setColumnStretch(1, 1)
        lay.addLayout(specs)

        tip = QLabel(d.download_mode)
        tip.setWordWrap(True)
        tip.setObjectName("Faint")
        lay.addWidget(tip)
        lay.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.fw_btn = QPushButton("Browse firmware")
        self.fw_btn.setCursor(Qt.PointingHandCursor)
        self.fw_btn.clicked.connect(lambda: self.browse.emit(d.category))
        row.addWidget(self.fw_btn, 1)
        if d.esp:
            use = QPushButton("Use")
            use.setToolTip("Set as the target device in the connection bar")
            use.setObjectName("Ghost")
            use.setCursor(Qt.PointingHandCursor)
            use.clicked.connect(lambda: self.select.emit(d.key))
            row.addWidget(use)
        lay.addLayout(row)

    def set_count(self, n: int):
        self.fw_btn.setText(f"Browse firmware  ({n:,})" if n else "Browse firmware")
        self.fw_btn.setEnabled(n > 0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self.layout().totalHeightForWidth(w)


class DevicesPage(QWidget):
    browseCategory = Signal(str)
    selectDevice = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 0)
        root.setSpacing(16)
        head = QHBoxLayout()
        head.addLayout(page_header("Devices", f"{sum(1 for d in devices.DEVICES)} supported M5Stack devices "
                                   "with chip, memory and download-mode details."), 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter devices…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.glyph_icon(G.SEARCH, theme.TEXT_MUTED, 14), QLineEdit.LeadingPosition)
        self.search.setFixedWidth(280)
        self.search.textChanged.connect(self._filter)
        head.addWidget(self.search, 0, Qt.AlignBottom)
        root.addLayout(head)

        inner = QWidget()
        self.flow = FlowLayout(inner, spacing=14, item_width=270)
        self.flow.setContentsMargins(0, 0, 8, 24)
        self.cards: list[DeviceCard] = []
        for d in devices.DEVICES:
            c = DeviceCard(d)
            c.browse.connect(self.browseCategory)
            c.select.connect(self.selectDevice)
            self.flow.addWidget(c)
            self.cards.append(c)
        root.addWidget(scroll_wrap(inner), 1)

    def set_counts(self, counts: dict[str, int]):
        for c in self.cards:
            c.set_count(counts.get(c.d.category, 0))

    def _filter(self, text: str):
        t = text.lower().strip()
        for c in self.cards:
            d = c.d
            hay = f"{d.name} {d.category} {d.chip} {devices.CHIP_LABELS.get(d.chip, '')}".lower()
            c.setVisible(not t or all(w in hay for w in t.split()))
        self.flow.invalidate()


# ============================================================================
# Tools page
# ============================================================================
class ToolCard(HoverCard):
    def __init__(self, glyph: str, title: str, text: str, color: str = "#9DBBFF", parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 18, 20, 18)
        self.lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        ic = QLabel()
        ic.setFixedSize(38, 38)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet("background:#1E2A42; border-radius:10px;")
        ic.setPixmap(theme.glyph_pixmap(glyph, color, 18))
        top.addWidget(ic)
        tl = QLabel(title)
        tl.setStyleSheet("font-size:12pt; font-weight:600; background:transparent;")
        top.addWidget(tl, 1)
        self.lay.addLayout(top)
        d = QLabel(text)
        d.setWordWrap(True)
        d.setObjectName("Muted")
        self.lay.addWidget(d)


class ToolsPage(QWidget):
    infoRequested = Signal()
    eraseRequested = Signal()
    backupRequested = Signal(str)
    checkUpdatesRequested = Signal()

    def set_update_status(self, text: str, kind: str = "muted", checking: bool = False):
        colors = {"muted": theme.TEXT_FAINT, "ok": theme.SUCCESS, "new": theme.ACCENT, "error": theme.WARNING}
        self.update_lbl.setText(text)
        self.update_lbl.setStyleSheet(f"color:{colors.get(kind, theme.TEXT_FAINT)}; font-size:9pt;")
        self.update_btn.setEnabled(not checking)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._busy = False
        self._port_ok = False
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 0)
        root.setSpacing(16)
        root.addLayout(page_header("Tools", "Inspect, erase and back up the device on the selected port, "
                                   "and keep the app up to date."))

        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 8, 24)
        grid.setSpacing(14)

        # device info
        self.info_card = ToolCard(G.INFO, "Device information",
                                  "Connect to the device and read its chip type, revision, MAC address "
                                  "and flash size.")
        self.info_btn = QPushButton("  Read device info")
        self.info_btn.setIcon(theme.glyph_icon(G.CHIP, theme.TEXT, 14))
        self.info_btn.clicked.connect(self.infoRequested)
        self.info_grid = QGridLayout()
        self.info_grid.setHorizontalSpacing(16)
        self.info_grid.setVerticalSpacing(5)
        self.info_card.lay.addLayout(self.info_grid)
        self.info_card.lay.addStretch(1)
        self.info_card.lay.addWidget(self.info_btn, 0, Qt.AlignLeft)
        grid.addWidget(self.info_card, 0, 0)

        # backup
        bc = ToolCard(G.SAVE, "Back up flash",
                      "Read the complete flash memory into a .bin file. You can restore it later on the "
                      "Custom .bin page at offset 0x0.")
        self.backup_btn = QPushButton("  Save backup…")
        self.backup_btn.setIcon(theme.glyph_icon(G.SAVE, theme.TEXT, 14))
        self.backup_btn.clicked.connect(self._backup)
        bc.lay.addStretch(1)
        bc.lay.addWidget(self.backup_btn, 0, Qt.AlignLeft)
        grid.addWidget(bc, 0, 1)

        # erase
        ec = ToolCard(G.ERASE, "Erase flash",
                      "Completely wipe the device's flash memory, including firmware, saved settings and "
                      "Wi-Fi credentials. Useful before a clean install.", theme.DANGER)
        self.erase_btn = QPushButton("  Erase flash…")
        self.erase_btn.setObjectName("Danger")
        self.erase_btn.setIcon(theme.glyph_icon(G.ERASE, "#FF8A8E", 14))
        self.erase_btn.clicked.connect(self.eraseRequested)
        ec.lay.addStretch(1)
        ec.lay.addWidget(self.erase_btn, 0, Qt.AlignLeft)
        grid.addWidget(ec, 1, 0)

        # cache
        cc = ToolCard(G.FOLDER, "Firmware cache",
                      "Downloaded firmware is kept locally so it can be re-burned offline.")
        self.cache_lbl = QLabel()
        self.cache_lbl.setObjectName("Faint")
        cc.lay.addWidget(self.cache_lbl)
        cc.lay.addStretch(1)
        row = QHBoxLayout()
        ob = QPushButton("  Open folder")
        ob.setIcon(theme.glyph_icon(G.FOLDER, theme.TEXT, 14))
        ob.clicked.connect(lambda: os.startfile(str(catalog.firmware_dir())))
        clr = QPushButton("Clear cache")
        clr.setObjectName("Ghost")
        clr.clicked.connect(self._clear_cache)
        row.addWidget(ob)
        row.addWidget(clr)
        row.addStretch(1)
        cc.lay.addLayout(row)
        grid.addWidget(cc, 1, 1)

        # updates
        uc = ToolCard(G.UPDATE, "Updates",
                      f"You're running version {APP_VERSION}. New versions are published on GitHub.")
        self.update_lbl = QLabel("Not checked yet")
        self.update_lbl.setObjectName("Faint")
        self.update_lbl.setWordWrap(True)
        uc.lay.addWidget(self.update_lbl)
        self.auto_update = QCheckBox("Check automatically at startup")
        uc.lay.addWidget(self.auto_update)
        uc.lay.addStretch(1)
        self.update_btn = QPushButton("  Check for updates")
        self.update_btn.setIcon(theme.glyph_icon(G.UPDATE, theme.TEXT, 14))
        self.update_btn.clicked.connect(self.checkUpdatesRequested)
        uc.lay.addWidget(self.update_btn, 0, Qt.AlignLeft)
        grid.addWidget(uc, 2, 0)

        # about
        import esptool
        ac = ToolCard(G.INFO, f"About {APP_NAME}",
                      f"Version {APP_VERSION}  •  esptool {esptool.__version__}\n"
                      "An independent tool, not affiliated with or endorsed by M5Stack. "
                      "The firmware catalog is provided by M5Stack; each firmware belongs to its author.")
        src = QPushButton("  Source code on GitHub")
        src.setObjectName("Ghost")
        src.setIcon(theme.glyph_icon(G.LINK, theme.TEXT_MUTED, 14))
        src.setCursor(Qt.PointingHandCursor)
        src.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{GITHUB_REPO}")))
        ac.lay.addStretch(1)
        ac.lay.addWidget(src, 0, Qt.AlignLeft)
        grid.addWidget(ac, 2, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(3, 1)
        root.addWidget(scroll_wrap(inner), 1)
        self.refresh_cache()
        self._update()

    def refresh_cache(self):
        files = list(catalog.firmware_dir().glob("*.bin"))
        size = sum(f.stat().st_size for f in files)
        self.cache_lbl.setText(f"{len(files)} file(s)  •  {catalog.human_size(size)}  •  {catalog.firmware_dir()}")

    def _clear_cache(self):
        for f in catalog.firmware_dir().glob("*"):
            try:
                f.unlink()
            except OSError:
                pass
        self.refresh_cache()

    def _backup(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save flash backup", str(Path.home() / "Documents" / "m5-backup.bin"),
                                              "Binary image (*.bin)")
        if path:
            self.backupRequested.emit(path)

    def show_info(self, info: dict[str, str]):
        while self.info_grid.count():
            w = self.info_grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, (k, v) in enumerate(info.items()):
            kl = QLabel(k)
            kl.setObjectName("Faint")
            vl = QLabel(v)
            vl.setWordWrap(True)
            vl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            vl.setStyleSheet("background:transparent;")
            self.info_grid.addWidget(kl, i, 0, Qt.AlignTop)
            self.info_grid.addWidget(vl, i, 1)
        self.info_grid.setColumnStretch(1, 1)

    def set_port_ok(self, ok: bool):
        self._port_ok = ok
        self._update()

    def set_busy(self, busy: bool):
        self._busy = busy
        self._update()

    def _update(self):
        en = self._port_ok and not self._busy
        for b in (self.info_btn, self.backup_btn, self.erase_btn):
            b.setEnabled(en)


INFO_KEYS = {
    "chip type": "Chip", "chip is": "Chip", "features": "Features", "crystal frequency": "Crystal",
    "crystal is": "Crystal", "mac": "MAC address", "usb mode": "USB mode",
    "detected flash size": "Flash size", "manufacturer": "Flash manufacturer", "device": "Flash device",
    "embedded flash": "Embedded flash", "embedded psram": "Embedded PSRAM",
}


def parse_info(output: str) -> dict[str, str]:
    info: dict[str, str] = {}
    for line in output.splitlines():
        s = line.strip()
        m = re.match(r"([A-Za-z][A-Za-z ]+?)\s*(?::|\bis\b)\s+(.+)", s)
        if not m:
            continue
        key = m.group(1).strip().lower()
        if s.lower().startswith("chip is"):
            key = "chip is"
        if s.lower().startswith("crystal is"):
            key = "crystal is"
        label = INFO_KEYS.get(key)
        if label and label not in info:
            info[label] = m.group(2).strip()
    return info
