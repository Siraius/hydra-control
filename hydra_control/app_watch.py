"""Opt-in Plasma 6 window events. No titles, command lines or desktop polling."""
import json
import os
from pathlib import Path
import secrets
import tempfile

from PySide6.QtCore import QObject, QSocketNotifier, QTimer, Signal, Slot

# KWin owns focus information on Wayland. Only pass identifiers, never captions.
SCRIPT = """
function describe(w) {
    if (!w || !w.normalWindow) return null;
    return [w.pid, String(w.desktopFileName || ""), String(w.resourceClass || ""),
            String(w.resourceName || "")];
}
function report(removed) {
    const windows = [];
    for (const w of workspace.windowList()) {
        if (w !== removed && w.normalWindow) windows.push(describe(w));
    }
    const active = workspace.activeWindow === removed ? null : describe(workspace.activeWindow);
    callDBus(SERVICE, PATH, "org.hydracontrol.Windows", "Changed", JSON.stringify([active, windows]));
}
function refresh() { report(null); }
function observe(w) {
    // Some games publish their app ID only after showing the first window.
    if (w.desktopFileNameChanged) w.desktopFileNameChanged.connect(refresh);
    if (w.windowClassChanged) w.windowClassChanged.connect(refresh);
}
for (const w of workspace.windowList()) observe(w);
workspace.windowActivated.connect(refresh);
workspace.windowAdded.connect(function(w) { observe(w); refresh(); });
workspace.windowRemoved.connect(report);
report(null);
"""


def identifiers(window):
    if not window:
        return set()
    pid, *names = window
    if pid == os.getpid():
        return set()
    if isinstance(pid, int) and pid > 0:
        try:
            names.append(Path(f"/proc/{pid}/exe").readlink().name)
        except OSError:
            pass
    return {name.strip().removesuffix(".desktop") for name in names
            if isinstance(name, str) and name.strip() and name not in ("python", "python3")
            and not name.startswith("python3.")}


class WindowWatch(QObject):
    changed = Signal()
    error = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.focused, self.opened = set(), set()
        self.bus = self.owner = None
        self.ready = False
        self.processes = {}
        self.keep = set()
        self.windows = []
        self.path = "/HydraControl/Windows" + secrets.token_hex(12)
        self.plugin = "hydra-control-auto-profiles"
        self.timeout = QTimer(self, singleShot=True, interval=3000)
        self.timeout.timeout.connect(self._unavailable)

    def _call(self, path, interface, method, *args):
        from PySide6.QtDBus import QDBusMessage
        msg = QDBusMessage.createMethodCall("org.kde.KWin", path, interface, method)
        msg.setAutoStartService(False)
        msg.setArguments(list(args))
        return self.bus.call(msg, timeout=1500)

    def start(self):
        if self.bus is not None:
            return
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusServiceWatcher
        except ImportError:
            self._unavailable()
            return
        self.bus = QDBusConnection.sessionBus()
        if not self.bus.isConnected() or not self.bus.registerObject(
                self.path, "org.hydracontrol.Windows", self, QDBusConnection.ExportAllSlots):
            self.bus = None
            self._unavailable()
            return
        self.owner = QDBusServiceWatcher("org.kde.KWin", self.bus,
                                         QDBusServiceWatcher.WatchForOwnerChange, self)
        self.owner.serviceOwnerChanged.connect(self._owner_changed)
        self._load()

    def _owner_changed(self, _name, _previous, current):
        if not self.bus:
            return
        if current:
            QTimer.singleShot(500, self, self._load)
        else:
            self._unavailable()

    def _load(self):
        if not self.bus:
            return
        from PySide6.QtDBus import QDBusMessage
        interface = "org.kde.kwin.Scripting"
        source = SCRIPT.replace("SERVICE", json.dumps(self.bus.baseService()))
        source = source.replace("PATH", json.dumps(self.path))
        # Remove any leftover script after a crash. KWin reads the file during run().
        self._call("/Scripting", interface, "unloadScript", self.plugin)
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".js") as script:
                script.write(source)
                script.flush()
                result = self._call("/Scripting", interface, "loadScript", script.name, self.plugin)
                args = result.arguments()
                if not args or not isinstance(args[0], int) or args[0] < 0:
                    self._unavailable()
                    return
                self.timeout.start()
                result = self._call(f"/Scripting/Script{args[0]}", "org.kde.kwin.Script", "run")
                if result.type() == QDBusMessage.ErrorMessage:
                    self._unavailable()
        except OSError:
            self._unavailable()

    def _unavailable(self):
        self.timeout.stop()
        self.ready = False
        self.error.emit("Window detection unavailable. Start KDE Plasma 6 and retry.")

    @Slot(str)
    def Changed(self, payload):
        if self.bus is None:
            return
        try:
            active, windows = json.loads(payload)
            focused = identifiers(active)
            current = [(w[0], identifiers(w)) for w in windows if w]
        except (TypeError, ValueError, IndexError, KeyError):
            return
        self.timeout.stop()
        self.ready = True
        self.focused = focused
        self.opened = set().union(*(names for _, names in current))
        self.windows = current
        self._track()
        self.changed.emit()

    def set_running_rules(self, keep):
        self.keep = keep
        for pid, (_, _, names) in list(self.processes.items()):
            names.intersection_update(keep)
            if not names:
                self._finished(pid)
        self._track()

    def _track(self):
        for pid, names in self.windows:
            matched = self.keep.intersection(n.casefold() for n in names)
            if matched and isinstance(pid, int) and pid > 0 and pid != os.getpid():
                self._follow(pid, matched)

    def _follow(self, pid, names):
        # A minimized or tray-only app can outlive its last visible window.
        if pid in self.processes:
            self.processes[pid][2].update(names)
            return
        try:
            fd = os.pidfd_open(pid)
        except (AttributeError, OSError, OverflowError):
            return
        watch = QSocketNotifier(fd, QSocketNotifier.Read, self)
        self.processes[pid] = (fd, watch, names)
        watch.activated.connect(lambda *_: self._finished(pid))

    def _finished(self, pid):
        if pid in self.processes:
            fd, watch, _ = self.processes.pop(pid)
            watch.setEnabled(False)
            watch.deleteLater()
            os.close(fd)
            self.changed.emit()

    def running(self):
        return self.opened.union(*(names for _, _, names in self.processes.values()))

    def stop(self):
        self.timeout.stop()
        if self.bus:
            self.bus.unregisterObject(self.path)
            self._call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", self.plugin)
            self.owner.deleteLater()
            self.owner = self.bus = None
        self.ready = False
        self.windows.clear()
        self.opened.clear()
        self.focused.clear()
        for pid in list(self.processes):
            self._finished(pid)
