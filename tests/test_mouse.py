import pytest

from hydra_control import actions, backup
from hydra_control.demo import DemoTransport
from hydra_control.mouse import (ALL_KEYS, Dpi, Light, Mouse, MouseAsleep, MouseError,
                              build_report, checksum)
from hydra_control.mouse import parse_plate_event
from hydra_control.transport import _ioc, find_event_node, find_nodes


@pytest.fixture
def mouse():
    return Mouse(DemoTransport(), sleep=lambda _: None)


def test_report_layout():
    r = build_report(0x02, 0x0C, 10, [1, 0x40, 0, 2, 2, 1, 6])
    assert len(r) == 90
    assert r[:15] == bytes([0, 0x1F, 0, 0, 0, 10, 2, 0x0C, 1, 0x40, 0, 2, 2, 1, 6])
    assert r[88] == 10 ^ 2 ^ 0x0C ^ 1 ^ 0x40 ^ 2 ^ 2 ^ 1 ^ 6


def test_ioctl_numbers():
    assert _ioc(6, 91) == 0xC05B4806 and _ioc(7, 91) == 0xC05B4807


def test_state(mouse):
    s = mouse.read_state()
    assert (s.firmware, s.battery, s.poll_rate, s.sleep_minutes) == ("1.01", 78, 1000, 5)
    assert s.dpi == Dpi([(d, d) for d in (400, 800, 1600, 3200, 6400)], 2)
    assert set(s.buttons) == set(ALL_KEYS)


def test_writes_round_trip(mouse):
    dpi = Dpi([(400, 800), (50000, 50000)], 1)
    mouse.set_dpi(dpi)
    assert mouse.dpi() == dpi
    for hz in (125, 500, 1000):
        mouse.set_poll_rate(hz)
        assert mouse.poll_rate() == hz
    mouse.set_sleep_minutes(15)
    mouse.set_scroll(2, True, False)
    for effect in (1, 2):
        light = Light(effect, (1, 2, 3), 99)
        mouse.set_light(5, light)
        assert mouse.light(5) == light
    for effect in (0, 3, 4):
        mouse.set_light(5, Light(effect))
        assert mouse.light(5).effect == effect


def test_button_writes_both_layers(mouse):
    action = actions.keyboard("C", ["Ctrl", "Shift"])
    mouse.set_button(0x40, action)
    assert mouse.transport.buttons[1, 0x40] == mouse.transport.buttons[0, 0x40] == action
    assert actions.describe(mouse.button(0x40)) == "Ctrl+Shift+C"


@pytest.mark.parametrize("dpi", [Dpi([], 0), Dpi([(99, 99)], 0), Dpi([(50001, 800)], 0),
                                 Dpi([(800, 800)], 1), Dpi([(800, 800)] * 6, 0)])
def test_bad_dpi_never_sent(mouse, dpi):
    with pytest.raises(ValueError):
        mouse.set_dpi(dpi)
    assert not mouse.transport.sent


def test_asleep(mouse):
    mouse.transport.asleep = True
    with pytest.raises(MouseAsleep):
        mouse.read_state()


def test_unsupported_setting_is_skipped(mouse):
    del mouse.transport.values[0x02, 0x30]
    assert mouse.read_state().scroll is None
    with pytest.raises(MouseError):
        mouse.set_scroll(0, False, False)


def test_stale_reply_is_not_accepted(mouse):
    """A leftover answer about another button must not be returned."""
    t = mouse.transport
    t.send(build_report(0x02, 0x8C, 10, [1, 0x40, 0]))
    stale, real = t.reply, t.receive
    replies = iter([stale, stale])
    t.receive = lambda: next(replies, None) or real()
    assert mouse.button(0x41) == actions.factory(0x41)


@pytest.mark.parametrize("code, plate", [(0, 0), (1, 2), (3, 12), (4, 6)])
def test_plate(mouse, code, plate):
    mouse.transport.values[0x00, 0x39] = [code]
    assert mouse.plate() == plate == mouse.read_state().plate
    assert parse_plate_event(bytes([5, 0x0E, code]) + bytes(13)) == plate


