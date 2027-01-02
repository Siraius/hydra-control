import json
import subprocess

import pytest

pytest.importorskip("PySide6.QtWidgets")
from test_ui import wait

from hydra_control import library
from hydra_control.app_watch import SCRIPT
from hydra_control.auto_profiles import LinkDialog, match


def setup_rules(w):
    w._store_profile("Desktop")
    lib = w.library
    for name, hz in (("Gaming", 500), ("Work", 125)):
        lib.profiles[name] = dict(library.snapshot(w.state), poll_rate=hz)
    lib.links = {"steam_app_123": ["Gaming", "running"], "editor": ["Work", "focus"]}
    lib.automatic = True
    w.auto.watch.ready = True
    w.auto.watch.opened = {"STEAM_APP_123", "editor"}


def evaluate(w):
    w.auto.evaluate()
    wait(lambda: not w.busy and not w.auto.switching and not w.reading_dpi)


def test_focus_over_running_and_restore(window):
    w = window
    setup_rules(w)
    w.hide()
    w.library.active = None
    before = library.snapshot(w.state)
    evaluate(w)
    assert w.library.active == "Gaming" and w.state.poll_rate == 500
    assert w.transport.values[0, 5] == [2]
    w.auto.watch.focused = {"Editor"}
    evaluate(w)
    assert w.library.active == "Work" and w.state.poll_rate == 125
    w.auto.watch.focused.clear()
    evaluate(w)
    assert w.state.poll_rate == 500
    w.transport.sent.clear()
    evaluate(w)
    assert not w.transport.sent
    w.auto.watch.opened = {"editor"}
    evaluate(w)
    assert w.library.active is None and w.library.return_to is None
    assert library.snapshot(w.state) == before
    assert w.transport.values[0, 5] == [1]


def test_drafts_manual_override_and_disable(window):
    w = window
    setup_rules(w)
    w.buttons.save.setEnabled(True)
    evaluate(w)
    assert w.library.active == "Desktop" and not w.library.return_to
    w.buttons.save.setEnabled(False)
    evaluate(w)
    assert w.library.active == "Gaming"
    w._use_profile("Desktop")
    wait(lambda: not w.busy)
    evaluate(w)
    assert w.library.active == "Desktop" and not w.library.return_to
    w.auto.watch.focused = {"editor"}
    evaluate(w)
    assert w.library.active == "Work"
    w.library.automatic = False
    w.auto.sync()
    evaluate(w)
    assert w.library.active == "Desktop" and w.state.poll_rate == 1000


def test_rules_and_recovery_survive_restart(window, tmp_path):
    w = window
    path = tmp_path / "library.json"
    w.library.path = path
    setup_rules(w)
    evaluate(w)
    lib = library.Library(path)
    assert lib.automatic and lib.active == "Gaming"
    assert lib.return_to["settings"]["poll_rate"] == 1000
    lib.relink("Desktop", "Default")
    assert lib.return_to["name"] == "Default"
    lib.relink("Gaming", "Game")
    assert lib.links["steam_app_123"] == ["Game", "running"]
    lib.relink("Game")
    lib.relink("Work")
    assert not lib.links and not lib.automatic
    w.auto.last = object()
    w.auto.watch.opened.clear()
    evaluate(w)
    assert library.Library(path).return_to is None


def test_dialog(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QInputDialog
    from hydra_control.auto_profiles import AppPicker
    setup_rules(window)
    watch = window.auto.watch
    watch.windows = [(123, {"deadlock.exe", "steam_app_1422450", "wine64"}),
                     (234, {"org.kde.kdenlive", "kdenlive"})]
    dialog = LinkDialog(window, watch)
    picker = AppPicker(dialog)
    assert picker.list.count() == 2
    picker.search.setText("dead")
    assert picker.list.currentItem().text() == "Deadlock"
    picker.choose()
    assert picker.key == "steam_app_1422450"
    key = "steam_app_123"
    profile, mode = dialog.controls[key]
    profile.setCurrentText("Work")
    mode.setCurrentIndex(0)
    assert dialog.links[key] == ["Work", "focus"]
    assert window.library.links[key] == ["Gaming", "running"]
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("My game", True))
    dialog.rename(key)
    assert dialog.aliases[key] == "My game"
    assert dialog.links[key] == ["Work", "focus"]
    window.library.path = tmp_path / "library.json"
    window.library.aliases = dict(dialog.aliases)
    window.library.save()
    assert library.Library(window.library.path).aliases[key] == "My game"
    dialog.unlink(key)
    assert key not in dialog.links and key not in dialog.aliases
    assert key in window.library.links
    dialog.reject()


