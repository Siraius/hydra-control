"""Read local launcher metadata once per profile editor. Never launch a game."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

_SHARED = {"wine", "wine64", "wine-preloader", "wine64-preloader", "proton", "python",
           "python3", "java", "javaw", "steam", "lutris", "heroic", "battle.net", "battle.net launcher",
           "launcher", "game", "start", "explorer", "cmd", "bash", "sh", "gamescope", "unrealwindow",
           "scummvm", "dosbox", "unityplayer", "rundll32", "electron"}


def _read(path, limit=4194304):
    try:
        if path.is_file() and path.stat().st_size <= limit:
            with path.open("rb") as stream:
                return stream.read(limit)
    except (OSError, ValueError):
        pass
    return b""


def _json(path):
    try:
        return json.loads(_read(path))
    except (ValueError, RecursionError):
        return {}


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _amazon(folder):
    installed = _json(folder / "installed.json")
    if not isinstance(installed, list) or not installed:
        return
    library = _json(folder / "library.json")
    titles = {}
    if isinstance(library, list):
        for entry in library:
            product = entry.get("product") if isinstance(entry, dict) else None
            if isinstance(product, dict) and product.get("id"):
                titles[str(product["id"])] = _text(product.get("title"))
    for game in installed:
        if not isinstance(game, dict):
            continue
        path = _text(game.get("path"))
        title = _text(game.get("title")) or titles.get(str(game.get("id")))
        if title and path.startswith("/"):
            fuel = _json(Path(path) / "fuel.json")
            main = fuel.get("Main") if isinstance(fuel, dict) else None
            if isinstance(main, dict):
                yield _text(main.get("Command")), title


def _heroic(config, prefixes):
    root = config / "heroic"
    yield from _amazon(root / "nile_config/nile")
    for path in (config / "legendary/installed.json", root / "legendaryConfig/legendary/installed.json",
                 root / "gog_store/installed.json", root / "sideload_apps/library.json"):
        records = _json(path)
        if isinstance(records, dict):
            records = records.get("installed", records.get("games", records))
        if isinstance(records, dict):
            records = list(records.values())
        if not isinstance(records, list):
            continue
        for game in records:
            if not isinstance(game, dict) or game.get("is_dlc"):
                continue
            info = game.get("install")
            if not isinstance(info, dict):
                info = game
            title = _text(game.get("title")) or _text(game.get("name"))
            exe = _text(info.get("executable"))
            folder = _text(info.get("install_path"))
            app = str(game.get("app_name", ""))
            if path.parent.name == "gog_store" and app.isdecimal() and folder.startswith("/"):
                data = _json(Path(folder) / f"goggame-{app}.info")
                if isinstance(data, dict):
                    title = title or _text(data.get("name"))
                    tasks = data.get("playTasks")
                    if isinstance(tasks, list):
                        tasks = [t for t in tasks if isinstance(t, dict) and t.get("path")]
                        if tasks:
                            exe = _text(max(tasks, key=lambda t: bool(t.get("isPrimary")))["path"])
            if re.fullmatch(r"[\w-]+", app) and "battle.net" in exe.casefold():
                settings = _json(root / "GamesConfig" / f"{app}.json")
                options = settings.get(app) if isinstance(settings, dict) else None
                if isinstance(options, dict):
                    prefixes.add(_text(options.get("winePrefix")))
            yield exe, title


def _lutris(config, data, prefixes):
    folder = data / "lutris"
    db = folder / "pga.db"
    if not db.is_file():
        return
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.05)) as conn:
            conn.row_factory = sqlite3.Row
            columns = {row[1] for row in conn.execute("PRAGMA table_info(games)")}
            fields = [c for c in ("name", "configpath", "executable", "slug") if c in columns]
            query = "SELECT " + ",".join(fields) + " FROM games"
            if "installed" in columns:
                query += " WHERE installed = 1"
            games = list(map(dict, conn.execute(query)))
    except (sqlite3.Error, ValueError):
        return
    for game in games:
        name = _text(game.get("name"))
        yield _text(game.get("slug")), name
        yield _text(game.get("executable")), name
        key = _text(game.get("configpath")).removesuffix(".yml")
        if not key or "/" in key:
            continue
        for base in (config / "lutris", folder):
            raw = _read(base / "games" / f"{key}.yml", 131072)
            if not raw:
                continue
            # Only plain path scalars from Lutris' game section are needed.
            section = False
            for line in raw.decode(errors="replace").splitlines():
                if line and not line[0].isspace() and not line.startswith("#"):
                    section = line.strip() == "game:"
                elif section:
                    field, _, value = line.strip().partition(":")
                    value = value.strip().strip("'\"")
                    if field == "exe":
                        yield value, name
                    elif field == "prefix":
                        prefixes.add(value)
            break


# Blizzard's Agent stores product codes rather than executable names.
_BLIZZARD = {
    b"wow": ("World of Warcraft", "Wow"),
    b"wow_classic": ("World of Warcraft Classic", "WowClassic"),
    b"wow_classic_era": ("World of Warcraft Classic Era", "WowClassic"),
    b"pro": ("Overwatch 2", "Overwatch"),
    b"fenris": ("Diablo IV", "Diablo IV"),
    b"d3": ("Diablo III", "Diablo III64", "Diablo III"),
    b"osi": ("Diablo II: Resurrected", "D2R"),
    b"hsb": ("Hearthstone", "Hearthstone"),
    b"hero": ("Heroes of the Storm", "HeroesOfTheStorm_x64", "HeroesOfTheStorm"),
    b"s1": ("StarCraft", "StarCraft"),
    b"s2": ("StarCraft II", "SC2_x64", "SC2"),
    b"w3": ("Warcraft III", "Warcraft III"),
    b"codhq": ("Call of Duty HQ", "cod"),
}


def _fields(data):
    """Read just the length-delimited fields of Battle.net's protobuf records."""
    pos = 0

    def number():
        nonlocal pos
        result = 0
        for shift in range(0, 70, 7):
            byte = data[pos]
            pos += 1
            result |= (byte & 127) << shift
            if byte < 128:
                return result
        raise ValueError

    try:
        while pos < len(data):
            field, wire = divmod(number(), 8)
            if wire == 2:
                size = number()
                if size > len(data) - pos:
                    return
                yield field, data[pos:pos + size]
                pos += size
            elif wire == 0:
                number()
            elif wire in (1, 5):
                pos += 8 if wire == 1 else 4
            else:
                return
    except (IndexError, ValueError):
        return


