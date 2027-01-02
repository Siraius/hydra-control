import os
import time

import pytest

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from hydra_control import actions, backup, theme
from hydra_control.mouse import HYPERSHIFT, MouseNotFound
from hydra_control.window import MainWindow


def wait(condition):
    # Not QTest.qWait: it holds Python's global lock and starves the mouse thread.
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "timed out"
        QApplication.processEvents()
        time.sleep(0.002)


def app():
    if not QApplication.instance():
        theme.apply(QApplication([]))  # only once: it restyles every window there is
    return QApplication.instance()


def settle(w):
    wait(lambda: not w.busy)


def click(stage, target):
    s, dx, dy = stage._transform()
    c = stage.targets[target][0].boundingRect().center()
    QTest.mouseClick(stage, Qt.LeftButton, pos=QPointF(c.x() * s + dx, c.y() * s + dy).toPoint())


def test_loads(window):
    assert window.connected and window.battery.text() == "78%"
    assert window.pointer.active == 2 and not window.pointer.apply.isEnabled()


def test_every_button_can_be_clicked(window):
    page = window.buttons
    seen = set()
    for plate in (12, 6, 2):
        page.plate.buttons[plate].click()
        QApplication.processEvents()
        for bid in page.stage.targets:
            click(page.stage, bid)
            assert page.stage.current == bid
            seen.add(bid)
    assert seen | {b | HYPERSHIFT for b in seen} == set(page.current)


def test_assign_and_restore(window, monkeypatch):
    w, t, page = window, window.transport, window.buttons
    original = t.buttons[1, 0x44]
    click(page.stage, 0x44)
    assert page.title.text() == "Side button 5" and not page.save.isEnabled()
    page._set_key(["Ctrl", "Shift"], "Z")
    page.save.click()
    settle(w)
    assert actions.describe(t.buttons[1, 0x44]) == "Ctrl+Shift+Z"
    assert not page.save.isEnabled()
    assert backup.load(w.backup_path)[0x44] == original
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    w._restore()
    settle(w)
    assert t.buttons[1, 0x44] == original


def test_mouse_and_default_actions(window):
    w, t, page = window, window.transport, window.buttons
    click(page.stage, 0x40)
    page.kind.buttons["mouse"].click()
    assert not page.save.isEnabled()  # nothing picked yet
    page.mouse_buttons["Back"].click()
    page.save.click()
    settle(w)
    assert actions.describe(t.buttons[1, 0x40]) == "Back"
    page.kind.buttons["other"].click()
    page.others["default"].click()
    page.save.click()
    settle(w)
    assert t.buttons[1, 0x40] == actions.factory(0x40)


def test_capture_by_scan_code(window):
    page = window.buttons
    for evdev, key, mods in ((46, Qt.Key_C, Qt.ControlModifier), (15, Qt.Key_Tab, Qt.AltModifier)):
        page.capture.setChecked(True)
        QApplication.sendEvent(page.capture, QKeyEvent(QEvent.KeyPress, key, mods, evdev + 8, 0, 0))
        assert not page.capture.isChecked()
    assert actions.describe(page.draft()) == "Alt+Tab" == page.capture.text()


def test_dpi(window):
    w, t, page = window, window.transport, window.pointer
    page.track.moved.emit(0, 1250)
    page._remove()
    page._use(0)
    page.apply.click()
    settle(w)
    assert t.values[4, 6][:3] == [1, 1, 4]
    assert not w.popup.isVisible()
    assert t.values[4, 6][4:6] == [1250 >> 8, 1250 & 255]
    page._add()
    assert page.stages[-1] == (6400, 6400)
    page.discard.click()
    assert len(page.stages) == 4 and not page.apply.isEnabled()


def test_dpi_track_positions(window):
    track = window.pointer.track
    track.resize(800, 112)
    for dpi in (100, 400, 1600, 50000):
        assert track.dpi_at(track._x(dpi)) == dpi


