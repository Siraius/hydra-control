import argparse
import os
from pathlib import Path
import sys

from . import __version__, actions, backup, storage
from .demo import DemoTransport
from .transport import connection_name
from .mouse import HYPERSHIFT, PLATE_2, PLATE_6, PLATE_12, TOP, Mouse, MouseError


def print_status(open_mouse):
    """Read-only report, useful for checking the connection and for bug reports."""
    try:
        s = open_mouse().read_state()
    except (MouseError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Naga V3 Pro via {connection_name(s.connection)}, firmware {s.firmware}, "
          f"battery {s.battery}%{' charging' if s.charging else ''}")
    plates = {None: "not reported", 0: "none attached"}
    print(f"side plate: {plates.get(s.plate, f'{s.plate} buttons')}")
    if s.macro_memory:
        print("macro memory: {} of {} bytes free".format(*s.macro_memory))
    else:
        print("macro memory: not reported")
    for name in ("dpi", "poll_rate", "sleep_minutes", "scroll", "lights"):
        print(f"{name}: {getattr(s, name)}")
    for group, buttons in (("12-plate", PLATE_12), ("6-plate", PLATE_6),
                           ("2-plate", PLATE_2), ("top", TOP)):
        for label, bid in buttons.items():
            for key, layer in ((bid, ""), (bid | HYPERSHIFT, " + Hypershift")):
                action = s.buttons.get(key)
                raw = action.hex(" ") if action else "-"
                print(f"{group} {label}{layer} [{bid:02x}]: {actions.describe(action)} ({raw})")
    return 0


def main():
    # Restart from the legacy launcher can still have the old PYTHONPATH.
    if Path(__file__).parent == storage.ROOT / "hydra_control" and Path(__file__).parent.is_symlink():
        os.environ["PYTHONPATH"] = str(storage.ROOT / "app")
        os.execv(sys.executable, [sys.executable, "-P", "-m", "hydra_control", *sys.argv[1:]])
    p = argparse.ArgumentParser(prog="hydra-control", description="Settings for the Razer Naga V3 Pro")
    p.add_argument("--tray", action="store_true", help="start in the tray when available")
    p.add_argument("--demo", action="store_true", help="use a simulated mouse")
    p.add_argument("--status", action="store_true",
                   help="print the current settings and exit; changes nothing")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args()
    open_mouse = (lambda: Mouse(DemoTransport())) if args.demo else Mouse.open
    if args.status:
        return print_status(open_mouse)
    try:
        from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    except ImportError:
        print("Qt for Python is missing. Install it with: sudo pacman -S pyside6", file=sys.stderr)
        return 1
    from . import theme, tray
    from .library import Library
    from .updater import Updater, update_folder
    from .window import MainWindow
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Hydra Control")
    app.setDesktopFileName("hydra-control")
    if not args.demo and tray.show_running():
        return 0  # it's already open or in the tray
    if not args.demo:
        storage.finish_upgrade()
    theme.apply(app)
    path = None if args.demo else backup.default_path()
    has_tray = QSystemTrayIcon.isSystemTrayAvailable()
    hidden = args.tray and has_tray
    window = MainWindow(open_mouse, path, Library(path and storage.CONFIG / "library.json"),
                        watch_devices=not args.demo, start_hidden=hidden)
    if not args.demo and (folder := update_folder()):
        window.use_updater(Updater(folder, storage.LOGS / "update.log", window))
    if not args.demo:
        window.server = tray.listen(window)
        window.auto.sync()
    if has_tray:
        window.tray = tray.create(window)
        window.tray.show()
        app.setQuitOnLastWindowClosed(False)
        # Logging out must not be held up by the window hiding instead of closing.
        app.commitDataRequest.connect(lambda _: setattr(window, "quitting", True))
    if not hidden:
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
