"""M5BurnerBuddy launcher.

``M5BurnerBuddy.exe --esptool <args>`` runs the bundled esptool (used internally
by the GUI to flash devices in a separate process).
"""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--esptool":
        from burnerbuddy.esptool_runner import run
        sys.exit(run(sys.argv[2:]))
    from burnerbuddy.app import main
    sys.exit(main())
