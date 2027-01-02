"""Persistent user data lives outside both swappable app directories."""
import fcntl
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path.home() / ".local/share/hydra-control"
CONFIG = ROOT / "config"
BACKUPS = ROOT / "backups"
LOGS = ROOT / "logs"
LEGACY = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "hydra-control"


def migrate():
    for folder in (CONFIG, BACKUPS, LOGS):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not LEGACY.is_dir() or LEGACY.is_symlink() or LEGACY.samefile(CONFIG):
        return
    # The 0.7 updater may still be writing the log. Finish on the next launch.
    lock = LEGACY / "update.lock"
    if lock.is_symlink():
        return
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        for name, folder in (
            ("original-buttons.json", BACKUPS), ("original-settings.json", BACKUPS),
            ("library.json", CONFIG), ("library.unreadable.json", CONFIG),
            ("skipped-update", CONFIG), ("update.log", LOGS),
        ):
            src, dst = LEGACY / name, folder / name
            if src.is_symlink() or not src.is_file():
                continue
            if dst.is_symlink() or dst.exists():
                # Preserve conflicting copies instead of overwriting newer data.
                dst = Path(tempfile.mkdtemp(prefix="legacy-", dir=BACKUPS)) / name
            shutil.move(src, dst)
        lock.unlink()
    try:
        LEGACY.rmdir()
    except OSError:
        pass  # Leave unrelated user files alone.


def finish_upgrade():
    link = ROOT / "hydra_control"
    if link.is_symlink() and link.readlink() == Path("app/hydra_control"):
        link.unlink()
    migrate()
