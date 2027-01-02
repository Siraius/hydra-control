"""Translate button actions between mouse bytes, Linux key codes and text."""
KEYBOARD, MOUSE, MEDIA = 0x02, 0x01, 0x0A
OFF = bytes(7)
HYPERSHIFT_KEY = bytes([0x0C, 1, 1, 0, 0, 0, 0])
MACRO_TIMES, MACRO_HELD, MACRO_TOGGLE = 0x03, 0x04, 0x05
MEDIA_KEYS = {"Play / pause": 0xCD, "Stop": 0xB7, "Previous track": 0xB6, "Next track": 0xB5,
              "Volume down": 0xEA, "Volume up": 0xE9, "Mute": 0xE2, "Calculator": 0x192,
              "Brightness down": 0x70, "Brightness up": 0x6F, "Browser back": 0x224,
              "Browser forward": 0x225, "Browser home": 0x223, "Browser refresh": 0x227}
DPI_STEPS = {"DPI up": bytes([0x06, 1, 1, 0, 0, 0, 0]),
             "DPI down": bytes([0x06, 1, 2, 0, 0, 0, 0])}
macro_names = {}  # macro id -> name, kept current by the library
MODIFIERS = {"Ctrl": 0x01, "Shift": 0x02, "Alt": 0x04, "Super": 0x08}
MOUSE_BUTTONS = {"Left click": 1, "Right click": 2, "Middle click": 3, "Back": 4,
                 "Forward": 5, "Scroll up": 9, "Scroll down": 10}

# (name, USB HID usage, Linux evdev code)
_KEYS = [(c, 0x04 + i, code) for i, (c, code) in enumerate(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    [30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50, 49, 24, 25, 16, 19, 31, 20,
     22, 47, 17, 45, 21, 44], strict=True))]
_KEYS += [(c, 0x1E + i, 2 + i) for i, c in enumerate("1234567890")]
_KEYS += [("Enter", 0x28, 28), ("Esc", 0x29, 1), ("Backspace", 0x2A, 14), ("Tab", 0x2B, 15),
          ("Space", 0x2C, 57), ("-", 0x2D, 12), ("=", 0x2E, 13), ("[", 0x2F, 26),
          ("]", 0x30, 27), ("\\", 0x31, 43), (";", 0x33, 39), ("'", 0x34, 40),
          ("`", 0x35, 41), (",", 0x36, 51), (".", 0x37, 52), ("/", 0x38, 53),
          ("Caps Lock", 0x39, 58)]
_KEYS += [(f"F{i + 1}", 0x3A + i, code) for i, code in
          enumerate([59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 87, 88])]
_KEYS += [(f"F{i + 13}", 0x68 + i, 183 + i) for i in range(12)]
_KEYS += [("Print Screen", 0x46, 99), ("Scroll Lock", 0x47, 70), ("Pause", 0x48, 119),
          ("Insert", 0x49, 110), ("Home", 0x4A, 102), ("Page Up", 0x4B, 104),
          ("Delete", 0x4C, 111), ("End", 0x4D, 107), ("Page Down", 0x4E, 109),
          ("Right", 0x4F, 106), ("Left", 0x50, 105), ("Down", 0x51, 108), ("Up", 0x52, 103),
          ("Num Lock", 0x53, 69), ("Num /", 0x54, 98), ("Num *", 0x55, 55),
          ("Num -", 0x56, 74), ("Num +", 0x57, 78), ("Num Enter", 0x58, 96)]
_KEYS += [(f"Num {(i + 1) % 10}", 0x59 + i, code) for i, code in
          enumerate([79, 80, 81, 75, 76, 77, 71, 72, 73, 82])]
_KEYS += [("Num .", 0x63, 83), ("< > (ISO)", 0x64, 86), ("Menu", 0x65, 127)]

KEY_USAGE = {name: usage for name, usage, _ in _KEYS}
USAGE_NAME = {usage: name for name, usage, _ in _KEYS}
EVDEV_NAME = {code: name for name, _, code in _KEYS}


def keyboard(key_name, modifiers=()):
    mods = 0
    for m in modifiers:
        mods |= MODIFIERS[m]
    return bytes([KEYBOARD, 2, mods, KEY_USAGE[key_name], 0, 0, 0])


def mouse_button(name):
    return bytes([MOUSE, 1, MOUSE_BUTTONS[name], 0, 0, 0, 0])


def media(name):
    usage = MEDIA_KEYS[name]
    return bytes([MEDIA, 2, usage >> 8, usage & 255, 0, 0, 0])


def macro(macro_id, mode=MACRO_TIMES, times=1):
    data = [macro_id >> 8, macro_id & 255] + ([times] if mode == MACRO_TIMES else [])
    return bytes([mode, len(data), *data]).ljust(7, b"\0")


def macro_id(action):
    if action and action[0] in (MACRO_TIMES, MACRO_HELD, MACRO_TOGGLE):
        return action[2] << 8 | action[3]
    return None


def is_hypershift(action):
    return bool(action) and action[0] == 0x0C


def factory(button_id):
    """The action the mouse shipped with, where it's known."""
    if 0x40 <= button_id <= 0x4B:
        usage = (*range(0x1E, 0x28), 0x2D, 0x2E)[button_id - 0x40]
        return bytes([KEYBOARD, 1, 0, usage, 0, 0, 0])
    if 0x50 <= button_id <= 0x55:
        return bytes([KEYBOARD, 1, 0, 0x1E + button_id - 0x50, 0, 0, 0])
    return {0x0B: DPI_STEPS["DPI up"],
            0x0C: DPI_STEPS["DPI down"],
            0x03: bytes([MOUSE, 1, 3, 0, 0, 0, 0]),
            0x04: bytes([MOUSE, 1, 4, 0, 0, 0, 0]),
            0x05: bytes([MOUSE, 1, 5, 0, 0, 0, 0]),
            0x34: bytes([0x0E, 1, 0x68, 0, 0x14, 0, 0]),
            0x35: bytes([0x0E, 1, 0x69, 0, 0x14, 0, 0]),
            0x39: HYPERSHIFT_KEY}.get(button_id)


def parse_keyboard(action):
    """(modifier names, key name), or None if it isn't a key this app knows."""
    if action[0] != KEYBOARD or action[3] not in USAGE_NAME:
        return None
    return [m for m, bit in MODIFIERS.items() if action[2] & bit], USAGE_NAME[action[3]]


def same(a, b):
    """Equal in effect; factory entries can carry a different length byte."""
    if a is None or b is None:
        return a is b
    return a[0] == b[0] and a[2:] == b[2:]


def describe(action):
    if action is None:
        return "Unavailable"
    if parsed := parse_keyboard(action):
        return "+".join([*parsed[0], parsed[1]])
    if action[0] == MOUSE:
        for name, value in MOUSE_BUTTONS.items():
            if value == action[2]:
                return name
    if action[0] == 0:
        # Off is all zeros. A length of 1 is how a button the mouse handles itself can read.
        return "Built-in function" if action[1] else "Off"
    if is_hypershift(action):
        return "Hypershift"
    for name, value in DPI_STEPS.items():
        if same(action, value):
            return name
    if action[0] == MEDIA:
        for name, value in MEDIA_KEYS.items():
            if value == action[2] << 8 | action[3]:
                return name
    if (mid := macro_id(action)) is not None:
        return macro_names.get(mid, "Other macro")
    if action[0] == 0x0E and action[2] in (0x68, 0x69):
        return "Scroll left" if action[2] == 0x68 else "Scroll right"
    return "Built-in function"
