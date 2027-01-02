"""Saved profiles and macros, kept in one file on this computer."""
import json
from dataclasses import asdict, dataclass, field, replace

from . import actions, macros
from .mouse import Dpi, Light, HYPERSHIFT

FIRST_ID = 0x4800


@dataclass
class Macro:
    id: int
    name: str
    steps: list = field(default_factory=list)
    # What was last written to the mouse, as hex. None: never written, so the id isn't
    # ours there yet. "": a write was started and may be incomplete.
    stored: str | None = None


def snapshot(state):
    """Everything a profile remembers, in a form that can be saved and compared."""
    s = {"buttons": {f"{k:03x}": a.hex() for k, a in sorted(state.buttons.items())}}
    if state.dpi:
        s["dpi"] = {"stages": [list(x) for x in state.dpi.stages], "active": state.dpi.active}
    if state.lights:
        s["lights"] = {str(z): [l.effect, list(l.color), l.brightness]
                       for z, l in state.lights.items()}
    for name in ("poll_rate", "sleep_minutes", "scroll"):
        if (value := getattr(state, name)) is not None:
            s[name] = value
    return s


def matches(profile, state):
    """The active DPI stage doesn't count: the mouse's own DPI button changes it."""
    def plain(s):
        # A profile saved before the app knew a button says nothing about it.
        buttons = {k: a for k, a in s["buttons"].items() if k in profile["buttons"]}
        s = {**s, "buttons": buttons}
        return {**s, "dpi": s["dpi"]["stages"]} if "dpi" in s else s
    return plain(profile) == plain(snapshot(state))


def profile_macros(profile):
    ids = (actions.macro_id(bytes.fromhex(a)) for a in profile["buttons"].values())
    return {i for i in ids if i is not None}


def store_macro(mouse, macro, reserved=()):
    """Make sure the mouse holds this macro. Runs with the other mouse commands, in order,
    so two uses in a row can't store it twice."""
    data = macros.encode(macro.steps)
    macro.id = mouse.put_macro(macro.id, data, macro.stored is not None, reserved)
    macro.stored = data.hex()


def apply_profile(mouse, profile, state):
    """Write only what differs from `state`, the mouse's present settings."""
    result = replace(state, buttons=dict(state.buttons))
    for key, wanted in profile["buttons"].items():
        key, wanted = int(key, 16), bytes.fromhex(wanted)
        if state.buttons.get(key) not in (None, wanted):
            mouse.set_button(key, wanted)
            result.buttons[key] = wanted
    now = snapshot(state)
    if "dpi" in profile and profile["dpi"] != now.get("dpi"):
        d = profile["dpi"]
        result.dpi = Dpi([tuple(s) for s in d["stages"]], d["active"])
        mouse.set_dpi(result.dpi)
    if "poll_rate" in profile and profile["poll_rate"] != now.get("poll_rate"):
        mouse.set_poll_rate(profile["poll_rate"])
        result.poll_rate = profile["poll_rate"]
    if "sleep_minutes" in profile and profile["sleep_minutes"] != now.get("sleep_minutes"):
        mouse.set_sleep_minutes(profile["sleep_minutes"])
        result.sleep_minutes = profile["sleep_minutes"]
    if "scroll" in profile and profile["scroll"] != now.get("scroll"):
        mouse.set_scroll(**profile["scroll"])
        result.scroll = profile["scroll"]
    for zone, light in profile.get("lights", {}).items():
        if light != now.get("lights", {}).get(zone):
            effect, color, brightness = light
            mouse.set_light(int(zone), Light(effect, tuple(color), brightness))
            result.lights = {**(result.lights or {}), int(zone): mouse.light(int(zone))}
    return result


class Library:
    def __init__(self, path=None):
        self.path = path  # None (demo mode) keeps everything in memory
        self.profiles, self.active, self.macros = {}, None, {}
        self.on_mouse = set()  # ids the mouse's buttons use, perhaps from other software
        self.problem = ""
        self.links = {}  # app identifier -> [profile name, trigger]
        self.aliases = {}
        self.automatic = False
        self.return_to = None
        if path and path.exists():
            try:
                data = json.loads(path.read_text())
                macros = [Macro(m["id"], m["name"], [tuple(s) for s in m["steps"]], m["stored"])
                          for m in data["macros"]]
                for p in data["profiles"].values():
                    profile_macros(p)
                self.profiles, self.active = data["profiles"], data["active"]
                if self.active is not None and (
                        not isinstance(self.active, str) or self.active not in self.profiles):
                    self.active = None
                    self.problem = "The active profile is missing. Select another saved profile."
                self.macros = {m.id: m for m in macros}
                links = data.get("links", {})
                if isinstance(links, dict):
                    self.links = {app: rule for app, rule in links.items()
                                  if app and isinstance(rule, list) and len(rule) == 2
                                  and isinstance(rule[0], str) and rule[0] in self.profiles
                                  and rule[1] in ("focus", "running")}
                aliases = data.get("aliases", {})
                if isinstance(aliases, dict):
                    self.aliases = {k: v for k, v in aliases.items()
                                    if k in self.links and isinstance(v, str) and v.strip()}
                self.automatic = bool(self.links) and data.get("automatic") is True
                saved = data.get("return_to")
                if isinstance(saved, dict) and isinstance(saved.get("settings"), dict):
                    try:
                        profile_macros(saved["settings"])
                        if saved.get("name") is None or isinstance(saved["name"], str):
                            self.return_to = saved
                    except (ValueError, KeyError, TypeError, AttributeError):
                        self.problem = "Could not read the settings saved before automatic switching."
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                kept = path.with_suffix(".unreadable.json")
                path.replace(kept)
                self.problem = f"Saved profiles and macros could not be read. Kept as {kept.name}."
        self._name_macros()

    def _name_macros(self):
        actions.macro_names.clear()
        actions.macro_names.update({m.id: m.name for m in self.macros.values()})

    def save(self):
        self._name_macros()
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"active": self.active, "profiles": self.profiles,
                                   "links": self.links, "automatic": self.automatic, "aliases": self.aliases,
                                   "return_to": self.return_to,
                                   "macros": [asdict(m) for m in self.macros.values()]}, indent=1))
        tmp.replace(self.path)

    def relink(self, old, new=None):
        self.links = {app: [new if name == old else name, mode]
                      for app, (name, mode) in self.links.items() if name != old or new}
        self.aliases = {k: v for k, v in self.aliases.items() if k in self.links}
        if not self.links:
            self.automatic = False
        if self.return_to and self.return_to.get("name") == old:
            self.return_to["name"] = new

    def new_macro(self):
        names = {m.name for m in self.macros.values()}
        n = next(n for n in range(1, 10000) if f"Macro {n}" not in names)
        macro_id = max(self.macros, default=FIRST_ID - 1) + 1
        while macro_id in self.on_mouse:
            macro_id += 1
        m = Macro(macro_id, f"Macro {n}")
        self.macros[m.id] = m
        return m

    def written(self):
        """After `store_macro`: file macros under the ids they got on the mouse."""
        self.macros = {m.id: m for m in self.macros.values()}
        self.save()

    def macro_users(self, macro_id, buttons, button_name):
        """What would break without this macro, in words."""
        users = [button_name(k & 0xFF) + (" (Hypershift)" if k & HYPERSHIFT else "")
                 for k, a in buttons.items() if actions.macro_id(a) == macro_id]
        if self.return_to and macro_id in profile_macros(self.return_to["settings"]):
            users.append("the settings to restore after automatic switching")
        return users + [f"the profile {n}" for n, p in self.profiles.items()
                        if macro_id in profile_macros(p)]
