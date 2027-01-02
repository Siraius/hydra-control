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


def test_editor_is_destroyed_and_rebuilt(window):
    from PySide6.QtCore import QCoreApplication, QEvent
    from shiboken6 import isValid

    w = window
    w.tray = tray.create(w)
    w.tray.show()
    w.pages.setCurrentIndex(2)
    before = w.pages, w.settings, w.buttons.stage
    worker = w.worker
    w.close()
    wait(lambda: w.pages is None)
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not any(isValid(widget) for widget in before)
    assert w.centralWidget() is None and w.dpi_timer.isActive() and w.battery_timer.isActive()
    w.transport.values[7, 0] = [0, 51]
    w._check_battery()
    wait(lambda: w.tray.level == (20, False))
    w._plate_event(6)
    w.transport.values[4, 5] = [0, 3, 32, 3, 32, 0, 0]
    w._check_dpi()
    wait(lambda: w.state.dpi.active == 1)
    assert w.pages is None and w.worker is worker
    w.reveal()
    assert w.pages.currentIndex() == 2 and w.pointer.active == 1
    assert w.buttons.attached == 6 and w.battery.text() == "20%"
    assert w.worker is worker
    w.quit()


def test_draft_survives_tray_close(window):
    w = window
    w.tray = tray.create(w)
    w.tray.show()
    w.pointer._set_value(0, 700)
    w.close()
    w.reveal()
    assert w.pointer.stages[0] == (700, 700) and w.pointer.apply.isEnabled()
    w.pointer._discard()
    w.close()
    wait(lambda: w.pages is None)
    w.quit()


def test_profile_and_updates_without_editor(window):
    from hydra_control.updater import Updater
    from test_auto_profiles import setup_rules, evaluate
    w = window
    w.tray = tray.create(w)
    w.tray.show()
    u = Updater(None, None, w, delay=10**6)
    w.use_updater(u)
    setup_rules(w)
    w.close()
    wait(lambda: w.pages is None)
    evaluate(w)
    assert w.library.active == "Gaming" and w.state.poll_rate == 500
    u.updated.emit()
    assert w.pages is None
    w.reveal()
    assert w.restart.isVisible() and w.settings.restart_pending
    assert w.profile.text() == "Gaming" and w.pointer.poll.value() == 500
    w.quit()


def test_close_waits_for_write_and_handles_lost_mouse(window):
    from threading import Event
    w = window
    w.tray = tray.create(w)
    w.tray.show()
    gate = Event()
    updated = []
    w._submit(lambda m: gate.wait(3), lambda _: updated.append(w.pages is not None))
    w.close()
    assert w.pages is not None
    gate.set()
    wait(lambda: w.pages is None)
    assert updated == [True]
    w._failed("Cable removed", True)
    assert not w.connected and w.tray.level is None
    w.reveal()
    assert w.welcome_text.text() == "Cable removed"
    w.quit()


def test_plate_popup_without_editor(window, monkeypatch):
    from PySide6.QtWidgets import QApplication

    w = window
    messages = []
    w._store_profile("Gaming")
    w.tray = tray.create(w)
    w.tray.show()
    w.set_background_dpi(False)
    w.close()
    wait(lambda: w.pages is None)
    monkeypatch.setattr(QApplication, "platformName", lambda: "wayland")
    monkeypatch.setattr(w, "_plasma_osd", lambda text: messages.append(text) or True)
    w.transport.sent.clear()
    w._show_plate(None, announce=False)
    w._show_plate(12, announce=False)
    for plate in (12, 0, 0, 6, 6, 2, 12):
        w.watcher.swapped.emit(plate)
    assert messages == ["Side plate removed · Gaming", "6-button plate attached · Gaming",
                        "2-button plate attached · Gaming", "12-button plate attached · Gaming"]
    assert w.pages is None and not w.transport.sent
    w.quit()
