"""Macros, the Hypershift layer and profiles, without the interface."""
import pytest

from hydra_control import actions, library, macros
from hydra_control.demo import DemoTransport
from hydra_control.library import FIRST_ID, Library
from hydra_control.mouse import HYPERSHIFT, Dpi, Light, Mouse, MouseAsleep, MouseError


@pytest.fixture
def mouse():
    return Mouse(DemoTransport(), sleep=lambda _: None)


def test_macro_bytes():
    assert macros.encode(macros.tap(["Ctrl"], "C")) == bytes.fromhex(
        "01e0 0106 1114 0206 02e0 1114")
    assert macros.encode([("wait", 255), ("wait", 256)]) == bytes.fromhex("11ff 120100")
    # Two mouse buttons share one state byte.
    assert macros.encode([("mouse", 1, True), ("mouse", 2, True), ("mouse", 1, False),
                          ("mouse", 2, False)]) == bytes.fromhex("0801 0803 0802 0800")


def test_macro_never_leaves_anything_held():
    assert macros.encode([("key", 4, True), ("key", 0xE1, True), ("mouse", 1, True)]) == \
        bytes.fromhex("0104 01e1 0801 0800 02e1 0204")


@pytest.mark.parametrize("steps", [[], [("wait", 0)], [("wait", 60001)],
                                   [("wait", 1000)] * 1400])
def test_macro_limits(steps):
    with pytest.raises(ValueError):
        macros.encode(steps)


def test_action_bytes():
    assert actions.media("Play / pause") == bytes.fromhex("0a0200cd000000")
    assert actions.media("Calculator") == bytes.fromhex("0a020192000000")
    assert actions.macro(0x4801, times=3) == bytes.fromhex("03034801030000")
    assert actions.macro(0x4801, actions.MACRO_TOGGLE) == bytes.fromhex("05024801000000")
    assert actions.describe(actions.OFF) == "Off"
    assert actions.describe(actions.factory(0x39)) == "Hypershift"
    for name in actions.MEDIA_KEYS:
        assert actions.describe(actions.media(name)) == name


def test_hypershift_layer_is_separate(mouse):
    mouse.set_button(0x41 | HYPERSHIFT, actions.media("Mute"))
    assert actions.describe(mouse.button(0x41 | HYPERSHIFT)) == "Mute"
    assert mouse.button(0x41) == actions.factory(0x41)
    sent = [r for r in mouse.transport.sent if r[6:8] == b"\x02\x0c"]
    assert [tuple(r[8:11]) for r in sent] == [(1, 0x41, 1), (0, 0x41, 1)]


@pytest.mark.parametrize("size", [1, 64, 65, 4000])
def test_macro_round_trip(mouse, size):
    data = bytes(i % 251 for i in range(size))
    assert mouse.put_macro(FIRST_ID, data, False) == FIRST_ID
    assert mouse.macro(FIRST_ID) == data
    used = mouse.transport.used
    mouse.put_macro(FIRST_ID, data, True)
    assert mouse.transport.used == used  # unchanged: no wear


def test_macros_of_other_software_survive(mouse):
    mouse.transport.macros = {FIRST_ID: bytearray(b"\1\4\2\4")}
    assert mouse.put_macro(FIRST_ID, b"\1\5\2\5", False) == FIRST_ID + 1
    assert mouse.macro(FIRST_ID) == b"\1\4\2\4"


def test_full_memory_changes_nothing(mouse):
    mouse.put_macro(FIRST_ID, b"\1\4\2\4", False)
    mouse.transport.used = mouse.transport.MEMORY - 256
    with pytest.raises(MouseError, match="full"):
        mouse.put_macro(FIRST_ID, b"\1\5\2\5", True)
    assert mouse.macro(FIRST_ID) == b"\1\4\2\4"


@pytest.mark.parametrize("command", [0x08, 0x03])
def test_lost_answer_is_not_an_error(mouse, command):
    """Creating or deleting twice is refused, but the first one had worked."""
    mouse.put_macro(FIRST_ID, b"\1\4\2\4", False)
    t, real, lost = mouse.transport, mouse.transport.send, []

    def send(report):
        real(report)
        if report[6:8] == bytes([6, command]) and not lost:
            lost.append(1)
            t.reply = bytes(90)
    t.send = send
    mouse.put_macro(FIRST_ID, b"\1\5\2\5", True)
    assert lost and mouse.macro(FIRST_ID) == b"\1\5\2\5"


def test_mouse_without_macros(mouse):
    mouse.transport._macro = lambda *a: False
    assert mouse.read_state().macro_memory is None
    with pytest.raises(MouseError):
        mouse.put_macro(FIRST_ID, b"\1\4\2\4", False)


def test_profile_round_trip(mouse):
    before = mouse.read_state()
    saved = library.snapshot(before)
    mouse.set_button(0x40, actions.media("Mute"))
    mouse.set_button(0x40 | HYPERSHIFT, actions.OFF)
    mouse.set_dpi(Dpi([(700, 700)], 0))
    mouse.set_poll_rate(125)
    mouse.set_sleep_minutes(9)
    mouse.set_scroll(2, True, True)
    mouse.set_light(4, Light(1, (1, 2, 3), 9))
    changed = mouse.read_state()
    assert not library.matches(saved, changed)
    library.apply_profile(mouse, saved, changed)
    assert library.matches(saved, mouse.read_state())
    # Applying it again writes nothing.
    mouse.transport.sent.clear()
    library.apply_profile(mouse, saved, before)
    assert not mouse.transport.sent


def test_active_dpi_stage_is_not_a_profile_change(mouse):
    state = mouse.read_state()
    saved = library.snapshot(state)
    state.dpi.active = 0
    assert library.matches(saved, state)


def test_library_file(tmp_path, mouse):
    path = tmp_path / "x" / "library.json"
    lib = Library(path)
    m = lib.new_macro()
    m.steps = macros.tap(["Alt"], "Tab")
    library.store_macro(mouse, m)
    lib.profiles["Work"] = library.snapshot(mouse.read_state())
    lib.active = "Work"
    lib.save()
    again = Library(path)
    assert (again.profiles, again.active, again.macros) == (lib.profiles, "Work", lib.macros)
    assert again.new_macro().id == m.id + 1
    assert library.matches(again.profiles["Work"], mouse.read_state())
    path.write_text("{oops")
    broken = Library(path)
    assert broken.problem and not broken.profiles
    assert (tmp_path / "x" / "library.unreadable.json").read_text() == "{oops"


def test_asleep_is_not_mistaken_for_missing(mouse):
    mouse.transport.asleep = True
    with pytest.raises(MouseAsleep):
        mouse.macro_length(FIRST_ID)


def test_missing_active_profile_keeps_valid_profiles(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.profiles["Desktop"] = {"buttons": {}}
    lib.active = "Deleted"
    lib.save()
    loaded = Library(lib.path)
    assert loaded.active is None and loaded.profiles == lib.profiles
    assert loaded.problem
