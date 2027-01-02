import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

import release as r
from build_release import build


@pytest.fixture
def home(tmp_path, monkeypatch):
    app = tmp_path / ".local/share/hydra-control"
    config = app / "config"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(r, "ROOT", app)
    monkeypatch.setattr(r, "APP", app / "app")
    monkeypatch.setattr(r, "PREVIOUS", app / "previous")
    monkeypatch.setattr(r, "CONFIG", config)
    monkeypatch.setattr(r, "SKIP", config / "skipped-update")
    return tmp_path


def metadata(data):
    tag = "v" + r.installed(Path("."))
    return dict(tag_name=tag, draft=False, prerelease=False, assets=[dict(
        name=r.ASSET, state="uploaded", digest="sha256:" + hashlib.sha256(data).hexdigest(),
        browser_download_url=f"https://github.com/{r.REPO}/releases/download/{tag}/{r.ASSET}")])


def test_package_and_digest(tmp_path, monkeypatch):
    target = tmp_path / "app.zip"
    build(target)
    data = target.read_bytes()
    info = metadata(data)
    dest = tmp_path / "dist"
    dest.mkdir()
    monkeypatch.setattr(r, "fetch", lambda url: data + b"tampered")
    with pytest.raises(ValueError, match="digest"):
        r.download(info, dest)
    assert not list(dest.iterdir())
    monkeypatch.setattr(r, "fetch", lambda url: data)
    r.download(info, dest)
    assert (dest / "hydra_control/gear.svg").exists()
    assert not (dest / "tests").exists()
    with pytest.raises(ValueError, match="Tag"):
        build(target, "v0.0.0")


