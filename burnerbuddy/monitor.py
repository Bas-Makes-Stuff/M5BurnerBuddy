"""Serial monitor page: live device output with ESP-IDF log colors."""
from __future__ import annotations

import codecs
import re
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QIODevice, QTimer, QVariantAnimation, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QTextCharFormat, QTextCursor
from PySide6.QtSerialPort import QSerialPort
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from . import theme
from .theme import G

MONITOR_BAUDS = [9600, 19200, 38400, 57600, 74880, 115200, 230400, 460800, 921600, 1500000]
LINE_ENDINGS = [("No line ending", ""), ("Newline (LF)", "\n"), ("Carriage return (CR)", "\r"),
                ("Both (CR+LF)", "\r\n")]

# ANSI SGR -> color (ESP-IDF uses 31 error, 33 warning, 32 info)
ANSI_COLORS = {
    30: "#8B93A3", 31: "#FF6B70", 32: "#6FDB9C", 33: "#F7C068",
    34: "#7FA8FF", 35: "#D58CFF", 36: "#5ED4E6", 37: "#E7EAF0",
    90: "#5D6575", 91: "#FF8A8E", 92: "#8FF0B6", 93: "#FFD58A",
    94: "#9DBBFF", 95: "#E4AEFF", 96: "#8CE6F2", 97: "#FFFFFF",
}
ANSI_SPLIT = re.compile(r"(\x1b\[[0-9;]*[A-Za-z])")
PARTIAL_TAIL = re.compile(r"(\x1b(\[[0-9;]*)?|\r)$")   # incomplete escape or a CR that may precede LF
DEFAULT_COLOR = "#B7C0D0"
TS_COLOR = "#5D6575"