def test_names_from_local_library(tmp_path, monkeypatch):
    from hydra_control.app_names import AppNames
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    steam = tmp_path / "Steam/steamapps"
    steam.mkdir(parents=True)
    drive = tmp_path / "second drive"
    (drive / "steamapps").mkdir(parents=True)
    (steam / "libraryfolders.vdf").write_text(f'"path"  "{drive}"')
    (drive / "steamapps/appmanifest_123.acf").write_text('"name"  "Example Game"')
    apps = tmp_path / "applications"
    apps.mkdir()
    (apps / "org.example.editor.desktop").write_text(
        "[Desktop Entry]\nName=Example Studio\n[Desktop Action New]\nName=New window")
    names = AppNames()
    assert names.title("STEAM_APP_123") == "Example Game"
    assert names.title("steam_app_1422450") == "Deadlock"
    assert names.title("org.example.editor") == "Example Studio"
    assert names.title("custom_game.exe") == "Custom Game"
    assert names.title("steam_app_456") == "Steam game 456"


def test_watch_process_after_last_window(window):
    watch = window.auto.watch
    with subprocess.Popen(["sleep", "10"]) as child:
        try:
            watch.bus = object()
            game = [child.pid, "game.desktop", "Steam_App_123", ""]
            watch.Changed(json.dumps([game, [game]]))
            assert "game" in watch.focused
            watch.set_running_rules({"steam_app_123"})
            assert child.pid in watch.processes
            watch.Changed("[null, []]")
            assert watch.running() == {"steam_app_123"}
            child.terminate()
            wait(lambda: not watch.running())
        finally:
            watch.bus = None
            child.kill()


def test_kwin_script(window):
    engine = pytest.importorskip("PySide6.QtQml").QJSEngine()
    result = engine.evaluate("""
        const SERVICE = ":1.1", PATH = "/windows";
        var data;
        function callDBus(s,p,i,m,payload) { data = payload; }
        const event = {connect: function(f) { this.fire = f; }};
        var game = {pid: 123, normalWindow: true, resourceClass: "game", caption: "Private"};
        var workspace = {windowList: () => [game, {normalWindow: false}],
                           activeWindow: game, windowActivated: event, windowAdded: event,
                           windowRemoved: event};
    """ + SCRIPT + "\ndata;")
    assert not result.isError(), result.toString()
    game = [123, "", "game", ""]
    assert json.loads(result.toString()) == [game, [game]]
    assert json.loads(engine.evaluate("workspace.windowRemoved.fire(game); data;").toString()) == [None, []]


def test_exact_match_and_order():
    links = {"a": ["First", "running"], "b": ["Second", "running"]}
    assert match(links, {"B"}, {"a", "b"}) == "Second"
    assert match(links, set(), {"a", "b"}) == "First"
    assert match(links, {"ab"}, {"abc"}) is None

def test_physical_dpi_restored_with_monitoring_off(window):
    w = window
    setup_rules(w)
    w.hide()
    w.set_background_dpi(False)
    w.transport.values[4, 5] = [0, 3, 32, 3, 32, 0, 0]  # 800 DPI selected on mouse
    evaluate(w)
    assert w.state.dpi.active == 2
    assert w.library.return_to["settings"]["dpi"]["active"] == 1
    w.auto.watch.opened.clear()
    evaluate(w)
    assert w.state.dpi.active == 1
    assert w.transport.values[4, 5][1:3] == [3, 32]


def test_brief_focus_changes_and_waking(window):
    w = window
    setup_rules(w)
    w.auto.watch.focused = {"editor"}
    w.auto.watch.changed.emit()
    assert w.auto.timer.isActive()
    w.auto.watch.focused.clear()
    w.auto.watch.changed.emit()
    assert not w.library.return_to
    w.transport.asleep = True
    evaluate(w)
    assert w.mouse_asleep and not w.library.return_to
    w.transport.asleep = False
    w._show_battery(75, False)
    wait(lambda: w.library.active == "Gaming" and not w.busy)
    assert w.library.return_to["name"] == "Desktop"


def test_failed_save_prevents_mouse_changes(window, monkeypatch):
    w = window
    setup_rules(w)
    monkeypatch.setattr(w, "_save_library", lambda: False)
    evaluate(w)
    assert not w.library.return_to and w.state.poll_rate == 1000
    assert w.transport.values[0, 5] == [1]


def test_dpi_popup_follows_automatic_profile_in_tray(window, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from hydra_control import tray

    w = window
    setup_rules(w)
    w.library.profiles["Gaming"]["dpi"]["active"] = 1
    messages = []
    monkeypatch.setattr(QApplication, "platformName", lambda: "wayland")
    monkeypatch.setattr(w, "_plasma_osd", lambda text: messages.append(text) or True)
    w.tray = tray.create(w)
    w.tray.show()
    w.close()
    wait(lambda: w.pages is None)
    evaluate(w)
    w.auto.watch.opened.clear()
    evaluate(w)
    assert messages == ["DPI 800 · Gaming", "DPI 1,600 · Desktop"]
    assert w.pages is None
    w.quit()


def test_reconnected_mouse_settings_restored_after_game(window):
    w = window
    setup_rules(w)
    w.transport.values[0, 5] = [8]  # 125 Hz while disconnected
    w.settings_stale = True
    evaluate(w)
    wait(lambda: w.library.active == "Gaming" and not w.busy)
    assert w.library.return_to["settings"]["poll_rate"] == 125
    w.auto.watch.opened.clear()
    evaluate(w)
    assert w.state.poll_rate == 125 and w.transport.values[0, 5] == [8]
