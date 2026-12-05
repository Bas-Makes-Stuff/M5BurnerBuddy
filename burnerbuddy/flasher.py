"""Serial port discovery and esptool job orchestration (Qt)."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")

# USB-serial bridges used on M5Stack / ESP boards
KNOWN_BRIDGES = {
    (0x10C4, 0xEA60): "CP210x",
    (0x1A86, 0x55D4): "CH9102",
    (0x1A86, 0x55D3): "CH9102",
    (0x1A86, 0x7523): "CH340",
    (0x0403, 0x6001): "FTDI",
    (0x0403, 0x6015): "FTDI FT231X",
    (0x303A, 0x1001): "ESP USB-JTAG",
    (0x303A, 0x0002): "ESP USB",
}


@dataclass
class PortInfo:
    device: str
    description: str
    bridge: str | None

    @property
    def label(self) -> str:
        desc = self.description
        if desc and desc.endswith(f"({self.device})"):
            desc = desc[: -len(self.device) - 2].strip()
        tag = f"  [{self.bridge}]" if self.bridge else ""
        return f"{self.device}  -  {desc or 'Serial port'}{tag}"


def list_ports() -> list[PortInfo]:
    try:
        from serial.tools import list_ports as lp
    except Exception:
        return []
    out = []
    for p in lp.comports():
        bridge = None
        if p.vid is not None and p.pid is not None:
            bridge = KNOWN_BRIDGES.get((p.vid, p.pid))
            if bridge is None and p.vid == 0x303A:
                bridge = "Espressif USB"
        out.append(PortInfo(p.device, p.description or "", bridge))

    def sort_key(pi: PortInfo):
        num = re.sub(r"\D", "", pi.device)
        return (pi.bridge is None, int(num) if num else 0)

    return sorted(out, key=sort_key)


def esptool_command(args: list[str]) -> tuple[str, list[str]]:
    """Program + argument list that runs esptool in a child process."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--esptool", *args]
    run_py = str(Path(__file__).resolve().parent.parent / "run.py")
    return sys.executable, [run_py, "--esptool", *args]


@dataclass
class Step:
    title: str
    args: list[str]


class EsptoolJob(QObject):
    """Runs a sequence of esptool invocations one after another."""

    log = Signal(str)
    progress = Signal(int)          # 0..100 for the current step
    stage = Signal(str)             # human readable stage name
    finished = Signal(bool, str)    # success, summary
    chip_detected = Signal(str)

    def __init__(self, steps: list[Step], parent=None):
        super().__init__(parent)
        self.steps = steps
        self._idx = -1
        self._proc: QProcess | None = None
        self._buf = ""
        self._cancelled = False
        self._last_error = ""
        self._output: list[str] = []

    @property
    def output(self) -> str:
        return "".join(self._output)

    def start(self):
        self._next()

    def cancel(self):
        self._cancelled = True
        if self._proc and self._proc.state() != QProcess.NotRunning:
            self._proc.kill()

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.NotRunning

    # -- internals --------------------------------------------------------
    def _next(self):
        self._idx += 1
        if self._idx >= len(self.steps):
            self.progress.emit(100)
            self.finished.emit(True, "Completed successfully")
            return
        step = self.steps[self._idx]
        self.stage.emit(step.title)
        self.progress.emit(0)
        prog, args = esptool_command(step.args)
        self.log.emit(f"\n> esptool {' '.join(step.args)}\n")
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("NO_COLOR", "1")
        env.insert("TERM", "dumb")
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.readyReadStandardOutput.connect(self._on_output)
        p.finished.connect(self._on_finished)
        p.errorOccurred.connect(self._on_error)
        self._proc = p
        self._buf = ""
        p.start(prog, args)

    def _on_output(self):
        if not self._proc:
            return
        data = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        data = ANSI_RE.sub("", data)
        self._output.append(data)
        self._buf += data
        # split on both \n and \r so in-place progress lines are seen
        parts = re.split(r"[\r\n]", self._buf)
        self._buf = parts.pop()
        for line in parts:
            self._handle_line(line)
        if self._buf:
            self._scan_progress(self._buf)

    def _handle_line(self, line: str):
        s = line.strip()
        if not s:
            return
        self._scan_progress(s)
        if PCT_RE.search(s) and ("Writing" in s or "Reading" in s or "Erasing" in s):
            return  # keep the log tidy: progress shows in the bar
        m = re.search(r"Chip (?:is|type):\s*(.+)", s)
        if m:
            self.chip_detected.emit(m.group(1).strip())
        if "error" in s.lower():
            self._last_error = s
        self.log.emit(s + "\n")

    def _scan_progress(self, s: str):
        if "Writing" in s or "Reading" in s or "Erasing" in s or "%" in s:
            m = None
            for m in PCT_RE.finditer(s):
                pass
            if m:
                try:
                    self.progress.emit(min(100, int(float(m.group(1)))))
                except ValueError:
                    pass

    def _on_error(self, err):
        if err == QProcess.FailedToStart:
            self.finished.emit(False, "Could not start the flashing engine.")

    def _on_finished(self, code, _status):
        if self._buf.strip():
            self._handle_line(self._buf)
            self._buf = ""
        if self._cancelled:
            self.finished.emit(False, "Cancelled by user")
            return
        if code != 0:
            msg = self._last_error or f"esptool exited with code {code}"
            self.finished.emit(False, friendly_error(msg, self.output))
            return
        self.progress.emit(100)
        self._next()


def friendly_error(msg: str, output: str) -> str:
    low = output.lower()
    if "failed to connect" in low or "no serial data received" in low or "wrong boot mode" in low:
        return ("Could not connect to the device. Make sure the right port is selected, try a lower "
                "baud rate, and put the device into download mode if needed.")
    if "could not open port" in low or "access is denied" in low or "permissionerror" in low:
        return ("The serial port is busy or unavailable. Close other programs that use it "
                "(Arduino IDE, serial monitors, other burners) and try again.")
    if "does not fit" in low or "exceeds" in low and "flash" in low:
        return "The image does not fit in the flash memory of this device."
    if "wrong chip" in low or "this chip is" in low and "not" in low:
        return "The connected chip does not match the selected chip type."
    return msg.replace("A fatal error occurred: ", "")


def write_steps(port: str, baud: int, chip: str, images: list[tuple[int, str]],
                erase: bool = False) -> list[Step]:
    # esptool 5 always verifies the written data with an MD5 check.
    base = ["--chip", chip or "auto", "--port", port, "--baud", str(baud)]
    write = [*base, "--before", "default-reset", "--after", "hard-reset", "write-flash", "-z"]
    if erase:
        write.append("--erase-all")
    for off, path in images:
        write += [hex(off), os.path.normpath(path)]
    title = "Erasing and writing firmware" if erase else "Writing firmware"
    return [Step(title, write)]


def erase_steps(port: str, baud: int, chip: str) -> list[Step]:
    return [Step("Erasing flash", ["--chip", chip or "auto", "--port", port, "--baud", str(baud),
                                   "erase-flash"])]


def info_steps(port: str, baud: int, chip: str) -> list[Step]:
    return [Step("Reading device info", ["--chip", chip or "auto", "--port", port, "--baud", str(baud),
                                         "flash-id"])]


def backup_steps(port: str, baud: int, chip: str, dest: str) -> list[Step]:
    return [Step("Backing up flash", ["--chip", chip or "auto", "--port", port, "--baud", str(baud),
                                      "read-flash", "0", "ALL", os.path.normpath(dest)])]
