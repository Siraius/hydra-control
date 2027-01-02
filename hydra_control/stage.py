"""The mouse, drawn from the side and from above, with parts you can click."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRegion)
from PySide6.QtWidgets import QToolTip, QWidget

from . import actions, theme

W, H = 900, 470
SIDE, LOGO, WHEEL = 0x05, 0x04, 0x01  # lighting zones
TX, TY = 500, 34  # origin of the top view


def _rounded(x, y, w, h, r):
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _side_body():
    p = QPainterPath(QPointF(14, 282))
    p.cubicTo(52, 222, 128, 118, 268, 100)
    p.cubicTo(404, 86, 476, 176, 480, 296)
    p.cubicTo(482, 350, 470, 372, 440, 374)
    p.lineTo(70, 374)
    p.cubicTo(36, 372, 20, 330, 14, 282)
    return p


def _top_body():
    p = QPainterPath(QPointF(TX + 17, TY + 40))
    p.cubicTo(TX + 34, TY + 14, TX + 66, TY + 10, TX + 90, TY)
    p.lineTo(TX + 126, TY)
    p.cubicTo(TX + 150, TY + 10, TX + 178, TY + 14, TX + 194, TY + 34)
    p.cubicTo(TX + 200, TY + 92, TX + 204, TY + 98, TX + 224, TY + 128)
    p.cubicTo(TX + 234, TY + 210, TX + 212, TY + 300, TX + 176, TY + 352)
    p.cubicTo(TX + 142, TY + 398, TX + 72, TY + 398, TX + 40, TY + 352)
    p.cubicTo(TX + 10, TY + 306, TX - 4, TY + 200, TX + 10, TY + 118)
    p.cubicTo(TX + 14, TY + 90, TX + 14, TY + 62, TX + 17, TY + 40)
    return p


def _plate(plate):
    """Button id -> outline on the side view."""
    keys = {}
    if plate == 12:  # columns run front to back, numbers count upward
        for i in range(12):
            col, row = i // 3, 2 - i % 3
            keys[0x40 + i] = _rounded(122 + col * 74, 167 + row * 63, 69, 58, 9)
    elif plate == 6:
        for i in range(6):
            row, col = divmod(i, 3)
            if row:  # The lower row runs back from 4 under 3 to 6 under 1.
                col = 2 - col
            keys[0x50 + i] = _rounded(128 + col * 94, 174 + row * 80, 87, 73, 11)
    else:
        for i, bid in enumerate((0x05, 0x04)):
            keys[bid] = _rounded(130 + i * 138, 174, 131, 58, 14)
    return keys


# Parts on the top view: button id -> (outline on the mouse, name, label position)
_TOP = {
    0x34: (_rounded(TX + 87, TY + 62, 9, 44, 4), "Wheel tilt left", 40),
    0x03: (_rounded(TX + 98, TY + 46, 20, 76, 8), "Wheel click", 96),
    0x35: (_rounded(TX + 120, TY + 62, 9, 44, 4), "Wheel tilt right", 152),
    0x6A: (_rounded(TX + 97, TY + 142, 22, 26, 6), "Scroll mode", 208),
    0x80: (_rounded(TX + 97, TY + 174, 22, 26, 6), "Rear wheel button", 264),
    0x39: (_rounded(TX + 208, TY + 150, 11, 76, 5), "Ring finger", 320),
}
# The DPI buttons sit left of the left click, so their labels go on that side.
_DPI = {0x0B: (_rounded(TX + 20, TY + 46, 11, 36, 4), "DPI up", 30),
        0x0C: (_rounded(TX + 20, TY + 88, 11, 36, 4), "DPI down", 82)}
_DPI_LABEL_X = 246
_PARTS = {**_TOP, **_DPI}
_LOGO_BAR = _rounded(TX + 82, TY + 311, 52, 5, 2.5)
_LABEL_X, _LABEL_W, _LABEL_H = 752, 146, 48


def button_name(bid):
    if 0x40 <= bid <= 0x4B:
        return f"Side button {bid - 0x3F}"
    if 0x50 <= bid <= 0x55:
        return f"Side button {bid - 0x4F}"
    return {0x05: "Front side button", 0x04: "Rear side button",
            0x39: "Ring finger button"}.get(bid) or _PARTS[bid][1]


class Stage(QWidget):
    selected = Signal(int)

    def __init__(self, lighting=False):
        super().__init__()
        self.lighting = lighting
        self.plate = 12
        self.current = SIDE if lighting else 0x40
        self.hover = None
        self.buttons = {}
        self.lights = {}
        self.setMinimumSize(620, 330)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Lighting zones" if lighting else "Mouse buttons")
        self.clock = QTimer(self, interval=66)
        self.clock.timeout.connect(lambda: self.update(self._glow_area))
        # Lighting only: the still picture, and each glow's shape, drawn once and reused.
        self._still = self._still_key = None
        self._glows, self._glow_area = [], QRegion()
        self._layout()

    def _layout(self):
        self.keys = _plate(self.plate)
        self.targets = {}  # id -> clickable shapes
        if self.lighting:
            self.targets = {
                SIDE: [_rounded(110, 155, 316, 208, 22)],
                WHEEL: [_rounded(TX + 84, TY + 36, 48, 96, 14), self._label_rect(96)],
                LOGO: [_rounded(TX + 60, TY + 288, 96, 50, 14), self._label_rect(322)]}
        else:
            self.targets = {bid: [shape] for bid, shape in self.keys.items()}
            for bid, (part, _name, y) in _TOP.items():
                self.targets[bid] = [self._label_rect(y)] + ([part] if part else [])
            for bid, (part, _name, y) in _DPI.items():
                self.targets[bid] = [self._label_rect(y, _DPI_LABEL_X), part]
        self.update()

    @staticmethod
    def _label_rect(y, x=_LABEL_X):
        return _rounded(x, y - _LABEL_H / 2, _LABEL_W, _LABEL_H, 9)

    def set_plate(self, plate):
        self.plate = plate
        self._layout()
        if not self.lighting and self.current not in self.targets:
            self.select(next(iter(self.keys)))

    def select(self, target):
        self.current = target
        self.update()
        self.selected.emit(target)

    def _transform(self):
        s = min(self.width() / W, self.height() / H, 1.35)
        return s, (self.width() - W * s) / 2, (self.height() - H * s) / 2

    def _at(self, pos):
        s, dx, dy = self._transform()
        q = QPointF((pos.x() - dx) / s, (pos.y() - dy) / s)
        return next((t for t, shapes in self.targets.items()
                     if any(shape.contains(q) for shape in shapes)), None)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and (t := self._at(e.position())) is not None:
            self.select(t)

    def mouseMoveEvent(self, e):
        t = self._at(e.position())
        if t != self.hover:
            self.hover = t
            self.setCursor(Qt.ArrowCursor if t is None else Qt.PointingHandCursor)
            self.update()
            if t is not None and not self.lighting:
                QToolTip.showText(e.globalPosition().toPoint(),
                                  f"{button_name(t)}: {actions.describe(self.buttons.get(t))}", self)

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def keyPressEvent(self, e):
        step = {Qt.Key_Right: 1, Qt.Key_Down: 1, Qt.Key_Left: -1, Qt.Key_Up: -1}.get(e.key())
        if step is None:
            super().keyPressEvent(e)
            return
        order = list(self.targets)
        i = order.index(self.current) if self.current in order else 0
        self.select(order[(i + step) % len(order)])

    # Drawing
    def paintEvent(self, _):
        p = QPainter(self)
        if not self.lighting:
            self._paint_mouse(p)
            return
        self._prepare_lighting()
        p.drawPixmap(0, 0, self._still)
        for zone, offset, corner, shape in self._glows:
            if color := self._glow(zone, offset):
                p.setOpacity(color.alphaF())
                color.setAlphaF(1)
                p.drawPixmap(corner, self._tinted(shape, color))
        animated = any(l.effect in (2, 3, 4) and l.brightness for l in self.lights.values())
        if animated and not self.clock.isActive():
            self.clock.start()
        elif not animated and self.clock.isActive():
            self.clock.stop()

    def _pixmap(self, size):
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap((size * ratio).toSize())
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.transparent)
        return pixmap

    def _lit(self, zone):
        light = self.lights.get(zone)
        return bool(light and light.effect and light.brightness)

    def _prepare_lighting(self):
        key = (self.size(), self.devicePixelRatioF(), self.plate, self.current, self.hover,
               *map(self._lit, (SIDE, WHEEL, LOGO)))
        if key == self._still_key:
            return
        self._still_key = key
        self._still = self._pixmap(QSizeF(self.size()))
        p = QPainter(self._still)
        self._paint_mouse(p)
        p.end()
        parts = [(SIDE, path, 20) for path in self.keys.values()]
        parts += [(WHEEL, _TOP[bid][0], 24) for bid in (0x34, 0x35)] + [(LOGO, _LOGO_BAR, 30)]
        s, dx, dy = self._transform()
        self._glows, self._glow_area = [], QRegion()
        for zone, path, spread in parts:
            if not self._lit(zone):
                continue
            r = path.boundingRect().adjusted(-spread, -spread, spread, spread)
            corner = QPointF(math.floor(r.x() * s + dx), math.floor(r.y() * s + dy))
            shape = self._pixmap(QSizeF(math.ceil(r.width() * s) + 1, math.ceil(r.height() * s) + 1))
            p = QPainter(shape)
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(QPointF(dx, dy) - corner)
            p.scale(s, s)
            self._paint_glow_shape(p, path, spread, solid=zone == LOGO)
            p.end()
            offset = path.boundingRect().center().x() / 500 if zone == SIDE else 0
            self._glows.append((zone, offset, corner, shape))
            self._glow_area |= QRegion(QRectF(corner, shape.deviceIndependentSize()).toAlignedRect())

    @staticmethod
    def _paint_glow_shape(p, path, spread, solid):
        """A lit part in white, ready to be tinted: soft light around it, then the part."""
        white = QColor("white")
        for i in range(5, 0, -1):  # widening translucent strokes
            white.setAlphaF(0.09)
            p.setPen(QPen(white, spread * i / 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.setPen(Qt.NoPen)
        p.setBrush(Qt.black)
        p.drawPath(path)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        white.setAlphaF(1 if solid else 0.45)
        p.setBrush(white)
        if not solid:
            p.setPen(QPen(Qt.white, 2))
        p.drawPath(path)

    @staticmethod
    def _tinted(shape, color):
        tinted = QPixmap(shape)
        p = QPainter(tinted)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(tinted.rect(), color)
        p.end()
        return tinted

    def _paint_mouse(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        s, dx, dy = self._transform()
        p.translate(dx, dy)
        p.scale(s, s)
        self._paint_side(p)
        self._paint_top(p)
        p.setPen(QColor(theme.FAINT))
        p.setFont(theme.font(12))
        p.drawText(QRectF(14, 386, 460, 20), Qt.AlignCenter, "Left side, front of the mouse to the left")
        p.drawText(QRectF(TX, 430, 230, 20), Qt.AlignCenter, "Top")

    def hideEvent(self, e):
        self.clock.stop()
        super().hideEvent(e)

    @staticmethod
    def _body(p, path, top, bottom):
        g = QLinearGradient(0, top, 0, bottom)
        g.setColorAt(0, QColor("#33474C"))
        g.setColorAt(0.35, QColor("#213135"))
        g.setColorAt(1, QColor("#142023"))
        p.setPen(QPen(QColor("#465E63"), 1.4))
        p.setBrush(g)
        p.drawPath(path)

    def _glow(self, zone, offset=0.0):
        """The color a zone shows right now, following its effect."""
        if not self._lit(zone):
            return None
        light = self.lights[zone]
        t = time.monotonic()
        level = 0.25 + 0.75 * light.brightness / 255
        if light.effect in (3, 4):
            shift = offset if light.effect == 4 else 0
            c = QColor.fromHsvF((t / 6 + shift) % 1, 0.75, 1)
        else:
            c = QColor(*light.color)
            if light.effect == 2:
                level *= 0.5 - 0.5 * math.cos(t * 1.8)
        c.setAlphaF(min(1, level))
        return c

    def _paint_side(self, p):
        body = _side_body()
        self._body(p, body, 100, 374)
        seam = QPainterPath(QPointF(20, 288))
        seam.cubicTo(74, 262, 92, 178, 180, 146)
        seam.cubicTo(290, 108, 410, 118, 466, 226)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#0F1A1C"), 2.5))
        p.drawPath(seam)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0B1214"))
        p.drawRoundedRect(QRectF(86, 372, 80, 5), 2, 2)
        p.drawRoundedRect(QRectF(342, 372, 80, 5), 2, 2)
        if self.lighting:
            self._zone_outline(p, SIDE)
        if self.plate == 2:
            p.setPen(QPen(QColor("#0F1A1C"), 2))
            p.setBrush(QColor("#19272A"))
            p.drawRoundedRect(QRectF(140, 248, 250, 92), 30, 30)
        for i, (bid, path) in enumerate(self.keys.items()):
            active = not self.lighting
            self._key(p, path, active and bid == self.current, active and bid == self.hover,
                      active or not self._lit(SIDE))
            if self.lighting:
                continue
            r = path.boundingRect()
            action = self.buttons.get(bid)
            number = str(i + 1) if self.plate != 2 else ("Front" if i == 0 else "Rear")
            p.setPen(QColor(theme.MUTED))
            p.setFont(theme.font(11))
            p.drawText(r.adjusted(8, 5, -6, 0), Qt.AlignLeft | Qt.AlignTop, number)
            self._action_text(p, r.adjusted(5, 15, -5, -3), bid, action, 14)

    def _paint_top(self, p):
        self._body(p, _top_body(), TY, TY + 390)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#0F1A1C"), 2))
        seam = QPainterPath(QPointF(TX + 15, TY + 70))
        seam.cubicTo(TX + 40, TY + 160, TX + 14, TY + 270, TX + 52, TY + 362)
        seam.moveTo(TX + 200, TY + 100)
        seam.cubicTo(TX + 176, TY + 180, TX + 200, TY + 280, TX + 164, TY + 362)
        p.drawPath(seam)
        p.setPen(QPen(QColor("#3A5055"), 1))
        p.setBrush(QColor("#0B1214"))
        p.drawPath(_rounded(TX + 84, TY - 1, 48, 212, 9))
        if self.lighting:
            self._zone_outline(p, WHEEL)
            self._zone_outline(p, LOGO)
        # Wheel
        wheel = _TOP[0x03][0]
        self._key(p, wheel, not self.lighting and self.current == 0x03,
                  not self.lighting and self.hover == 0x03)
        p.setPen(QPen(QColor("#0F1A1C"), 1.5))
        for y in range(54, 118, 7):
            p.drawLine(QPointF(TX + 102, TY + y), QPointF(TX + 114, TY + y))
        for bid in (0x34, 0x35):
            part = _TOP[bid][0]
            self._key(p, part, not self.lighting and self.current == bid,
                      not self.lighting and self.hover == bid,
                      not self.lighting or not self._lit(WHEEL))
        for bid in (0x6A, 0x80, 0x0B, 0x0C):
            self._key(p, _PARTS[bid][0], not self.lighting and self.current == bid,
                      not self.lighting and self.hover == bid)
        # Logo light bar
        if not self.lighting or not self._lit(LOGO):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#465E63"))
            p.drawPath(_LOGO_BAR)
        if self.lighting:
            for zone, name, y, x in ((WHEEL, "Scroll wheel", 96, 132), (LOGO, "Logo", 322, 156)):
                self._leader(p, zone, QPointF(TX + x, TY + (84 if zone == WHEEL else 313)), y)
                self._label(p, zone, y, name, None)
            return
        for bid, (part, name, y) in _TOP.items():
            if part:
                r = part.boundingRect()
                # The left tilt line leaves from the top so it doesn't cross the wheel.
                start = {0x34: QPointF(r.center().x(), r.top()),
                         0x39: QPointF(r.center().x(), r.bottom())}.get(
                             bid, QPointF(r.right(), r.center().y()))
                self._leader(p, bid, start, y)
                if bid == 0x39:  # over the other lines, which pass beneath it
                    self._key(p, part, self.current == bid, self.hover == bid)
            self._label(p, bid, y, name, self.buttons.get(bid))
        for bid, (part, name, y) in _DPI.items():
            r = part.boundingRect()
            on = bid in (self.current, self.hover)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT if on else theme.FAINT), 1.5 if on else 1))
            line = QPainterPath(QPointF(r.left(), r.center().y()))
            line.lineTo(_DPI_LABEL_X + _LABEL_W + 16, y)
            line.lineTo(_DPI_LABEL_X + _LABEL_W, y)
            p.drawPath(line)
            self._label(p, bid, y, name, self.buttons.get(bid), _DPI_LABEL_X)

    def _leader(self, p, target, start, y):
        on = target in (self.current, self.hover)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme.ACCENT if on else theme.FAINT), 1.5 if on else 1))
        line = QPainterPath(start)
        if target == 0x34:
            line.lineTo(start.x(), TY + 38)
        line.lineTo(_LABEL_X - 16, y)
        line.lineTo(_LABEL_X, y)
        p.drawPath(line)

    def _label(self, p, target, y, name, action, x=_LABEL_X):
        r = QRectF(x, y - _LABEL_H / 2, _LABEL_W, _LABEL_H)
        self._key(p, self._label_rect(y, x), target == self.current, target == self.hover)
        if self.lighting:
            p.setPen(QColor(theme.TEXT))
            p.setFont(theme.font(13, QFont.DemiBold))
            p.drawText(r, Qt.AlignCenter, name)
            return
        p.setPen(QColor(theme.MUTED))
        p.setFont(theme.font(11))
        p.drawText(r.adjusted(11, 6, -6, 0), Qt.AlignLeft | Qt.AlignTop, name)
        self._action_text(p, r.adjusted(11, 19, -6, -4), target, action, 13, Qt.AlignLeft)

    def _zone_outline(self, p, zone):
        if zone in (self.current, self.hover):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT if zone == self.current else theme.FAINT), 1.6))
            p.drawPath(self.targets[zone][0])

    @staticmethod
    def _key(p, path, selected, hover, unlit=True):
        """A key; a lit one is only its dark base, for the glow to go on."""
        fill = QColor(theme.HOVER if hover else theme.RAISED)
        edge = QColor("#3C5358")
        if selected:
            fill, edge = QColor("#4A2D27"), QColor(theme.ACCENT)
        if not unlit:
            fill = edge = QColor("#101A1C")
        p.setPen(QPen(edge, 2 if selected else 1))
        p.setBrush(fill)
        p.drawPath(path)

    @staticmethod
    def _action_text(p, rect, bid, action, size, align=Qt.AlignHCenter):
        """Bright when you changed the button, quiet when it's still the factory action."""
        factory = action is None or actions.same(action, actions.factory(bid)) \
            or actions.factory(bid) is None and actions.describe(action) == "Built-in function"
        p.setPen(QColor(theme.MUTED if factory else theme.TEXT))
        text = "Built-in" if action and actions.describe(action) == "Built-in function" \
            else actions.describe(action)
        weight = QFont.Medium if factory else QFont.Bold
        lines = text
        while size > 10:
            p.setFont(theme.font(size, weight))
            if p.fontMetrics().horizontalAdvance(text) <= rect.width():
                break
            size -= 1
        else:  # too long for one line: break before the last key, or between words
            mods, plus, key = text.rpartition("+")
            words = text.split()
            if plus and mods:
                lines = f"{mods}\n+ {key}"
            elif len(words) > 1:
                cut = min(range(1, len(words)), key=lambda i: abs(
                    len(" ".join(words[:i])) - len(" ".join(words[i:]))))
                lines = " ".join(words[:cut]) + "\n" + " ".join(words[cut:])
            p.setFont(theme.font(10, weight))
            lines = "\n".join(p.fontMetrics().elidedText(part, Qt.ElideRight, int(rect.width()))
                              for part in lines.split("\n"))
        p.drawText(rect, align | Qt.AlignVCenter, lines)
