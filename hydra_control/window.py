"""The main window and the thread that talks to the mouse."""
import os
import queue

from PySide6.QtCore import QObject, QSocketNotifier, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget)

from . import backup, theme
from .mouse import MouseError, parse_plate_event
from .pages import ButtonsPage, LightingPage, PointerPage, ScrollPage
from .transport import find_event_node
from .widgets import Battery, button, label


class Worker(QThread):
    """Runs every mouse command in order, off the interface thread."""
    done = Signal(object, object)   # callback, result
    failed = Signal(str, bool)      # message, connection lost
    idle = Signal()

    def __init__(self, open_mouse):
        super().__init__()
        self._open = open_mouse
        self._jobs = queue.Queue()
        self._mouse = None

    def submit(self, job, callback):
        self._jobs.put((job, callback))

    def stop(self):
        self._jobs.put(None)
        self.wait()

    def run(self):
        while (item := self._jobs.get()) is not None:
            job, callback = item
            try:
                if self._mouse is None:
                    self._mouse = self._open()
                self.done.emit(callback, job(self._mouse))
            except OSError as e:
                self._drop()
                self.failed.emit(f"Lost the connection to the mouse ({e.strerror or e}).", True)
            except MouseError as e:
                self.failed.emit(str(e), self._mouse is None)
            except Exception as e:  # keep the thread alive and show the problem
                self.failed.emit(f"Unexpected error: {e!r}", False)
            if self._jobs.empty():
                self.idle.emit()
        self._drop()

    def _drop(self):
        if self._mouse:
            self._mouse.close()
        self._mouse = None


class PlateWatcher(QObject):
    """Hears the mouse announce that its side plate was swapped."""
    swapped = Signal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self._fd = self._notifier = None

    def start(self, path):
        self.stop()
        try:
            self._fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError:
            return  # the regular check still notices swaps
        self._notifier = QSocketNotifier(self._fd, QSocketNotifier.Read, self)
        self._notifier.activated.connect(self._read)

    def stop(self):
        if self._notifier:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            os.close(self._fd)
        self._fd = self._notifier = None

    def _read(self, *_):
        while self._fd is not None:
            try:
                data = os.read(self._fd, 64)
            except BlockingIOError:
                return
            except OSError:
                data = b""
            if not data:  # unplugged
                self.stop()
                return
            plate = parse_plate_event(data)
            if plate is not None:
                self.swapped.emit(plate)