class StatusDot(QWidget):
    """Small status dot that softly pulses while connected."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(10, 10)
        self._color = QColor(theme.TEXT_FAINT)
        self._glow = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1600)
        self._anim.setLoopCount(-1)
        self._anim.setEasingCurve(QEasingCurve.InOutSine)
        self._anim.valueChanged.connect(self._tick)

    def _tick(self, v):
        v = float(v)
        self._glow = v * 2 if v < 0.5 else (1 - v) * 2
        self.update()

    def setActive(self, active: bool):
        self._color = QColor(theme.SUCCESS if active else theme.TEXT_FAINT)
        if active:
            self._anim.start()
        else:
            self._anim.stop()
            self._glow = 0.0
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if self._glow > 0:
            g = QColor(self._color)
            g.setAlpha(int(90 * self._glow))
            p.setBrush(g)
            p.drawEllipse(self.rect())
        p.setBrush(self._color)
        p.drawEllipse(self.rect().adjusted(2, 2, -2, -2))


class MonitorPage(QWidget):
    """Serial monitor. The port comes from the main window's connection bar."""

    connectedChanged = Signal(bool)
    message = Signal(str, str)  # text, toast kind

    def __init__(self, port_provider, parent=None):
        super().__init__(parent)
        self._port_provider = port_provider  # callable -> PortInfo | None
        self.serial = QSerialPort(self)
        self.serial.readyRead.connect(self._read)
        self.serial.errorOccurred.connect(self._error)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._at_line_start = True
        self._color = DEFAULT_COLOR
        self._pending = ""
        self._rx = 0
        self._busy = False
        self._history: list[str] = []
        self._hist_idx = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(14)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        t = QLabel("Serial monitor")
        t.setObjectName("PageTitle")
        s = QLabel("See what your device prints over USB, and send it commands.")
        s.setObjectName("PageSubtitle")
        tl.addWidget(t)
        tl.addWidget(s)
        head.addLayout(tl, 1)
        pill = QFrame()
        pill.setStyleSheet(f"QFrame{{background:{theme.SURFACE_2}; border:1px solid {theme.BORDER};"
                           "border-radius:14px;} QLabel{background:transparent;border:none;}")
        pl = QHBoxLayout(pill)
        pl.setContentsMargins(12, 6, 14, 6)
        pl.setSpacing(8)
        self.dot = StatusDot()
        pl.addWidget(self.dot)
        self.state = QLabel("Disconnected")
        self.state.setObjectName("Muted")
        pl.addWidget(self.state)
        head.addWidget(pill, 0, Qt.AlignBottom)
        root.addLayout(head)

        # toolbar
        tb = QHBoxLayout()
        tb.setSpacing(8)
        self.connect_btn = QPushButton("  Connect")
        self.connect_btn.setObjectName("Primary")
        self.connect_btn.setIcon(theme.glyph_icon(G.USB, "#FFFFFF", 14))
        self.connect_btn.setMinimumSize(130, 36)
        self.connect_btn.setCursor(Qt.PointingHandCursor)
        self.connect_btn.clicked.connect(self.toggle)
        tb.addWidget(self.connect_btn)
        self.baud = QComboBox()
        for b in MONITOR_BAUDS:
            self.baud.addItem(f"{b:,} baud", b)
        self.baud.setCurrentIndex(MONITOR_BAUDS.index(115200))
        self.baud.setToolTip("Must match the baud rate your firmware uses (usually 115,200)")
        self.baud.currentIndexChanged.connect(self._baud_changed)
        tb.addWidget(self.baud)
        self.reset_btn = QPushButton("  Reset device")
        self.reset_btn.setIcon(theme.glyph_icon(G.REFRESH, theme.TEXT, 13))
        self.reset_btn.setToolTip("Restart the device through the USB control lines")
        self.reset_btn.clicked.connect(self.reset_device)
        tb.addWidget(self.reset_btn)
        tb.addSpacing(8)
        self.ts = QCheckBox("Timestamps")
        self.autoscroll = QCheckBox("Autoscroll")
        self.autoscroll.setChecked(True)
        self.after_burn = QCheckBox("Open after burning")
        self.after_burn.setToolTip("Connect automatically after a successful burn to watch the device boot")
        tb.addWidget(self.ts)
        tb.addWidget(self.autoscroll)
        tb.addWidget(self.after_burn)
        tb.addStretch(1)
        self.rx_lbl = QLabel("0 B received")
        self.rx_lbl.setObjectName("Faint")
        tb.addWidget(self.rx_lbl)
        save = QPushButton()
        save.setIcon(theme.glyph_icon(G.SAVE, theme.TEXT, 14))
        save.setToolTip("Save output to a file")
        save.setFixedSize(38, 36)
        save.clicked.connect(self.save_log)
        clear = QPushButton()
        clear.setIcon(theme.glyph_icon(G.DELETE, theme.TEXT, 14))
        clear.setToolTip("Clear output")
        clear.setFixedSize(38, 36)
        clear.clicked.connect(self.clear)
        tb.addWidget(save)
        tb.addWidget(clear)
        root.addLayout(tb)

        # output
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(20000)
        self.view.setUndoRedoEnabled(False)
        self.view.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        f = QFont("Cascadia Mono")
        f.setStyleHint(QFont.Monospace)
        f.setPointSizeF(9.5)
        self.view.setFont(f)
        self.view.setStyleSheet(
            f"QPlainTextEdit{{background:#0B0D11; border:1px solid {theme.BORDER}; border-radius:10px;"
            f"padding:10px 12px; color:{DEFAULT_COLOR}; font-family:'Cascadia Mono','Consolas';}}")
        self.view.setPlaceholderText("Select your device's port in the bar below and press Connect.")
        root.addWidget(self.view, 1)

        # input
        ib = QHBoxLayout()
        ib.setSpacing(8)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a message and press Enter to send  (Up/Down for history)")
        self.input.returnPressed.connect(self.send)
        self.input.installEventFilter(self)
        ib.addWidget(self.input, 1)
        self.ending = QComboBox()
        for label, val in LINE_ENDINGS:
            self.ending.addItem(label, val)
        self.ending.setCurrentIndex(1)
        ib.addWidget(self.ending)
        self.send_btn = QPushButton("  Send")
        self.send_btn.setIcon(theme.glyph_icon(G.SEND, theme.TEXT, 13))
        self.send_btn.setMinimumHeight(36)
        self.send_btn.clicked.connect(self.send)
        ib.addWidget(self.send_btn)
        root.addLayout(ib)
        self._update_ui()

    # ------------------------------------------------------------------ state
    def is_open(self) -> bool:
        return self.serial.isOpen()

    def set_busy(self, busy: bool):
        self._busy = busy
        self._update_ui()

    def set_port_available(self, _ok: bool):
        self._update_ui()

    def _update_ui(self):
        open_ = self.is_open()
        has_port = self._port_provider() is not None
        self.connect_btn.setText("  Disconnect" if open_ else "  Connect")
        self.connect_btn.setObjectName("Ghost" if open_ else "Primary")
        self.connect_btn.setIcon(theme.glyph_icon(G.CLOSE if open_ else G.USB,
                                                  theme.TEXT if open_ else "#FFFFFF", 13))
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self.connect_btn.setEnabled(open_ or (has_port and not self._busy))
        self.reset_btn.setEnabled(open_)
        self.input.setEnabled(open_)
        self.send_btn.setEnabled(open_)
        self.dot.setActive(open_)
        if open_:
            self.state.setText(f"Connected  •  {self.serial.portName()} @ {self.serial.baudRate():,}")
        else:
            self.state.setText("Disconnected")

    # ------------------------------------------------------------------ connection
    def toggle(self):
        if self.is_open():
            self.close_port()
        else:
            self.open_port()

    def open_port(self) -> bool:
        p = self._port_provider()
        if p is None or self._busy:
            return False
        self.serial.setPortName(p.device)
        self.serial.setBaudRate(int(self.baud.currentData()))
        self.serial.setDataBits(QSerialPort.Data8)
        self.serial.setParity(QSerialPort.NoParity)
        self.serial.setStopBits(QSerialPort.OneStop)
        self.serial.setFlowControl(QSerialPort.NoFlowControl)
        if not self.serial.open(QIODevice.ReadWrite):
            self.message.emit(f"Could not open {p.device}: {self.serial.errorString()}", "error")
            self._update_ui()
            return False
        # keep EN/IO0 released so the board runs normally
        self.serial.setDataTerminalReady(False)
        self.serial.setRequestToSend(False)
        self._decoder.reset()
        self._system_line(f"Connected to {p.device} at {self.serial.baudRate():,} baud")
        self._update_ui()
        self.connectedChanged.emit(True)
        return True

    def close_port(self, note: str = "Disconnected"):
        if not self.is_open():
            return
        self.serial.close()
        self._system_line(note)
        self._update_ui()
        self.connectedChanged.emit(False)

    def _baud_changed(self, *_):
        if self.is_open():
            self.serial.setBaudRate(int(self.baud.currentData()))
            self._system_line(f"Baud rate changed to {self.serial.baudRate():,}")
            self._update_ui()

    def reset_device(self):
        if not self.is_open():
            return
        # EN low via RTS, keep IO0 high (DTR false), then release
        self.serial.setDataTerminalReady(False)
        self.serial.setRequestToSend(True)
        QTimer.singleShot(120, lambda: self.is_open() and self.serial.setRequestToSend(False))
        self._system_line("Reset")

    def _error(self, err):
        if err in (QSerialPort.NoError,):
            return
        if err == QSerialPort.ResourceError and self.is_open():
            self.close_port("Device disconnected")
            self.message.emit("The serial device was disconnected.", "warning")

    # ------------------------------------------------------------------ data
    def _read(self):
        data = bytes(self.serial.readAll())
        if not data:
            return
        self._rx += len(data)
        self.rx_lbl.setText(f"{_size(self._rx)} received")
        self.feed(self._decoder.decode(data))
        if self._pending:
            pending = self._pending
            QTimer.singleShot(150, lambda: self._flush_pending(pending))

    def _flush_pending(self, expected: str):
        # nothing arrived after a held tail: a bare CR ends the line, a broken escape is dropped
        if self._pending and self._pending == expected:
            self._pending = ""
            if expected == "\r":
                self.feed("\n")

    def feed(self, text: str):
        """Append device text, honoring ANSI colors and optional timestamps.

        Serial data arrives in arbitrary chunks, so an escape sequence or a
        CR+LF pair can be split; the incomplete tail is held for the next call.
        """
        text = self._pending + text
        self._pending = ""
        tail = PARTIAL_TAIL.search(text)
        if tail:
            self._pending = text[tail.start():]
            text = text[:tail.start()]
        if not text:
            return
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        cursor = QTextCursor(self.view.document())
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        for part in ANSI_SPLIT.split(text):
            if not part:
                continue
            if part.startswith("\x1b["):
                if part.endswith("m"):
                    self._apply_sgr(part[2:-1])
                continue
            lines = part.split("\n")
            for i, seg in enumerate(lines):
                if i > 0:
                    cursor.insertText("\n")
                    self._at_line_start = True
                if not seg:
                    continue
                if self._at_line_start and self.ts.isChecked():
                    fmt.setForeground(QColor(TS_COLOR))
                    now = time.time()
                    cursor.insertText(time.strftime("%H:%M:%S", time.localtime(now))
                                      + f".{int(now * 1000) % 1000:03d}  ", fmt)
                fmt.setForeground(QColor(self._color))
                cursor.insertText(seg, fmt)
                self._at_line_start = False
        if self.autoscroll.isChecked():
            sb = self.view.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _apply_sgr(self, params: str):
        for code in (int(c) for c in params.split(";") if c.isdigit()) if params else [0]:
            if code == 0 or code == 39:
                self._color = DEFAULT_COLOR
            elif code in ANSI_COLORS:
                self._color = ANSI_COLORS[code]

    def _system_line(self, text: str):
        cursor = QTextCursor(self.view.document())
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(theme.ACCENT))
        prefix = "" if self._at_line_start or self.view.document().isEmpty() else "\n"
        cursor.insertText(f"{prefix}— {text} —\n", fmt)
        self._at_line_start = True
        self._color = DEFAULT_COLOR
        if self.autoscroll.isChecked():
            self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def send(self):
        if not self.is_open():
            return
        text = self.input.text()
        payload = (text + self.ending.currentData()).encode("utf-8")
        if not payload:
            return
        self.serial.write(payload)
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)
        self._hist_idx = len(self._history)
        self.input.clear()

    def eventFilter(self, obj, ev):
        if obj is self.input and ev.type() == ev.Type.KeyPress and self._history:
            if ev.key() == Qt.Key_Up:
                self._hist_idx = max(0, self._hist_idx - 1)
                self.input.setText(self._history[self._hist_idx])
                return True
            if ev.key() == Qt.Key_Down:
                self._hist_idx = min(len(self._history), self._hist_idx + 1)
                self.input.setText(self._history[self._hist_idx] if self._hist_idx < len(self._history) else "")
                return True
        return False

    def clear(self):
        self.view.clear()
        self._at_line_start = True
        self._pending = ""
        self._rx = 0
        self.rx_lbl.setText("0 B received")

    def save_log(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save serial output",
            str(Path.home() / "Documents" / f"serial-{time.strftime('%Y%m%d-%H%M%S')}.log"),
            "Log files (*.log *.txt)")
        if path:
            Path(path).write_text(self.view.toPlainText(), encoding="utf-8")
            self.message.emit(f"Saved to {path}", "success")


def _size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.1f} MB"
