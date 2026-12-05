"""Main window and application entry point."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout,
                               QLabel, QMainWindow, QPlainTextEdit, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from . import APP_NAME, APP_VERSION, ORG_NAME, catalog, devices, flasher, theme, updates
from .catalog import Firmware, FirmwareVersion
from .flasher import EsptoolJob, PortInfo
from .library import LibraryPage
from .monitor import MonitorPage
from .pages import CustomPage, DevicesPage, ToolsPage, parse_info
from .theme import G
from .widgets import (AnimatedProgressBar, AnimatedStack, Collapsible, NavRail, Task, ToastHost,
                      h_line)

BAUDS = [115200, 230400, 460800, 750000, 921600, 1500000]


def dark_titlebar(w: QWidget):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(w.winId())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), 4)          # immersive dark mode
        c = QColorRef(theme.SURFACE)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(c), 4)           # caption color (Win11)
        b = QColorRef(theme.BORDER)
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(b), 4)           # border color (Win11)
    except Exception:
        pass


def QColorRef(hex_color: str):
    import ctypes
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return ctypes.c_int(r | (g << 8) | (b << 16))


# ============================================================================
# dialogs
# ============================================================================
class FadeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def showEvent(self, e):
        dark_titlebar(self)
        self.setWindowOpacity(0.0)
        super().showEvent(e)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _buttons(self, lay, ok_text: str, ok_name: str = "Primary", glyph: str | None = None):
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setMinimumSize(100, 38)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(("  " + ok_text) if glyph else ok_text)
        ok.setObjectName(ok_name)
        ok.setMinimumSize(140, 38)
        if glyph:
            ok.setIcon(theme.glyph_icon(glyph, "#FFFFFF" if ok_name == "Primary" else "#FF8A8E", 14))
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        return ok


class ConfirmDialog(FadeDialog):
    def __init__(self, parent, title: str, text: str, ok_text: str, danger: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(14)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(theme.glyph_pixmap(G.WARNING if danger else G.INFO,
                                        theme.DANGER if danger else theme.ACCENT, 22))
        head.addWidget(ic, 0, Qt.AlignTop)
        t = QLabel(title)
        t.setStyleSheet("font-size:14pt; font-weight:600;")
        head.addWidget(t, 1)
        lay.addLayout(head)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setObjectName("Muted")
        lay.addWidget(body)
        lay.addSpacing(4)
        self._buttons(lay, ok_text, "Danger" if danger else "Primary")


class BurnDialog(FadeDialog):
    def __init__(self, parent, fw: Firmware, v: FirmwareVersion, port: PortInfo | None,
                 preferred_device: str | None):
        super().__init__(parent)
        self.setWindowTitle("Burn firmware")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 22)
        lay.setSpacing(14)
        t = QLabel("Burn firmware")
        t.setStyleSheet("font-size:15pt; font-weight:600;")
        lay.addWidget(t)

        card = QFrame()
        card.setObjectName("Card")
        g = QVBoxLayout(card)
        g.setContentsMargins(16, 14, 16, 14)
        g.setSpacing(8)

        def row(k, val):
            r = QHBoxLayout()
            kl = QLabel(k)
            kl.setObjectName("Muted")
            kl.setFixedWidth(90)
            vl = QLabel(val)
            vl.setWordWrap(True)
            vl.setStyleSheet("background:transparent;")
            r.addWidget(kl)
            r.addWidget(vl, 1)
            g.addLayout(r)

        row("Firmware", f"<b>{_esc(fw.name)}</b>  <span style='color:{theme.TEXT_MUTED}'>by {_esc(fw.author)}</span>")
        row("Version", f"{_esc(v.version)}  <span style='color:{theme.TEXT_FAINT}'>{v.published_at}</span>")
        if v.is_downloaded:
            row("Size", catalog.human_size(v.local_path.stat().st_size))
        row("Port", port.label if port else "—")
        lay.addWidget(card)

        dl = QLabel("Target device")
        dl.setObjectName("SectionTitle")
        lay.addWidget(dl)
        self.device = QComboBox()
        cands = [d for d in devices.devices_for_category(fw.category) if d.esp]
        others = [d for d in devices.DEVICES if d.esp and d not in cands]
        sel = 0
        for d in cands:
            self.device.addItem(f"{d.name}   —   {devices.CHIP_LABELS.get(d.chip, d.chip)}", d.key)
            if d.key == preferred_device:
                sel = self.device.count() - 1
        self.device.addItem("Auto-detect chip", None)
        if not cands:
            sel = self.device.count() - 1
        for d in others:
            self.device.addItem(f"{d.name}   —   {devices.CHIP_LABELS.get(d.chip, d.chip)}", d.key)
            if d.key == preferred_device and not cands:
                sel = self.device.count() - 1
        self.device.setCurrentIndex(sel)
        self.device.setMaxVisibleItems(16)
        lay.addWidget(self.device)
        hint = QLabel("The chip type is checked before writing, so a mismatched device is refused safely.")
        hint.setObjectName("Faint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.erase = QCheckBox("Erase entire flash first (clean install)")
        lay.addWidget(self.erase)
        eh = QLabel("Recommended when switching to a different firmware. Removes saved settings and Wi-Fi credentials.")
        eh.setObjectName("Faint")
        eh.setWordWrap(True)
        eh.setContentsMargins(24, 0, 0, 0)
        lay.addWidget(eh)
        lay.addWidget(h_line())
        warn = QLabel("Keep the device connected until burning finishes.")
        warn.setStyleSheet(f"color:{theme.WARNING}; font-size:9pt;")
        lay.addWidget(warn)
        self._buttons(lay, "Burn", "Primary", G.FLASH)

    def chip(self) -> str:
        key = self.device.currentData()
        return devices.DEVICE_BY_KEY[key].chip if key else "auto"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ============================================================================
# connection bar
# ============================================================================
class ConnectionBar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setFixedHeight(68)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 10, 16, 10)
        lay.setSpacing(10)

        ic = QLabel()
        ic.setPixmap(theme.glyph_pixmap(G.USB, theme.TEXT_MUTED, 18))
        lay.addWidget(ic)
        self.port = QComboBox()
        self.port.setMinimumWidth(300)
        self.port.setToolTip("Serial port of the connected device")
        lay.addWidget(self.port)
        self.refresh = QToolButton()
        self.refresh.setIcon(theme.glyph_icon(G.REFRESH, theme.TEXT_MUTED, 14))
        self.refresh.setToolTip("Rescan ports")
        self.refresh.setFixedSize(32, 32)
        lay.addWidget(self.refresh)

        sep = QFrame()
        sep.setFixedSize(1, 28)
        sep.setStyleSheet(f"background:{theme.BORDER};")
        lay.addWidget(sep)

        self.device = QComboBox()
        self.device.addItem("Auto-detect device", None)
        for d in devices.DEVICES:
            if d.esp:
                self.device.addItem(d.name, d.key)
        self.device.setMinimumWidth(170)
        self.device.setMaxVisibleItems(18)
        self.device.setToolTip("Target device (sets the chip type and a reliable baud rate)")
        lay.addWidget(self.device)

        self.baud = QComboBox()
        for b in BAUDS:
            self.baud.addItem(f"{b:,} baud", b)
        self.baud.setToolTip("Upload speed. Lower it if burning fails.")
        self.baud.setMinimumWidth(130)
        lay.addWidget(self.baud)

        lay.addSpacing(10)
        prog = QVBoxLayout()
        prog.setSpacing(6)
        prog.setContentsMargins(0, 4, 0, 4)
        self.stage = QLabel("Ready")
        self.stage.setObjectName("StageLabel")
        prog.addWidget(self.stage)
        self.bar = AnimatedProgressBar()
        prog.addWidget(self.bar)
        lay.addLayout(prog, 1)

        self.cancel = QPushButton("Cancel")
        self.cancel.setObjectName("Ghost")
        self.cancel.hide()
        lay.addWidget(self.cancel)

        self.console_btn = QToolButton()
        self.console_btn.setIcon(theme.glyph_icon(G.CONSOLE, theme.TEXT_MUTED, 16))
        self.console_btn.setToolTip("Show console output")
        self.console_btn.setFixedSize(34, 32)
        self.console_btn.setCheckable(True)
        lay.addWidget(self.console_btn)

    def baud_value(self) -> int:
        return int(self.baud.currentData() or 921600)

    def set_baud(self, b: int):
        i = self.baud.findData(b)
        if i >= 0:
            self.baud.setCurrentIndex(i)


# ============================================================================
# update banner
# ============================================================================
class UpdateBanner(QFrame):
    skipRequested = Signal(str)
    closeRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.release: updates.Release | None = None
        self.setFixedHeight(52)
        self.setStyleSheet(
            f"UpdateBanner{{background:#142038; border-bottom:1px solid #24375C;}}"
            "QLabel{background:transparent;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 8, 14, 8)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(theme.glyph_pixmap(G.UPDATE, "#9DBBFF", 16))
        lay.addWidget(ic)
        self.text = QLabel()
        lay.addWidget(self.text, 1)
        notes = QPushButton("What's new")
        notes.setObjectName("Ghost")
        notes.setCursor(Qt.PointingHandCursor)
        notes.clicked.connect(lambda: self.release and QDesktopServices.openUrl(QUrl(self.release.url)))
        skip = QPushButton("Skip this version")
        skip.setObjectName("Ghost")
        skip.setCursor(Qt.PointingHandCursor)
        skip.clicked.connect(lambda: self.release and self.skipRequested.emit(self.release.version))
        dl = QPushButton("  Download")
        dl.setObjectName("Primary")
        dl.setIcon(theme.glyph_icon(G.DOWNLOAD, "#FFFFFF", 13))
        dl.setCursor(Qt.PointingHandCursor)
        dl.clicked.connect(lambda: self.release and QDesktopServices.openUrl(QUrl(self.release.download_url)))
        close = QToolButton()
        close.setIcon(theme.glyph_icon(G.CLOSE, theme.TEXT_MUTED, 11))
        close.setToolTip("Dismiss")
        close.clicked.connect(self.closeRequested)
        for w in (notes, skip, dl, close):
            lay.addWidget(w)

    def set_release(self, rel: updates.Release):
        self.release = rel
        self.text.setText(f"<b>{APP_NAME} {rel.version}</b> is available "
                          f"<span style='color:{theme.TEXT_MUTED}'>(you have {APP_VERSION})</span>")


# ============================================================================
# main window
# ============================================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(theme.app_icon())
        self.setMinimumSize(1120, 720)
        self.settings = QSettings(ORG_NAME, APP_NAME)
        self.job: EsptoolJob | None = None
        self.dl_task: Task | None = None
        self.busy = False
        self.ports: list[PortInfo] | None = None
        self._known_ports: set[str] | None = None

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # --- nav rail
        self.nav = NavRail()
        brand = QWidget()
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(4, 0, 0, 0)
        bl.setSpacing(10)
        logo = QLabel()
        lp = theme.app_icon_pixmap(72)
        lp.setDevicePixelRatio(2.0)
        logo.setPixmap(lp)
        bl.addWidget(logo)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        t1 = QLabel(APP_NAME)
        t1.setObjectName("BrandTitle")
        t2 = QLabel("M5Stack firmware burner")
        t2.setObjectName("BrandSub")
        bt.addWidget(t1)
        bt.addWidget(t2)
        bl.addLayout(bt, 1)
        self.nav.addHeader(brand)
        self.nav.addSpacing(22)
        self.nav.addItem(G.LIBRARY, "Firmware library")
        self.nav.addItem(G.FLASH, "Custom .bin")
        self.nav.addItem(G.MONITOR, "Serial monitor")
        self.nav.addItem(G.DEVICES, "Devices")
        self.nav.addItem(G.TOOLS, "Tools")
        self.nav.addStretch()
        import esptool
        foot = QLabel(f"v{APP_VERSION}  •  esptool {esptool.__version__}")
        foot.setObjectName("NavFooter")
        self.nav.addWidget(foot)
        h.addWidget(self.nav)

        # --- right side
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        self.banner = UpdateBanner()
        self.banner_panel = Collapsible(self.banner, 52)
        rv.addWidget(self.banner_panel)
        self.stack = AnimatedStack()
        self.library = LibraryPage()
        self.custom = CustomPage()
        self.monitor = MonitorPage(self.current_port)
        self.devices = DevicesPage()
        self.tools = ToolsPage()
        for p in (self.library, self.custom, self.monitor, self.devices, self.tools):
            self.stack.addWidget(p)
        rv.addWidget(self.stack, 1)

        # console
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        chead = QFrame()
        chead.setStyleSheet(f"QFrame{{background:#0B0D11; border-top:1px solid {theme.BORDER};}}")
        chl = QHBoxLayout(chead)
        chl.setContentsMargins(14, 4, 8, 0)
        ct = QLabel("CONSOLE")
        ct.setStyleSheet(f"color:{theme.TEXT_FAINT}; font-size:8pt; font-weight:600; letter-spacing:1px; border:none;")
        chl.addWidget(ct)
        chl.addStretch(1)
        copy = QToolButton()
        copy.setIcon(theme.glyph_icon(G.COPY, theme.TEXT_MUTED, 13))
        copy.setToolTip("Copy log")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.console.toPlainText()))
        clear = QToolButton()
        clear.setIcon(theme.glyph_icon(G.DELETE, theme.TEXT_MUTED, 13))
        clear.setToolTip("Clear log")
        clear.clicked.connect(lambda: self.console.clear())
        chl.addWidget(copy)
        chl.addWidget(clear)
        cl.addWidget(chead)
        self.console = QPlainTextEdit()
        self.console.setObjectName("Console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)
        self.console.setStyleSheet("#Console{border-top:none;}")
        cl.addWidget(self.console)
        self.console_panel = Collapsible(cw, 220)
        rv.addWidget(self.console_panel)

        self.bar = ConnectionBar()
        rv.addWidget(self.bar)
        h.addWidget(right, 1)
        self.toasts = ToastHost(self.stack)

        # --- wiring
        self.nav.currentChanged.connect(self.stack.setCurrentIndexAnimated)
        self.bar.console_btn.toggled.connect(self.console_panel.setOpen)
        self.bar.refresh.clicked.connect(lambda: self.scan_ports(manual=True))
        self.bar.port.currentIndexChanged.connect(self._port_changed)
        self.bar.device.currentIndexChanged.connect(self._device_changed)
        self.bar.cancel.clicked.connect(self.cancel)

        self.library.burnRequested.connect(self.burn_firmware)
        self.library.downloadRequested.connect(lambda fw, v: self.download(fw, v, None))
        self.library.status.connect(lambda t, k: self.toasts.show(t, k))
        self.library.model.modelReset.connect(
            lambda: self.devices.set_counts(self.library.category_counts()))
        self.custom.burnRequested.connect(self.burn_custom)
        self.devices.browseCategory.connect(self._browse_category)
        self.devices.selectDevice.connect(self._select_device)
        self.tools.infoRequested.connect(self.read_info)
        self.tools.eraseRequested.connect(self.erase_flash)
        self.tools.backupRequested.connect(self.backup_flash)
        self.tools.checkUpdatesRequested.connect(lambda: self.check_updates(silent=False))
        self.tools.auto_update.toggled.connect(lambda v: self.settings.setValue("autoUpdate", v))
        self.monitor.message.connect(lambda t, k: self.toasts.show(t, k))
        self.banner.closeRequested.connect(lambda: self.banner_panel.setOpen(False))
        self.banner.skipRequested.connect(self._skip_version)

        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Escape"), self, activated=self.library.close_drawer)
        for i in range(5):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self.nav.setCurrent(i))
        QShortcut(QKeySequence("Ctrl+`"), self, activated=lambda: self.bar.console_btn.toggle())

        # --- state
        self._restore()
        self.nav.setCurrent(0, animate=False)
        self.scan_ports()
        self.port_timer = QTimer(self)
        self.port_timer.setInterval(1500)
        self.port_timer.timeout.connect(self.scan_ports)
        self.port_timer.start()
        QTimer.singleShot(50, self.library.load)
        if self.tools.auto_update.isChecked():
            QTimer.singleShot(2500, lambda: self.check_updates(silent=True))

    # ------------------------------------------------------------------ settings
    def _restore(self):
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1360, 860)
        dev = self.settings.value("device")
        i = self.bar.device.findData(dev) if dev else 0
        self.bar.device.setCurrentIndex(max(0, i))
        baud = self.settings.value("baud")
        if baud:
            self.bar.set_baud(int(baud))
        else:
            self.bar.set_baud(921600)
        self._saved_port = self.settings.value("port")
        auto = self.settings.value("autoUpdate", True)
        self.tools.auto_update.setChecked(auto in (True, "true", "1", 1))
        self.monitor.after_burn.setChecked(self.settings.value("monitorAfterBurn", False) in (True, "true"))
        mb = self.settings.value("monitorBaud")
        if mb:
            i = self.monitor.baud.findData(int(mb))
            if i >= 0:
                self.monitor.baud.setCurrentIndex(i)

    def closeEvent(self, e):
        if self.busy:
            d = ConfirmDialog(self, "Burning in progress",
                              "Closing now will interrupt the operation and may leave the device without "
                              "working firmware. Close anyway?", "Close anyway", danger=True)
            if d.exec() != QDialog.Accepted:
                e.ignore()
                return
            self.cancel()
        self.monitor.close_port()
        self.settings.setValue("monitorAfterBurn", self.monitor.after_burn.isChecked())
        self.settings.setValue("monitorBaud", self.monitor.baud.currentData())
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("device", self.bar.device.currentData())
        self.settings.setValue("baud", self.bar.baud_value())
        p = self.current_port()
        if p:
            self.settings.setValue("port", p.device)
        super().closeEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        dark_titlebar(self)

    # ------------------------------------------------------------------ ports
    def scan_ports(self, manual: bool = False):
        if self.busy and not manual:
            return
        ports = flasher.list_ports()
        names = [p.device for p in ports]
        if self.ports is not None and [p.label for p in self.ports] == [p.label for p in ports]:
            if manual:
                self.toasts.show(f"{len(ports)} serial port(s) found." if ports else "No serial ports found.", "info", 2200)
            return
        cur = self.current_port()
        cur_name = cur.device if cur else self._saved_port
        new = [p for p in ports if self._known_ports is not None and p.device not in self._known_ports]
        gone = [n for n in (self._known_ports or set()) if n not in names]
        self.ports = ports
        self._known_ports = set(names)

        combo = self.bar.port
        combo.blockSignals(True)
        combo.clear()
        if not ports:
            combo.addItem("No device connected", None)
        for p in ports:
            combo.addItem(p.label, p.device)
        target = new[0].device if new else cur_name
        idx = combo.findData(target) if target else -1
        if idx < 0 and ports:
            idx = next((i for i, p in enumerate(ports) if p.bridge), 0)
        combo.setCurrentIndex(max(0, idx))
        combo.setEnabled(bool(ports) and not self.busy)
        combo.blockSignals(False)
        self._port_changed()

        for p in new:
            self.toasts.show(f"Device connected on {p.device}" + (f" ({p.bridge})" if p.bridge else ""), "success")
        if cur and cur.device in gone:
            self.toasts.show(f"{cur.device} was disconnected.", "warning")

    def current_port(self) -> PortInfo | None:
        if not hasattr(self, "bar"):
            return None
        dev = self.bar.port.currentData()
        return next((p for p in (self.ports or []) if p.device == dev), None)

    def _port_changed(self, *_):
        ok = self.current_port() is not None
        self.custom.set_port_ok(ok)
        self.tools.set_port_ok(ok)
        p = self.current_port()
        if self.monitor.is_open() and (p is None or p.device != self.monitor.serial.portName()):
            self.monitor.close_port("Port changed")
        self.monitor.set_port_available(ok)
        if not self.busy:
            p = self.current_port()
            self.bar.stage.setText(f"Ready  •  {p.device}" if p else "Connect your M5Stack via USB")

    def _device_changed(self, *_):
        key = self.bar.device.currentData()
        if key:
            self.bar.set_baud(devices.DEVICE_BY_KEY[key].baud)

    def _select_device(self, key: str):
        i = self.bar.device.findData(key)
        if i >= 0:
            self.bar.device.setCurrentIndex(i)
            self.toasts.show(f"Target device set to {devices.DEVICE_BY_KEY[key].name}.", "info", 2500)

    def _browse_category(self, cat: str):
        self.library.set_category(cat)
        self.nav.setCurrent(0)

    def _focus_search(self):
        self.nav.setCurrent(0)
        self.library.focus_search()

    def selected_chip(self) -> str:
        key = self.bar.device.currentData()
        return devices.DEVICE_BY_KEY[key].chip if key else "auto"

    def require_port(self) -> PortInfo | None:
        p = self.current_port()
        if not p:
            self.toasts.show("Connect your device with a USB data cable and select its port first.", "warning")
            self._pulse_port()
        return p

    def _pulse_port(self):
        combo = self.bar.port
        combo.setStyleSheet(f"QComboBox{{border-color:{theme.WARNING};}}")
        QTimer.singleShot(1400, lambda: combo.setStyleSheet(""))

    # ------------------------------------------------------------------ busy
    def set_busy(self, busy: bool):
        self.busy = busy
        self.bar.cancel.setVisible(busy)
        self.bar.port.setEnabled(not busy and bool(self.ports))
        self.bar.refresh.setEnabled(not busy)
        self.bar.device.setEnabled(not busy)
        self.bar.baud.setEnabled(not busy)
        self.library.set_busy(busy)
        self.custom.set_busy(busy)
        self.tools.set_busy(busy)
        self.monitor.set_busy(busy)
        if busy:
            self.bar.bar.setState("")
            self.bar.bar.setPercent(0, animate=False)

    def log(self, text: str):
        self.console.moveCursor(self.console.textCursor().MoveOperation.End)
        self.console.insertPlainText(text)
        self.console.ensureCursorVisible()

    def cancel(self):
        if self.dl_task:
            self.dl_task.cancelled = True
        if self.job:
            self.job.cancel()

    # ------------------------------------------------------------------ downloads
    def download(self, fw: Firmware, v: FirmwareVersion, then):
        if self.busy:
            return
        self.set_busy(True)
        name = f"{fw.name} {v.version}"
        self.bar.stage.setText(f"Downloading {name}…")
        self.log(f"\nDownloading {name}\n  {v.url}\n")
        t = Task(catalog.download_file, v.url, v.local_path, with_progress=True)

        def prog(vals):
            done, total = vals
            if total:
                self.bar.bar.setPercent(done * 100 / total)
                self.bar.stage.setText(f"Downloading {name}  •  {catalog.human_size(done)} of "
                                       f"{catalog.human_size(total)}")

        def ok(_):
            self.dl_task = None
            self.log(f"Saved to {v.local_path}\n")
            self.library.firmware_changed(fw)
            self.tools.refresh_cache()
            self.set_busy(False)
            if then:
                then()
            else:
                self.bar.bar.setPercent(100)
                self.bar.bar.setState("ok")
                self.bar.stage.setText(f"Downloaded {name}")
                self.toasts.show(f"{name} downloaded.", "success")

        def err(msg):
            self.dl_task = None
            self.set_busy(False)
            self.bar.bar.setState("error")
            cancelled = "cancel" in msg.lower()
            self.bar.stage.setText("Download cancelled" if cancelled else "Download failed")
            self.log(f"Download failed: {msg}\n")
            self.toasts.show("Download cancelled." if cancelled else f"Download failed: {msg}",
                             "warning" if cancelled else "error", 5000)

        t.signals.progress.connect(prog)
        t.signals.result.connect(ok)
        t.signals.error.connect(err)
        self.dl_task = t.start()

    # ------------------------------------------------------------------ flashing
    def burn_firmware(self, fw: Firmware, v: FirmwareVersion):
        port = self.require_port()
        if not port or self.busy:
            return
        dlg = BurnDialog(self, fw, v, port, self.bar.device.currentData())
        if dlg.exec() != QDialog.Accepted:
            return
        chip, erase = dlg.chip(), dlg.erase.isChecked()
        label = f"{fw.name} {v.version}"

        def go():
            if not v.is_downloaded:
                self.toasts.show("The downloaded file is missing.", "error")
                return
            self.run_write([(0, str(v.local_path))], chip, erase, label)

        if v.is_downloaded:
            go()
        else:
            self.download(fw, v, go)

    def burn_custom(self, images: list, chip: str, erase: bool):
        port = self.require_port()
        if not port or self.busy:
            return
        names = ", ".join(Path(p).name for _, p in images)
        msg = (f"Write {len(images)} image(s) to the device on {port.device}?\n\n{names}"
               + ("\n\nThe entire flash will be erased first." if erase else ""))
        if ConfirmDialog(self, "Burn custom firmware", msg, "Burn").exec() != QDialog.Accepted:
            return
        self.run_write(images, chip, erase, names if len(images) == 1 else f"{len(images)} images")

    def run_write(self, images, chip: str, erase: bool, label: str):
        port = self.require_port()
        if not port:
            return
        steps = flasher.write_steps(port.device, self.bar.baud_value(), chip, images, erase)
        self.run_job(steps, on_ok=lambda job: self._write_ok(label),
                     ok_text=f"Burned {label}", write=True)

    def _write_ok(self, label: str):
        self.toasts.show(f"{label} burned successfully. The device is restarting.", "success", 5000)

    def read_info(self):
        port = self.require_port()
        if not port or self.busy:
            return

        def ok(job):
            info = parse_info(job.output)
            if not info:
                info = {"Result": "Connected, but no details could be parsed. See the console."}
            self.tools.show_info(info)
            self.toasts.show("Device information read.", "success", 2500)

        self.run_job(flasher.info_steps(port.device, self.bar.baud_value(), self.selected_chip()),
                     on_ok=ok, ok_text="Device information read")

    def erase_flash(self):
        port = self.require_port()
        if not port or self.busy:
            return
        d = ConfirmDialog(self, "Erase flash?",
                          f"This permanently erases everything on the device connected to {port.device}: "
                          "firmware, saved settings and Wi-Fi credentials. The device will not run until "
                          "new firmware is burned.", "Erase flash", danger=True)
        if d.exec() != QDialog.Accepted:
            return
        self.run_job(flasher.erase_steps(port.device, self.bar.baud_value(), self.selected_chip()),
                     on_ok=lambda job: self.toasts.show("Flash erased.", "success"),
                     ok_text="Flash erased")

    def backup_flash(self, dest: str):
        port = self.require_port()
        if not port or self.busy:
            return
        self.run_job(flasher.backup_steps(port.device, self.bar.baud_value(), self.selected_chip(), dest),
                     on_ok=lambda job: self.toasts.show(f"Backup saved to {dest}", "success", 5000),
                     ok_text="Backup complete")

    def run_job(self, steps, on_ok, ok_text: str, write: bool = False):
        if self.busy:
            return
        # the serial port can only be used by one program at a time
        resume_monitor = self.monitor.is_open()
        if resume_monitor:
            self.monitor.close_port("Paused while the device is being flashed")
        self.set_busy(True)
        job = EsptoolJob(steps, self)
        self.job = job
        job.log.connect(self.log)
        job.progress.connect(lambda v: self.bar.bar.setPercent(v))
        job.stage.connect(lambda s: self.bar.stage.setText(f"{s}…  •  {self.current_port().device if self.current_port() else ''}"))

        def done(ok: bool, msg: str):
            self.job = None
            self.set_busy(False)
            if ok:
                self.bar.bar.setPercent(100)
                self.bar.bar.setState("ok")
                self.bar.stage.setText(ok_text)
                on_ok(job)
            else:
                self.bar.bar.setState("error")
                cancelled = msg.startswith("Cancelled")
                self.bar.stage.setText("Cancelled" if cancelled else "Failed. See the console for details.")
                self.toasts.show(msg, "warning" if cancelled else "error", 7000)
                if not cancelled and not self.console_panel.isOpen():
                    self.bar.console_btn.setChecked(True)
            QTimer.singleShot(300, self.scan_ports)
            if resume_monitor or (ok and write and self.monitor.after_burn.isChecked()):
                # give the board (and USB-JTAG ports that re-enumerate) time to come back
                QTimer.singleShot(1200, self._reopen_monitor)
            job.deleteLater()

        job.finished.connect(done)
        job.start()

    def _reopen_monitor(self, attempt: int = 0):
        if self.busy or self.monitor.is_open():
            return
        self.scan_ports()
        if self.monitor.open_port():
            if self.stack.currentWidget() is not self.monitor:
                self.toasts.show("Serial monitor connected.", "info", 2200)
        elif attempt < 4:
            QTimer.singleShot(800, lambda: self._reopen_monitor(attempt + 1))

    # ------------------------------------------------------------------ updates
    def check_updates(self, silent: bool):
        self.tools.set_update_status("Checking GitHub for a newer version…", checking=True)
        t = Task(updates.fetch_latest)

        def ok(rel: updates.Release):
            if rel.version and updates.is_newer(rel.version):
                self.tools.set_update_status(f"Version {rel.version} is available.", "new")
                skipped = self.settings.value("skipVersion")
                if not silent or skipped != rel.version:
                    self.banner.set_release(rel)
                    self.banner_panel.setOpen(True)
            else:
                self.tools.set_update_status(f"You're up to date. Latest release: {rel.version or APP_VERSION}.", "ok")
                if not silent:
                    self.toasts.show(f"You're running the latest version ({APP_VERSION}).", "success", 2800)

        def err(msg: str):
            self.tools.set_update_status(f"Couldn't check for updates: {msg}", "error")
            if not silent:
                self.toasts.show("Couldn't reach GitHub to check for updates.", "warning")

        t.signals.result.connect(ok)
        t.signals.error.connect(err)
        t.start()

    def _skip_version(self, version: str):
        self.settings.setValue("skipVersion", version)
        self.banner_panel.setOpen(False)
        self.toasts.show(f"Version {version} skipped. You can still update from Tools.", "info", 3000)


# ============================================================================
def _write_ui_assets() -> tuple[str, str]:
    d = catalog.data_dir() / "ui"
    d.mkdir(parents=True, exist_ok=True)
    check = d / "check.png"
    arrow = d / "arrow.png"
    theme.glyph_pixmap(G.CHECK, "#FFFFFF", 12, 2.0).save(str(check))
    theme.glyph_pixmap(G.CHEVRON_DOWN, theme.TEXT_MUTED, 10, 2.0).save(str(arrow))
    return str(check), str(arrow)


def main() -> int:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("M5BurnerBuddy.App")
        except Exception:
            pass
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    app.setWindowIcon(theme.app_icon())
    f = QFont(theme.ui_font_family())
    f.setPointSizeF(10)
    app.setFont(f)
    check, arrow = _write_ui_assets()
    app.setStyleSheet(theme.stylesheet(check, arrow))
    w = MainWindow()
    w.show()
    return app.exec()