def test_scroll_and_polling(window):
    w, t = window, window.transport
    w.scroll.modes[1].click()
    w.scroll.reel.click()
    w.pointer.poll.buttons[500].click()
    settle(w)
    assert t.values[2, 0x30][:2] == [1, 1] and t.values[2, 0x17][:2] == [1, 1]
    assert t.values[0, 5] == [2]


def test_lighting(window):
    w, t, page = window, window.transport, window.lighting
    w.pages.setCurrentWidget(page)
    QApplication.processEvents()
    click(page.stage, 4)
    page.effects[1].click()
    page._change(color=(255, 0, 128))
    page.save.click()
    settle(w)
    assert t.effects[4][:7] == [1, 0, 0, 1, 255, 0, 128]
    assert t.effects[5][0] == 3  # other zones untouched
    page.link.setChecked(True)
    page._change(brightness=10)
    page.save.click()
    settle(w)
    assert set(t.brightness.values()) == {10}


def test_failed_change_is_shown_and_undone(window):
    w, t = window, window.transport
    t.asleep = True
    w.pointer.poll.buttons[125].click()
    settle(w)
    assert "isn't answering" in w.toast.text()
    assert w.connected and w.pointer.poll.value() == 1000


def test_unplug_then_reconnect(window):
    w, t = window, window.transport
    real = t.send

    def gone(_):
        raise OSError(19, "No such device")
    t.send = gone
    w.refresh()
    settle(w)
    assert not w.connected and "Lost the connection" in w.welcome_text.text()
    t.send = real
    w.retry.click()
    settle(w)
    assert w.connected


def test_no_mouse():
    app()

    def nothing():
        raise MouseNotFound("No Naga V3 Pro found.")
    w = MainWindow(nothing)
    settle(w)
    assert "No Naga" in w.welcome_text.text() and not w.connected
    w.close()


def test_plate_is_followed(window, tmp_path):
    w, t, page = window, window.transport, window.buttons
    assert page.attached == 12 and page.plate_note.text() == "Attached now"
    # A swap announced by the mouse, through a real file descriptor.
    fifo = tmp_path / "events"
    os.mkfifo(fifo)
    w.watcher.start(fifo)
    fd = os.open(fifo, os.O_WRONLY)
    os.write(fd, bytes([5, 0x0E, 4]))
    wait(lambda: page.attached == 6)
    assert page.stage.plate == 6 == page.plate.value()
    assert not w.popup.isVisible()
    assert w.lighting.stage.plate == 6
    # Looking at another plate offers the way back.
    page.plate.buttons[2].click()
    assert page.show_attached.isVisibleTo(page)
    page.show_attached.click()
    assert page.stage.plate == 6
    # Unplugging closes the event channel quietly.
    os.close(fd)
    wait(lambda: w.watcher._fd is None)
    # A missed announcement is caught by the regular check.
    t.values[0, 0x39] = [1]
    w._check_plate()
    wait(lambda: page.attached == 2)
    assert not w.popup.isVisible()
    t.values[0, 0x39] = [0]
    w._check_plate()
    wait(lambda: page.attached == 0)
    assert not w.popup.isVisible()
    assert page.plate_note.text() == "No plate attached" and page.stage.plate == 2


def test_swap_keeps_unsaved_change(window):
    w, page = window, window.buttons
    page._set_key(["Ctrl"], "K")
    w._plate_event(6)
    assert page.stage.plate == 12 and page.save.isEnabled()
    assert page.show_attached.isVisibleTo(page)


def test_plate_check_is_silent_when_asleep(window):
    w = window
    w.toast.hide()
    w.transport.asleep = True
    w._check_plate()
    done = []
    w.worker.submit(lambda m: 1, done.append)
    wait(lambda: done)
    assert w.connected and page_attached(w) == 12 and not w.toast.isVisible()


def page_attached(w):
    return w.buttons.attached


