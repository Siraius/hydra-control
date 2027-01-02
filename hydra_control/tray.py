"""The tray icon, and making sure only one copy of the app runs."""
import os

from PySide6.QtGui import QIcon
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


def create(window):
    """Click to open the window; right-click for the menu."""
    tray = QSystemTrayIcon(QIcon(theme.ICON), window)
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
