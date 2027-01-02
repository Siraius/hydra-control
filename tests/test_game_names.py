import json
import sqlite3
from types import SimpleNamespace

import pytest

from hydra_control.app_names import AppNames


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("WINEPREFIX", raising=False)
    return tmp_path


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def products(prefix, *codes):
    db = prefix / "drive_c/ProgramData/Battle.net/Agent/product.db"
    db.parent.mkdir(parents=True)
    data = bytearray()
    for code in codes:
        record = b"\x0a\x03uid\x12" + bytes([len(code)]) + code
        data.extend(b"\x0a" + bytes([len(record)]) + record)
    db.write_bytes(data)
    return db


def test_heroic_names_and_picker(home):
    root = home / "config/heroic"
    installed = root / "legendaryConfig/legendary/installed.json"
    write(installed, {"a": {"title": "Example World", "executable": r"bin\Example-Win64.exe"}})
    write(root / "sideload_apps/library.json",
          {"games": [{"title": "Space Run", "install": {"executable": "/opt/games/sr"}}]})
    write(root / "gog_store/installed.json",
          {"installed": [{"app_name": "123", "install_path": str(home / "game")}]})
    write(home / "game/goggame-123.info", {"name": "Example Adventure", "playTasks": [
        {"path": "setup.exe"}, {"path": "bin/adv.exe", "isPrimary": True}]})
    names = AppNames()
    watch = SimpleNamespace(windows=[(1, {"com.heroicgameslauncher.hgl", "Example-Win64.exe", "wine"})])
    assert names.choices(watch) == ["Example-Win64.exe"]
    assert names.title("EXAMPLE-win64.exe") == "Example World"
    assert names.title("sr") == "Space Run"
    assert names.title("ADV") == "Example Adventure"
    assert "setup.exe" not in names.games
    installed.unlink()
    assert names.title("Example-Win64") == "Example World"
    assert "example-win64" not in AppNames().games


@pytest.mark.parametrize("flatpak", [False, True])
def test_lutris_and_battlenet_prefix(home, flatpak):
    root = home / ".var/app/net.lutris.Lutris" if flatpak else home
    folder = root / "data/lutris"
    folder.mkdir(parents=True)
    db = folder / "pga.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE games(name,slug,executable,configpath,installed)")
    conn.executemany("INSERT INTO games VALUES(?,?,?,?,?)", [
        ("Some Game", "some-game", "/usr/bin/sg", None, 1),
        ("Another Game", None, None, "another", 1),
        ("Battle.net", None, None, "blizzard", 1),
        ("Gone", None, "removed.exe", None, 0)])
    conn.commit()
    conn.close()
    original = db.read_bytes()
    configs = root / "config/lutris/games"
    configs.mkdir(parents=True)
    (configs / "another.yml").write_text("game:\n  exe: 'games/Another-Win64.exe'\n")
    prefix = home / "Other drive/Blizzard"
    (configs / "blizzard.yml").write_text(f"game:\n  exe: Battle.net.exe\n  prefix: {prefix}\n")
    products(prefix, b"pro", b"fenris", b"unknown")
    names = AppNames()
    assert names.title("sg") == "Some Game"
    assert names.title("Another-Win64.exe") == "Another Game"
    assert names.title("overwatch.exe") == "Overwatch 2"
    assert names.title("diablo iv.exe") == "Diablo IV"
    assert "removed.exe" not in names.games
    assert "battle.net.exe" not in names.games
    assert db.read_bytes() == original


def test_flatpak_and_ambiguous_executables(home):
    path = home / ".var/app/com.heroicgameslauncher.hgl/config/heroic/sideload_apps/library.json"
    write(path, {"games": [{"title": title, "install": {"executable": exe}}
                           for title, exe in [("First", "same.exe"), ("Second", "same.exe"),
                                              ("Third", "wine64"), ("Another", "other.exe")]]})
    names = AppNames()
    assert names.title("other.exe") == "Another"
    assert "same.exe" not in names.games and "wine64" not in names.games


def test_bad_metadata_does_not_break_other_names(home):
    db = products(home / ".wine", b"wow")
    db.write_bytes(db.read_bytes() + b"\x0a\x80")
    write(home / "data/lutris/pga.db", "invalid")
    write(home / "config/heroic/gog_store/installed.json", {"installed": [None, {"title": []}]})
    assert AppNames().title("WoW.exe") == "World of Warcraft"
    db.write_bytes(b"\x80" * 12)
    assert AppNames().title("sample-game.exe") == "Sample Game"


def test_heroic_amazon_and_battle_net(home):
    root = home / "config/heroic"
    nile = root / "nile_config/nile"
    write(nile / "installed.json", [{"id": "123", "path": str(home / "Amazon")}])
    write(nile / "library.json", [{"product": {"id": "123", "title": "Example Quest"}}])
    write(home / "Amazon/fuel.json", {"Main": {"Command": r"bin\Quest64.exe"}})
    write(root / "sideload_apps/library.json", {"games": [{"title": "Battle.net", "app_name": "test",
                                                          "install": {"executable": "Battle.net.exe"}}]})
    prefix = home / "My Games"
    write(root / "GamesConfig/test.json", {"test": {"winePrefix": str(prefix)}})
    products(prefix / "pfx", b"osi")
    names = AppNames()
    assert names.title("quest64.exe") == "Example Quest"
    assert names.title("D2R.exe") == "Diablo II: Resurrected"
    assert names.title("Battle.net.exe") == "Battle.net"
