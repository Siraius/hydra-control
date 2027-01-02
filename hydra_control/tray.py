"""The tray icon, and making sure only one copy of the app runs."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import theme

INSTANCE = f"hydra-control-{os.getuid()}"


def show_running(name=INSTANCE):
    """Ask a copy that's already running to open its window. False when there is none."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(500):
        return False
    socket.disconnectFromServer()
    return True


def listen(window, name=INSTANCE):
    """Open the window whenever another copy is started."""
    QLocalServer.removeServer(name)  # left behind by a copy that crashed
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.UserAccessOption)

    def asked():
        server.nextPendingConnection().close()
        window.reveal()
    server.newConnection.connect(asked)
    server.listen(name)
    return server


def battery_icon(percent, charging):
    """Render the percentage at panel sizes without relying on a desktop font size."""
    icon = QIcon()
    color = theme.GOOD if charging else theme.ACCENT if percent <= 20 else theme.TEXT
    glyphs = QPainterPath()
    glyphs.addText(0, 0, theme.font(64, QFont.Bold), f"{percent}%")
    bounds = glyphs.boundingRect()
    for size in (16, 22, 24, 32, 48, 64):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(theme.PANEL))
        painter.drawRoundedRect(pixmap.rect(), size / 5, size / 5)
        margin = max(1, round(size * .08))
        width = size - 2 * margin
        bar = max(1, round(size * .08))
        y = size - margin - bar
        painter.fillRect(margin, y, width, bar, QColor(theme.FAINT))
        painter.fillRect(margin, y, round(width * percent / 100), bar, QColor(color))
        height = size * .52
        sx = min(width / bounds.width(), height / bounds.height())
        painter.translate((size - sx * bounds.width()) / 2, (y - height) / 2)
        painter.scale(sx, height / bounds.height())
        painter.translate(-bounds.topLeft())
        painter.fillPath(glyphs, QColor(color))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class TrayIcon(QSystemTrayIcon):
    level = None

    def show_battery(self, percent, charging):
        level = (percent, charging) if percent is not None else None
        if level != self.level:
            self.level = level
            self.setIcon(battery_icon(*level) if level else QIcon(theme.ICON))


def create(window):
    """Click to open the window; right-click for the menu."""
    tray = TrayIcon(QIcon(theme.ICON), window)
    if window.connected:
        tray.show_battery(window.state.battery, window.state.charging)
    tray.setToolTip("Hydra Control")
    menu = QMenu(window)
    menu.addAction("Open Hydra Control", window.reveal)
    dpi = menu.addAction("Monitor DPI in background")
    dpi.setCheckable(True)
    dpi.setChecked(window.background_dpi)
    dpi.toggled.connect(window.set_background_dpi)
    menu.addSeparator()
    menu.addAction("Quit", window.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: window.reveal() if reason == QSystemTrayIcon.Trigger else None)
    return tray
