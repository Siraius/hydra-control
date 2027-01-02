"""Build a runtime-only zip for CI. Run from the repository root."""
from pathlib import Path
import sys
import zipfile

from release import ASSET, FILES, installed, version


def build(target, tag=None):
    current = installed(Path("."))
    version(current)
    if tag and tag != f"v{current}":
        raise ValueError("Tag must match hydra_control.__version__")
    files = {Path(name) for name in FILES}
    for pattern in ("*.py", "*.svg"):
        files.update(Path("hydra_control").glob(pattern))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as package:
        for path in sorted(files):
            package.write(path)


if __name__ == "__main__":
    build(ASSET, *sys.argv[1:])
