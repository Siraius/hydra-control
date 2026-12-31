"""Keep a copy of the button mappings as they were before this app changed any."""
import json
import os
from pathlib import Path


def default_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "hydra-control" / "original-buttons.json"


def save_once(buttons, path):
    """Add buttons not backed up yet; never overwrite an existing entry."""
    saved = load(path)
    merged = {**buttons, **saved}
    if merged == saved:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({f"{k:02x}": v.hex() for k, v in merged.items()}, indent=1))
    tmp.replace(path)


def load(path):
    if not path.exists():
        return {}
    return {int(k, 16): bytes.fromhex(v) for k, v in json.loads(path.read_text()).items()}
