"""Runs the project's update script in the background and reports what came of it."""
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

UPDATED = 10
_MESSAGES = {
    12: "The update failed its startup check. Your current installation was kept.",
    16: "Another update is in progress.",
    13: "An update needs your password. Run: bash {folder}/update.sh",
    14: "GitHub refused the update check. Details: {log}",
    15: "",  # offline: nothing worth interrupting for
}


def update_folder(installed=None):
    """Locate the stable update script for a ZipApp or a legacy install."""
    if installed is None:
        if hasattr(__loader__, "archive"):
            installed = Path(sys.argv[0]).absolute()
        else:
            installed = Path(__file__).parents[1]
    if installed.name == "hydra-control" and installed.is_file():
        folder = installed.parent.parent
        if installed.parent.name == "app" and (folder / "update.sh").is_file():
            return folder
    if all((installed / name).is_file() for name in ("version", "release.py")):
        if (installed.parent / "update.sh").is_file() and installed.name == "app":
            return installed.parent
    return None


class Updater(QObject):
    status = Signal(str, bool)
    updated = Signal()
    problem = Signal(str)

    def __init__(self, folder, log, parent=None, delay=3000, poll=1000):
        super().__init__(parent)
        self.folder, self.log = folder, log
        self._process, self._said = None, None
        self._poll = QTimer(self, interval=poll)
        self._poll.timeout.connect(self._look)
        self._again = QTimer(self, interval=6 * 3600 * 1000)
        self._again.timeout.connect(self.check)
        self._again.start()
        QTimer.singleShot(delay, self, self.check)

    def check(self):
        if self._process:
            return
        try:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log, "w") as out:
                # On its own, with a file for its output: closing the app can't cut it short.
                self._process = subprocess.Popen(
                    ["nice", "bash", self.folder / "update.sh", "--auto"], stdout=out, stderr=out,
                    stdin=subprocess.DEVNULL, start_new_session=True, env=dict(os.environ))
        except OSError as e:
            self._say(f"Could not check for updates: {e.strerror or e}")
            return
        self.status.emit("Checking for updates…", True)
        self._poll.start()

    def _look(self):
        code = self._process.poll()
        if code is None:
            return
        self._poll.stop()
        self._process = None
        if code == UPDATED:
            self.updated.emit()
        elif code == 0:
            self.status.emit("No pending updates.", False)
        elif code == 15:
            self.status.emit("Unable to reach GitHub. Check your connection and try again.", False)
        else:
            self._say(_MESSAGES.get(code, "The update didn't work. Details: {log}").format(
                folder=self.folder, log=self.log))

    def _say(self, text):
        self.status.emit(text, False)
        if text and text != self._said:  # once per session
            self._said = text
            self.problem.emit(text)
