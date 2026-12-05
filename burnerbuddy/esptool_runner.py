"""Runs esptool inside a child copy of the application.

The GUI starts ``StackForge.exe --esptool <args>`` so flashing happens in an
isolated process whose output can be streamed and which can be cancelled.
"""
from __future__ import annotations

import os
import sys


def _fix_stdio() -> None:
    # A windowed (no console) build starts with sys.stdout/stderr = None.
    # Reattach them to the pipe handles the parent process passed us.
    if sys.platform == "win32" and (sys.stdout is None or sys.stderr is None):
        import ctypes
        import msvcrt

        k32 = ctypes.windll.kernel32
        k32.GetStdHandle.restype = ctypes.c_void_p
        for std, attr in ((-11, "stdout"), (-12, "stderr")):
            if getattr(sys, attr) is not None:
                continue
            stream = None
            h = k32.GetStdHandle(std)
            if h not in (None, 0, ctypes.c_void_p(-1).value):
                try:
                    fd = msvcrt.open_osfhandle(h, os.O_WRONLY)
                    stream = open(fd, "w", encoding="utf-8", errors="replace", buffering=1)
                except OSError:
                    stream = None
            setattr(sys, attr, stream or open(os.devnull, "w"))
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(line_buffering=True, encoding="utf-8", errors="replace")
        except Exception:
            pass


def run(args: list[str]) -> int:
    _fix_stdio()
    import esptool

    sys.argv = ["esptool", *args]
    try:
        esptool._main()
        return 0
    except SystemExit as e:
        code = e.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1
    except Exception as e:  # pragma: no cover - last resort
        print(f"\nA fatal error occurred: {e}", flush=True)
        return 2
    finally:
        try:
            sys.stdout.flush()
        except Exception:
            pass
