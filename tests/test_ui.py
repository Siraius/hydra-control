import pytest

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from naga_tuner import actions, backup
from naga_tuner.demo import DemoTransport
from naga_tuner.mouse import Mouse, MouseNotFound
from naga_tuner.ui import ButtonDialog, MainWindow


def wait(condition):
    for _ in range(500):
        if condition():
            return
        QTest.qWait(10)
    pytest.fail("timed out")


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    t = DemoTransport()
    w = MainWindow(lambda: Mouse(t, sleep=lambda _: None), tmp_path / "backup.json")
    w.transport = t
    w.show()
    wait(w.tabs.isEnabled)
    yield w
    w.close()
    app.processEvents()


def test_loads(window):
    assert "78%" in window.battery.text()
    assert window.pointer.rows[2][0].isChecked()


def test_apply_everything(window):
    w, t = window, window.transport
    w.pointer.rows[0][1].setValue(1234)
    w.pointer._emit_dpi()
    wait(w.tabs.isEnabled)
    assert t.values[4, 6][4:6] == [1234 >> 8, 1234 & 255]
    w.scroll.mode.setCurrentIndex(1)
    w.scroll.apply.emit(1, True, True)
    wait(w.tabs.isEnabled)
    assert t.values[2, 0x17][:2] == [1, 1]
    w.lighting.effect.setCurrentText("Static")
    w.lighting._set_color((255, 0, 128))
    w.lighting.all.click()
    wait(w.tabs.isEnabled)
    assert all(e[:7] == [1, 0, 0, 1, 255, 0, 128] for e in t.effects.values())


def test_assign_and_restore(window, monkeypatch):
    w, t = window, window.transport
    original = t.buttons[1, 0x40]
    w.buttons.assign.emit(0x40, actions.keyboard("F13"))
    wait(w.tabs.isEnabled)
    assert "F13" in w.buttons.widgets[0x40].text()
    assert backup.load(w.backup_path)[0x40] == original
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    w._restore()
    wait(w.tabs.isEnabled)
    assert t.buttons[1, 0x40] == original


def test_capture_by_scan_code(window):
    d = ButtonDialog("x", 0x40, actions.factory(0x40), window)
    d.show()
    for evdev, key, mods in ((46, Qt.Key_C, Qt.ControlModifier), (15, Qt.Key_Tab, Qt.AltModifier)):
        d.capture.setChecked(True)
        QApplication.sendEvent(d.capture, QKeyEvent(QEvent.KeyPress, key, mods, evdev + 8, 0, 0))
        assert not d.capture.isChecked()
    assert actions.describe(d.action()) == "Alt+Tab"
    d.close()


def test_sleep_and_unplug(window):
    w, t = window, window.transport
    t.asleep = True
    w.pointer.apply_poll.emit(500)
    wait(w.tabs.isEnabled)
    assert "isn't answering" in w.statusBar().currentMessage()
    t.asleep = False

    def gone(_):
        raise OSError(19, "No such device")
    t.send = gone
    w.refresh()
    wait(w.refresh_button.isEnabled)
    assert not w.connected and not w.tabs.isEnabled()


def test_no_mouse():
    QApplication.instance() or QApplication([])

    def nothing():
        raise MouseNotFound("No Naga V3 Pro found.")
    w = MainWindow(nothing)
    wait(w.refresh_button.isEnabled)
    assert "No Naga" in w.info.text() and not w.tabs.isEnabled()
    w.close()
