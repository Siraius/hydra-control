"""Keep a copy of the mouse's settings as they were before this app changed any."""
import json
import os
from pathlib import Path

from . import library
from .mouse import MouseError


def default_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "hydra-control" / "original-buttons.json"


def save_once(buttons, path):
    """Add buttons not backed up yet; never overwrite an existing entry."""
    saved = load(path)
    merged = {**buttons, **saved}
    if merged == saved:
        return
    _write({f"{k:02x}": v.hex() for k, v in merged.items()}, path)


def _write(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(path)


def load(path):
    if not path.exists():
        return {}
    return {int(k, 16): bytes.fromhex(v) for k, v in json.loads(path.read_text()).items()}


def settings_path(path):
    return path.with_name("original-settings.json")


def save_settings(mouse, state, path):
    """Copy every setting, and the macros on the buttons, before anything is changed.

    Only reads from the mouse. What is in the file already is never replaced; settings the
    mouse didn't report before are added. Returns whether this made the first copy.
    """
    problem = (f"Your mouse's original settings could not be copied to {path} ({{}}). "
               "Nothing was changed on the mouse.").format
    now = library.snapshot(state)
    try:
        saved = json.loads(path.read_text()) if path.exists() else {}
        merged = {**now, **saved, "buttons": {**now["buttons"], **saved.get("buttons", {})}}
        wanted = library.profile_macros(merged)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise MouseError(problem(e)) from e
    if merged == saved:
        return False
    if "lights" in merged and "effects" not in merged:
        merged["effects"] = {z: mouse.effect(int(z)).hex() for z in merged["lights"]}
    contents = merged.setdefault("macros", {})
    for macro_id in wanted:
        if str(macro_id) not in contents and (data := mouse.optional(
                lambda macro_id=macro_id: mouse.macro(macro_id))):
            contents[str(macro_id)] = data.hex()
    try:
        _write(merged, path)
    except OSError as e:
        raise MouseError(problem(e)) from e
    return not saved


def restore_settings(mouse, state, path):
    """Put everything back as it was, writing only what differs."""
    saved = json.loads(path.read_text())
    for macro_id, data in saved["macros"].items():
        if mouse.macro_length(int(macro_id)) is None:
            mouse.put_macro(int(macro_id), bytes.fromhex(data), False)
    lights = saved.pop("lights", {})
    library.apply_profile(mouse, saved, state)
    for zone, (_effect, _color, brightness) in lights.items():
        mouse.restore_light(int(zone), bytes.fromhex(saved["effects"][zone]), brightness)
