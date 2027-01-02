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
    config = tmp_path / ".config/hydra-control"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(r, "APP", app)
    monkeypatch.setattr(r, "PREVIOUS", app.with_suffix(".previous"))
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
    (r.APP / "hydra_control").mkdir(parents=True)
    (r.APP / "hydra_control/__init__.py").write_text('__version__ = "0.6.0"')
    (r.APP / "source").write_text(str(home / "personal-checkout"))
    assert r.main(["--auto"]) == 10
    assert r.installed(r.APP) == r.installed(Path("."))
    assert (r.APP / "version").is_file() and not (r.APP / "source").exists()
    assert r.main(["--auto"]) == 0
    assert r.main(["--undo"]) == 0
    assert r.installed(r.APP) == "0.6.0" and (r.APP / "update.sh").exists()
    assert r.main(["--auto"]) == 0
    assert calls[2:] == [r.API, r.API]
    assert r.main(["--undo"]) == 0
    assert r.installed(r.APP) == r.installed(Path("."))
    assert not list(r.APP.parent.glob("hydra-control.new.*"))


def test_retire_only_clean_managed_clone(home, monkeypatch):
    source = r.APP.parent / "hydra-control-source"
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
