"""Macros: lists of steps, and the byte format the mouse plays them from.

A step is ("key", usage, pressed), ("mouse", button bit, pressed) or ("wait", milliseconds).
"""
from . import actions

MAX_BYTES = 4093
MAX_WAIT = 60000
TAP_WAIT = 20
MODIFIER_USAGE = {"Ctrl": 0xE0, "Shift": 0xE1, "Alt": 0xE2, "Super": 0xE3}
_MODIFIER_NAME = {**{u: n for n, u in MODIFIER_USAGE.items()}, 0xE4: "Right Ctrl",
                  0xE5: "Right Shift", 0xE6: "Right Alt", 0xE7: "Right Super"}
_MODIFIER_EVDEV = {29: 0xE0, 42: 0xE1, 56: 0xE2, 125: 0xE3,
                   97: 0xE4, 54: 0xE5, 100: 0xE6, 126: 0xE7}
CLICKS = {"Left click": 1, "Right click": 2, "Middle click": 4}


def usage_for_evdev(code):
    if code in actions.EVDEV_NAME:
        return actions.KEY_USAGE[actions.EVDEV_NAME[code]]
    return _MODIFIER_EVDEV.get(code)


def tap(modifiers, key):
    """Press and release a shortcut, with short waits so programs notice it."""
    held = [MODIFIER_USAGE[m] for m in modifiers]
    usage = actions.KEY_USAGE[key]
    return [*(("key", m, True) for m in held), ("key", usage, True), ("wait", TAP_WAIT),
            ("key", usage, False), *(("key", m, False) for m in reversed(held)),
            ("wait", TAP_WAIT)]


def click(name):
    bit = CLICKS[name]
    return [("mouse", bit, True), ("wait", TAP_WAIT), ("mouse", bit, False), ("wait", TAP_WAIT)]


def held_at_end(steps):
    """Releases for everything the steps leave pressed, latest first."""
    held = []
    for kind, code, *pressed in steps:
        if kind == "wait":
            continue
        if (kind, code) in held:
            held.remove((kind, code))
        if pressed[0]:
            held.append((kind, code))
    return [(kind, code, False) for kind, code in reversed(held)]


def encode(steps):
    """Bytes for the mouse. Nothing stays pressed when the macro ends."""
    out = bytearray()
    mouse = 0
    for kind, code, *pressed in [*steps, *held_at_end(steps)]:
        if kind == "key":
            out += bytes([0x01 if pressed[0] else 0x02, code])
        elif kind == "mouse":
            mouse = mouse | code if pressed[0] else mouse & ~code
            out += bytes([0x08, mouse])
        elif kind == "wait" and 0 < code <= MAX_WAIT:
            out += bytes([0x11, code]) if code < 256 else bytes([0x12, code >> 8, code & 255])
        else:
            raise ValueError(f"invalid macro step {kind} {code}")
    if not out:
        raise ValueError("The macro has no steps.")
    if len(out) > MAX_BYTES:
        raise ValueError("The macro is too long for the mouse.")
    return bytes(out)


def describe(step):
    kind, code, *pressed = step
    if kind == "wait":
        return f"Wait {code} ms"
    if kind == "mouse":
        name = next((n for n, bit in CLICKS.items() if bit == code), "mouse button").lower()
        return f"{'Hold' if pressed[0] else 'Release'} {name}"
    name = _MODIFIER_NAME.get(code) or actions.USAGE_NAME.get(code, f"key {code:02X}")
    return f"{'Press' if pressed[0] else 'Release'} {name}"
