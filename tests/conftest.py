import pytest


@pytest.fixture
def window(tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    from test_ui import app, wait

    from hydra_control.demo import DemoTransport
    from hydra_control.mouse import Mouse
    from hydra_control.window import MainWindow
    app()
    t = DemoTransport()
    w = MainWindow(lambda: Mouse(t, sleep=lambda _: None), tmp_path / "backup.json")
    w.transport = t
    w.show()
    wait(lambda: not w.busy)
    yield w
    w.close()
    w.deleteLater()