def test_plate_unknown(mouse):
    mouse.transport.values[0x00, 0x39] = [9]
    assert mouse.read_state().plate is None
    del mouse.transport.values[0x00, 0x39]
    assert mouse.read_state().plate is None
    for other in (b"", bytes([5, 2, 3]), bytes([4, 0x0E, 3]), bytes([5, 0x0E, 9])):
        assert parse_plate_event(other) is None


def test_button_reply_may_carry_another_layer(mouse):
    t, real = mouse.transport, mouse.transport.receive

    def receive():
        r = bytearray(real())
        r[10] = 1
        r[88] = 0
        r[88] = checksum(r)
        return bytes(r)
    t.receive = receive
    assert mouse.button(0x41) == actions.factory(0x41)


def test_key_table():
    assert len(actions.KEY_USAGE) == len(actions.USAGE_NAME) == len(actions.EVDEV_NAME)
    assert actions.KEY_USAGE["Z"] == 0x1D and actions.KEY_USAGE["F24"] == 0x73
    assert actions.EVDEV_NAME[44] == "Z" and actions.EVDEV_NAME[194] == "F24"


def test_backup_keeps_first_value(tmp_path):
    path = tmp_path / "a" / "b.json"
    first, second = actions.keyboard("A"), actions.keyboard("B")
    backup.save_once({0x40: first}, path)
    backup.save_once({0x40: second, 0x41: second}, path)
    assert backup.load(path) == {0x40: first, 0x41: second}


def test_find_nodes(tmp_path):
    def node(n, product, iface):
        hid = tmp_path / f"usb{n}" / "hid"
        hid.mkdir(parents=True)
        (hid / "uevent").write_text(f"DRIVER=x\nHID_ID=0003:00001532:{product:08X}\n")
        (hid.parent / "bInterfaceNumber").write_text(f"{iface:02x}\n")
        entry = tmp_path / "class" / f"hidraw{n}"
        entry.mkdir(parents=True)
        (entry / "device").symlink_to(hid)
    for args in ((0, 0xE8, 0), (1, 0xE8, 3), (2, 0x00A8, 0), (3, 0xE7, 1), (4, 0xE7, 0)):
        node(*args)
    assert find_event_node("Cable", tmp_path / "class").name == "hidraw3"
    assert find_event_node("Wireless", tmp_path / "class") is None
    assert [(p.name, c) for p, c in find_nodes(tmp_path / "class")] == [
        ("hidraw4", "Cable"), ("hidraw3", "Cable"), ("hidraw1", "Wireless"), ("hidraw0", "Wireless")]


def test_dpi_buttons_are_named():
    # As read from a real V3 Pro.
    for button_id, raw, name in ((0x0B, "06010100000000", "DPI up"),
                                 (0x0C, "06010200000000", "DPI down")):
        action = bytes.fromhex(raw)
        assert actions.describe(action) == name and actions.factory(button_id) == action


@pytest.mark.parametrize(("connection", "delay"), [("Cable", 0.031), ("Wireless", 0.100)])
def test_naga_battery_reports(connection, delay):
    transport = DemoTransport()
    transport.connection = connection
    waits = []
    mouse = Mouse(transport, sleep=waits.append)
    for raw in range(256):
        transport.values[7, 0] = [99, raw]
        percent = raw / 255 * 100
        result = mouse.battery()
        assert result == round(percent)
        assert result == (raw * 100 + 127) // 255  # machillef/naga-control
        assert result - int(percent) in (0, 1)
        assert transport.sent[-1] == bytes.fromhex("00 1f 00 00 00 02 07 80") + bytes(80) + b"\x85\0"
    for value in (0, 1):
        transport.values[7, 4] = [99, value]
        assert mouse.charging() is bool(value)
        assert transport.sent[-1] == bytes.fromhex("00 1f 00 00 00 02 07 84") + bytes(80) + b"\x81\0"
    assert waits == [delay] * 258


def test_wireless_battery_waits_before_first_read(mouse):
    t = mouse.transport
    t.connection = "Wireless"
    t.values[7, 0] = [0, 128]
    mouse.battery()
    previous = t.reply
    t.values[7, 0] = [0, 255]
    waits = []
    current = t.receive
    t.receive = lambda: previous if sum(waits) < 0.0999 else current()
    assert Mouse(t, sleep=waits.append).battery() == 100
    assert waits == [0.1]
