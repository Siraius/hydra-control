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
