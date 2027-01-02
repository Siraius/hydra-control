"""Display names for the profile editor. Window matching always uses the original ID."""
import os
from pathlib import Path
import re
from functools import cached_property


def _read(path):
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            return f.read(2 * 1024 * 1024)
    except (OSError, ValueError):
        return ""


def _libraries():
    home = Path.home()
    data = Path(os.getenv("XDG_DATA_HOME") or home / ".local/share")
    roots = [data / "Steam", home / ".steam/steam", home / ".steam/root",
             home / ".var/app/com.valvesoftware.Steam/data/Steam"]
    paths = {}
    for root in roots:
        folder = root / "steamapps"
        paths[folder] = None
        for path in re.findall(r'"path"\s*"([^"]+)"', _read(folder / "libraryfolders.vdf")):
            if Path(path).is_absolute():
                paths[Path(path) / "steamapps"] = None
    return list(paths)


def steam_id(key):
    result = re.fullmatch(r"steam[_-]app[_-](\d+)", key, re.I)
    return result[1] if result else None


class AppNames:
    def __init__(self):
        self.cache = {}
        self.libraries = None
        data = os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share"
        dirs = (os.getenv("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
        self.desktops = [Path(root) / "applications" for root in [data, *dirs] if root]

    @cached_property
    def games(self):
        from .game_names import game_names
        return game_names()

    def title(self, key):
        if key not in self.cache:
            self.cache[key] = self._resolve(key)
        return self.cache[key]

    def _resolve(self, key):
        if game := steam_id(key):
            if self.libraries is None:
                self.libraries = _libraries()
            for folder in self.libraries:
                manifest = _read(folder / f"appmanifest_{game}.acf")
                if match := re.search(r'"name"\s*"([^"]+)"', manifest):
                    if name := match[1].strip():
                        return name
            if game == "1422450":
                return "Deadlock"
            return f"Steam game {game}"
        if key.casefold() in ("battle.net", "battle.net.exe", "battle.net launcher.exe"):
            return "Battle.net"
        if title := self.games.get(key.casefold()):
            return title
        if "/" not in key:
            for folder in self.desktops:
                entry = _read(folder / f"{key}.desktop")
                main = entry.partition("[Desktop Entry]")[2].split("\n[", 1)[0]
                if match := re.search(r"^Name=(.+)$", main, re.M):
                    if name := match[1].strip():
                        return name
        base = re.sub(r"\.exe$", "", key, flags=re.I).rsplit(".", 1)[-1]
        return " ".join(w.capitalize() if w.islower() else w for w in
                        re.split(r"[_ -]+", base) if w) or key

    def choices(self, watch):
        """Prefer a game-specific class over a shared Wine or Steam executable."""
        def rank(key):
            return (not steam_id(key), key.casefold() not in self.games,
                    key.count(".") < 2, key.lower().endswith(".exe"),
                    -len(key), key.casefold(), key)

        groups = [names for _, names in watch.windows if names]
        if not groups:
            groups = [{name} for name in watch.opened]
        unique = {}
        for group in groups:
            key = min(group, key=rank)
            unique.setdefault(key.casefold(), key)
        return sorted(unique.values(), key=lambda k: (self.title(k).casefold(), k))
