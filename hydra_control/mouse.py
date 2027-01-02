"""Razer Naga V3 Pro command set. See docs/PROTOCOL.md for sources."""
import time
from dataclasses import dataclass, field

from .transport import REPORT_LEN, HidrawTransport, find_nodes

BUSY, OK, TIMEOUT = 0x01, 0x02, 0x04
LIVE, STORED = 0x00, 0x01

DPI_MIN, DPI_MAX, MAX_STAGES = 100, 50000, 5
POLL_RATES = {1000: 0x01, 500: 0x02, 125: 0x08}
SCROLL_MODES = {"Tactile": 0, "Free spin": 1, "Precision tactile": 2}
ZONES = {"Side buttons": 0x05, "Logo": 0x04, "Scroll wheel": 0x01}
EFFECTS = {"Off": 0, "Static": 1, "Breathing": 2, "Color cycle": 3, "Wave": 4}

# What the mouse reports as its side plate -> number of buttons (0: none attached)
PLATE_CODES = {0x00: 0, 0x01: 2, 0x03: 12, 0x04: 6}
PLATE_12 = {f"Button {i + 1}": 0x40 + i for i in range(12)}
PLATE_6 = {f"Button {i + 1}": 0x50 + i for i in range(6)}
PLATE_2 = {"Front": 0x05, "Rear": 0x04}
TOP = {"Wheel click": 0x03, "Wheel tilt left": 0x34, "Wheel tilt right": 0x35,
       "DPI up": 0x0B, "DPI down": 0x0C, "Scroll mode": 0x6A, "Rear wheel button": 0x80,
       "Ring finger": 0x39}
ALL_BUTTONS = [*PLATE_12.values(), *PLATE_6.values(), *PLATE_2.values(), *TOP.values()]
# A mapping's key is the button id, plus this for what it does while Hypershift is held.
HYPERSHIFT = 0x100
ALL_KEYS = [*ALL_BUTTONS, *(b | HYPERSHIFT for b in ALL_BUTTONS)]
PAGE = 256  # macro memory is handed out in pages


class MouseError(Exception):
    """The mouse answered, but not with success."""


class MouseAsleep(MouseError):
    """The receiver is there but the mouse isn't answering."""


class MouseNotFound(MouseError):
    pass


@dataclass
class Light:
    effect: int
    color: tuple = (0, 255, 0)
    brightness: int = 255


@dataclass
class Dpi:
    stages: list          # [(x, y), ...]
    active: int           # index into stages


@dataclass
class State:
    connection: str = ""
    firmware: str = ""
    battery: int | None = None
    charging: bool | None = None
    plate: int | None = None  # 12, 6, 2, 0 when detached, None when not reported
    # Each settings section is None when the mouse wouldn't report it.
    dpi: Dpi | None = None
    poll_rate: int | None = None
    sleep_minutes: int | None = None
    scroll: dict | None = None
    lights: dict | None = None
    buttons: dict = field(default_factory=dict)  # mapping key -> 7 action bytes
    macro_memory: tuple | None = None  # (free, total) bytes
    battery_checked: str = ""


def build_report(cls, cmd, size, args=()):
    if len(args) > 80:
        raise ValueError("too many arguments")
    r = bytearray(REPORT_LEN)
    r[1], r[5], r[6], r[7] = 0x1F, size, cls, cmd
    r[8:8 + len(args)] = bytes(args)
    r[88] = checksum(r)
    return bytes(r)


def checksum(report):
    crc = 0
    for b in report[2:88]:
        crc ^= b
    return crc


def _u16(value):
    return [value >> 8, value & 0xFF]


def parse_plate_event(data):
    """Buttons on the newly attached plate (0: removed), or None for other reports."""
    if len(data) >= 3 and data[0] == 0x05 and data[1] == 0x0E:
        return PLATE_CODES.get(data[2])
    return None


