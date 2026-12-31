"""The settings window."""
import queue
from functools import partial

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
    QRadioButton, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from . import actions, backup
from .mouse import (
    DPI_MAX, DPI_MIN, EFFECTS, MAX_STAGES, PLATE_2, PLATE_6, PLATE_12, POLL_RATES,
    SCROLL_MODES, TOP, ZONES, Dpi, Light, MouseError)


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
                lost = self._mouse is None
                self.failed.emit(str(e), lost)
            except Exception as e:  # keep the thread alive and show the problem
                self.failed.emit(f"Unexpected error: {e!r}", False)
            if self._jobs.empty():
                self.idle.emit()
        self._drop()

    def _drop(self):
        if self._mouse:
            self._mouse.close()
        self._mouse = None


class KeyCapture(QPushButton):
    captured = Signal(list, str)

    def __init__(self):
        super().__init__("Press a key combination…")
        self.setCheckable(True)
        self.toggled.connect(self._toggled)

    def _toggled(self, on):
        self.setText("Listening… press the keys now" if on else "Press a key combination…")
        self.grabKeyboard() if on else self.releaseKeyboard()

    def event(self, e):
        # Tab and shortcuts would otherwise be swallowed before keyPressEvent.
        if self.isChecked() and e.type() in (e.Type.KeyPress, e.Type.ShortcutOverride):
            if e.type() == e.Type.KeyPress:
                self.keyPressEvent(e)
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if not self.isChecked():
            return super().keyPressEvent(e)
        # On X11 and Wayland the native scan code is the evdev code plus 8.
        name = actions.EVDEV_NAME.get(e.nativeScanCode() - 8)
        if name is None:
            return None  # a modifier on its own, or an unsupported key
        held = e.modifiers()
        flags = {"Ctrl": Qt.ControlModifier, "Shift": Qt.ShiftModifier,
                 "Alt": Qt.AltModifier, "Super": Qt.MetaModifier}
        self.setChecked(False)
        self.captured.emit([m for m, f in flags.items() if held & f], name)
        return None

    def hideEvent(self, e):
        self.setChecked(False)
        super().hideEvent(e)


