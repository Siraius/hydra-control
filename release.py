"""Standalone installer for Hydra Control stable GitHub releases (stdlib only)."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
import zipfile

REPO = "Siraius/hydra-control"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "hydra-control.zip"
ROOT = Path.home() / ".local/share/hydra-control"
APP = ROOT / "app"
PREVIOUS = ROOT / "previous"
CONFIG = ROOT / "config"
SKIP = CONFIG / "skipped-update"
LIMIT = 8 * 1024 * 1024
FILES = {"install.sh", "update.sh", "uninstall.sh", "release.py",
         "packaging/70-hydra-control.rules", "packaging/hydra-control.desktop"}


def version(text):
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", text, re.ASCII):
        raise ValueError("Expected a stable major.minor.patch version")
    return tuple(map(int, text.split(".")))


def read(path):
    return path.read_text().strip() if path.is_file() else ""


def installed(folder):
    # Legacy installations only recorded a Git commit.
    binary = folder / "hydra-control"
    if binary.is_file():
        with zipfile.ZipFile(binary) as package:
            source = package.read("hydra_control/__init__.py").decode()
    else:
        source = read(folder / "hydra_control/__init__.py")
    match = re.search(r'^__version__ = "([0-9.]+)"$', source, re.M)
    if not match:
        raise ValueError(f"Cannot determine version in {folder}")
    return match[1]


def pack(target):
    """Build a reproducible executable zip from the verified release files."""
    folder = Path(__file__).resolve().parent
    bootstrap = """import os, runpy, sys
# Keep deferred imports on the running version across an update or rollback.
archive_fd = os.open(sys.argv[0], os.O_RDONLY)
sys.path[0] = f"/proc/self/fd/{archive_fd}"
if sys.argv[1:2] == ["--internal-update"]:
    del sys.argv[1]
    runpy.run_module("release", run_name="__main__")
else:
    from hydra_control.__main__ import main
    sys.exit(main())
"""
    with target.open("xb") as stream:
        stream.write(b"#!/usr/bin/python3 -I\n")
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as package:
            def add(name, data):
                package.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)

            add("__main__.py", bootstrap)
            add("release.py", (folder / "release.py").read_bytes())
            for file in sorted((folder / "hydra_control").iterdir()):
                if file.suffix in (".py", ".svg"):
                    add(file.relative_to(folder).as_posix(), file.read_bytes())
    target.chmod(0o755)


def fetch(url):
    with urlopen(url, timeout=30) as response:
        if not response.url.startswith("https://"):
            raise ValueError("Insecure download")
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Download too large")
    return data


def unpack(data, dest, expected):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        total = 0
        for item in archive.infolist():
            name = item.filename
            if name not in FILES and not re.fullmatch(r"hydra_control/[\w-]+\.(py|svg)", name):
                raise ValueError(f"Unexpected archive entry {name}")
            total += item.file_size
            if total > LIMIT:
                raise ValueError("Expanded release too large")
            path = dest / name
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as out:
                out.write(archive.read(item))
    if not all((dest / name).is_file() for name in FILES) or installed(dest) != expected:
        raise ValueError("Incomplete release or wrong version")


def download(info, dest):
    tag = info["tag_name"]
    asset, = [a for a in info["assets"] if a["name"] == ASSET]
    url = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}"
    if asset["browser_download_url"] != url or asset["state"] != "uploaded":
        raise ValueError("Unexpected release source")
    data = fetch(url)
    if asset.get("digest") != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError("GitHub release digest missing or incorrect")
    unpack(data, dest, tag[1:])


def retire_source():
    """Only trash a clean default checkout. Never recursively delete user repositories."""
    source = ROOT.parent / "hydra-control-source"
    if (source.is_symlink() or not (source / ".git").is_dir() or (source / ".git").is_symlink()
            or read(PREVIOUS / "source") != str(source)):
        return

    def git(*args):
        return subprocess.check_output(["git", "-C", source, *args], text=True, timeout=15).strip()

    def tags_are_published():
        tags = git("show-ref", "--tags", "--head")
        local = {tuple(line.split()) for line in tags.splitlines() if "refs/tags/" in line}
        if not local:
            return True
        remote = git("ls-remote", "--tags", "--refs", "origin")
        return local <= {tuple(line.split()) for line in remote.splitlines()}

    try:
        if (git("remote") == "origin" and git("remote", "get-url", "origin") ==
                f"https://github.com/{REPO}.git" and
                git("branch", "--show-current") == "main" and
                git("rev-parse", "HEAD") == git("rev-parse", "origin/main") and
                git("for-each-ref", "--format=%(refname)", "refs/heads", "refs/stash") ==
                "refs/heads/main" and git("worktree", "list", "--porcelain").count("worktree ") == 1 and
                not git("status", "--porcelain", "--ignored", "--untracked-files=all") and
                tags_are_published()):
            subprocess.run(["gio", "trash", "--", source], check=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        print(f"Leaving the old checkout at {source}.")


def undo():
    if not PREVIOUS.is_dir():
        raise ValueError("No previous installation available")
    current = installed(APP)
    target = installed(PREVIOUS)
    swap = APP.with_suffix(".swap")
    if swap.exists():
        raise ValueError(f"Unfinished rollback in {swap}")
    APP.rename(swap)
    try:
        PREVIOUS.rename(APP)
        try:
            swap.rename(PREVIOUS)
        except OSError:
            APP.rename(PREVIOUS)
            raise
    except OSError:
        swap.rename(APP)
        raise
    SKIP.write_text(current if version(current) > version(target) else "")
    print(f"Restored {target}. Restart Hydra Control.")


def update(mode):
    info = json.loads(fetch(API))
    tag = info["tag_name"]
    if info["draft"] or info["prerelease"] or not tag.startswith("v"):
        raise ValueError("Expected a stable release")
    latest = tag[1:]
    number = version(latest)
    current = APP if APP.is_dir() else ROOT
    if ((current / "hydra_control").is_dir() or (current / "hydra-control").is_file()) and (
            number <= version(installed(current)) or latest == read(SKIP)):
        print("No pending updates.")
        return 0
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        download(info, dest)
        args = ["bash", "install.sh"]
        if mode:
            args.append("--auto")
        result = subprocess.run(args, cwd=dest)
        if result.returncode:
            return result.returncode
    if installed(APP) != latest:
        raise ValueError("Installed version mismatch")
    SKIP.unlink(missing_ok=True)
    retire_source()
    return 10 if mode == "--auto" else 0


def main(args):
    if os.geteuid() == 0 or args not in ([], ["--auto"], ["--undo"], ["--bridge"]):
        sys.exit("Run as a normal user: bash update.sh [--auto | --undo]")
    CONFIG.mkdir(parents=True, exist_ok=True)
    mode = args[0] if args else ""
    with (CONFIG / "update.lock").open("a") as lock:
        # The old updater keeps its own lock while calling install.sh.
        if mode != "--bridge":
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 16
        if mode == "--undo":
            undo()
            return 0
        return update(mode)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--pack":
            pack(Path(sys.argv[2]))
        else:
            sys.exit(main(sys.argv[1:]))
    except HTTPError as error:
        print(error, file=sys.stderr)
        sys.exit(14)
    except (URLError, TimeoutError) as error:
        print(error, file=sys.stderr)
        sys.exit(15)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
