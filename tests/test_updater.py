import pytest

pytest.importorskip("PySide6.QtWidgets")
from hydra_control.updater import Updater, source_folder
from test_ui import app, wait


def script(folder, body):
    folder.mkdir(exist_ok=True)
    (folder / "update.sh").write_text(body)
    return folder


@pytest.mark.parametrize("code, said", [
    (0, None), (15, None), (10, "updated"), (11, "changes of your own"), (12, "failed its tests"),
    (13, "password"), (14, "GitHub refused"), (1, "Details")])
def test_outcomes(tmp_path, code, said):
    app()
    folder = script(tmp_path / "my project", f'[ "$1" = --auto ] && echo hi && exit {code}')
    u = Updater(folder, tmp_path / "x" / "log", delay=0, poll=5)
    heard = []
    u.updated.connect(lambda: heard.append("updated"))
    u.problem.connect(heard.append)
    for _ in range(2):  # a repeated problem is only mentioned once
        wait(lambda: u._process)
        wait(lambda: not u._process)
        u.check()
    wait(lambda: not u._process)
    assert (tmp_path / "x" / "log").read_text() == "hi\n"
    if said is None:
        assert not heard
    else:
        assert said in heard[0] and (code == 10 or len(heard) == 1)


def test_restart_button(window, monkeypatch):
    from hydra_control import window as module
    started = []
    monkeypatch.setattr(module.QProcess, "startDetached", lambda *a: started.append(a))
    u = Updater(None, None, window, delay=10**6)
    window.use_updater(u)
    assert not window.restart.isVisible()
    u.updated.emit()
    assert window.restart.isVisible()
    window.restart.click()
    assert started and not window.isVisible() and window.worker.isFinished()


def test_source_folder(tmp_path):
    assert source_folder(tmp_path) is None  # a copy that wasn't installed from a clone
    project = script(tmp_path / "p", "")
    (tmp_path / "source").write_text(f"{project}\n")
    assert source_folder(tmp_path) is None
    (project / ".git").mkdir()
    assert source_folder(tmp_path) == project


@pytest.mark.parametrize("code, result", [(0, "No pending"), (15, "Unable to reach"), (10, "installed")])
def test_settings_manual_check(window, tmp_path, code, result):
    folder = script(tmp_path / "project", f'[ "$1" = --auto ] && exit {code}')
    updater = Updater(folder, tmp_path / "log", window, delay=10**6, poll=5)
    window.use_updater(updater)
    window.settings_button.click()
    page = window.settings
    page.check.click()
    assert not page.check.isEnabled() and "Checking" in page.status.text()
    wait(lambda: updater._process is None)
    assert result in page.status.text()
    assert page.check.isEnabled() == (code != 10)
    page.close()
    assert window.restart.isVisible() == (code == 10)