class ButtonDialog(QDialog):
    def __init__(self, title, button_id, current, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.factory = actions.factory(button_id)
        self.key_radio = QRadioButton("Keyboard")
        self.mouse_radio = QRadioButton("Mouse")
        self.default_radio = QRadioButton("Factory default")
        self.default_radio.setEnabled(self.factory is not None)

        self.capture = KeyCapture()
        self.capture.captured.connect(self._set_key)
        self.mods = {m: QCheckBox(m) for m in actions.MODIFIERS}
        self.key = QComboBox()
        self.key.addItems(actions.KEY_USAGE)
        row = QHBoxLayout()
        for box in self.mods.values():
            row.addWidget(box)
        row.addWidget(self.key)
        self.key_area = QWidget()
        key_layout = QVBoxLayout(self.key_area)
        key_layout.addWidget(self.capture)
        key_layout.addLayout(row)
        self.mouse = QComboBox()
        self.mouse.addItems(actions.MOUSE_BUTTONS)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = box.button(QDialogButtonBox.Ok)
        self.ok.setText("Assign")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Currently: {actions.describe(current)}"))
        for w in (self.key_radio, self.key_area, self.mouse_radio, self.mouse,
                  self.default_radio, box):
            layout.addWidget(w)
        for r in (self.key_radio, self.mouse_radio, self.default_radio):
            r.toggled.connect(self._sync)
        if parsed := actions.parse_keyboard(current):
            self._set_key(*parsed)
        elif actions.describe(current) in actions.MOUSE_BUTTONS:
            self.mouse_radio.setChecked(True)
            self.mouse.setCurrentText(actions.describe(current))
        self._sync()

    def _set_key(self, modifiers, key):
        self.key_radio.setChecked(True)
        for m, box in self.mods.items():
            box.setChecked(m in modifiers)
        self.key.setCurrentText(key)

    def _sync(self):
        self.key_area.setEnabled(self.key_radio.isChecked())
        self.mouse.setEnabled(self.mouse_radio.isChecked())
        self.ok.setEnabled(any(r.isChecked() for r in (
            self.key_radio, self.mouse_radio, self.default_radio)))

    def action(self):
        if self.key_radio.isChecked():
            return actions.keyboard(self.key.currentText(),
                                    [m for m, b in self.mods.items() if b.isChecked()])
        if self.mouse_radio.isChecked():
            return actions.mouse_button(self.mouse.currentText())
        return self.factory


class ButtonsTab(QWidget):
    assign = Signal(int, bytes)
    restore = Signal()

    def __init__(self):
        super().__init__()
        self.widgets = {}
        self.current = {}
        layout = QHBoxLayout(self)
        side = QGroupBox("Side plate")
        side_layout = QVBoxLayout(side)
        self.plate = QComboBox()
        side_layout.addWidget(self.plate)
        pages = []
        for name, buttons, columns in (("12 buttons", PLATE_12, 3), ("6 buttons", PLATE_6, 3),
                                       ("2 buttons", PLATE_2, 2)):
            self.plate.addItem(name)
            page = QWidget()
            grid = QGridLayout(page)
            grid.setContentsMargins(0, 0, 0, 0)
            for i, (label, bid) in enumerate(buttons.items()):
                grid.addWidget(self._button(label, bid, name), i // columns, i % columns)
            side_layout.addWidget(page)
            pages.append(page)
        side_layout.addStretch()
        self.plate.currentIndexChanged.connect(
            lambda n: [p.setVisible(i == n) for i, p in enumerate(pages)])
        for p in pages[1:]:
            p.hide()
        top = QGroupBox("Wheel and top buttons")
        top_layout = QVBoxLayout(top)
        for label, bid in TOP.items():
            top_layout.addWidget(self._button(label, bid, "Top"))
        top_layout.addStretch()
        restore = QPushButton("Restore original mappings…")
        restore.clicked.connect(self.restore)
        top_layout.addWidget(restore)
        layout.addWidget(side, 3)
        layout.addWidget(top, 2)

    def _button(self, label, bid, group):
        b = QPushButton()
        b.setMinimumSize(120, 48)
        b.setProperty("label", label)
        b.clicked.connect(partial(self._edit, bid, f"{group}: {label}"))
        self.widgets[bid] = b
        return b

    def _edit(self, bid, title, _checked=False):
        d = ButtonDialog(title, bid, self.current[bid], self)
        if d.exec() and d.action() != self.current[bid]:
            self.assign.emit(bid, d.action())

    def show_state(self, buttons):
        self.current.update(buttons)
        for bid, w in self.widgets.items():
            text = actions.describe(self.current.get(bid)).replace("&", "&&")
            w.setText(f"{w.property('label')}\n→ {text}")
            w.setEnabled(bid in self.current)


class PointerTab(QWidget):
    apply_dpi = Signal(object)
    apply_poll = Signal(int)
    apply_sleep = Signal(int)

    def __init__(self):
        super().__init__()
        self.stages = []
        layout = QVBoxLayout(self)
        self.dpi_box = QGroupBox("DPI stages")
        grid = QGridLayout(self.dpi_box)
        self.count = QSpinBox(minimum=1, maximum=MAX_STAGES)
        self.count.valueChanged.connect(self._sync)
        grid.addWidget(QLabel("Number of stages"), 0, 0)
        grid.addWidget(self.count, 0, 1)
        self.group = QButtonGroup(self)
        self.rows = []
        for i in range(MAX_STAGES):
            radio = QRadioButton(f"Stage {i + 1}")
            spin = QSpinBox(minimum=DPI_MIN, maximum=DPI_MAX, singleStep=50, value=800 * (i + 1))
            spin.setSuffix(" DPI")
            self.group.addButton(radio, i)
            grid.addWidget(radio, i + 1, 0)
            grid.addWidget(spin, i + 1, 1)
            self.rows.append((radio, spin))
        b = QPushButton("Apply DPI")
        b.clicked.connect(self._emit_dpi)
        grid.addWidget(QLabel("The selected stage is the one in use."), 6, 0)
        grid.addWidget(b, 6, 1)
        layout.addWidget(self.dpi_box)
        other = QGroupBox("Polling and power")
        form = QFormLayout(other)
        self.poll = QComboBox()
        for hz in POLL_RATES:
            self.poll.addItem(f"{hz} Hz", hz)
        self.poll.activated.connect(lambda _: self.apply_poll.emit(self.poll.currentData()))
        self.sleep = QComboBox()
        for m in range(1, 16):
            self.sleep.addItem(f"{m} min", m)
        self.sleep.activated.connect(lambda _: self.apply_sleep.emit(self.sleep.currentData()))
        form.addRow("Polling rate", self.poll)
        form.addRow("Sleep after", self.sleep)
        layout.addWidget(other)
        layout.addStretch()

    def _sync(self):
        n = self.count.value()
        for i, (radio, spin) in enumerate(self.rows):
            radio.setEnabled(i < n)
            spin.setEnabled(i < n)
        if self.group.checkedId() >= n:
            self.rows[n - 1][0].setChecked(True)

    def _emit_dpi(self):
        stages = []
        for i in range(self.count.value()):
            x = self.rows[i][1].value()
            # Keep a separate Y value set elsewhere unless this stage was edited.
            same = i < len(self.stages) and self.stages[i][0] == x
            stages.append(self.stages[i] if same else (x, x))
        self.apply_dpi.emit(Dpi(stages, max(0, self.group.checkedId())))

    def show_dpi(self, dpi):
        self.dpi_box.setEnabled(dpi is not None)
        if dpi:
            self.stages = list(dpi.stages)
            for (_, spin), (x, _y) in zip(self.rows, dpi.stages):
                spin.setValue(x)
            self.rows[dpi.active][0].setChecked(True)
            self.count.setValue(len(dpi.stages))
            self._sync()

    def show_poll(self, hz):
        self.poll.setCurrentIndex(self.poll.findData(hz))

    def show_sleep(self, minutes):
        self.sleep.setEnabled(minutes is not None)
        self.sleep.setCurrentIndex(self.sleep.findData(minutes))


class ScrollTab(QWidget):
    apply = Signal(int, bool, bool)

    def __init__(self):
        super().__init__()
        form = QFormLayout(self)
        self.mode = QComboBox()
        for name, value in SCROLL_MODES.items():
            self.mode.addItem(name, value)
        self.accel = QCheckBox("Scroll faster the faster you spin")
        self.reel = QCheckBox("Switch between tactile and free spin automatically")
        b = QPushButton("Apply scroll settings")
        b.clicked.connect(lambda: self.apply.emit(
            self.mode.currentData(), self.accel.isChecked(), self.reel.isChecked()))
        form.addRow("Wheel feel", self.mode)
        form.addRow("Acceleration", self.accel)
        form.addRow("Smart Reel", self.reel)
        form.addRow("", b)

    def show_state(self, scroll):
        self.setEnabled(scroll is not None)
        if scroll:
            self.mode.setCurrentIndex(self.mode.findData(scroll["mode"]))
            self.accel.setChecked(scroll["acceleration"])
            self.reel.setChecked(scroll["smart_reel"])


class LightingTab(QWidget):
    apply = Signal(object)  # {zone: Light}; Signal(dict) can't carry integer keys

    def __init__(self):
        super().__init__()
        self.lights = {}
        self.color = (0, 255, 0)
        form = QFormLayout(self)
        self.zone = QComboBox()
        for name, value in ZONES.items():
            self.zone.addItem(name, value)
        self.zone.currentIndexChanged.connect(self._load)
        self.effect = QComboBox()
        for name, value in EFFECTS.items():
            self.effect.addItem(name, value)
        self.effect.currentIndexChanged.connect(self._sync)
        self.color_button = QPushButton()
        self.color_button.clicked.connect(self._pick)
        self.brightness = QSlider(Qt.Horizontal, minimum=0, maximum=100)
        self.percent = QLabel()
        self.brightness.valueChanged.connect(lambda v: self.percent.setText(f"{v}%"))
        level = QHBoxLayout()
        level.addWidget(self.brightness)
        level.addWidget(self.percent)
        self.one = QPushButton("Apply to this zone")
        self.all = QPushButton("Apply to all zones")
        self.one.clicked.connect(lambda: self._emit([self.zone.currentData()]))
        self.all.clicked.connect(lambda: self._emit(ZONES.values()))
        buttons = QHBoxLayout()
        buttons.addWidget(self.one)
        buttons.addWidget(self.all)
        form.addRow("Zone", self.zone)
        form.addRow("Effect", self.effect)
        form.addRow("Color", self.color_button)
        form.addRow("Brightness", level)
        form.addRow("", buttons)

    def _pick(self):
        c = QColorDialog.getColor(QColor(*self.color), self, "Lighting color")
        if c.isValid():
            self._set_color((c.red(), c.green(), c.blue()))

    def _set_color(self, rgb):
        self.color = tuple(rgb)
        c = QColor(*self.color)
        ink = "black" if c.lightness() > 120 else "white"
        self.color_button.setText(c.name().upper())
        self.color_button.setStyleSheet(f"background:{c.name()};color:{ink};padding:6px")

    def _sync(self):
        effect = self.effect.currentData()
        self.color_button.setVisible(effect in (1, 2))
        self.layout().labelForField(self.color_button).setVisible(effect in (1, 2))
        self.one.setEnabled(effect is not None)
        self.all.setEnabled(effect is not None)

    def _load(self):
        if light := self.lights.get(self.zone.currentData()):
            self.effect.setCurrentIndex(self.effect.findData(light.effect))
            self._set_color(light.color)
            self.brightness.setValue(round(light.brightness * 100 / 255))
        self._sync()

    def _emit(self, zones):
        light = Light(self.effect.currentData(), self.color,
                      round(self.brightness.value() * 255 / 100))
        self.apply.emit({z: light for z in zones})

    def show_state(self, lights):
        self.setEnabled(lights is not None)
        if lights:
            self.lights = lights
            self._load()


class MainWindow(QMainWindow):
    def __init__(self, open_mouse, backup_path=None):
        super().__init__()
        self.backup_path = backup_path  # None (demo mode) keeps no backup file
        self.connected = False
        self.setWindowTitle("Naga Tuner")
        self.resize(760, 560)
        self.info = QLabel("Looking for your mouse…")
        self.battery = QLabel()
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        header = QHBoxLayout()
        header.addWidget(self.info, 1)
        header.addWidget(self.battery)
        header.addWidget(self.refresh_button)
        self.buttons = ButtonsTab()
        self.pointer = PointerTab()
        self.scroll = ScrollTab()
        self.lighting = LightingTab()
        self.tabs = QTabWidget()
        for name, tab in (("Buttons", self.buttons), ("Pointer", self.pointer),
                          ("Scroll wheel", self.scroll), ("Lighting", self.lighting)):
            self.tabs.addTab(tab, name)
        self.tabs.setEnabled(False)
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.addLayout(header)
        layout.addWidget(self.tabs)
        self.setCentralWidget(center)
        self.statusBar()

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

    def _busy(self, busy):
        self.tabs.setEnabled(self.connected and not busy)
        self.refresh_button.setEnabled(not busy)

    def _done(self, callback, result):
        callback(result)

    def _idle(self):
        self._busy(False)

    def refresh(self):
        self._busy(True)
        self.worker.submit(lambda m: m.read_state(), self._show)

    def _tick(self):
        if not self.refresh_button.isEnabled():
            return
        self.ticks += 1
        if not self.connected:
            self.refresh()
        elif self.ticks % 12 == 0:
            self.worker.submit(lambda m: (m.battery(), m.charging()),
                               lambda r: self._show_battery(*r))

    def _show_battery(self, percent, charging):
        self.battery.setText(f"Battery {percent}%" + (" (charging)" if charging else ""))

    def _show(self, s):
        self.connected = True
        self.info.setText(f"Razer Naga V3 Pro · {s.connection} · firmware {s.firmware}")
        self._show_battery(s.battery, s.charging)
        self.buttons.show_state(s.buttons)
        self.pointer.show_dpi(s.dpi)
        self.pointer.show_poll(s.poll_rate)
        self.pointer.show_sleep(s.sleep_minutes)
        self.scroll.show_state(s.scroll)
        self.lighting.show_state(s.lights)
        self.statusBar().showMessage("Settings loaded", 4000)

    def _failed(self, message, lost):
        if lost or not self.connected:
            self.connected = False
            self.info.setText(message)
            self.battery.clear()
        else:
            self.statusBar().showMessage(message)

    def _write(self, job, show, message):
        def finished(result):
            show(result)
            self.statusBar().showMessage(message, 4000)
        self._busy(True)
        self.worker.submit(job, finished)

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
            QMessageBox.warning(self, "Naga Tuner", f"Could not read the backup: {e}")
            return
        changes = {b: a for b, a in saved.items() if self.buttons.current.get(b) not in (None, a)}
        if not changes:
            QMessageBox.information(self, "Naga Tuner", "The original mappings are already in place.")
            return
        if QMessageBox.question(
                self, "Naga Tuner", f"Restore {len(changes)} button(s) to how they were before "
                "Naga Tuner changed them?") == QMessageBox.Yes:
            self._write_buttons(changes, "Original mappings restored")

    def closeEvent(self, e):
        self.timer.stop()
        self.worker.stop()
        super().closeEvent(e)