class MainWindow(QMainWindow):
    def __init__(self, open_mouse, backup_path=None):
        super().__init__()
        self.backup_path = backup_path  # None (demo mode) keeps no backup file
        self.connected = False
        self.busy = False
        self._restore_shown = []
        self.setWindowTitle("Hydra Control")
        self.setMinimumSize(1100, 700)
        self.resize(1240, 780)

        self.buttons = ButtonsPage()
        self.pointer = PointerPage()
        self.scroll = ScrollPage()
        self.lighting = LightingPage()
        self.pages = QStackedWidget()
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._top_bar())
        self.body = QStackedWidget()
        self.body.addWidget(self._welcome())
        self.body.addWidget(self.pages)
        layout.addWidget(self.body, 1)
        self.setCentralWidget(center)
        self.toast = QLabel(center)
        self.toast.setObjectName("toast")
        self.toast.hide()
        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(self.toast.hide)

        self.buttons.assign.connect(self._assign)
        self.buttons.restore.connect(self._restore)
        self.pointer.apply_dpi.connect(lambda v: self._write(
            lambda m: (m.set_dpi(v), m.dpi())[1], self.pointer.show_dpi, "DPI saved"))
        self.pointer.apply_poll.connect(lambda v: self._write(
            lambda m: (m.set_poll_rate(v), m.poll_rate())[1], self.pointer.show_poll,
            "Polling rate saved"))
        self.pointer.apply_sleep.connect(lambda v: self._write(
            lambda m: (m.set_sleep_minutes(v), m.sleep_minutes())[1], self.pointer.show_sleep,
            "Sleep timer saved"))
        self.scroll.apply.connect(lambda *v: self._write(
            lambda m: (m.set_scroll(*v), m.scroll())[1], self.scroll.show_state,
            "Scroll settings saved"))
        self.lighting.apply.connect(lambda v: self._write(
            lambda m: ([m.set_light(z, l) for z, l in v.items()], m.lights())[1],
            self.lighting.show_state, "Lighting saved"))

        self.plate_events = 0
        self.watcher = PlateWatcher(self)
        self.watcher.swapped.connect(self._plate_event)
        self.worker = Worker(open_mouse)
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        self.worker.idle.connect(self._idle)
        self.worker.start()
        self.timer = QTimer(self, interval=5000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.ticks = 0
        self.refresh()

    # Layout
    def _top_bar(self):
        bar = QFrame()
        bar.setObjectName("topbar")
        bar.setFixedHeight(64)
        row = QHBoxLayout(bar)
        row.setContentsMargins(20, 0, 16, 0)
        row.setSpacing(0)
        mark = QLabel()
        mark.setPixmap(QIcon(theme.ICON).pixmap(34, 34))
        row.addWidget(mark)
        row.addSpacing(10)
        row.addWidget(label("Hydra Control", "brand"))
        row.addSpacing(36)
        self.nav = QWidget()
        nav = QHBoxLayout(self.nav)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(0)
        group = QButtonGroup(self)
        for i, (name, page) in enumerate((("Buttons", self.buttons), ("Pointer", self.pointer),
                                          ("Scroll wheel", self.scroll),
                                          ("Lighting", self.lighting))):
            self.pages.addWidget(page)
            b = button(name, "nav", lambda n=i: self.pages.setCurrentIndex(n))
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
            group.addButton(b)
            nav.addWidget(b)
        row.addWidget(self.nav)
        row.addStretch()
        self.info = label("", "muted")
        self.battery_icon = Battery()
        self.battery = label()
        self.refresh_button = button("Refresh", "quiet", self.refresh)
        self.refresh_button.setToolTip("Read the settings from the mouse again. "
                                       "Unsaved changes are dropped.")
        row.addWidget(self.info)
        row.addSpacing(18)
        row.addWidget(self.battery_icon)
        row.addSpacing(6)
        row.addWidget(self.battery)
        row.addSpacing(8)
        row.addWidget(self.refresh_button)
        return bar

    def _welcome(self):
        page = QWidget()
        page.setObjectName("page")
        box = QVBoxLayout(page)
        box.setSpacing(12)
        mark = QLabel()
        mark.setPixmap(QIcon(theme.ICON).pixmap(96, 96))
        self.welcome_title = label("Looking for your mouse…", "title")
        self.welcome_text = label("", "muted", wrap=True)
        self.welcome_text.setFixedWidth(420)
        self.welcome_text.setAlignment(Qt.AlignCenter)
        self.retry = button("Try again", "primary", self.refresh)
        box.addStretch()
        for w in (mark, self.welcome_title, self.welcome_text, self.retry):
            box.addWidget(w, 0, Qt.AlignHCenter)
        box.addStretch()
        return page

    def _set_connected(self, on):
        self.connected = on
        self.body.setCurrentIndex(1 if on else 0)
        self.nav.setVisible(on)
        for w in (self.info, self.battery, self.battery_icon, self.refresh_button):
            w.setVisible(on)

    def _notify(self, text, error=False):
        self.toast.setProperty("error", error)
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.setText(text)
        self.toast.adjustSize()
        self._place_toast()
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start(8000 if error else 2500)

    def _place_toast(self):
        c = self.centralWidget()
        self.toast.move((c.width() - self.toast.width()) // 2,
                        c.height() - self.toast.height() - 24)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_toast()

    # Talking to the mouse
    def _submit(self, job, callback):
        self.busy = True
        self.refresh_button.setEnabled(False)
        self.retry.setEnabled(False)
        self.worker.submit(job, callback)

    def _idle(self):
        self.busy = False
        self.refresh_button.setEnabled(True)
        self.retry.setEnabled(True)

    def _done(self, callback, result):
        callback(result)

    def refresh(self):
        if not self.connected:
            self._set_connected(False)
        self._submit(lambda m: m.read_state(), self._show)

    def _tick(self):
        if self.busy:
            return
        self.ticks += 1
        if not self.connected:
            self.refresh()
            return
        self._check_plate()
        if self.ticks % 12 == 0:
            self._submit(lambda m: (m.battery(), m.charging()), lambda r: self._show_battery(*r))

    def _check_plate(self):
        """Backup for a missed swap announcement; says nothing if the mouse is asleep."""
        seen = self.plate_events

        def job(m):
            try:
                return m.plate()
            except MouseError:
                return None

        def finished(plate):
            if plate is not None and seen == self.plate_events:
                self._show_plate(plate)
        self.worker.submit(job, finished)

    def _plate_event(self, plate):
        self.plate_events += 1
        self._show_plate(plate)

    def _follow_plate(self, plate):
        self.buttons.show_plate(plate)
        if plate:
            self.lighting.stage.set_plate(plate)

    def _show_plate(self, plate):
        if plate != self.buttons.attached:
            self._follow_plate(plate)
            self._notify(f"{plate}-button plate attached" if plate else "Side plate removed")

    def _show_battery(self, percent, charging):
        self.battery_icon.show_level(percent, charging)
        self.battery.setText(f"{percent}%" + (" charging" if charging else ""))

    def _show(self, s):
        self.info.setText(f"Naga V3 Pro · {s.connection}")
        self.info.setToolTip(f"Firmware {s.firmware}")
        self._show_battery(s.battery, s.charging)
        self.buttons.show_state(s.buttons)
        self._follow_plate(s.plate)
        if path := find_event_node(s.connection):
            self.watcher.start(path)
        self.pointer.show_dpi(s.dpi)
        self.pointer.show_poll(s.poll_rate)
        self.pointer.show_sleep(s.sleep_minutes)
        self.scroll.show_state(s.scroll)
        self.lighting.show_state(s.lights)
        self._remember()
        self._set_connected(True)

    def _remember(self):
        """Note what the click-to-apply controls show while it matches the mouse."""
        scroll = self.scroll.shown
        poll, sleep = self.pointer.poll.value(), self.pointer.sleep.currentData()
        self._restore_shown = [lambda: self.scroll.show_state(scroll),
                               lambda: self.pointer.show_poll(poll),
                               lambda: self.pointer.show_sleep(sleep)]

    def _failed(self, message, lost):
        if lost or not self.connected:
            self.watcher.stop()
            self._set_connected(False)
            self.welcome_title.setText("Your mouse isn't connected")
            self.welcome_text.setText(message)
        else:
            self._notify(message, error=True)
            # Click-to-apply settings must not keep showing a choice that wasn't saved.
            for restore in self._restore_shown:
                restore()

    def _write(self, job, show, message):
        def finished(result):
            show(result)
            self._remember()
            self._notify(message)
        self._submit(job, finished)

    def _write_buttons(self, changes, message):
        path = self.backup_path
        known = dict(self.buttons.current)

        def job(m):
            if path:
                backup.save_once(known, path)
            for bid, action in changes.items():
                m.set_button(bid, action)
            return {bid: m.button(bid) for bid in changes}
        self._write(job, self.buttons.show_state, message)

    def _assign(self, bid, action):
        self._write_buttons({bid: action}, "Button saved to the mouse")

    def _restore(self):
        try:
            saved = backup.load(self.backup_path) if self.backup_path else {}
        except (OSError, ValueError) as e:
            self._notify(f"Could not read the backup: {e}", error=True)
            return
        changes = {b: a for b, a in saved.items() if self.buttons.current.get(b) not in (None, a)}
        if not changes:
            self._notify("The original mappings are already in place")
            return
        if QMessageBox.question(
                self, "Restore original mappings", f"Put {len(changes)} button(s) back to how "
                "they were before Hydra Control changed them?") == QMessageBox.Yes:
            self._write_buttons(changes, "Original mappings restored")

    def closeEvent(self, e):
        self.timer.stop()
        self.watcher.stop()
        self.worker.stop()
        super().closeEvent(e)