class Mouse:
    def __init__(self, transport, sleep=time.sleep):
        self.transport = transport
        self._sleep = sleep

    @classmethod
    def open(cls):
        """Connect to the first interface that answers a harmless firmware query."""
        nodes = find_nodes()
        if not nodes:
            raise MouseNotFound("No Naga V3 Pro found. Plug in its cable or receiver.")
        failure = None
        for path, label in nodes:
            try:
                mouse = cls(HidrawTransport(path, label))
            except PermissionError:
                failure = failure or MouseError(
                    f"No permission to open {path}. Run install.sh, then replug the mouse.")
                continue
            except OSError as e:
                failure = failure or MouseError(f"Could not open {path}: {e.strerror}")
                continue
            try:
                mouse.firmware()
                return mouse
            except (MouseError, OSError) as e:
                failure = failure or (e if isinstance(e, MouseError) else MouseError(str(e)))
                mouse.close()
        raise failure

    def close(self):
        self.transport.close()

    def query(self, cls, cmd, size, args=(), echo=0, skip=0, *, attempts=3):
        """Send one command and return its 80 argument bytes.

        `echo` leading arguments must come back unchanged, so that a late answer
        to the previous command can't be mistaken for this one. The first `skip` of
        them aren't compared.
        """
        request = build_report(cls, cmd, size, args)
        first_wait = 0.03
        if cls == 0x07 and cmd in (0x80, 0x84):
            # The V3 Pro OpenRazer driver allows the receiver 99.9 ms to
            # replace a previous report, even when the command is identical.
            first_wait = 0.100 if self.transport.connection == "Wireless" else 0.031
        status = None
        for _attempt in range(attempts):
            self.transport.send(request)
            for _poll in range(12):
                self._sleep(first_wait if _poll == 0 else 0.03)
                r = self.transport.receive()
                if len(r) != REPORT_LEN or r[6:8] != request[6:8] or r[0] in (0, BUSY):
                    continue
                if r[0] != OK:
                    status = r[0]
                    break
                if r[88] == checksum(r) and r[8 + skip:8 + echo] == request[8 + skip:8 + echo]:
                    return r[8:88]
            if status not in (None, TIMEOUT):
                raise MouseError(f"The mouse refused command {cls:02X}/{cmd:02X} (status {status}).")
        raise MouseAsleep("The mouse isn't answering. Move it to wake it, then refresh.")

    # Device information
    def firmware(self, *, attempts=3):
        a = self.query(0x00, 0x81, 2, attempts=attempts)
        return f"{a[0]}.{a[1]:02d}"

    def battery(self, *, attempts=3):
        return round(self.query(0x07, 0x80, 2, attempts=attempts)[1] * 100 / 255)

    def charging(self):
        return self.query(0x07, 0x84, 2)[1] == 1

    def plate(self):
        code = self.query(0x00, 0xB9, 1)[0]
        if code not in PLATE_CODES:
            raise MouseError(f"The mouse reported an unknown side plate ({code:02X}).")
        return PLATE_CODES[code]

    # Pointer
    def dpi(self):
        a = self.query(0x04, 0x86, 0x26, [STORED], echo=1)
        active_id, count = a[1], a[2]
        if not 1 <= count <= MAX_STAGES:
            raise MouseError("The mouse sent an unreadable DPI list.")
        ids, stages = [], []
        for i in range(count):
            s = a[3 + i * 7:]
            ids.append(s[0])
            stages.append((s[1] << 8 | s[2], s[3] << 8 | s[4]))
        return Dpi(stages, ids.index(active_id) if active_id in ids else 0)

    def live_dpi(self, attempts=3):
        a = self.query(0x04, 0x85, 7, [LIVE], attempts=attempts)
        return a[1] << 8 | a[2], a[3] << 8 | a[4]

    def poll_dpi(self, cached):
        """A button normally only selects another known stage."""
        if cached is None:
            return self.current_dpi()
        try:
            now = self.live_dpi(attempts=1)  # the next tick can retry
        except MouseAsleep:
            raise
        except MouseError:
            return self.dpi()  # firmware without live readback
        if now == cached.stages[cached.active]:
            return cached
        if now in cached.stages:
            return Dpi(cached.stages, cached.stages.index(now))
        return self.dpi()

    def current_dpi(self):
        """The stages, with the one in use going by the DPI the sensor is set to right now.

        The mouse's own buttons change that without the app being involved.
        """
        dpi = self.dpi()
        now = self.optional(self.live_dpi)
        if now in dpi.stages and dpi.stages[dpi.active] != now:
            dpi.active = dpi.stages.index(now)
        return dpi

    def set_dpi(self, dpi):
        if not 1 <= len(dpi.stages) <= MAX_STAGES or not 0 <= dpi.active < len(dpi.stages):
            raise ValueError("invalid DPI stages")
        args = [STORED, dpi.active + 1, len(dpi.stages)]
        for i, (x, y) in enumerate(dpi.stages):
            if not (DPI_MIN <= x <= DPI_MAX and DPI_MIN <= y <= DPI_MAX):
                raise ValueError("DPI out of range")
            args += [i + 1, *_u16(x), *_u16(y), 0, 0]
        self.query(0x04, 0x06, 0x26, args)
        x, y = dpi.stages[dpi.active]
        self.query(0x04, 0x05, 7, [LIVE, *_u16(x), *_u16(y), 0, 0])
        self._verify(self.dpi(), dpi, "DPI")

    def poll_rate(self):
        code = self.query(0x00, 0x85, 1)[0]
        return next((hz for hz, c in POLL_RATES.items() if c == code), None)

    def set_poll_rate(self, hz):
        self.query(0x00, 0x05, 1, [POLL_RATES[hz]])
        self._verify(self.poll_rate(), hz, "polling rate")

    def sleep_minutes(self):
        a = self.query(0x07, 0x83, 2)
        return round((a[0] << 8 | a[1]) / 60)

    def set_sleep_minutes(self, minutes):
        if not 1 <= minutes <= 15:
            raise ValueError("sleep timer out of range")
        self.query(0x07, 0x03, 2, _u16(minutes * 60))
        self._verify(self.sleep_minutes(), minutes, "sleep timer")

    # Scroll wheel
    def scroll(self):
        return {"mode": self.query(0x02, 0xB0, 2, [STORED])[1],
                "acceleration": self.query(0x02, 0x96, 2, [STORED])[1] == 1,
                "smart_reel": self.query(0x02, 0x97, 2, [STORED])[1] == 1}

    def set_scroll(self, mode, acceleration, smart_reel):
        if mode not in SCROLL_MODES.values():
            raise ValueError("invalid scroll mode")
        self.query(0x02, 0x30, 2, [STORED, mode])
        self.query(0x02, 0x16, 2, [STORED, int(acceleration)])
        # This model wants the full 80-byte block for Smart Reel.
        self.query(0x02, 0x17, 0x50, [STORED, int(smart_reel)])
        self._verify(self.scroll(), {"mode": mode, "acceleration": bool(acceleration),
                                     "smart_reel": bool(smart_reel)}, "scroll")

    # Lighting
    def _read_light(self, cmd, size, zone):
        # The V3 Pro answers with 0 where STORED was asked for, so only the zone is compared.
        return self.query(0x0F, cmd, size, [STORED, zone], echo=2, skip=1)

    def light(self, zone):
        e = self._read_light(0x82, 0x0C, zone)
        b = self._read_light(0x84, 3, zone)
        color = tuple(e[6:9]) if e[2] in (1, 2) and e[5] else (0, 255, 0)
        return Light(e[2], color, b[2])

    def set_light(self, zone, light):
        rgb = list(light.color)
        body = {0: [0, 0, 0, 0], 1: [1, 0, 0, 1, *rgb], 2: [2, 1, 0, 1, *rgb],
                3: [3, 0, 0, 0], 4: [4, 1, 40, 0]}.get(light.effect)
        if body:  # leave an effect this app doesn't know as it is
            args = [STORED, zone, *body]
            self.query(0x0F, 0x02, len(args), args)
        self.query(0x0F, 0x04, 3, [STORED, zone, light.brightness])

    def effect(self, zone):
        """The effect exactly as the mouse describes it, with speed, direction and colors."""
        return bytes(self._read_light(0x82, 0x0C, zone)[2:12])

    def restore_light(self, zone, effect, brightness):
        """Put back what `effect` returned earlier."""
        if self.effect(zone) != effect and effect[3] <= 2:  # colors that fit in the answer
            args = [STORED, zone, *effect[:4 + 3 * effect[3]]]
            self.query(0x0F, 0x02, len(args), args)
        if self.light(zone).brightness != brightness:
            self.query(0x0F, 0x04, 3, [STORED, zone, brightness])

    # Buttons
    def button(self, key):
        # The reply's layer byte repeats the last layer written, so it isn't compared.
        args = [STORED, key & 0xFF, key >> 8]
        return bytes(self.query(0x02, 0x8C, 10, args, echo=2)[3:10])

    def set_button(self, key, action):
        action = bytes(action)
        if len(action) != 7 or key not in ALL_KEYS:
            raise ValueError("invalid button mapping")
        self.query(0x02, 0x0C, 10, [STORED, key & 0xFF, key >> 8, *action])
        self._verify(self.button(key), action, "button")
        try:
            # Also update the working copy so the change applies straight away.
            self.query(0x02, 0x0C, 10, [LIVE, key & 0xFF, key >> 8, *action])
        except MouseAsleep:
            raise
        except MouseError:
            pass  # The verified stored copy is the one that matters.

    # Macros
    def macro_memory(self):
        a = self.query(0x06, 0x8E, 14)
        return int.from_bytes(a[6:10], "big"), int.from_bytes(a[2:6], "big")

    def macro_length(self, macro_id):
        """None when the mouse has no such macro."""
        try:
            a = self.query(0x06, 0x88, 6, _u16(macro_id), echo=2)
        except MouseAsleep:
            raise
        except MouseError:
            return None
        return int.from_bytes(a[2:6], "big") or None

    def macro(self, macro_id):
        data = b""
        length = self.macro_length(macro_id) or 0
        while len(data) < length:
            n = min(64, length - len(data))
            args = [*_u16(macro_id), *len(data).to_bytes(4, "big"), n]
            data += bytes(self.query(0x06, 0x89, 7 + n, args, echo=6)[7:7 + n])
        return data

    def put_macro(self, macro_id, data, owned, reserved=()):
        """Store a macro and return its id.

        Only an `owned` id, one this app wrote before, may be replaced. Otherwise the
        next free id is used, so macros made by other software are left alone.
        """
        if not owned:
            # A free slot on the mouse may belong to a different local macro.
            while macro_id in reserved or self.macro_length(macro_id) is not None:
                macro_id += 1
        present = self.macro_length(macro_id) is not None
        if present and self.macro(macro_id) == data:
            return macro_id
        if self.macro_memory()[0] < (len(data) + PAGE - 1) // PAGE * PAGE + PAGE:
            raise MouseError("The mouse's macro memory is full. Nothing was changed.")
        if present:
            self.delete_macro(macro_id)
        self._once(lambda: self.query(0x06, 0x08, 6, [*_u16(macro_id),
                                                      *len(data).to_bytes(4, "big")]),
                   lambda: self.macro_length(macro_id) == len(data))
        for at in range(0, len(data), 64):
            part = data[at:at + 64]
            self.query(0x06, 0x09, 7 + len(part),
                       [*_u16(macro_id), *at.to_bytes(4, "big"), len(part), *part])
        self._verify(self.macro(macro_id), data, "macro")
        return macro_id

    def delete_macro(self, macro_id):
        self._once(lambda: self.query(0x06, 0x03, 2, _u16(macro_id)),
                   lambda: self.macro_length(macro_id) is None)

    @staticmethod
    def _once(command, already_done):
        """For commands that are refused when a lost answer makes `query` repeat them."""
        try:
            command()
        except MouseAsleep:
            raise
        except MouseError:
            if not already_done():
                raise

    @staticmethod
    def _verify(actual, wanted, what):
        if actual != wanted:
            raise MouseError(f"The mouse didn't keep the new {what} setting.")

    # Whole-device reads
    def lights(self):
        return {zone: self.light(zone) for zone in ZONES.values()}

    def buttons(self):
        result = {}
        for key in ALL_KEYS:
            action = self.optional(lambda key=key: self.button(key))
            if action is not None:
                result[key] = action
        return result

    @staticmethod
    def optional(read):
        """None for a setting this mouse refuses; still fail if it stops answering."""
        try:
            return read()
        except MouseAsleep:
            raise
        except MouseError:
            return None

    def read_state(self):
        o = self.optional
        return State(self.transport.connection, self.firmware(), self.battery(),
                     o(self.charging), o(self.plate), o(self.current_dpi), o(self.poll_rate),
                     o(self.sleep_minutes), o(self.scroll), o(self.lights), self.buttons(),
                     o(self.macro_memory))
