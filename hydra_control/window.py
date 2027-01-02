"""The main window and the thread that talks to the mouse."""
import os
import queue
import sys
import time
from dataclasses import replace

from PySide6.QtCore import (
    QFileSystemWatcher, QObject, QProcess, QSize, QSocketNotifier, Qt, QThread, QTimer, Signal)
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox,
    QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import actions, backup, library, macros, theme
from .auto_profiles import AutomaticProfiles
from .mouse import HYPERSHIFT, MouseAsleep, MouseError, parse_plate_event
from .transport import connection_name, device_snapshot, find_event_node
from .widgets import Battery, button, label


class Worker(QThread):
    """Runs every mouse command in order, off the interface thread."""
    done = Signal(object, object)   # callback, result
    failed = Signal(str, bool)      # message, connection lost
    idle = Signal()
    completed = Signal()

    def __init__(self, open_mouse):
        super().__init__()
        self._open = open_mouse
        self._jobs = queue.Queue()
        self.pending = 0
        self.completed.connect(self._completed)
        self._mouse = None

    def submit(self, job, callback, *, reopen=False):
        self.pending += 1
        self._jobs.put((job, callback, reopen))

    def _completed(self):
        # Count queued callbacks too. A late idle signal must never tear down
        # an editor while a second write is still waiting to update it.
        self.pending -= 1
        if not self.pending:
            self.idle.emit()

    def stop(self):
        self._jobs.put(None)
        self.wait()

    def run(self):
        while (item := self._jobs.get()) is not None:
            job, callback, reopen = item
            try:
                if reopen:
                    self._drop()
                if self._mouse is None:
                    self._mouse = self._open()
                self.done.emit(callback, job(self._mouse))
            except OSError as e:
                self._drop()
                self.failed.emit(f"Lost the connection to the mouse ({e.strerror or e}).", True)
            except MouseError as e:
                if reopen:
                    self._drop()
                self.failed.emit(str(e), self._mouse is None)
            except Exception as e:  # keep the thread alive and show the problem
                self.failed.emit(f"Unexpected error: {e!r}", False)
            del item, job, callback
            self.completed.emit()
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
    def __init__(self, open_mouse, backup_path=None, saved=None, *, watch_devices=False, start_hidden=False):
        super().__init__()
        self.library = saved or library.Library()
        self.state = None
        self.backup_path = backup_path  # None (demo mode) keeps no backup file
        self.connected = False
        self.pending_profile = None
        self.settings_stale = False
        self.busy = False
        self._restore_shown = []
        self.tray = self.server = None
        self.quitting = False
        self.setWindowTitle("Hydra Control")
        self.setMinimumSize(1100, 700)
        self.resize(1240, 780)

        self.auto = AutomaticProfiles(self)
        self._osd_request = None
        self.updater = None
        self.update_ready = False
        self.update_status = None
        self.last_error = ""
        self.pending_notice = ""
        self.pages = None
        self._release_pending = False
        self._last_page = 0
        if not start_hidden:
            self._build_ui()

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
        self.background_dpi = True
        self.battery_timer = QTimer(self, singleShot=True)
        self.battery_timer.timeout.connect(self._battery_timeout)
        self.battery_last = 0
        self.mouse_asleep = False
        self.checking_battery = False
        self.devices = None
        self.rescan = QTimer(self, singleShot=True)
        self.rescan.timeout.connect(self._check_devices)
        if watch_devices:
            # Watch /dev rather than sysfs, which does not reliably send inotify events.
            self.usb = QFileSystemWatcher(["/dev"], self)
            self.usb.directoryChanged.connect(self._device_event)
            self.devices = device_snapshot()
        # Often enough that a press of a DPI button shows up straight away.
        self.reading_dpi = False
        self.dpi_timer = QTimer(self, interval=1000)
        self.dpi_timer.timeout.connect(self._check_dpi)
        self.popup = QLabel(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                            Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.popup.setTextFormat(Qt.PlainText)
        self.popup.setAttribute(Qt.WA_ShowWithoutActivating)
        self.popup.setStyleSheet(f"background: {theme.PANEL}; color: {theme.TEXT}; "
                                 f"border-left: 4px solid {theme.ACCENT}; padding: 12px 22px; "
                                 "font-size: 22px; font-weight: bold;")
        self.popup_timer = QTimer(self, singleShot=True, interval=1500)
        self.popup_timer.timeout.connect(self.popup.hide)
        self.refresh()
        if self.library.problem:
            self._notify(self.library.problem, error=True)

    # Layout
    def _build_ui(self):
        from .macro_page import MacroPage
        from .pages import ButtonsPage, LightingPage, PointerPage, ScrollPage
        from .settings import Settings

        self.buttons = ButtonsPage(self.library)
        self.macros = MacroPage(self.library)
        self.pointer = PointerPage()
        self.scroll = ScrollPage()
        self.lighting = LightingPage()
        self.settings = Settings(self)
        self.settings.test_dpi.clicked.connect(lambda: self._show_dpi_popup(self.state.dpi, preview=True))
        self.pages = QStackedWidget()
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._top_bar())
        layout.addWidget(self._update_bar())
        self.body = QStackedWidget()
        self.body.addWidget(self._welcome())
        self.body.addWidget(self.pages)
        layout.addWidget(self.body, 1)
        self.setCentralWidget(center)
        self.toast = QLabel(center)
        self.toast.setObjectName("toast")
        self.toast.hide()
        self.toast_timer = QTimer(center, singleShot=True)
        self.toast_timer.timeout.connect(self.toast.hide)

        self.buttons.assign.connect(self._assign)
        self.buttons.restore.connect(self._restore)
        self.buttons.make_macro.connect(self._make_macro)
        self.macros.save.connect(self._save_macro)
        self.macros.delete.connect(self._delete_macro)
        self.buttons.show_library()
        self.pointer.apply_dpi.connect(lambda v: self._write(
            lambda m: (m.set_dpi(v), m.dpi())[1], self.pointer.show_dpi, "DPI saved", "dpi"))
        self.pointer.apply_poll.connect(lambda v: self._write(
            lambda m: (m.set_poll_rate(v), m.poll_rate())[1], self.pointer.show_poll,
            "Polling rate saved", "poll_rate"))
        self.pointer.apply_sleep.connect(lambda v: self._write(
            lambda m: (m.set_sleep_minutes(v), m.sleep_minutes())[1], self.pointer.show_sleep,
            "Sleep timer saved", "sleep_minutes"))
        self.scroll.apply.connect(lambda *v: self._write(
            lambda m: (m.set_scroll(*v), m.scroll())[1], self.scroll.show_state,
            "Scroll settings saved", "scroll"))
        self.lighting.apply.connect(lambda v: self._write(
            lambda m: ([m.set_light(z, l) for z, l in v.items()], m.lights())[1],
            self.lighting.show_state, "Lighting saved", "lights"))

        if self.updater:
            self._attach_updates()

    def has_drafts(self):
        if self.pages is None:
            return False
        m = self.macros
        return bool((self.state and (self.buttons.save.isEnabled() or self.pointer.apply.isEnabled()
                                     or self.lighting.save.isEnabled()))
                    or m.record.isChecked() or (m.macro and (
                        m.name.text().strip() != m.macro.name or m.draft() != m.macro.steps)))

    def _release_ui(self):
        if not self._release_pending or self.isVisible() or self.quitting or self.worker.pending:
            return
        self._release_pending = False
        if self.pages is None or self.has_drafts() or self.auto.editing:
            return
        self._last_page = self.pages.currentIndex()
        self._restore_shown.clear()
        self.settings.deleteLater()
        self.takeCentralWidget().deleteLater()
        # Keep the window shell, worker, state and tray. Release all Python
        # references to the widget tree, including the detached settings dialog.
        for name in ("settings", "buttons", "macros", "pointer", "scroll", "lighting", "pages",
                     "body", "nav", "profile", "info", "battery", "battery_icon", "settings_button",
                     "refresh_button", "retry", "welcome_title", "welcome_text", "update_bar",
                     "restart", "toast", "toast_timer"):
            setattr(self, name, None)
        # Let deferred widget deletions run before returning reusable heap pages.
        QTimer.singleShot(50, self, self._release_memory)

    def _release_memory(self):
        if self.pages is not None or self.quitting:
            return
        self.destroy()  # release the native window and its backing store
        import ctypes
        import gc
        gc.collect()
        trim = getattr(ctypes.CDLL(None), "malloc_trim", None)
        if trim is not None:  # glibc, once per close, never on a polling timer
            trim(ctypes.c_size_t(0))

    def _restore_ui(self):
        self._release_pending = False
        if self.pages is not None:
            return
        self._build_ui()
        self._render_connection()
        self._render_busy()
        self.set_switching(self.auto.switching)
        if self.state:
            self._render_state()
            self._render_battery()
        if self.last_error and not self.connected:
            self._show_disconnected()
        self.nav.findChildren(QPushButton)[self._last_page].click()
        if self.pending_notice:
            self._notify(self.pending_notice, error=True)
            self.pending_notice = ""

    def set_switching(self, switching):
        if self.pages is not None:
            self.pages.setEnabled(not switching)
            self.profile.setEnabled(not switching)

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
        row.addSpacing(22)
        self.nav = QWidget()
        nav = QHBoxLayout(self.nav)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(0)
        group = QButtonGroup(self.nav)
        for i, (name, page) in enumerate((("Buttons", self.buttons), ("Macros", self.macros),
                                          ("Pointer", self.pointer),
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
        self.profile = QPushButton()
        self.profile.setObjectName("profile")
        self.profile.setMenu(QMenu(self.profile))
        self.profile.menu().aboutToShow.connect(self._fill_profile_menu)
        self.info = label("", "muted")
        self.battery_icon = Battery()
        self.battery = label()
        self.refresh_button = button("Refresh", "quiet", self.refresh)
        self.refresh_button.setToolTip("Read the settings from the mouse again. "
                                       "Unsaved changes are dropped.")
        row.addWidget(self.profile)
        row.addSpacing(16)
        row.addWidget(self.info)
        row.addSpacing(12)
        row.addWidget(self.battery_icon)
        row.addSpacing(6)
        row.addWidget(self.battery)
        row.addSpacing(8)
        row.addWidget(self.refresh_button)
        self.settings_button = button("", "quiet", self._open_settings)
        self.settings_button.setIcon(QIcon(theme.GEAR))
        self.settings_button.setIconSize(QSize(22, 22))
        self.settings_button.setFixedSize(36, 36)
        self.settings_button.setStyleSheet("padding: 0;")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.setToolTip("Settings")
        row.addWidget(self.settings_button)
        return bar

    def _open_settings(self):
        self.settings.show_state(self.state if self.connected else None)
        self.settings.open()

    def _update_bar(self):
        self.update_bar = QFrame()
        self.update_bar.setObjectName("updatebar")
        row = QHBoxLayout(self.update_bar)
        row.setContentsMargins(24, 6, 16, 6)
        row.addWidget(label("A new version of Hydra Control is installed."))
        row.addStretch()
        self.restart = button("Restart to update", "update", self._restart)
        row.addWidget(self.restart)
        self.update_bar.hide()
        return self.update_bar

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
        if on:
            self.auto.schedule()
        self._sync_timers()
        if self.pages is not None:
            self._render_connection()

    def _render_connection(self):
        on = self.connected
        if self.state:
            self.info.setText(connection_name(self.state.connection))
            self.info.setToolTip(f"Naga V3 Pro, firmware {self.state.firmware}")
        self.body.setCurrentIndex(1 if on else 0)
        self.nav.setVisible(on)
        for w in (self.profile, self.info, self.battery, self.battery_icon, self.refresh_button):
            w.setVisible(on)

    def _notify(self, text, error=False):
        if self.pages is None:
            if error:
                self.pending_notice = text
            return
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
        if self.pages is not None:
            self._place_toast()

    # Updates
    def use_updater(self, updater):
        self.updater = updater
        updater.updated.connect(self._update_installed)
        updater.status.connect(self._update_status)
        updater.problem.connect(lambda text: self._notify(text, error=True))
        if self.pages is not None:
            self._attach_updates()

    def _update_installed(self):
        self.update_ready = True
        if self.pages is not None:
            self.update_bar.show()

    def _update_status(self, text, running):
        self.update_status = text, running

    def _attach_updates(self):
        self.settings.use_updater(self.updater)
        if self.update_ready:
            self.settings.installed()
            self.update_bar.show()
        elif self.update_status:
            self.settings.show_status(*self.update_status)

    def _restart(self):
        if self.macros.may_leave():
            self._shut_down()  # lets go of the mouse first
            if self.updater and self.updater.folder:
                launcher = self.updater.folder / "app/hydra-control"
                if launcher.is_file():
                    QProcess.startDetached(sys.executable, ["-I", str(launcher), *sys.argv[1:]])
                    return
            QProcess.startDetached(sys.executable, ["-P", "-m", "hydra_control", *sys.argv[1:]])

    # Tray
    def reveal(self):
        self._restore_ui()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def quit(self):
        if self.pages is None:
            self._shut_down()
            return
        if self.macros.apply.isEnabled():
            self.reveal()  # so the question about unsaved changes has its window
        if self.macros.may_leave():
            self._shut_down()

    def _shut_down(self):
        self.quitting = True
        if self.server:
            self.server.close()  # or a restarted copy would find this one and leave
        self.close()
        if self.tray:
            self.tray.hide()
            QApplication.quit()

    # Talking to the mouse
    def _submit(self, job, callback, *, reopen=False):
        self.busy = True
        self._render_busy()
        self.worker.submit(job, callback, reopen=reopen)

    def _idle(self):
        # A successful switch clears the preview in its completion callback.
        # If the worker failed mid-write, recover the actual settings once.
        if self.pending_profile is not None:
            self.pending_profile = None
            self.set_switching(False)
            self._show_profile()
            if self.connected and not self.quitting:
                self._submit(lambda m: m.read_state(), self._show)
                return
        self.busy = False
        self._render_busy()
        self._release_ui()

    def _render_busy(self):
        if self.pages is not None:
            self.refresh_button.setEnabled(not self.busy)
            self.retry.setEnabled(not self.busy)

    def _done(self, callback, result):
        callback(result)
        if self.settings is not None and self.settings.isVisible():
            self.settings.show_state(self.state if self.connected else None)

    def refresh(self, *, reopen=False):
        if not self.connected:
            self._set_connected(False)
        path = self.backup_path

        def job(m):
            state = m.read_state()
            # Nothing can be changed until this copy exists.
            return state, bool(path) and backup.save_settings(m, state, backup.settings_path(path))

        def finished(result):
            self._show(result[0])
            if result[1]:
                self._notify("Saved a copy of your mouse's settings")
        self._submit(job, finished, reopen=reopen)

    def set_background_dpi(self, enabled):
        self.background_dpi = enabled
        self._sync_timers()

    def showEvent(self, event):
        # Cancel any pending Plasma fallback when returning to the editor.
        self._osd_request = None
        self.popup_timer.stop()
        self.popup.hide()
        self._restore_ui()
        super().showEvent(event)
        self._sync_timers()
        if self.devices is not None and not self.busy:
            self._check_devices()
        if self.connected:
            self._check_battery()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_timers()

    def _sync_timers(self):
        if self.quitting:
            return
        visible = self.isVisible() and not self.isMinimized()
        if visible:
            self.timer.start()
        else:
            self.timer.stop()
        if self.connected and (visible or self.background_dpi):
            self.dpi_timer.start(1000)
        else:
            self.dpi_timer.stop()
        self._schedule_battery()

    def follow_dpi(self, dpi):
        if self.pages is not None:
            self.pointer.follow_dpi(dpi)

    def _dpi_changed(self, old, new):
        if not old or not new or old.stages[old.active] == new.stages[new.active]:
            return
        self._show_dpi_popup(new)

    def _show_dpi_popup(self, dpi, *, preview=False):
        x, y = dpi.stages[dpi.active]
        value = f"{x:,}" if x == y else f"{x:,} × {y:,}"
        self._show_mouse_popup(f"DPI {value}", preview=preview)

    def _show_mouse_popup(self, text, *, preview=False):
        if not preview and not self._out_of_sight():
            return
        if self.library.active:
            text += f" · {self.library.active}"
        platform = QApplication.platformName()
        if platform.startswith("wayland") or (
                platform == "xcb" and os.getenv("XDG_SESSION_TYPE") == "wayland"):
            if self._plasma_osd(text):
                return
        self._popup_fallback(text)

    def _plasma_osd(self, text):
        """Let Plasma draw over fullscreen windows without activating a Qt window."""
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
        except ImportError:
            return False
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return False
        message = QDBusMessage.createMethodCall(
            "org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText")
        message.setAutoStartService(False)
        message.setArguments(["input-mouse", text])
        request = QDBusPendingCallWatcher(bus.asyncCall(message, 600), self)
        self._osd_request = request

        def finished():
            request.deleteLater()
            if self._osd_request is request:
                self._osd_request = None
                if request.isError() and not self.quitting:
                    self._popup_fallback(text)

        if request.isFinished():
            finished()
        else:
            request.finished.connect(finished)
        return True

    def _popup_fallback(self, text):
        desktops = os.getenv("XDG_CURRENT_DESKTOP", "").lower().split(":")
        if (QApplication.platformName().startswith("wayland") and "kde" not in desktops
                and not os.getenv("KDE_FULL_SESSION") and self.tray and self.tray.supportsMessages()):
            self.tray.showMessage("Hydra Control", text, self.tray.NoIcon, 1500)
            return
        self.popup.setText(text)
        self.popup.adjustSize()
        screen = QApplication.screenAt(QCursor.pos()) or self.screen()
        area = screen.availableGeometry()
        self.popup.move(area.center().x() - self.popup.width() // 2,
                        area.bottom() - self.popup.height() - 64)
        self.popup.show()
        self.popup_timer.start()

    def _out_of_sight(self):
        # Wayland doesn't tell programs they're minimized, only that nothing shows.
        handle = self.windowHandle()
        return not self.isVisible() or self.isMinimized() or (bool(handle) and not handle.isExposed())

    def _device_event(self, _path):
        # Give udev time to grant access and coalesce the mouse's USB interfaces.
        if not self.quitting and (not self.rescan.isActive() or self.rescan.remainingTime() > 350):
            self.rescan.start(350)

    def _check_devices(self):
        """Rebind only on relevant USB changes, including while hidden in the tray."""
        if self.quitting or self.devices is None:
            return
        if self.busy:
            self.rescan.start(500)
            return
        nodes = device_snapshot()
        if self.connected and nodes == self.devices and nodes and nodes[0][0] == self.state.connection:
            return
        self.devices = nodes
        if not nodes and not self.connected:
            return
        self.watcher.stop()
        self.plate_events += 1
        if self.state is None:
            self.refresh(reopen=True)
            return

        # A cable swap should not replace unsaved edits with a full settings read.
        def status(m):
            return (m.transport.connection, m.firmware(), m.battery(), m.optional(m.charging),
                    m.optional(m.plate), m.optional(m.current_dpi))

        def switched(result):
            connection, firmware, battery, charging, plate, dpi = result
            # This lightweight probe preserves drafts but cannot confirm mappings.
            self.settings_stale = True
            self.state.connection, self.state.firmware = connection, firmware
            self._show_connection()
            self._show_battery(battery, charging)
            self._show_plate(plate, announce=False)
            if dpi is not None and dpi != self.state.dpi:
                self.state.dpi = dpi
                self.follow_dpi(dpi)
                self._show_profile()
            self._set_connected(True)
            if self.devices and connection != self.devices[0][0]:
                self.rescan.start(10000)

        self._submit(status, switched, reopen=True)

    def _tick(self):
        if self.busy or self._out_of_sight():
            return
        if self.devices is not None and not self.rescan.isActive():
            self._check_devices()
        elif self.devices is None and not self.connected:
            self.refresh(reopen=True)
        if not self.connected or self.busy:
            return
        self._check_plate()

    def _battery_delay(self):
        seconds = 300 if self._out_of_sight() and not self.state.charging else 60
        return round((self.battery_last + seconds - time.monotonic()) * 1000)

    def _schedule_battery(self):
        self.battery_timer.stop()
        if self.connected and not self.quitting and not self.checking_battery:
            self.battery_timer.start(max(0, self._battery_delay()))

    def _battery_timeout(self):
        if self.quitting or not self.connected:
            return
        # Wayland may stop exposing the window without sending a minimize event.
        if self._battery_delay() > 0:
            self._schedule_battery()
        elif self.mouse_asleep and self.dpi_timer.isActive() and (
                self.background_dpi or not self._out_of_sight()):
            return  # The next successful DPI read will resume the schedule.
        else:
            self._check_battery()

    def _check_battery(self):
        if self.quitting or not self.connected or self.checking_battery:
            return
        if self.busy:
            self.battery_timer.start(1000)
            return
        self.battery_timer.stop()
        self.checking_battery = True
        asleep = self.mouse_asleep

        def read(m):
            try:
                if asleep:
                    # With DPI monitoring off, probe only at the scheduled interval.
                    m.firmware(attempts=1)
                return m.battery(attempts=1), m.optional(m.charging)
            except MouseAsleep:
                return MouseAsleep
            except MouseError:
                return None

        def finished(result):
            self.checking_battery = False
            if result is None or result is MouseAsleep:
                self.mouse_asleep = result is MouseAsleep
                self.battery_last = time.monotonic()
                self.state.battery = self.state.charging = None
                self._render_battery()
                self._schedule_battery()
            else:
                self._show_battery(*result)
        self.worker.submit(read, finished)

    def _check_dpi(self):
        """Says nothing if the mouse is asleep."""
        if self.busy or self.reading_dpi or not self.connected:
            return
        background = self._out_of_sight()
        if background and not self.background_dpi:
            return
        self.reading_dpi = True
        cached = self.state.dpi

        def job(m):
            try:
                return m.poll_dpi(cached) if background else m.current_dpi()
            except MouseAsleep:
                return MouseAsleep
            except MouseError:
                return None

        def finished(dpi):
            self.reading_dpi = False
            woke = self.mouse_asleep and dpi is not MouseAsleep
            self.mouse_asleep = dpi is MouseAsleep
            if self.mouse_asleep:
                dpi = None
            self.dpi_timer.setInterval(10000 if dpi is None and self._out_of_sight() else 1000)
            if woke and self.connected:
                self.auto.schedule()
                if self.state.battery is None:
                    self._check_battery()
                else:
                    self._schedule_battery()
            if dpi is None or not self.connected or dpi == self.state.dpi:
                return
            old, self.state.dpi = self.state.dpi, dpi
            self.follow_dpi(dpi)
            self._show_profile()
            self._dpi_changed(old, dpi)
        self.worker.submit(job, finished)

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
        if self.settings is not None and self.settings.isVisible():
            self.settings.show_state(self.state)

    def _follow_plate(self, plate):
        self.buttons.show_plate(plate)
        if plate:
            self.lighting.stage.set_plate(plate)

    def _show_plate(self, plate, *, announce=True):
        previous = self.state.plate
        self.state.plate = plate
        if self.pages is not None and plate != self.buttons.attached:
            self._follow_plate(plate)
        if announce and plate is not None and plate != previous:
            self._show_mouse_popup(f"{plate}-button plate attached" if plate else "Side plate removed")

    def _show_connection(self):
        self.last_error = ""
        s = self.state
        self.watcher.stop()
        if path := find_event_node(s.connection):
            self.watcher.start(path)

    def _render_battery(self):
        percent, charging = self.state.battery, self.state.charging
        level = "—" if percent is None else f"{percent}%" + (" charging" if charging else "")
        text = f"Last battery reading: {self.state.battery_checked}"
        if self.state.battery is None:
            text = "Battery unavailable. " + text
        elif self.state.charging is None:
            text += " · Charging status unavailable"
        else:
            text += " · Charging" if self.state.charging else " · Not charging"
        if self.pages is not None:
            self.battery_icon.show_level(percent, bool(charging))
            self.battery.setText(level)
            self.battery.setToolTip(text)
            self.battery_icon.setToolTip(text)
        if self.tray and (self.connected or not self.last_error):
            self.tray.show_battery(self.state.battery, self.state.charging)
            link = connection_name(self.state.connection)
            self.tray.setToolTip(f"Hydra Control · {link} · {level}\n{text}")

    def _show_battery(self, percent, charging):
        if self.mouse_asleep:
            self.auto.schedule()
        self.battery_last = time.monotonic()
        self.mouse_asleep = False
        self.state.battery_checked = time.strftime("%H:%M:%S")
        self.state.battery, self.state.charging = percent, charging
        self._render_battery()
        self._schedule_battery()

    def _show(self, s, *, profile_only=False):
        if self.connected:
            self._dpi_changed(self.state.dpi, s.dpi)
        if profile_only:
            # Plate events and battery callbacks can arrive during a slow write.
            s.plate = self.state.plate
            s.battery, s.charging = self.state.battery, self.state.charging
            s.battery_checked = self.state.battery_checked
        self.settings_stale = False
        self.state = s
        self.library.on_mouse = {actions.macro_id(a) for a in s.buttons.values()} - {None}
        if not profile_only:
            self._show_connection()
            self._show_battery(s.battery, s.charging)
        if self.pages is not None:
            self._render_state()
        if profile_only:
            return
        self._set_connected(True)
        if self.devices and s.connection != self.devices[0][0]:
            self.rescan.start(10000)

    def _render_state(self):
        s = self.state
        self.buttons.show_state(s.buttons)
        self._follow_plate(s.plate)
        self.pointer.show_dpi(s.dpi)
        self.pointer.show_poll(s.poll_rate)
        self.pointer.show_sleep(s.sleep_minutes)
        self.scroll.show_state(s.scroll)
        self.lighting.show_state(s.lights)
        self.macros.show_memory(s.macro_memory)
        self._show_profile()
        self._remember()

    def _remember(self):
        """Note what the click-to-apply controls show while it matches the mouse."""
        scroll = self.scroll.shown
        poll, sleep = self.pointer.poll.value(), self.pointer.sleep.currentData()
        self._restore_shown = [lambda: self.scroll.show_state(scroll),
                               lambda: self.pointer.show_poll(poll),
                               lambda: self.pointer.show_sleep(sleep)]

    def _failed(self, message, lost):
        if self.auto.switching:
            self.auto.finish(message)
            if lost:
                self.auto.problem = ""
                self.auto.last = object()
            if not lost:
                self._submit(lambda m: m.read_state(), self._show)
        self.reading_dpi = False
        if lost or not self.connected:
            self.checking_battery = False
            if self.devices is not None and not self.quitting:
                self.rescan.start(1500 if self.connected else 10000)
            self.watcher.stop()
            self._set_connected(False)
            self.last_error = message
            if self.pages is not None:
                self._show_disconnected()
            if self.tray:
                self.tray.show_battery(None, None)
                self.tray.setToolTip("Hydra Control · Disconnected")
        else:
            self._notify(message, error=True)
            # Click-to-apply settings must not keep showing a choice that wasn't saved.
            for restore in self._restore_shown:
                restore()

    def _show_disconnected(self):
        self.settings.show_state(None)
        self.welcome_title.setText("Your mouse isn't connected")
        self.welcome_text.setText(self.last_error)

    def _write(self, job, show, message, field=None):
        def finished(result):
            if field == "dpi":
                self._dpi_changed(self.state.dpi, result)
            show(result)
            if field:
                setattr(self.state, field, result)
            self._show_profile()
            self._remember()
            self._notify(message)
        self._submit(job, finished)

    def _write_buttons(self, changes, message, macro=None):
        """Change mappings, first storing the macro they play, if any."""
        path = self.backup_path
        known = dict(self.buttons.current)

        def job(m):
            if path:
                backup.save_once(known, path)
            wanted = changes
            if macro:
                self._store_macro(m, macro)
                wanted = {k: a[:2] + macro.id.to_bytes(2, "big") + a[4:]
                          for k, a in changes.items()}
            for key, action in wanted.items():
                m.set_button(key, action)
            return {key: m.button(key) for key in wanted}, m.optional(m.macro_memory)

        def show(result):
            self.state.buttons.update(result[0])
            self.buttons.show_state(result[0])
            self.state.macro_memory = result[1]
            self.macros.show_memory(result[1])
        self._write(job, show, message)

    def _assign(self, key, action):
        changes = {key: action}
        if key < HYPERSHIFT:
            # The Hypershift key must stay one while it's held, and stop being one in both layers.
            above = self.buttons.current.get(key | HYPERSHIFT)
            if above and actions.is_hypershift(action) != actions.is_hypershift(above):
                changes[key | HYPERSHIFT] = action
        self._write_buttons(changes, "Button saved to the mouse",
                            self.library.macros.get(actions.macro_id(action)))

    # Macros
    def _save_library(self):
        try:
            self.library.save()
        except OSError as e:
            self._notify(f"Could not save on this computer: {e.strerror or e}", error=True)
            return False
        return True

    def _store_macro(self, mouse, macro):
        """Runs on the mouse thread; noted at once, even if a later step fails."""
        reserved = {m.id for m in self.library.macros.values() if m is not macro}
        library.store_macro(mouse, macro, reserved)
        self.worker.done.emit(self._macros_written, None)

    def _macros_written(self, _=None):
        try:
            self.library.written()
        except OSError as e:
            self._notify(f"Could not save on this computer: {e.strerror or e}", error=True)
        if self.pages is not None:
            self.buttons.show_library()
            self.macros.show_library()

    def _make_macro(self):
        self.nav.findChildren(QPushButton)[1].click()
        self.macros.new()

    def _save_macro(self, macro, name, steps):
        macro.name, macro.steps = name, steps
        data = macros.encode(steps)
        upload = macro.stored is not None and macro.stored != data.hex()
        if upload:
            macro.stored = ""  # until the mouse confirms the new version
        saved = self._save_library()
        self.buttons.show_library()
        self.macros.show_library()
        if not saved:
            return
        if not upload:
            self._notify("Macro saved")
            return

        self._write(lambda m: (self._store_macro(m, macro), m.optional(m.macro_memory))[1],
                    self.macros.show_memory, "Macro updated on the mouse", "macro_memory")

    def _delete_macro(self, macro):
        from .stage import button_name
        users = self.library.macro_users(macro.id, self.state.buttons, button_name)
        if users:
            QMessageBox.information(self, "Macro in use",
                                    f"{macro.name} is used by:\n\n" + "\n".join(users[:8]) +
                                    "\n\nChange those first, then delete it.")
            return
        if macro.steps and QMessageBox.question(
                self, "Delete macro", f"Delete {macro.name}?") != QMessageBox.Yes:
            return

        def finished(_=None):
            self.library.macros.pop(macro.id, None)
            self._save_library()
            self.buttons.show_library()
            self.macros.show_library()
        if macro.stored is None:
            finished()
            return
        macro_id = macro.id
        self._write(lambda m: m.macro_length(macro_id) and m.delete_macro(macro_id),
                    finished, "Macro deleted")

    # Profiles
    def _show_profile(self):
        if self.pages is None:
            return
        name = self.pending_profile or self.library.active
        text = "Profiles"
        if name:
            text = name if len(name) <= 16 else name[:15] + "…"
            if not self.pending_profile and not library.matches(self.library.profiles[name], self.state):
                text += " *"
        self.profile.setText(text)
        self.profile.setToolTip(f"{name}: the mouse has changes not saved in this profile"
                                if text.endswith(" *") else name or "Save your settings as a profile")

    def _fill_profile_menu(self):
        menu, lib = self.profile.menu(), self.library
        menu.clear()
        for name in lib.profiles:
            a = menu.addAction(name.replace("&", "&&"), lambda n=name: self._use_profile(n))
            a.setCheckable(True)
            a.setChecked(name == lib.active)
        if lib.profiles:
            menu.addSeparator()
        if lib.active:
            shown = lib.active.replace("&", "&&")
            a = menu.addAction(f"Save changes to {shown}", lambda: self._store_profile(lib.active))
            a.setEnabled(not library.matches(lib.profiles[lib.active], self.state))
        menu.addAction("Save as new profile…", self._new_profile)
        menu.addAction("Automatic profiles…", self.auto.configure)
        if self.auto.problem:
            menu.addAction("Retry automatic switching", self.auto.retry)
        if lib.active:
            menu.addAction(f"Rename {shown}…", self._rename_profile)
            menu.addAction(f"Delete {shown}…", self._delete_profile)
        if self.backup_path and backup.settings_path(self.backup_path).exists():
            menu.addSeparator()
            menu.addAction("Restore original settings…", self._restore_all)

    def _ask_name(self, title, text=""):
        name, ok = QInputDialog.getText(self, title, "Profile name:", text=text)
        name = name.strip()[:40]
        if not ok or not name or name == text:
            return None
        if name in self.library.profiles:
            self._notify(f"There is already a profile called {name}", error=True)
            return None
        return name

    def _store_profile(self, name):
        if name != self.library.active:
            self.auto.manual()
        self.library.profiles[name] = library.snapshot(self.state)
        self.library.active = name
        if self._save_library():
            self._notify(f"Profile {name} saved")
        self._show_profile()

    def _new_profile(self):
        if name := self._ask_name("New profile"):
            self._store_profile(name)

    def _rename_profile(self):
        lib = self.library
        if name := self._ask_name("Rename profile", lib.active):
            lib.profiles = {name if n == lib.active else n: p for n, p in lib.profiles.items()}
            if self.auto.last == lib.active:
                self.auto.last = name
            lib.relink(lib.active, name)
            lib.active = name
            self._save_library()
            self._show_profile()

    def _delete_profile(self):
        name = self.library.active
        if QMessageBox.question(self, "Delete profile", f"Delete {name}? The settings on your "
                                "mouse stay as they are.") == QMessageBox.Yes:
            del self.library.profiles[name]
            self.library.relink(name)
            self.auto.sync()
            self.library.active = None
            self._save_library()
            self._show_profile()

    def _use_profile(self, name, *, automatic=False, restore=False):
        profile = self.library.return_to["settings"] if restore else self.library.profiles[name]
        path = self.backup_path
        cached = self.state
        refresh_first = self.busy or self.settings_stale
        if not automatic:
            self.pending_profile = name
            self.set_switching(True)
            self._show_profile()
        needed = [m for i in library.profile_macros(profile)
                  if (m := self.library.macros.get(i)) and m.steps]

        def job(m):
            # A queued write can invalidate the cache. Otherwise only the DPI
            # button changes settings independently of the editor.
            state = cached
            if refresh_first:
                state = m.read_state()
            elif not automatic and "dpi" in profile:
                state = replace(cached, dpi=m.optional(m.current_dpi))
            if path:
                backup.save_once(state.buttons, path)
            for macro in needed:
                self._store_macro(m, macro)
            result = library.apply_profile(m, profile, state)
            if needed:
                result.macro_memory = m.optional(m.macro_memory)
            return result

        def finished(result):
            if not automatic:
                self.pending_profile = None
                self.set_switching(False)
                self.auto.manual()
            if restore:
                self.library.return_to = None
            self.library.active = name if name in self.library.profiles else None
            self._save_library()
            if automatic:
                self.auto.finish()
            self._show(result, profile_only=True)
            self._notify("Previous settings restored" if restore else f"Switched to {name}")
        self._notify("Restoring previous settings…" if restore else f"Switching to {name}…")
        self._submit(job, finished)

    def _restore_all(self):
        if QMessageBox.question(
                self, "Restore original settings", "Put the buttons, pointer, scroll wheel and "
                "lighting back to how they were when Hydra Control first connected? Your saved "
                "profiles and macros are kept.") != QMessageBox.Yes:
            return
        path = backup.settings_path(self.backup_path)

        def finished(_):
            self.auto.manual()
            self.library.active = None
            self._save_library()
            self._notify("Original settings restored")
        self._notify("Restoring your original settings…")
        self._submit(lambda m: backup.restore_settings(m, m.read_state(), path), finished)
        self._submit(lambda m: m.read_state(), self._show)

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
        if self.tray and self.tray.isVisible() and not self.quitting:
            e.ignore()
            self.hide()
            self._release_pending = True
            self._release_ui()
            return
        self.auto.stop()
        self.timer.stop()
        self.dpi_timer.stop()
        self.quitting = True
        self.rescan.stop()
        self.battery_timer.stop()
        self.popup.close()
        self.watcher.stop()
        self.worker.stop()
        super().closeEvent(e)
