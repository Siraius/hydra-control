"""Small reusable controls."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QHBoxLayout, QLabel, QPushButton, QSpinBox, QWidget)

from . import actions, macros, theme
from .mouse import DPI_MAX, DPI_MIN


def label(text="", name="", wrap=False):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, name="", on_click=None):
    w = QPushButton(text)
    w.setObjectName(name)
    w.setCursor(Qt.PointingHandCursor)
    if on_click:
        w.clicked.connect(lambda _checked=False: on_click())
    return w


def spin(low, high, value, suffix=""):
    w = QSpinBox()
    w.setRange(low, high)
    w.setValue(value)
    w.setSuffix(suffix)
    w.setButtonSymbols(QSpinBox.NoButtons)
    return w


class Segmented(QWidget):
    """A row of choices, one active. `chosen` fires only for user clicks."""
    chosen = Signal(object)

    def __init__(self, options):
        super().__init__()
        self.setObjectName("segments")
        self.setAttribute(Qt.WA_StyledBackground)
        self.group = QButtonGroup(self)
        self.buttons = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        for text, value in options.items():
            b = button(text, "segment", lambda v=value: self.chosen.emit(v))
            b.setCheckable(True)
            self.group.addButton(b)
            self.buttons[value] = b
            row.addWidget(b, 1)

    def value(self):
        return next((v for v, b in self.buttons.items() if b.isChecked()), None)

    def set_value(self, value):
        self.group.setExclusive(False)
        for v, b in self.buttons.items():
            b.setChecked(v == value)
        self.group.setExclusive(True)


class Switch(QAbstractButton):
    def __init__(self, name):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)

    def sizeHint(self):
        return QSize(46, 26)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(1, 1, 44, 24)
        p.setPen(QPen(QColor(theme.TEXT if self.hasFocus() else
                             theme.ACCENT if on else theme.FAINT), 1))
        p.setBrush(QColor(theme.ACCENT if on else theme.RAISED))
        p.drawRoundedRect(r, 12, 12)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ON_ACCENT if on else theme.MUTED))
        p.drawEllipse(QPointF(33 if on else 13, 13), 8, 8)


class Battery(QWidget):
    def __init__(self):
        super().__init__()
        self.percent, self.charging = None, False
        self.setFixedSize(34, 18)

    def show_level(self, percent, charging):
        self.percent, self.charging = percent, charging
        self.update()

    def paintEvent(self, _):
        if self.percent is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.MUTED), 1.4))
        p.drawRoundedRect(QRectF(1, 2, 28, 14), 4, 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.MUTED))
        p.drawRoundedRect(QRectF(30.5, 6.5, 2.5, 5), 1, 1)
        low = self.percent <= 20 and not self.charging
        p.setBrush(QColor(theme.WARN if low else theme.GOOD))
        p.drawRoundedRect(QRectF(3.5, 4.5, max(2, 23 * self.percent / 100), 9), 2, 2)


class KeyCapture(QPushButton):
    captured = Signal(list, str)
    active_text = "Press the keys now…"

    def __init__(self):
        super().__init__()
        self.setObjectName("capture")
        self.setCheckable(True)
        self.idle_text = ""
        self.toggled.connect(self._toggled)

    def show_keys(self, text):
        self.idle_text = text
        if not self.isChecked():
            self.setText(text)

    def _toggled(self, on):
        self.setText(self.active_text if on else self.idle_text)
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
            super().keyPressEvent(e)
            return
        # On X11 and Wayland the native scan code is the evdev code plus 8.
        name = actions.EVDEV_NAME.get(e.nativeScanCode() - 8)
        if name is None:
            return  # a modifier on its own, or an unsupported key
        flags = {"Ctrl": Qt.ControlModifier, "Shift": Qt.ShiftModifier,
                 "Alt": Qt.AltModifier, "Super": Qt.MetaModifier}
        self.setChecked(False)
        self.captured.emit([m for m, f in flags.items() if e.modifiers() & f], name)

    def focusOutEvent(self, e):
        self.setChecked(False)
        super().focusOutEvent(e)

    def hideEvent(self, e):
        self.setChecked(False)
        super().hideEvent(e)


class Recorder(KeyCapture):
    """Reports every key press and release, with the waits between them."""
    step = Signal(tuple)
    active_text = "Recording… click to stop"

    def __init__(self):
        super().__init__()
        self.timing = False
        self._held, self._last = [], None
        self.show_keys("Click to record keys")

    def _toggled(self, on):
        super()._toggled(on)
        if not on:
            for usage in reversed(self._held):
                self.step.emit(("key", usage, False))
        self._held, self._last = [], None

    def _key(self, e, pressed):
        usage = macros.usage_for_evdev(e.nativeScanCode() - 8)
        if usage is None or e.isAutoRepeat() or (usage in self._held) == pressed:
            return
        now = time.monotonic()
        if self._last is not None:
            gap = round((now - self._last) * 1000) if self.timing else macros.TAP_WAIT
            self.step.emit(("wait", min(macros.MAX_WAIT, max(1, gap))))
        self._last = now
        self._held.append(usage) if pressed else self._held.remove(usage)
        self.step.emit(("key", usage, pressed))

    def keyPressEvent(self, e):
        self._key(e, True) if self.isChecked() else super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        self._key(e, False) if self.isChecked() else super().keyReleaseEvent(e)


class DpiTrack(QWidget):
    """Every stage on one logarithmic scale; drag a marker to change it."""
    moved = Signal(int, int)  # stage index, new DPI
    TICKS = (100, 200, 400, 800, 1600, 3200, 6400, 12800, 25600, 50000)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(112)
        self.setMouseTracking(True)
        self.values, self.active, self.drag = [], 0, None

    def show_values(self, values, active):
        self.values, self.active = list(values), active
        self.update()

    def _x(self, dpi):
        span = math.log(DPI_MAX / DPI_MIN)
        return 26 + (self.width() - 52) * math.log(dpi / DPI_MIN) / span

    def dpi_at(self, x):
        part = min(1, max(0, (x - 26) / (self.width() - 52)))
        raw = DPI_MIN * (DPI_MAX / DPI_MIN) ** part
        step = 50 if raw < 5000 else 100 if raw < 20000 else 500
        return min(DPI_MAX, max(DPI_MIN, round(raw / step) * step))

    def _hit(self, x):
        near = sorted((abs(self._x(v) - x), i != self.active, i) for i, v in enumerate(self.values))
        return near[0][2] if near and near[0][0] < 22 else None

    def mousePressEvent(self, e):
        self.drag = self._hit(e.position().x())

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self.drag is not None:
            self.moved.emit(self.drag, self.dpi_at(x))
        self.setCursor(Qt.ArrowCursor if self.drag is None and self._hit(x) is None
                       else Qt.SizeHorCursor)

    def mouseReleaseEvent(self, _):
        self.drag = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = 48
        p.setPen(QPen(QColor(theme.HOVER), 6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(26, y), QPointF(self.width() - 26, y))
        if not self.values:
            return
        p.setPen(QPen(QColor(theme.ACCENT), 6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(26, y), QPointF(self._x(self.values[self.active]), y))
        p.setFont(theme.font(11))
        for t in self.TICKS:
            x = self._x(t)
            p.setPen(QPen(QColor(theme.FAINT), 1))
            p.drawLine(QPointF(x, y + 21), QPointF(x, y + 27))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x - 30, y + 30, 60, 18), Qt.AlignCenter, f"{t:,}")
        order = [i for i in range(len(self.values)) if i != self.active] + [self.active]
        for i in order:
            c = QPointF(self._x(self.values[i]), y)
            on = i == self.active
            p.setPen(QPen(QColor(theme.BG), 3))
            p.setBrush(QColor(theme.ACCENT if on else theme.TEXT))
            p.drawEllipse(c, 15, 15)
            p.setPen(QColor(theme.ON_ACCENT if on else theme.BG))
            p.setFont(theme.font(13, theme.QFont.Bold))
            p.drawText(QRectF(c.x() - 15, y - 15, 30, 30), Qt.AlignCenter, str(i + 1))


class WheelFeel(QAbstractButton):
    """A choice card that draws how the wheel feels as it turns."""

    def __init__(self, title, text, kind):
        super().__init__()
        self.title, self.text_, self.kind = title, text, kind
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setMinimumSize(210, 190)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, hot = self.isChecked(), self.underMouse() or self.hasFocus()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(theme.ACCENT if on else theme.FAINT if hot else theme.LINE),
                      2 if on else 1))
        p.setBrush(QColor(theme.RAISED if on or hot else theme.PANEL))
        p.drawRoundedRect(r, 14, 14)
        left, right, base = 22, self.width() - 22, 74
        height, period = {0: (30, 38), 1: (0, 38), 2: (15, 15)}[self.kind]
        path = QPainterPath(QPointF(left, base))
        x = left
        while x < right:
            phase = ((x - left) % period) / period
            path.lineTo(x, base - height * abs(math.sin(math.pi * phase)) ** 0.8)
            x += 0.5
        p.setPen(QPen(QColor(theme.ACCENT if on else theme.MUTED), 2.5, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setPen(QColor(theme.TEXT))
        p.setFont(theme.font(15, theme.QFont.DemiBold))
        p.drawText(QRectF(22, 100, r.width() - 40, 24), Qt.AlignVCenter, self.title)
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.font(13))
        p.drawText(QRectF(22, 126, r.width() - 40, 54), Qt.TextWordWrap, self.text_)