def test_lighting_preview_only_redraws_the_glow(window, monkeypatch):
    stage = window.lighting.stage
    window.pages.setCurrentWidget(window.lighting)
    wait(stage.clock.isActive)
    now = [1.0]
    monkeypatch.setattr("hydra_control.stage.time.monotonic", lambda: now[0])
    first = stage.grab().toImage()
    still = stage._still
    now[0] = 3.0
    second = stage.grab().toImage()
    assert first != second and stage._still is still
    # Everything outside the area that gets repainted has to stay the same.
    ratio = first.devicePixelRatio()
    for y in range(0, stage.height(), 7):
        for x in range(0, stage.width(), 7):
            if not stage._glow_area.contains(QPoint(x, y)):
                at = QPoint(int(x * ratio), int(y * ratio))
                assert first.pixel(at) == second.pixel(at)
    # A resize or another plate makes a new picture; no light, no animation.
    stage.set_plate(6)
    stage.grab()
    assert stage._still is not still
    window.lighting.link.setChecked(True)
    window.lighting._change(effect=0)
    stage.grab()
    assert not stage.clock.isActive() and stage._glow_area.isEmpty()


def test_mouse_is_left_alone_while_minimized(window):
    w, t = window, window.transport
    w.dpi_timer.stop()  # only the regular tick is counted here

    def tick():
        t.sent.clear()
        w._tick()
        done = []
        w.worker.submit(lambda m: 1, done.append)
        wait(lambda: done)
        return len(t.sent)
    assert tick() == 1
    w.showMinimized()
    assert tick() == 0
    t.values[0, 0x39] = [4]  # a swap in the meantime shows up once you're back
    t.values[7, 0] = [0, 255]
    w.showNormal()
    wait(lambda: not w._out_of_sight() and not w.checking_battery)
    assert w.battery.text() == "100%"
    assert tick() == 1 and w.buttons.attached == 6


def press_dpi_button(transport, dpi):
    """The mouse changes its live DPI by itself."""
    transport.values[0x04, 0x05] = [0, dpi >> 8, dpi & 255, dpi >> 8, dpi & 255, 0, 0]


def test_dpi_button_is_followed(window):
    w, page = window, window.pointer
    w.dpi_timer.stop()
    press_dpi_button(w.transport, 3200)
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    assert page.active == 3 == w.state.dpi.active and not page.apply.isEnabled()
    assert not w.popup.isVisible()


def test_dpi_button_keeps_unsaved_edit(window):
    w, page = window, window.pointer
    w.dpi_timer.stop()
    page.cells[0][2].setValue(500)
    press_dpi_button(w.transport, 6400)
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    assert page.stages[0] == (500, 500) and page.active == 4 and page.apply.isEnabled()


def test_dpi_check_runs_by_itself(window):
    press_dpi_button(window.transport, 400)
    wait(lambda: window.pointer.active == 0)


def test_tray_dpi_cost_and_popup(window):
    w, t = window, window.transport
    w.hide()
    assert not w.timer.isActive() and w.dpi_timer.isActive()
    w.dpi_timer.stop()
    t.sent.clear()
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    assert len(t.sent) == 1 and not w.popup.isVisible()
    press_dpi_button(t, 800)
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    assert len(t.sent) == 2 and w.popup.text() == "DPI 800"
    assert w.popup.isVisible() and not w.isVisible()
    assert w.popup.windowFlags() & Qt.WindowDoesNotAcceptFocus
    wait(lambda: not w.popup.isVisible())
    w.set_background_dpi(False)
    w._check_dpi()
    assert not w.dpi_timer.isActive() and not w.reading_dpi
    w.show()
    assert w.timer.isActive() and w.dpi_timer.isActive()


def test_background_sleep_backoff(window):
    w, t = window, window.transport
    w.hide()
    t.asleep = True
    t.sent.clear()
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    assert len(t.sent) == 1 and w.dpi_timer.interval() == 10000
    t.asleep = False
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    assert w.dpi_timer.interval() == 1000