def test_archive_traversal(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as package:
        package.writestr("../outside", b"bad")
    with pytest.raises(ValueError, match="Unexpected"):
        r.unpack(buf.getvalue(), tmp_path, "0.7.0")


def test_install_rollback_and_skip(home, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    if os.geteuid() == 0:
        pytest.skip("installer requires an unprivileged account")
    # Exercise the real installer against a private home, interpreter and udev rule.
    bundle = home / "app.zip"
    build(bundle)
    data = bundle.read_bytes()
    calls = []

    def fetch(url):
        calls.append(url)
        return json.dumps(metadata(data)) if url == r.API else data

    monkeypatch.setattr(r, "fetch", fetch)
    unpack = r.unpack

    def stage(data, dest, version):
        unpack(data, dest, version)
        script = dest / "install.sh"
        text = script.read_text().replace("/usr/bin/python3", sys.executable)
        text = text.replace("/etc/udev/rules.d/", str(dest / "packaging") + "/")
        script.write_text(text.replace("sudo ", "false "))

    monkeypatch.setattr(r, "unpack", stage)
    (r.ROOT / "hydra_control").mkdir(parents=True)
    (r.ROOT / "hydra_control/__init__.py").write_text('__version__ = "0.6.0"')
    (r.ROOT / "source").write_text(str(home / "personal-checkout"))
    legacy = home / ".config/hydra-control"
    legacy.mkdir(parents=True)
    (legacy / "library.json").write_text("profiles")
    (legacy / "original-buttons.json").write_text("bindings")
    (legacy / "original-settings.json").write_text("settings")
    (legacy / "update.log").write_text("log")
    (r.ROOT.with_suffix(".previous") / "hydra_control").mkdir(parents=True)
    (r.ROOT.with_suffix(".previous") / "hydra_control/__init__.py").touch()
    assert r.main(["--auto"]) == 10
    assert r.installed(r.APP) == r.installed(Path("."))
    assert not legacy.exists() and not r.ROOT.with_suffix(".previous").exists()
    assert (r.CONFIG / "library.json").read_text() == "profiles"
    assert (r.ROOT / "backups/original-settings.json").read_text() == "settings"
    assert (r.ROOT / "logs/update.log").read_text() == "log"
    binary = r.APP / "hydra-control"
    assert os.access(binary, os.X_OK) and zipfile.is_zipfile(binary)
    assert not (r.APP / "source").exists()
    # The running legacy updater can still verify the new version and restart it.
    assert (r.APP / "hydra_control/__init__.py").is_file()
    env = dict(os.environ, PYTHONPATH=str(r.APP))
    assert subprocess.check_output([sys.executable, "-P", "-m", "hydra_control", "--version"],
                                   env=env, text=True).strip() == r.installed(r.APP)
    assert subprocess.check_output([home / ".local/bin/hydra-control", "--version"],
                                   text=True).strip() == r.installed(r.APP)
    assert r.main(["--auto"]) == 0
    assert r.main(["--undo"]) == 0
    assert r.installed(r.APP) == "0.6.0" and (r.ROOT / "update.sh").exists()
    assert r.main(["--auto"]) == 0
    assert calls[2:] == [r.API, r.API]
    assert r.main(["--undo"]) == 0
    assert r.installed(r.APP) == r.installed(Path("."))
    assert not list(r.ROOT.glob("app.new.*"))
    env = dict(os.environ, PYTHONPATH=str(binary))
    subprocess.run([sys.executable, "-P", "-c",
                    "from hydra_control.storage import finish_upgrade; finish_upgrade()"],
                   env=env, check=True)
    assert list(r.APP.iterdir()) == [binary]
    assert subprocess.run(["bash", r.ROOT / "update.sh", "--undo"]).returncode == 0
    assert r.installed(r.APP) == "0.6.0"
    subprocess.run(["bash", r.ROOT / "update.sh", "--undo"], check=True)
    assert r.installed(r.APP) == r.installed(Path("."))
    assert {f.name for f in r.ROOT.iterdir()} == {
        "app", "previous", "config", "backups", "logs", "update.sh", "uninstall.sh"}
    uninstall = (r.ROOT / "uninstall.sh").read_text().replace("sudo ", "true ")
    subprocess.run(["bash", "-c", uninstall], check=True)
    assert {f.name for f in r.ROOT.iterdir()} == {"config", "backups"}
    assert (r.CONFIG / "library.json").read_text() == "profiles"
    assert (r.ROOT / "backups/original-buttons.json").read_text() == "bindings"


def test_retire_only_clean_managed_clone(home, monkeypatch):
    source = r.ROOT.parent / "hydra-control-source"
    r.PREVIOUS.mkdir(parents=True)
    (r.PREVIOUS / "source").write_text(str(source))
    source.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", source, *args], check=True)

    git("init", "-b", "main")
    git("remote", "add", "origin", f"https://github.com/{r.REPO}.git")
    (source / ".gitignore").write_text("private\n")
    git("add", ".gitignore")
    git("-c", "user.name=Tester", "-c", "user.email=test@example.org", "commit", "-m", "initial")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    gio = home / "gio"
    gio.write_text('#!/bin/sh\necho "$@" > "$HOME/trashed"\n')
    gio.chmod(0o755)
    monkeypatch.setenv("PATH", f"{home}:{os.environ['PATH']}")
    for name in ("private", "untracked"):
        (source / name).touch()
        r.retire_source()
        assert not (home / "trashed").exists()
        (source / name).unlink()
    git("branch", "personal")
    r.retire_source()
    assert not (home / "trashed").exists()
    git("branch", "-d", "personal")
    r.retire_source()
    assert (home / "trashed").read_text().strip() == f"trash -- {source}"


@pytest.mark.parametrize("tag", ["v0.1.0", "v0.7.0"])
def test_no_downgrade_or_reinstall(home, monkeypatch, tag):
    folder = r.APP / "hydra_control"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text('__version__ = "0.7.0"')

    def fetch(url):
        assert url == r.API
        return json.dumps(dict(tag_name=tag, draft=False, prerelease=False))

    monkeypatch.setattr(r, "fetch", fetch)
    assert r.update("--auto") == 0


def test_failed_startup_keeps_previous(home, monkeypatch):
    folder = r.APP / "hydra_control"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text('__version__ = "0.6.0"')
    monkeypatch.setattr(r, "fetch", lambda url: json.dumps(metadata(b"")))
    staged = []

    def download(info, dest):
        staged.append(dest)
        (dest / "install.sh").write_text("exit 12")

    monkeypatch.setattr(r, "download", download)
    assert r.update("--auto") == 12
    assert r.installed(r.APP) == "0.6.0"
    assert not staged[0].exists()


def test_migration_waits_for_legacy_updater_and_preserves_conflicts(home, monkeypatch):
    import fcntl

    from hydra_control import storage

    legacy = home / "custom-config/hydra-control"
    legacy.mkdir(parents=True)
    monkeypatch.setattr(storage, "LEGACY", legacy)
    monkeypatch.setattr(storage, "ROOT", r.ROOT)
    monkeypatch.setattr(storage, "CONFIG", r.CONFIG)
    monkeypatch.setattr(storage, "BACKUPS", r.ROOT / "backups")
    monkeypatch.setattr(storage, "LOGS", r.ROOT / "logs")
    (legacy / "personal").write_text("mine")
    (legacy / "original-buttons.json").write_text("older")
    with (legacy / "update.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        storage.migrate()
        assert (legacy / "original-buttons.json").exists()
        (legacy / "library.json").write_text("last edit")
    (storage.BACKUPS / "original-buttons.json").write_text("newer")
    storage.finish_upgrade()
    storage.finish_upgrade()
    assert (r.CONFIG / "library.json").read_text() == "last edit"
    assert (storage.BACKUPS / "original-buttons.json").read_text() == "newer"
    assert [p.read_text() for p in storage.BACKUPS.glob("legacy-*/original-buttons.json")] == ["older"]
    assert (legacy / "personal").read_text() == "mine"


def test_release_version_order():
    assert r.version("0.8.0") < r.version("0.8.1") < r.version("0.9.0") < r.version("0.10.0")
    assert r.version("0.10.0") < r.version("1.0.0")
    for text in ("v0.8.0", "0.08.0", "0.8", "0.8.0-beta", "0.8.0+build"):
        with pytest.raises(ValueError):
            r.version(text)


def test_zipapp_tray_start_and_reopen_after_update(home):
    pytest.importorskip("PySide6.QtWidgets")
    r.APP.mkdir(parents=True)
    (r.ROOT / "update.sh").touch()
    program = r.APP / "hydra-control"
    r.pack(program)
    r.pack(home / "other")
    assert program.read_bytes() == (home / "other").read_bytes()
    # Exercise the entry point with an emulated desktop tray. Move the archive
    # before the first UI import, as the updater does when switching versions.
    code = """
import runpy, sys, time
from pathlib import Path
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from PySide6.QtCore import QCoreApplication, QEvent

def run():
    from hydra_control.window import MainWindow
    from hydra_control.updater import update_folder
    app = QApplication.instance()
    window = next(w for w in app.topLevelWidgets() if isinstance(w, MainWindow))
    def wait():
        until = time.monotonic() + 5
        while window.worker.pending:
            app.processEvents()
            time.sleep(.002)
            assert time.monotonic() < until
    try:
        wait()
        assert window.connected and window.pages is None and window.tray.isVisible()
        assert 'hydra_control.pages' not in sys.modules
        exe = Path(sys.argv[0])
        assert update_folder() == exe.parent.parent
        exe.rename(exe.with_name("previous"))
        for _ in range(3):
            window.reveal()
            wait()
            assert window.pages.count() == 5 and not window.settings_button.icon().isNull()
            window.close()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            assert window.pages is None and window.worker.isRunning()
    finally:
        window.quit()
    return 0

QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: True)
QApplication.exec = staticmethod(run)
sys.argv = [sys.argv[1], "--tray", "--demo"]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    subprocess.run([sys.executable, "-I", "-c", code, str(program)], cwd=home,
                   env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), check=True, timeout=20)
