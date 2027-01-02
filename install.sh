#!/usr/bin/env bash
# Install Hydra Control for the current user. Uses sudo only for packages and the udev rule.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if [[ $EUID -eq 0 ]]; then
    echo "Run this as your normal user, not with sudo." >&2
    exit 1
fi
root="$HOME/.local/share/hydra-control"
app="$root/app"
bin="$HOME/.local/bin"

# The previous Git updater invokes install.sh after fetching main while holding fd 9.
if [[ -d .git && -f "$root/source" && -e /proc/self/fd/9 && ${1:-} != --local ]]; then
    exec /usr/bin/python3 -I release.py --bridge
fi
auto=false
[[ ${1:-} != --auto ]] || auto=true

# Dependencies: install what's missing, then make sure it really works.
needs='import sys, PySide6.QtWidgets, PySide6.QtSvg; assert sys.version_info >= (3, 11)'
if ! /usr/bin/python3 -c "$needs" 2>/dev/null || ! command -v cmp >/dev/null; then
    if "$auto"; then exit 13; fi
    if ! command -v pacman >/dev/null; then
        echo "Hydra Control needs CachyOS or another Arch-based system." >&2
        exit 1
    fi
    echo "Installing what the app needs…"
    sudo pacman -S --needed --noconfirm pyside6 qt6-svg diffutils
    if ! /usr/bin/python3 -c "$needs"; then
        echo "The packages are installed but don't work (see above). Update your system with" >&2
        echo "sudo pacman -Syu, then run this again. Nothing else was changed." >&2
        exit 1
    fi
fi

# Prepare the new copy beside the installed one and make sure it starts.
mkdir -p "$root"
new=$(mktemp -d "$app.new.XXXXXXXX")
trap 'rm -rf "$new"' EXIT
/usr/bin/python3 -I release.py --pack "$new/hydra-control"
/usr/bin/python3 -I "$new/hydra-control" --version
if ! QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$new/hydra-control" /usr/bin/python3 -P -c '
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
from hydra_control import theme, tray
from hydra_control.window import MainWindow
from hydra_control.demo import DemoTransport
from hydra_control.mouse import Mouse
app = QApplication([])
theme.apply(app)
window = MainWindow(lambda: Mouse(DemoTransport(), sleep=lambda _: None))
loop = QEventLoop()
window.worker.idle.connect(loop.quit)
QTimer.singleShot(5000, loop.quit)
if window.busy:
    loop.exec()
window.close()
if not window.connected:
    raise SystemExit(1)'; then
    echo "The staged app failed its startup check." >&2
    exit 12
fi

rule=/etc/udev/rules.d/70-hydra-control.rules
if ! cmp -s packaging/70-hydra-control.rules "$rule"; then
    if "$auto"; then exit 13; fi
    sudo install -Dm644 packaging/70-hydra-control.rules "$rule"
    if ! { sudo udevadm control --reload-rules &&
        sudo udevadm trigger --action=add --subsystem-match=hidraw; }; then
        echo "Restart your computer so the app gets access to the mouse." >&2
    fi
fi

# Version 0.1 was called Naga Tuner: carry over its mapping backup, then remove it.
config="${XDG_CONFIG_HOME:-$HOME/.config}"
if [[ -f "$config/naga-tuner/original-buttons.json" && ! -e "$config/hydra-control/original-buttons.json" ]]; then
    install -Dm644 "$config/naga-tuner/original-buttons.json" "$config/hydra-control/original-buttons.json"
fi
rm -rf "$HOME/.local/share/naga-tuner"
rm -f "$HOME/.local/bin/naga-tuner" "$HOME/.local/share/applications/naga-tuner.desktop"
if [[ -e /etc/udev/rules.d/70-naga-tuner.rules ]]; then
    if "$auto"; then exit 13; fi
    sudo rm -f /etc/udev/rules.d/70-naga-tuner.rules
fi