def test_settings_report(window):
    gear = window.settings_button
    assert gear.accessibleName() == "Settings" and not gear.text()
    assert not gear.icon().pixmap(22).isNull() and not window.nav.isAncestorOf(gear)
    from hydra_control import __version__
    window.dpi_timer.stop()
    window.transport.sent.clear()
    window.settings_button.click()
    page = window.settings
    assert page.isVisible() and not page.check.isEnabled()
    assert not window.transport.sent
    window._plate_event(6)
    press_dpi_button(window.transport, 3200)
    window._check_dpi()
    wait(lambda: not window.reading_dpi)
    page.copy_report()
    text = QApplication.clipboard().text()
    assert __version__ in text and "Active DPI: 3,200" in text and "Side plate: 6 buttons" in text
    window._failed("Disconnected", True)
    page.copy_report()
    assert "Disconnected" in QApplication.clipboard().text()
    assert "Active DPI" not in QApplication.clipboard().text()


def test_six_button_plate_positions(window):
    window._plate_event(6)
    stage = window.buttons.stage
    scale, dx, dy = stage._transform()
    for row, ids in enumerate(((0x50, 0x51, 0x52), (0x55, 0x54, 0x53))):
        for col, bid in enumerate(ids):
            pos = QPointF(dx + (171 + 94 * col) * scale, dy + (210 + 80 * row) * scale)
            QTest.mouseClick(stage, Qt.LeftButton, pos=pos.toPoint())
            assert stage.current == bid


def test_wayland_dpi_preview_and_background(window, monkeypatch):
    messages = []
    monkeypatch.setattr(QApplication, "platformName", lambda: "wayland")
    monkeypatch.setattr(window, "_plasma_osd", lambda text: messages.append(text) or True)
    window.dpi_timer.stop()
    window.transport.sent.clear()
    window.settings_button.click()
    window.settings.test_dpi.click()
    assert messages == ["DPI 1,600"] and not window.transport.sent
    window.settings.close()
    window.hide()
    press_dpi_button(window.transport, 3200)
    window._check_dpi()
    wait(lambda: not window.reading_dpi)
    assert messages == ["DPI 1,600", "DPI 3,200"]
    assert not window.popup.isVisible() and not window.isVisible()


def test_kde_osd_unavailable(window, monkeypatch):
    monkeypatch.setattr(QApplication, "platformName", lambda: "wayland")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(window, "_plasma_osd", lambda text: False)
    window.settings.test_dpi.click()
    assert window.popup.isVisible() and window.popup.text() == "DPI 1,600"


def test_battery_status_when_visible_and_in_tray(window):
    from hydra_control import tray
    window.tray = tray.create(window)
    w, t = window, window.transport
    w.dpi_timer.stop()
    w.settings_button.click()
    t.values[7, 0] = [0, 128]
    t.values[7, 4] = [0, 1]
    w.battery_last -= 61
    w._battery_timeout()
    wait(lambda: not w.checking_battery)
    assert w.battery.text() == "50% charging"
    assert w.settings.rows["Battery"][1].text() == "50% · Charging"
    last = w.settings.rows["Battery last read"][1].text()
    assert last and last in w.battery.toolTip()
    assert last in w.tray.toolTip() and "50% charging" in w.tray.toolTip()
    t.asleep = True
    w._check_battery()
    wait(lambda: not w.checking_battery)
    assert w.state.battery is None and w.battery.text() == "—"
    assert w.state.battery_checked == last
    w.settings.close()
    w.hide()
    t.asleep = False
    t.values[7, 0] = [0, 51]
    t.values[7, 4] = [0, 0]
    w._check_dpi()
    wait(lambda: not w.reading_dpi and not w.checking_battery)
    assert w.state.battery == 20 and w.state.charging is False