def _battlenet(prefixes):
    for prefix in prefixes:
        if not prefix.startswith("/"):
            continue
        for subdir in ("drive_c", "pfx/drive_c"):
            db = Path(prefix) / subdir / "ProgramData/Battle.net/Agent/product.db"
            for field, record in _fields(_read(db)):
                if field != 1:
                    continue
                product = dict(_fields(record))
                game = _BLIZZARD.get(product.get(2)) or _BLIZZARD.get(product.get(1))
                if game:
                    for exe in game[1:]:
                        yield exe + ".exe", game[0]


def game_names():
    home = Path.home()
    config = Path(os.getenv("XDG_CONFIG_HOME") or home / ".config")
    data = Path(os.getenv("XDG_DATA_HOME") or home / ".local/share")
    flatpak = home / ".var/app"
    lutris = flatpak / "net.lutris.Lutris"
    prefixes = {str(home / path) for path in (".wine", "Games/battlenet", "Games/battle-net",
                                              "Games/battle.net", "Games/Battle.net")}
    prefixes.add(os.getenv("WINEPREFIX", ""))
    names = {}
    sources = (_heroic(config, prefixes),
               _heroic(flatpak / "com.heroicgameslauncher.hgl/config", prefixes),
               _lutris(config, data, prefixes),
               _lutris(lutris / "config", lutris / "data", prefixes),
               _battlenet(prefixes))
    for source in sources:
        for path, title in source:
            key = path.replace("\\", "/").rsplit("/", 1)[-1].casefold()
            stem = key.removesuffix(".exe")
            if not title or not stem or stem in _SHARED:
                continue
            for alias in (key, stem):
                names.setdefault(alias, {}).setdefault(title.casefold(), title)
    # A shared executable cannot identify two different games.
    return {k: next(iter(v.values())) for k, v in names.items() if len(v) == 1}