# The data directories and command scripts stay put when versions change.
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$new/hydra-control" /usr/bin/python3 -P -c '
from hydra_control.storage import migrate
migrate()'
install -m644 update.sh uninstall.sh "$root/"
previous="$root/previous"
legacy="$root/hydra_control"
if [[ -d "$legacy" && ! -L "$legacy" ]]; then
    if [[ -e "$app" || ! -f "$legacy/__init__.py" ]]; then
        echo "Unexpected installation layout. Keeping both folders." >&2
        exit 1
    fi
    # Stage a compatible rollback copy before retiring the old flat layout.
    mkdir "$app"
    cp -R "$legacy" "$app/hydra_control"
    for file in version source commit; do
        if [[ -f "$root/$file" ]]; then cp "$root/$file" "$app/"; fi
    done
    # Legacy builds put their profiles, logs and backups together. Redirect
    # their entry point so rollback shares the migrated files.
    if [[ -f "$app/hydra_control/__main__.py" ]]; then
        cp hydra_control/storage.py "$app/hydra_control/"
        sed -i -e '1i from . import storage' \
            -e 's/backup.default_path()/storage.BACKUPS \/ "original-buttons.json"/g' \
            -e 's/path.with_name("library.json")/storage.CONFIG \/ "library.json"/g' \
            -e 's/path.with_name("update.log")/storage.LOGS \/ "update.log"/g' \
            -e 's/folder := update_folder()/folder := storage.ROOT/g' \
            -e 's/folder := source_folder()/folder := storage.ROOT/g' \
            "$app/hydra_control/__main__.py"
    fi
fi
# Older updaters inspect __init__.py and restart via python -m hydra_control.
# Keep a temporary bridge until the first normal launch of the executable.
if [[ -f "$app/hydra_control/__init__.py" && ! -f "$app/hydra-control" ]]; then
    mkdir "$new/hydra_control"
    cp hydra_control/__init__.py "$new/hydra_control/"
    cat > "$new/hydra_control/__main__.py" <<'BRIDGE'
import os, sys
from pathlib import Path
program = Path(__file__).resolve().parents[1] / "hydra-control"
os.execv(sys.executable, [sys.executable, "-I", str(program), *sys.argv[1:]])
BRIDGE
    touch "$new/.upgrade-bridge"
fi
if [[ -d "$app" ]]; then
    old="$new.old"
    mv -T "$app" "$old"
    if ! mv -T "$new" "$app"; then
        mv -T "$old" "$app"
        exit 1
    fi
    if cmp -s "$old/hydra-control" "$app/hydra-control"; then
        rm -rf "$old"
    else
        rm -rf "$previous"
        mv -T "$old" "$previous"
    fi
else
    mv -T "$new" "$app"
fi
if [[ -d "$legacy" && ! -L "$legacy" ]]; then
    # The running 0.7 updater still checks this path and restarts from it.
    rm -rf "$legacy"
    ln -s app/hydra_control "$legacy"
    rm -f "$root/__pycache__"/release.*.pyc
    rmdir "$root/__pycache__" 2>/dev/null || true
    rm -f "$root/version" "$root/source" "$root/commit" "$root/release.py"
    if [[ -f "$root.previous/hydra_control/__init__.py" ]]; then
        rm -rf "$root.previous"
    fi
fi

mkdir -p "$bin" "$HOME/.local/share/applications"
install -Dm644 hydra_control/hydra-control.svg \
    "$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg"
# Rollback may restore an older Python package.
cat > "$bin/hydra-control" <<'LAUNCH'
#!/bin/sh
app="$HOME/.local/share/hydra-control/app"
if [ -f "$app/hydra-control" ]; then
    exec /usr/bin/python3 -I "$app/hydra-control" "$@"
fi
PYTHONPATH="$app" exec /usr/bin/python3 -P -m hydra_control "$@"
LAUNCH
chmod 755 "$bin/hydra-control"
# The icon by its full path, so a stale icon cache can't leave it blank.
sed -e "s|^Exec=.*|Exec=\"$bin/hydra-control\"|" \
    -e "s|^Icon=.*|Icon=$HOME/.local/share/icons/hicolor/scalable/apps/hydra-control.svg|" packaging/hydra-control.desktop \
    > "$HOME/.local/share/applications/hydra-control.desktop"
echo "Installed. Open Hydra Control from your app menu, or run: $bin/hydra-control"