def test_usb_swaps_visible_hidden_and_quit(tmp_path, monkeypatch):
    from hydra_control import mouse, window
    from hydra_control.demo import DemoTransport

    app()
    dev = tmp_path / "dev"
    dev.mkdir()
    receiver, cable = dev / "receiver", dev / "cable"
    receiver.touch()
    devices = {}
    receiver_rate = 1

    def candidates():
        return [(path, mode) for path, mode in ((cable, "Cable"), (receiver, "Wireless")) if path.exists()]

    def open_transport(path, connection):
        t = DemoTransport()
        t.connection = connection
        if path == receiver:
            t.values[0, 5] = [receiver_rate]
        t.values[7, 0] = [0, 255 if path == cable else 102]
        t.values[7, 4] = [0, 0]  # A full wired mouse need not be charging.
        t.closed = False
        t.close = lambda: setattr(t, "closed", True)
        devices[path] = t
        return t

    class FastMouse(mouse.Mouse):
        def __init__(self, transport):
            super().__init__(transport, sleep=lambda _: None)

    monkeypatch.setattr(mouse, "find_nodes", candidates)
    monkeypatch.setattr(mouse, "HidrawTransport", open_transport)
    monkeypatch.setattr(window, "find_event_node", lambda connection: None)
    monkeypatch.setattr(window, "device_snapshot", lambda: tuple((c, p) for p, c in candidates()))

    def start():
        w = MainWindow(FastMouse.open, watch_devices=True)
        w.usb.removePath("/dev")
        assert w.usb.addPath(str(dev))
        w.show()
        settle(w)
        return w

    w = start()
    try:
        assert w.info.text() == "Wireless (2.4 GHz)" and w.battery.text() == "40%"
        w.pointer.cells[0][2].setValue(500)
        w.settings_button.click()
        cable.touch()
        wait(lambda: w.info.text() == "Wired (USB)")
        assert devices[receiver].closed and w.battery.text() == "100%"
        assert w.settings.rows["Connection"][1].text() == "Wired (USB)"
        assert w.pointer.apply.isEnabled() and w.pointer.stages[0] == (500, 500)
        w.settings.close()
        w._store_profile("Desktop")
        w.set_background_dpi(False)
        w.hide()
        cable.unlink()
        wait(lambda: w.state.connection == "Wireless")
        assert devices[cable].closed and w.state.battery == 40 and not w.isVisible()
        receiver.unlink()
        wait(lambda: not w.connected)
        receiver_rate = 2
        receiver.touch()
        wait(lambda: w.connected)
        assert not w.isVisible() and not w.dpi_timer.isActive()
        w.reveal()
        w._use_profile("Desktop")
        settle(w)
        assert devices[receiver].values[0, 5] == [1]
    finally:
        w.close()
    cable.touch()
    assert not w.worker.isRunning()
    w = start()
    try:
        assert w.state.connection == "Cable"
    finally:
        w.close()


@pytest.mark.parametrize("monitor", [False, True])
def test_battery_schedule(window, monitor):
    w, t = window, window.transport
    wait(lambda: not w._out_of_sight())
    assert 58000 <= w._battery_delay() <= 60000
    w.set_background_dpi(monitor)
    w.hide()
    assert w.battery_timer.isActive() and w.dpi_timer.isActive() == monitor
    assert 298000 <= w.battery_timer.interval() <= 300000
    t.sent.clear()
    w.battery_last -= 61
    w._battery_timeout()
    assert not w.checking_battery and not t.sent
    t.values[7, 4] = [0, 1]
    w.battery_last -= 240
    w._battery_timeout()
    wait(lambda: not w.checking_battery)
    assert w.state.charging and 58000 <= w.battery_timer.interval() <= 60000
    t.values[7, 4] = [0, 0]
    w.battery_last -= 61
    w._battery_timeout()
    wait(lambda: not w.checking_battery)
    assert not w.state.charging and 298000 <= w.battery_timer.interval() <= 300000
    t.values[7, 0] = [0, 255]
    w.show()
    wait(lambda: w.state.battery == 100)
    assert 58000 <= w.battery_timer.interval() <= 60000
    w.close()
    assert not w.battery_timer.isActive()


def test_no_battery_reads_during_sleep(window):
    w, t = window, window.transport
    w.hide()
    t.asleep = True
    w._check_dpi()
    wait(lambda: not w.reading_dpi)
    t.sent.clear()
    w.battery_last -= 301
    w.battery_timer.stop()
    w._battery_timeout()
    assert not w.checking_battery and not t.sent
    t.asleep = False
    t.values[7, 0] = [0, 102]
    w._check_dpi()
    wait(lambda: w.state.battery == 40)
    assert w.battery_timer.isActive()


