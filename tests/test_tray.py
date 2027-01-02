import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
from test_ui import app, wait

from hydra_control import tray


def test_closing_hides_in_the_tray_and_quit_exits(window):
    window.tray = tray.create(window)
    window.tray.show()
    window.close()
    assert not window.isVisible() and window.worker.isRunning()
    window.reveal()
    assert window.isVisible()
    window.quit()
    assert not window.isVisible() and not window.worker.isRunning()


def test_quit_keeps_unsaved_macro_when_asked_to(window, monkeypatch):
    monkeypatch.setattr(window.macros, "may_leave", lambda: False)
    window.quit()
    assert window.worker.isRunning()


def test_second_copy_opens_the_first(window):
    app()
    name = f"hydra-control-test-{os.getpid()}"  # never the name a running app uses
    assert not tray.show_running(name)
    window.server = tray.listen(window, name)
    window.hide()
    assert tray.show_running(name)
    wait(window.isVisible)
    window.server.close()


def test_percentage_updates_without_extra_reads_or_redraws(window):
    window.dpi_timer.stop()
    window.transport.sent.clear()
    icon = window.tray = tray.create(window)
    assert icon.level == (78, False)
    initial = icon.icon().cacheKey()
    window._show_battery(78, False)
    assert icon.icon().cacheKey() == initial
    window._show_battery(9, False)
    assert icon.level == (9, False) and icon.icon().cacheKey() != initial
    low = icon.icon().pixmap(22).toImage()
    window._show_battery(9, True)
    assert icon.icon().pixmap(22).toImage() != low
    window._show_battery(100, False)
    assert icon.level == (100, False) and "100%" in icon.toolTip()
    window._failed("Unplugged", True)
    assert icon.level is None and "Disconnected" in icon.toolTip()
    assert not window.transport.sent


def test_tray_sizes():
    app()
    for percent in (0, 1, 20, 78, 100):
        icon = tray.battery_icon(percent, False)
        for size in (16, 22, 24, 32, 48, 64):
            image = icon.pixmap(size).toImage()
            assert image.width() == size
            assert image.pixelColor(0, 0).alpha() < 16
            assert image.pixelColor(size // 2, size // 2).alpha() == 255