def test_sleep_and_wake_without_dpi_monitor(window):
    w, t = window, window.transport
    w.set_background_dpi(False)
    w.hide()
    t.asleep = True
    w._check_battery()
    wait(lambda: not w.checking_battery)
    assert w.mouse_asleep and w.state.battery is None
    t.sent.clear()
    w.battery_last -= 301
    w._battery_timeout()
    wait(lambda: not w.checking_battery)
    assert [tuple(report[6:8]) for report in t.sent] == [(0, 0x81)]
    t.asleep = False
    w.battery_last -= 301
    w._battery_timeout()
    wait(lambda: not w.checking_battery)
    assert w.state.battery == 78 and not w.mouse_asleep and not w.dpi_timer.isActive()


def test_profile_dpi_preview_and_button(window):
    window._store_profile("Work & <Play>")
    window.settings.test_dpi.click()
    assert window.popup.text() == "DPI 1,600 · Work & <Play>"
    assert window.popup.textFormat() == Qt.PlainText
    window.showMinimized()
    press_dpi_button(window.transport, 3200)
    window._check_dpi()
    wait(lambda: not window.reading_dpi)
    assert window.popup.text() == "DPI 3,200 · Work & <Play>"


def test_manual_profile_shows_selection_before_mouse_confirms(window, monkeypatch):
    from threading import Event
    from hydra_control.mouse import Mouse

    w = window
    w._store_profile("Desktop")
    w.library.profiles["Gaming"] = dict(w.library.profiles["Desktop"], poll_rate=500)
    press_dpi_button(w.transport, 3200)
    started, release = Event(), Event()
    write = Mouse.set_poll_rate

    def slow_write(mouse, rate):
        started.set()
        assert release.wait(5)
        write(mouse, rate)

    monkeypatch.setattr(Mouse, "set_poll_rate", slow_write)
    full_reads = []
    monkeypatch.setattr(Mouse, "read_state", lambda _: full_reads.append(1))
    w._fill_profile_menu()
    try:
        w.profile.menu().actions()[1].trigger()
        assert w.profile.text() == "Gaming"
        wait(started.is_set)
        w._plate_event(6)
        w._show_battery(30, False)
        assert w.library.active == "Desktop" and not w.pages.isEnabled()
    finally:
        release.set()
    settle(w)
    assert w.library.active == "Gaming" and w.pages.isEnabled()
    assert not full_reads
    assert w.state.plate == w.buttons.attached == 6
    assert w.state.battery == 30
    assert w.pointer.poll.value() == 500
    assert w.worker._mouse.current_dpi() == w.state.dpi


def test_manual_profile_recovers_partial_write(window, monkeypatch):
    from hydra_control.mouse import Mouse, MouseError

    w = window
    w._store_profile("Desktop")
    w.library.profiles["Gaming"] = dict(w.library.profiles["Desktop"], poll_rate=500, sleep_minutes=4)

    def fail(mouse, minutes):
        raise MouseError("Sleep setting rejected")

    monkeypatch.setattr(Mouse, "set_sleep_minutes", fail)
    w._use_profile("Gaming")
    settle(w)
    assert w.library.active == "Desktop" and w.profile.text() == "Desktop *"
    assert w.profile.isEnabled() and w.pages.isEnabled()
    assert w.pointer.poll.value() == w.state.poll_rate == 500
    assert "rejected" in w.toast.text()


def test_mouse_popup_only_while_minimized(window, monkeypatch):
    w = window
    messages = []
    monkeypatch.setattr(QApplication, "platformName", lambda: "wayland")
    monkeypatch.setattr(w, "_plasma_osd", lambda text: messages.append(text) or True)

    def change(dpi, plate):
        press_dpi_button(w.transport, dpi)
        w._check_dpi()
        wait(lambda: not w.reading_dpi)
        w._plate_event(plate)

    change(3200, 6)
    assert not messages
    w.showMinimized()
    change(800, 2)
    assert messages == ["DPI 800", "2-button plate attached"]
    w.showNormal()
    wait(lambda: not w._out_of_sight())
    change(1600, 12)
    assert len(messages) == 2
    assert w.state.plate == 12 and w.state.dpi.active == 2
